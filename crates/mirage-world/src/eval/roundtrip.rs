use super::*;
use mirage_ir::codec::{decode_ir, encode_ir};

fn lit(n: i64) -> IrExpr {
    IrExpr::synth(Ty::Int, IrKind::IntLit(n))
}

fn neg(e: IrExpr) -> IrExpr {
    IrExpr::synth(
        Ty::Int,
        IrKind::Unary {
            op: UnOp::Neg,
            expr: Box::new(e),
        },
    )
}

fn run(expr: &IrExpr) -> (Result<Value, MirageError>, u64) {
    let mut ev = Evaluator {
        contracts: ContractMode::Unchecked,
        bricks_by_hash: &BTreeMap::new(),
        env: Vec::new(),
        fuel_used: 0,
    };
    let result = ev.eval(expr);
    (result, ev.fuel_used)
}

fn boolean(b: bool) -> IrExpr {
    IrExpr::synth(Ty::Bool, IrKind::BoolLit(b))
}

fn binary(op: BinOp, left: IrExpr, right: IrExpr) -> IrExpr {
    let ty = match op {
        BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div | BinOp::Mod => Ty::Int,
        _ => Ty::Bool,
    };
    IrExpr::synth(
        ty,
        IrKind::Binary {
            op,
            left: Box::new(left),
            right: Box::new(right),
        },
    )
}

fn check(expr: &IrExpr, expected: Result<Value, &'static str>, fuel: u64) -> Vec<u8> {
    let before = run(expr);
    assert_eq!(
        before.0.as_ref().map_err(|e| e.code.as_str()),
        expected.as_ref().map_err(|e| *e)
    );
    assert_eq!(before.1, fuel);
    let mut bytes = Vec::new();
    encode_ir(&mut bytes, expr);
    let decoded = decode_ir(&bytes).unwrap();
    assert_eq!(&decoded, expr);
    assert_eq!(run(&decoded), before);
    let mut again = Vec::new();
    encode_ir(&mut again, &decoded);
    assert_eq!(again, bytes);
    for end in 0..bytes.len() {
        assert_eq!(
            decode_ir(&bytes[..end]).unwrap_err().code,
            "C010_CODEC_DECODE"
        );
    }
    again.push(0);
    assert_eq!(decode_ir(&again).unwrap_err().code, "C010_CODEC_DECODE");
    bytes
}

fn truth(op: BinOp, left: bool, right: bool) -> (bool, bool) {
    match op {
        BinOp::And => (left && right, left),
        BinOp::Or => (left || right, !left),
        BinOp::Eq => (left == right, true),
        BinOp::Ne => (left != right, true),
        _ => unreachable!(),
    }
}

#[test]
fn all_balanced_boolean_trees_at_depth_two() {
    let ops = [BinOp::And, BinOp::Or, BinOp::Eq, BinOp::Ne];
    for bits in 0..1024 {
        let [x, y, z] = [0, 2, 4].map(|shift| ops[(bits >> shift) & 3]);
        let [a, b, c, d] = [6, 7, 8, 9].map(|shift| (bits >> shift) & 1 != 0);
        let left = binary(y, boolean(a), boolean(b));
        let right = binary(z, boolean(c), boolean(d));
        let (l, needs_b) = truth(y, a, b);
        let (r, needs_d) = truth(z, c, d);
        let (value, needs_r) = truth(x, l, r);
        let fuel = 3 + u64::from(needs_b) + u64::from(needs_r) * (2 + u64::from(needs_d));
        let bytes = check(&binary(x, left, right), Ok(Value::Bool(value)), fuel);
        let [a, b, c, d] = [a, b, c, d].map(u8::from);
        assert_eq!(
            bytes,
            [
                2,
                7,
                x.tag(),
                2,
                7,
                y.tag(),
                2,
                2,
                a,
                2,
                2,
                b,
                2,
                7,
                z.tag(),
                2,
                2,
                c,
                2,
                2,
                d
            ]
        );
    }
}

#[test]
fn errors_and_skipped_branches_preserve_fuel() {
    let overflow = neg(neg(lit(i64::MIN)));
    check(&overflow, Err("E003_OVERFLOW"), 3);
    check(&neg(neg(lit(i64::MAX))), Ok(Value::Int(i64::MAX)), 3);
    let div = binary(BinOp::Div, lit(1), lit(0));
    let bad = binary(BinOp::Eq, div.clone(), lit(0));
    for (op, skip) in [(BinOp::And, false), (BinOp::Or, true)] {
        check(
            &binary(op, boolean(skip), bad.clone()),
            Ok(Value::Bool(skip)),
            2,
        );
        check(
            &binary(op, boolean(!skip), bad.clone()),
            Err("E006_DIV_ZERO"),
            6,
        );
    }
    let var = |i| IrExpr::synth(Ty::Int, IrKind::Var(i));
    let bind = |n, e| {
        IrExpr::synth(
            Ty::Int,
            IrKind::Let {
                value: Box::new(lit(n)),
                body: Box::new(e),
            },
        )
    };
    let body = IrExpr::synth(
        Ty::Int,
        IrKind::If {
            cond: Box::new(binary(BinOp::Lt, var(1), var(0))),
            then_br: Box::new(binary(BinOp::Sub, var(0), var(1))),
            else_br: Box::new(div),
        },
    );
    check(&bind(3, bind(10, body.clone())), Ok(Value::Int(7)), 11);
    check(&bind(10, bind(3, body)), Err("E006_DIV_ZERO"), 11);
}

fn fold(lo: i64, hi: i64, fuel_max: i64) -> IrExpr {
    let var = |i| IrExpr::synth(Ty::Int, IrKind::Var(i));
    IrExpr::synth(
        Ty::Int,
        IrKind::ForFold {
            start: Box::new(lit(lo)),
            end: Box::new(lit(hi)),
            fuel_max,
            init: Box::new(lit(0)),
            step: Box::new(binary(BinOp::Add, var(0), var(1))),
        },
    )
}

#[test]
fn fold_limits_survive_encoding() {
    let max = LOOP_FUEL_HARD_MAX;
    for (lo, hi, cap) in [
        (i64::MIN, i64::MAX, i64::MAX),
        (1, 0, 1),
        (0, 0, -1),
        (0, 3, 2),
        (0, max + 1, i64::MAX),
    ] {
        check(&fold(lo, hi, cap), Err("E008_FUEL_EXCEEDED"), 3);
    }
    check(&fold(1, 1, 0), Ok(Value::Int(0)), 4);
    check(
        &fold(i64::MIN, i64::MIN + 1, 1),
        Ok(Value::Int(i64::MIN)),
        7,
    );
    check(
        &fold(0, max, max),
        Ok(Value::Int(max * (max - 1) / 2)),
        4 + 3 * max as u64,
    );
}

#[test]
fn canonical_call_preserves_labels_contract_and_metering() {
    use mirage_core::error::Span;
    use mirage_ir::codec::{decode_canonical_brick, encode_brick_bytes};
    use mirage_ir::ir::{BrickContract, BrickLabels};

    let var = |idx| IrExpr::synth(Ty::Int, IrKind::Var(idx));
    let callee = CanonicalBrick::finalize(
        "inc".into(),
        vec!["n".into()],
        vec![Ty::Int],
        Ty::Int,
        BrickContract::default(),
        binary(BinOp::Add, var(0), lit(1)),
    );
    let call = IrKind::CallBrick {
        callee_hash: callee.merkle_hash.clone(),
        callee_name: callee.name.clone(),
        args: vec![var(0)],
    };
    let contract = BrickContract {
        requires: vec![binary(BinOp::Ge, var(0), lit(0))],
        ensures: vec![binary(BinOp::Gt, var(0), var(1))],
        spend_limit: Some(10),
    };
    let brick = CanonicalBrick::finalize(
        "caller".into(),
        vec!["x".into()],
        vec![Ty::Int],
        Ty::Int,
        contract,
        IrExpr::new(Ty::Int, call, Span { line: 3, col: 7 }),
    );
    let encode =
        |b: &CanonicalBrick| encode_brick_bytes(&b.param_types, &b.return_ty, &b.contract, &b.body);
    let bytes = encode(&brick);
    let labels = BrickLabels::from_brick(&brick);
    let decoded = decode_canonical_brick(&bytes, &brick.merkle_hash, &labels).unwrap();
    assert_eq!(decoded, brick);
    assert_eq!(decoded.body.span, Span::default());
    assert_eq!(encode(&decoded), bytes);
    let all = BTreeMap::from([(callee.name.clone(), callee)]);
    for b in [&brick, &decoded] {
        let args = vec![Value::Int(41)];
        assert!(eval_brick_requires(b, &args, &all).unwrap());
        assert!(!eval_brick_requires(b, &[Value::Int(-1)], &all).unwrap());
        let (out, fuel) = eval_brick_metered(b, args.clone(), &all).unwrap();
        assert_eq!((&out, fuel), (&Value::Int(42), 5));
        assert!(eval_brick_ensures(b, &args, &out, &all).unwrap());
        assert!(!eval_brick_ensures(b, &args, &args[0], &all).unwrap());
    }
}

fn wide_answer(op: BinOp, a: i64, b: i64) -> Result<Value, &'static str> {
    let (x, y) = (i128::from(a), i128::from(b));
    let wide = match op {
        BinOp::Add => x + y,
        BinOp::Sub => x - y,
        BinOp::Mul => x * y,
        BinOp::Div | BinOp::Mod if y == 0 => return Err("E006_DIV_ZERO"),
        BinOp::Mod if a == i64::MIN && b == -1 => return Err("E003_OVERFLOW"),
        BinOp::Div => x / y,
        BinOp::Mod => x % y,
        _ => unreachable!(),
    };
    i64::try_from(wide)
        .map(Value::Int)
        .map_err(|_| "E003_OVERFLOW")
}

fn build_arithmetic_brick(op: BinOp, local: i64, bits: usize) -> CanonicalBrick {
    use mirage_ir::ir::BrickContract;

    let [l, r, fallback] = [0, 1, 2].map(|n| (bits >> n) & 1);
    let cond = bits & 8 != 0;
    let var = |i| IrExpr::synth(Ty::Int, IrKind::Var(i));
    let branch = IrExpr::synth(
        Ty::Int,
        IrKind::If {
            cond: Box::new(boolean(cond)),
            then_br: Box::new(binary(op, var(l), var(r))),
            else_br: Box::new(var(fallback)),
        },
    );
    let body = IrExpr::synth(
        Ty::Int,
        IrKind::Let {
            value: Box::new(lit(local)),
            body: Box::new(branch),
        },
    );
    let contract = BrickContract {
        spend_limit: (bits & 16 != 0).then_some(12),
        ..Default::default()
    };
    CanonicalBrick::finalize(
        "f".into(),
        vec!["x".into()],
        vec![Ty::Int],
        Ty::Int,
        contract,
        body,
    )
    .with_local_names(vec!["y".into()])
}

fn check_arithmetic_brick(op: BinOp, local: i64, bits: usize) {
    use mirage_ir::codec::{decode_canonical_brick, encode_brick_bytes};
    use mirage_ir::ir::BrickLabels;

    let [l, r, fallback] = [0, 1, 2].map(|n| (bits >> n) & 1);
    let cond = bits & 8 != 0;
    let brick = build_arithmetic_brick(op, local, bits);
    let bytes = encode_brick_bytes(
        &brick.param_types,
        &brick.return_ty,
        &brick.contract,
        &brick.body,
    );
    let decoded =
        decode_canonical_brick(&bytes, &brick.merkle_hash, &BrickLabels::from_brick(&brick))
            .unwrap();
    assert_eq!(decoded, brick);
    for arg in ARITHMETIC_VALUES {
        let vars = [local, arg];
        let expected = if cond {
            wide_answer(op, vars[l], vars[r])
        } else {
            Ok(Value::Int(vars[fallback]))
        };
        for initial in [0, u64::MAX - 6] {
            let mut ev = Evaluator {
                bricks_by_hash: &BTreeMap::new(),
                env: vec![Value::Int(arg)],
                fuel_used: initial,
                contracts: ContractMode::Unchecked,
            };
            let result = ev.eval(&decoded.body);
            assert_eq!(
                result.as_ref().map_err(|e| e.code.as_str()),
                expected.as_ref().map_err(|e| *e)
            );
            assert_eq!(ev.env, [Value::Int(arg)]);
            assert_eq!(
                ev.fuel_used,
                initial.saturating_add(if cond { 7 } else { 5 })
            );
        }
    }
}

const ARITHMETIC_VALUES: [i64; 5] = [i64::MIN, -1, 0, 1, i64::MAX];

#[test]
fn scoped_arithmetic_bricks() {
    for op in [BinOp::Add, BinOp::Sub, BinOp::Mul, BinOp::Div, BinOp::Mod] {
        for local in ARITHMETIC_VALUES {
            for bits in 0..32 {
                check_arithmetic_brick(op, local, bits);
            }
        }
    }
}

#[test]
fn transitive_calls_charge_failed_bodies_and_restore_the_environment() {
    use mirage_ir::ir::BrickContract;
    let var = || IrExpr::synth(Ty::Int, IrKind::Var(0));
    let make = |name: &str, body, contract| {
        CanonicalBrick::finalize(
            name.into(),
            vec!["x".into()],
            vec![Ty::Int],
            Ty::Int,
            contract,
            body,
        )
    };
    let contract = BrickContract {
        requires: vec![binary(BinOp::Ge, var(), lit(0))],
        ensures: vec![binary(BinOp::Gt, var(), lit(0))],
        spend_limit: None,
    };
    let leaf = make("leaf", binary(BinOp::Div, lit(10), var()), contract);
    let call = |b: &CanonicalBrick| {
        IrExpr::synth(
            Ty::Int,
            IrKind::CallBrick {
                callee_hash: b.merkle_hash.clone(),
                callee_name: b.name.clone(),
                args: vec![var()],
            },
        )
    };
    let middle = make("middle", call(&leaf), BrickContract::default());
    let root = make("root", call(&middle), BrickContract::default());
    let all = BTreeMap::from([(leaf.name.clone(), leaf), (middle.name.clone(), middle)]);
    let index = index_bricks(&all);
    for (arg, expected, fuel) in [
        (-1, Err("E012_REQUIRES_FAILED"), 4),
        (0, Err("E006_DIV_ZERO"), 7),
        (11, Err("E013_ENSURES_FAILED"), 7),
        (2, Ok(Value::Int(5)), 7),
    ] {
        for initial in [0, u64::MAX - 5] {
            let mut ev = Evaluator {
                bricks_by_hash: &index,
                env: vec![Value::Int(arg)],
                fuel_used: initial,
                contracts: ContractMode::All,
            };
            let result = ev.eval_brick_body(&root);
            assert_eq!(
                result.as_ref().map_err(|e| e.code.as_str()),
                expected.as_ref().map_err(|e| *e)
            );
            assert_eq!(ev.fuel_used, initial.saturating_add(fuel));
            assert_eq!(ev.env, [Value::Int(arg)]);
        }
    }
}
