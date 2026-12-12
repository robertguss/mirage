use super::*;

fn frame(argument: i64, fuel_used: u64) -> Evaluator<'static, i64> {
    static EMPTY: BTreeMap<String, &CanonicalBrick> = BTreeMap::new();
    let mut env = Vec::with_capacity(3);
    env.push(argument);
    Evaluator { bricks_by_hash: &EMPTY, env, fuel_used, contracts: ContractMode::All }
}

#[kani::proof]
#[kani::unwind(4)]
fn nested_scope_restoration() {
    let (arg, first, second): (i64, i64, i64) = kani::any();
    let index: usize = kani::any();
    kani::assume(index < 3);
    let fail: bool = kani::any();
    let mut ev = frame(arg, 0);
    let result = ev.with_binding(first, |outer| {
        let result = outer.with_binding(second, |inner| {
            assert_eq!(inner.env.len(), 3);
            let value = *inner.binding(index);
            if fail { Err(value) } else { Ok(value) }
        });
        assert_eq!(outer.env.len(), 2);
        assert_eq!(*outer.binding(0), first);
        assert_eq!(*outer.binding(1), arg);
        result
    });
    assert_eq!(ev.env.len(), 1);
    assert_eq!(*ev.binding(0), arg);
    let expected = [second, first, arg][index];
    assert_eq!(result, if fail { Err(expected) } else { Ok(expected) });
    kani::cover!(fail && first != second && index == 0);
    kani::cover!(!fail && arg != first && index == 2);
}

#[kani::proof]
#[kani::unwind(4)]
fn nested_call_fuel_and_isolation() {
    let (initial, before, nested, after): (u64, u64, u64, u64) = kani::any();
    let (arg, x, y): (i64, i64, i64) = kani::any();
    let fail: bool = kani::any();
    let mut ev = frame(arg, initial);
    if kani::any() {
        ev.contracts = ContractMode::Callees;
    }
    let result = ev.call_frame(vec![x], |child| {
        assert_eq!(child.fuel_used, 0);
        assert_eq!(child.contracts, ContractMode::All);
        child.charge(before);
        let output = child.call_frame(vec![y], |leaf| {
            assert_eq!(leaf.contracts, ContractMode::All);
            assert_eq!(leaf.env.len(), 1);
            assert_eq!(leaf.fuel_used, 0);
            leaf.charge(nested);
            if fail { Err(()) } else { Ok(*leaf.binding(0)) }
        })?;
        assert_eq!(*child.binding(0), x);
        child.charge(after);
        Ok(output)
    });
    let total = u128::from(initial)
        + u128::from(before)
        + u128::from(nested)
        + if fail { 0 } else { u128::from(after) };
    assert_eq!(ev.fuel_used, total.min(u128::from(u64::MAX)) as u64);
    assert_eq!(result, if fail { Err(()) } else { Ok(y) });
    assert_eq!(ev.env.len(), 1);
    assert_eq!(*ev.binding(0), arg);
    kani::cover!(fail && nested > 0 && total < u128::from(u64::MAX));
    kani::cover!(!fail && total > u128::from(u64::MAX));
    kani::cover!(!fail && arg != x && x != y && y != arg);
}

fn predicate(i: u8, flags: u8, faults: u8) -> Result<bool, u8> {
    if faults & (1 << i) != 0 { Err(i) } else { Ok(flags & (1 << i) != 0) }
}

#[kani::proof]
#[kani::unwind(4)]
fn contract_order_and_result_binding() {
    let (flags, faults): (u8, u8) = kani::any();
    let (arg, output): (i64, i64) = kani::any();
    let (initial, body_cost, clause_cost): (u64, u64, u64) = kani::any();
    let mut ev = frame(arg, initial);
    let step = std::cell::Cell::new(0u8);
    let result = ev.invoke(
        &[0u8, 1],
        &[3, 4],
        |ctx, &i| {
            assert_eq!(step.get(), i);
            step.set(i + 1);
            if i < 2 {
                assert_eq!(ctx.env.len(), 1);
                assert_eq!(*ctx.binding(0), arg);
            } else {
                assert_eq!(ctx.env.len(), 2);
                assert_eq!(*ctx.binding(0), output);
                assert_eq!(*ctx.binding(1), arg);
            }
            ctx.charge(clause_cost);
            predicate(i, flags, faults)
        },
        |ctx| {
            assert_eq!(step.get(), 2);
            step.set(3);
            ctx.charge(body_cost);
            if faults & 4 != 0 { Err(2) } else { Ok(output) }
        },
        |phase| if phase == ContractPhase::Requires { 5 } else { 6 },
    );
    let failed = faults | (!flags & 0b11011);
    let first = (failed | 0b100000).trailing_zeros() as u8;
    let expected = if first == 5 {
        Ok(output)
    } else if faults & (1 << first) != 0 {
        Err(first)
    } else if first < 2 {
        Err(5)
    } else {
        Err(6)
    };
    assert_eq!(result, expected);
    assert_eq!(step.get(), (first + 1).min(5));
    assert_eq!(ev.env.len(), 1);
    assert_eq!(*ev.binding(0), arg);
    let cost = if first < 2 { 0 } else { body_cost };
    assert_eq!(ev.fuel_used, initial.saturating_add(cost));
    kani::cover!(result == Err(5));
    kani::cover!(result == Err(2));
    kani::cover!(result == Err(6));
    kani::cover!(result == Err(4));
    kani::cover!(result.is_ok() && arg != output);
}
