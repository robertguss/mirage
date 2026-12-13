use super::*;
use mirage_ir::codec::scoped::{Program, roundtrip_program};

fn check_wide(op: BinOp, a: i64, b: i64, wide: i128) {
    let result = arithmetic(op, Some(a), Some(b));
    match i64::try_from(wide) {
        Ok(value) => assert_eq!(result.unwrap(), value),
        Err(_) => {
            assert!(matches!(result, Err(ArithmeticError::Overflow(_))));
        }
    }
}

#[kani::proof]
fn add_sub_wide() {
    let (a, b): (i64, i64) = kani::any();
    let (x, y) = (i128::from(a), i128::from(b));
    check_wide(BinOp::Add, a, b, x + y);
    check_wide(BinOp::Sub, a, b, x - y);
    kani::cover!(x + y > i128::from(i64::MAX));
    kani::cover!(x - y < i128::from(i64::MIN));
}

#[kani::proof]
fn multiply_wide() {
    let (a, b): (i64, i64) = kani::any();
    let wide = i128::from(a) * i128::from(b);
    check_wide(BinOp::Mul, a, b, wide);
    kani::cover!(wide > i128::from(i64::MAX));
    kani::cover!(wide < i128::from(i64::MIN));
}

#[kani::proof]
#[kani::solver(z3)]
fn full_width_division_and_remainder() {
    let (a, b): (i64, i64) = kani::any();
    let div = arithmetic(BinOp::Div, Some(a), Some(b));
    let rem = arithmetic(BinOp::Mod, Some(a), Some(b));
    if b == 0 {
        assert!(matches!(div, Err(ArithmeticError::Zero(_))));
        assert!(matches!(rem, Err(ArithmeticError::Zero(_))));
    } else if a == i64::MIN && b == -1 {
        assert!(matches!(div, Err(ArithmeticError::Overflow(_))));
        assert!(matches!(rem, Err(ArithmeticError::Overflow(_))));
    } else {
        assert_eq!(div.unwrap(), a / b);
        assert_eq!(rem.unwrap(), a % b);
    }
    kani::cover!(a == i64::MIN && b == -1);
    kani::cover!(b == 0);
    kani::cover!(a == i64::MIN && b == i64::MAX);
}

#[kani::proof]
fn division_and_remainder() {
    let a = if kani::any() {
        i64::MIN
    } else {
        i64::from(kani::any::<i8>())
    };
    let b = i64::from(kani::any::<i8>());
    let div = arithmetic(BinOp::Div, Some(a), Some(b));
    let rem = arithmetic(BinOp::Mod, Some(a), Some(b));
    if b == 0 {
        assert!(matches!(div, Err(ArithmeticError::Zero(_))));
        assert!(matches!(rem, Err(ArithmeticError::Zero(_))));
    } else if a == i64::MIN && b == -1 {
        assert!(matches!(div, Err(ArithmeticError::Overflow(_))));
        assert!(matches!(rem, Err(ArithmeticError::Overflow(_))));
    } else {
        let (q, r) = (i128::from(div.unwrap()), i128::from(rem.unwrap()));
        assert_eq!(q * i128::from(b) + r, i128::from(a));
        assert!(r.abs() < i128::from(b).abs());
        assert!(r == 0 || (r < 0) == (a < 0));
    }
    kani::cover!(b == 0);
    kani::cover!(a == i64::MIN && b == -1);
    kani::cover!(a < 0 && b > 1);
}

fn execute(p: Program, arg: i64, initial: u64) -> (Result<i64, ArithmeticError>, u64) {
    static EMPTY: BTreeMap<String, &CanonicalBrick> = BTreeMap::new();
    let mut ev = Evaluator {
        contracts: ContractMode::Unchecked,
        bricks_by_hash: &EMPTY,
        env: Vec::with_capacity(2),
        fuel_used: initial,
    };
    ev.env.push(arg);
    ev.charge(2);
    let result = ev.with_binding(p.value, |ev| {
        ev.charge(2);
        ev.branch(p.condition, &Some(p.op), &None, |ev, op| {
            ev.charge(1);
            match op {
                Some(op) => {
                    ev.charge(2);
                    arithmetic(*op, Some(*ev.binding(p.left)), Some(*ev.binding(p.right)))
                }
                None => Ok(*ev.binding(p.fallback)),
            }
        })
    });
    assert_eq!(ev.env.len(), 1);
    assert_eq!(*ev.binding(0), arg);
    (result, ev.fuel_used)
}

fn verify_program(limit: Option<i64>) {
    let index = || usize::from(kani::any::<bool>());
    let p = Program {
        value: kani::any(),
        condition: kani::any(),
        limit,
        op: if kani::any() { BinOp::Add } else { BinOp::Sub },
        left: index(),
        right: index(),
        fallback: index(),
    };
    let arg = kani::any();
    let initial = kani::any();
    let decoded = roundtrip_program(p);
    let (result, fuel) = execute(decoded, arg, initial);
    let lookup = |i| {
        if i == 0 {
            i128::from(p.value)
        } else {
            i128::from(arg)
        }
    };
    let expected = if !p.condition {
        lookup(p.fallback)
    } else if p.op == BinOp::Add {
        lookup(p.left) + lookup(p.right)
    } else {
        lookup(p.left) - lookup(p.right)
    };
    match i64::try_from(expected) {
        Ok(value) => assert_eq!(result.unwrap(), value),
        Err(_) => {
            assert!(matches!(result, Err(ArithmeticError::Overflow(_))));
        }
    }
    let total = u128::from(initial) + if p.condition { 7 } else { 5 };
    assert_eq!(fuel, total.min(u128::from(u64::MAX)) as u64);
    kani::cover!(p.condition && i64::try_from(expected).is_err());
    kani::cover!(!p.condition && p.fallback == 1 && p.value != arg);
    kani::cover!(total > u128::from(u64::MAX));
}

#[kani::proof]
#[kani::unwind(4)]
fn scoped_execution_with_limit() {
    verify_program(Some(kani::any()));
}

#[kani::proof]
#[kani::unwind(4)]
fn scoped_execution_without_limit() {
    verify_program(None);
}
