use super::*;
use mirage_ir::codec::{decode_canonical_brick, encode_brick_bytes};
use mirage_ir::ir::BrickLabels;
use mirage_lang::checker::{CheckOptions, check_source};
use JsonVal::{Arr, Int, Str};

type Program = BTreeMap<String, CanonicalBrick>;

fn terms(xs: &[IrExpr]) -> JsonVal {
    Arr(xs.iter().map(term).collect())
}

fn term(expr: &IrExpr) -> JsonVal {
    let tag = |s: &str| Str(s.into());
    Arr(match &expr.kind {
        IrKind::IntLit(x) => vec![tag("lit"), Int(*x)],
        IrKind::BoolLit(x) => vec![tag("lit"), JsonVal::Bool(*x)],
        IrKind::StrLit(s) => vec![tag("lit"), Str(s.clone())],
        IrKind::Var(i) => vec![tag("var"), Int(*i as i64)],
        IrKind::Binary { op, left, right } => vec![tag("bin"), tag(op.symbol()), term(left), term(right)],
        IrKind::Let { value, body } => vec![tag("let"), term(value), term(body)],
        IrKind::If { cond, then_br, else_br } => vec![tag("if"), term(cond), term(then_br), term(else_br)],
        IrKind::CallBrick { callee_hash, args, .. } => vec![tag("call"), Str(callee_hash.clone()), terms(args)],
        IrKind::ForFold { start, end, fuel_max, init, step } => {
            vec![tag("fold"), term(start), term(end), Int(*fuel_max), term(init), term(step)]
        }
        other => panic!("unsupported call fixture {other:?}"),
    })
}

fn definition(b: &CanonicalBrick) -> JsonVal {
    JsonVal::obj(vec![
        ("hash", Str(b.merkle_hash.clone())),
        ("arity", Int(b.param_types.len() as i64)),
        ("pre", terms(&b.contract.requires)),
        ("body", term(&b.body)),
        ("post", terms(&b.contract.ensures)),
    ])
}

fn decode(brick: &CanonicalBrick) -> CanonicalBrick {
    let bytes = encode_brick_bytes(&brick.param_types, &brick.return_ty, &brick.contract, &brick.body);
    let labels = BrickLabels::from_brick(brick);
    decode_canonical_brick(&bytes, &brick.merkle_hash, &labels).unwrap()
}

fn cases(name: &str, program: &Program, inputs: Vec<Vec<Value>>) -> JsonVal {
    let decoded: Program = program.iter().map(|(k, b)| (k.clone(), decode(b))).collect();
    let index = index_bricks(&decoded);
    let entry = &decoded["entry"];
    let mut runs = Vec::new();
    for args in inputs {
        let input = Arr(args.iter().map(Value::to_json).collect());
        let mut ev = Evaluator { bricks_by_hash: &index, env: args.clone(), fuel_used: 0, contracts: ContractMode::All };
        let outcome = match ev.eval_brick_body(entry) {
            Ok(v) => JsonVal::obj(vec![("value", v.to_json())]),
            Err(e) => JsonVal::obj(vec![("error", Str(e.code))]),
        };
        assert_eq!(ev.env, args);
        runs.push(JsonVal::obj(vec![
            ("args", input),
            ("outcome", outcome),
            ("fuel", Int(i64::try_from(ev.fuel_used).unwrap())),
        ]));
    }
    JsonVal::obj(vec![
        ("name", Str(name.into())),
        ("entry", Str(entry.merkle_hash.clone())),
        ("bricks", Arr(decoded.values().map(definition).collect())),
        ("runs", Arr(runs)),
    ])
}

fn compile(src: &str) -> Program {
    check_source(src, None, None, &CheckOptions::default()).unwrap().bricks
}

fn dispatch_cases() -> Vec<JsonVal> {
    let mut program = compile(r#"
brick delta(x: Int, y: Int) -> Int { x - y }
brick other(x: Int, y: Int) -> Int { y - x }
brick single(x: Int) -> Int { x }
brick divide(x: Int) -> Int { 10 / x }
brick increment(y: Int) -> Int { y + 1 }
brick entry(x: Int, y: Int) -> Int { delta(divide(x), increment(y)) }
"#);
    let mut inputs = Vec::new();
    for x in [-2, 0, 2, i64::MAX] {
        for y in [i64::MIN, -1, 0, 6, i64::MAX] {
            inputs.push(vec![Value::Int(x), Value::Int(y)]);
        }
    }
    let mut groups = vec![cases("ordered", &program, inputs.clone())];
    let entry = program["entry"].clone();
    for (name, target) in [("different-label", "other"), ("wrong-arity", "single")] {
        let link = BTreeMap::from([("delta".into(), program[target].merkle_hash.clone())]);
        program.insert("entry".into(), entry.relink_callees(&link).unwrap());
        groups.push(cases(name, &program, inputs.clone()));
    }
    program.insert("entry".into(), entry);
    program.remove("delta");
    groups.push(cases("missing", &program, inputs));
    groups
}

fn mixed_cases() -> JsonVal {
    let program = compile(r#"
brick is_live(tag: Str) -> Bool { tag == "λ" }
brick checked(x: Int) -> Int
    requires x >= 0
    requires 20 / (x + 1) >= 0
    ensures result > 0
    ensures 10 / result > 0
{ 10 / x }
brick choose(flag: Bool, x: Int, tag: Str) -> Int {
    let flag = flag && is_live(tag);
    if (flag || x == 3) { checked(x) } else { x }
}
brick entry(x: Int, flag: Bool, tag: Str) -> Int {
    let y = choose(flag, x, tag);
    y - x
}
"#);
    let mut inputs = Vec::new();
    for x in [i64::MIN, -1, 0, 1, 2, 3, 10, 11, i64::MAX] {
        for flag in [false, true] {
            for tag in ["λ", "off", ""] {
                inputs.push(vec![Value::Int(x), Value::Bool(flag), Value::Str(tag.into())]);
            }
        }
    }
    cases("mixed", &program, inputs)
}

fn fold_cases() -> JsonVal {
    let program = compile(r#"
brick zero() -> Int { 0 }
brick add(x: Int, y: Int) -> Int { x + y }
brick step(acc: Int, i: Int, x: Int) -> Int { add(acc, 12 / (x - i)) }
brick entry(n: Int, x: Int) -> Int {
    for i in 0..n max 8 with acc = zero() { step(acc, i, x) }
}
"#);
    let mut inputs = Vec::new();
    for n in -1..=9 {
        for x in [i64::MIN, -1, 0, 1, 4, 7, 8, i64::MAX] {
            inputs.push(vec![Value::Int(n), Value::Int(x)]);
        }
    }
    cases("fold", &program, inputs)
}

#[test]
fn decoded_call_cases() {
    let mut groups = dispatch_cases();
    groups.extend([mixed_cases(), fold_cases()]);
    let mut outcomes = BTreeMap::new();
    for group in &groups {
        for run in group.get("runs").unwrap().as_arr().unwrap() {
            let result = run.get("outcome").unwrap();
            let key = result.get("error").and_then(JsonVal::as_str).unwrap_or("value");
            *outcomes.entry(key).or_insert(0) += 1;
        }
    }
    assert_eq!(outcomes, BTreeMap::from([
        ("value", 116),
        ("E003_OVERFLOW", 22),
        ("E005_CALLEE_MISSING", 12),
        ("E006_DIV_ZERO", 41),
        ("E008_FUEL_EXCEEDED", 16),
        ("E012_REQUIRES_FAILED", 2),
        ("E013_ENSURES_FAILED", 1),
        ("T011_ARITY", 12),
    ]));
    if let Some(path) = std::env::var_os("MIRAGE_CALL_CASES") {
        std::fs::write(path, Arr(groups).to_compact_string()).unwrap();
    }
}
