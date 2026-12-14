use super::*;
use JsonVal::{Arr, Int, Str};
use mirage_ir::codec::{decode_canonical_brick, encode_brick_bytes};
use mirage_ir::ir::BrickLabels;
use mirage_lang::checker::{CheckOptions, check_source};

mod builtins;
mod bytes;
mod maps;

type Program = BTreeMap<String, CanonicalBrick>;

fn terms(xs: &[IrExpr]) -> JsonVal {
    Arr(xs.iter().map(term).collect())
}

fn arm(arm: &mirage_ir::ir::MatchArmIr) -> JsonVal {
    let tag = match &arm.pat {
        MatchPatIr::Ok => "ok",
        MatchPatIr::Err => "err",
        MatchPatIr::Some => "some",
        MatchPatIr::None => "none",
        MatchPatIr::EnumVariant { enum_name, variant } => {
            return Arr(vec![
                Str("enum".into()),
                Str(enum_name.clone()),
                Str(variant.clone()),
                term(&arm.body),
            ]);
        }
    };
    Arr(vec![Str(tag.into()), term(&arm.body)])
}

fn term(expr: &IrExpr) -> JsonVal {
    let tag = |s: &str| Str(s.into());
    Arr(match &expr.kind {
        IrKind::IntLit(x) => vec![tag("lit"), Int(*x)],
        IrKind::BoolLit(x) => vec![tag("lit"), JsonVal::Bool(*x)],
        IrKind::BytesLit(bs) => vec![tag("lit"), bytes::encoded(bs)],
        IrKind::StrLit(s) => vec![tag("lit"), Str(s.clone())],
        IrKind::Var(i) => vec![tag("var"), Int(*i as i64)],
        IrKind::Unary { op, expr } => vec![
            tag(match op {
                UnOp::Neg => "neg",
                UnOp::Not => "not",
            }),
            term(expr),
        ],
        IrKind::RecordLit { name, fields } => {
            let ordered = fields
                .iter()
                .map(|(k, v)| Arr(vec![tag(k), term(v)]))
                .collect();
            vec![tag("record"), tag(name), Arr(ordered)]
        }
        IrKind::FieldAccess { base, field } => vec![tag("field"), term(base), tag(field)],
        IrKind::Binary { op, left, right } => {
            vec![tag("bin"), tag(op.symbol()), term(left), term(right)]
        }
        IrKind::Let { value, body } => vec![tag("let"), term(value), term(body)],
        IrKind::If {
            cond,
            then_br,
            else_br,
        } => vec![tag("if"), term(cond), term(then_br), term(else_br)],
        IrKind::EnumLit { enum_name, variant } => {
            vec![tag("enum"), Str(enum_name.clone()), Str(variant.clone())]
        }
        IrKind::OptionNone => vec![tag("none")],
        IrKind::OptionSome(v) => vec![tag("some"), term(v)],
        IrKind::ResultOk(v) => vec![tag("ok"), term(v)],
        IrKind::ResultErr(v) => vec![tag("err"), term(v)],
        IrKind::Match { scrutinee, arms } => vec![
            tag("match"),
            term(scrutinee),
            Arr(arms.iter().map(arm).collect()),
        ],
        IrKind::Builtin { op, args } => vec![tag("builtin"), tag(op.name()), terms(args)],
        IrKind::CallBrick {
            callee_hash, args, ..
        } => vec![tag("call"), Str(callee_hash.clone()), terms(args)],
        IrKind::ForFold {
            start,
            end,
            fuel_max,
            init,
            step,
        } => {
            vec![
                tag("fold"),
                term(start),
                term(end),
                Int(*fuel_max),
                term(init),
                term(step),
            ]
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
    let bytes = encode_brick_bytes(
        &brick.param_types,
        &brick.return_ty,
        &brick.contract,
        &brick.body,
    );
    let labels = BrickLabels::from_brick(brick);
    decode_canonical_brick(&bytes, &brick.merkle_hash, &labels).unwrap()
}

fn observed_value(v: &Value) -> JsonVal {
    match v {
        Value::Bytes(bs) => bytes::encoded(bs),
        Value::Budget(n) => JsonVal::obj(vec![("budget", Int(*n))]),
        Value::Map(m) => {
            let items = m
                .iter()
                .map(|(k, v)| (k.clone(), observed_value(v)))
                .collect();
            JsonVal::obj(vec![("map", JsonVal::Obj(items))])
        }
        Value::List(xs) => Arr(xs.iter().map(observed_value).collect()),
        Value::Record { name, fields } => {
            let values = fields
                .iter()
                .map(|(k, v)| (k.clone(), observed_value(v)))
                .collect();
            JsonVal::obj(vec![
                ("record", Str(name.clone())),
                ("fields", JsonVal::Obj(values)),
            ])
        }
        Value::OptionSome(v) => JsonVal::obj(vec![("some", observed_value(v))]),
        Value::ResultOk(v) => JsonVal::obj(vec![("ok", observed_value(v))]),
        Value::ResultErr(v) => JsonVal::obj(vec![("err", observed_value(v))]),
        _ => v.to_json(),
    }
}

fn cases(name: &str, program: &Program, inputs: Vec<Vec<Value>>) -> JsonVal {
    let decoded: Program = program
        .iter()
        .map(|(k, b)| (k.clone(), decode(b)))
        .collect();
    let index = index_bricks(&decoded);
    let entry = &decoded["entry"];
    let mut runs = Vec::new();
    for args in inputs {
        let input = Arr(args
            .iter()
            .enumerate()
            .map(|(i, v)| {
                let mut input = observed_value(v);
                if let (JsonVal::Obj(obj), Some(Ty::Map(k, _))) =
                    (&mut input, entry.param_types.get(i))
                {
                    obj.insert("integerKeys".into(), JsonVal::Bool(**k == Ty::Int));
                }
                input
            })
            .collect());
        let mut ev = Evaluator {
            bricks_by_hash: &index,
            env: args.clone(),
            fuel_used: 0,
            contracts: ContractMode::All,
        };
        let outcome = match ev.eval_brick_body(entry) {
            Ok(v) => JsonVal::obj(vec![("value", observed_value(&v))]),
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
    check_source(src, None, None, &CheckOptions::default())
        .unwrap()
        .bricks
}

fn dispatch_cases() -> Vec<JsonVal> {
    let mut program = compile(
        r#"
brick delta(x: Int, y: Int) -> Int { x - y }
brick other(x: Int, y: Int) -> Int { y - x }
brick single(x: Int) -> Int { x }
brick divide(x: Int) -> Int { 10 / x }
brick increment(y: Int) -> Int { y + 1 }
brick entry(x: Int, y: Int) -> Int { delta(divide(x), increment(y)) }
"#,
    );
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
    let program = compile(
        r#"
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
"#,
    );
    let mut inputs = Vec::new();
    for x in [i64::MIN, -1, 0, 1, 2, 3, 10, 11, i64::MAX] {
        for flag in [false, true] {
            for tag in ["λ", "off", ""] {
                inputs.push(vec![
                    Value::Int(x),
                    Value::Bool(flag),
                    Value::Str(tag.into()),
                ]);
            }
        }
    }
    cases("mixed", &program, inputs)
}

fn fold_cases() -> JsonVal {
    let program = compile(
        r#"
brick zero() -> Int { 0 }
brick add(x: Int, y: Int) -> Int { x + y }
brick step(acc: Int, i: Int, x: Int) -> Int { add(acc, 12 / (x - i)) }
brick entry(n: Int, x: Int) -> Int {
    for i in 0..n max 8 with acc = zero() { step(acc, i, x) }
}
"#,
    );
    let mut inputs = Vec::new();
    for n in -1..=9 {
        for x in [i64::MIN, -1, 0, 1, 4, 7, 8, i64::MAX] {
            inputs.push(vec![Value::Int(n), Value::Int(x)]);
        }
    }
    cases("fold", &program, inputs)
}

fn variant_cases() -> Vec<JsonVal> {
    let source = r#"
brick classify(x: Int, enabled: Bool) -> Result<Option<Int>, Str> {
    if (enabled) {
        if (x == 0) { Ok(None) } else { Ok(Some(12 / x)) }
    } else { Err("offline") }
}
brick bump(x: Int) -> Int { x + 1 }
"#;
    let with_entry = |entry: &str| compile(&[source, entry].concat());
    let direct = with_entry(
        r#"
brick entry(x: Int, enabled: Bool) -> Result<Option<Int>, Str> { classify(x, enabled) }
"#,
    );
    let matched = with_entry(
        r#"
brick entry(x: Int, enabled: Bool) -> Int {
    let y = match classify(x, enabled) {
        Err(tag) => if (tag == "offline") { x } else { 1 / 0 },
        Ok(opt) => match opt {
            None => bump(x),
            Some(x) => bump(x)
        }
    };
    y + x
}
"#,
    );
    let mut inputs = Vec::new();
    for x in [i64::MIN, -2, -1, 0, 1, 2, 12, i64::MAX] {
        for flag in [false, true] {
            inputs.push(vec![Value::Int(x), Value::Bool(flag)]);
        }
    }
    vec![
        cases("variants", &direct, inputs.clone()),
        cases("match", &matched, inputs),
    ]
}

fn replace_entry(program: &mut Program, entry: CanonicalBrick) {
    let updated = CanonicalBrick::finalize(
        entry.name,
        entry.param_names,
        entry.param_types,
        entry.return_ty,
        entry.contract,
        entry.body,
    )
    .with_local_names(entry.local_names)
    .with_privileged_sink(entry.uses_privileged_sink);
    program.insert("entry".into(), updated);
}

fn enum_cases() -> Vec<JsonVal> {
    let mut program = compile(
        r#"
enum Status { Active, Frozen }
brick status(flag: Bool) -> Status {
    if (flag) { Status::Active } else { Status::Frozen }
}
brick entry(flag: Bool, x: Int) -> Int {
    match status(flag) {
        Status::Frozen => x,
        Status::Active => 10 / x
    }
}
"#,
    );
    let inputs = vec![
        vec![Value::Bool(false), Value::Int(0)],
        vec![Value::Bool(true), Value::Int(0)],
        vec![Value::Bool(true), Value::Int(5)],
    ];
    let complete = cases("enum", &program, inputs.clone());
    let mut entry = program.remove("entry").unwrap();
    let IrKind::Match { arms, .. } = &mut entry.body.kind else {
        panic!("expected a match")
    };
    arms.pop().unwrap();
    replace_entry(&mut program, entry);
    vec![complete, cases("missing-arm", &program, inputs)]
}

fn clause_cases() -> JsonVal {
    let program = compile(
        r#"
brick probe(x: Int) -> Int
    requires x >= 0
    ensures result > 0
{ 10 / x }
brick check(x: Int) -> Bool { probe(x) > 1 }
brick entry(x: Int, skip: Bool) -> Int
    requires skip || check(x)
    ensures skip || (check(result) && result != 3)
{ x - 2 }
"#,
    );
    let mut inputs = Vec::new();
    for x in [i64::MIN, -1, 0, 1, 2, 3, 4, 5, 6, 10, 11, i64::MAX] {
        for skip in [false, true] {
            inputs.push(vec![Value::Int(x), Value::Bool(skip)]);
        }
    }
    let group = cases("clauses", &program, inputs);
    for run in group.get("runs").unwrap().as_arr().unwrap() {
        let args = run.get("args").unwrap().as_arr().unwrap();
        let x = args[0].as_i64().unwrap();
        let skip = args[1].as_bool().unwrap();
        let started = skip || (1..=5).contains(&x);
        assert_eq!(
            run.get("fuel"),
            Some(&Int(if started { 3 } else { 0 })),
            "{args:?}"
        );
    }
    group
}

fn nested_record_cases() -> Vec<JsonVal> {
    let source = r#"
record Detail { amount: Int, active: Bool }
record Packet { detail: Detail, original: Option<Detail> }
brick make(x: Int, flag: Bool) -> Detail {
    Detail { active: !flag, amount: -x }
}
brick pack(x: Int, flag: Bool) -> Packet {
    Packet {
        original: if (flag) { Some(Detail { amount: x, active: flag }) } else { None },
        detail: make(x, flag)
    }
}
"#;
    let with_entry = |entry: &str| compile(&[source, entry].concat());
    let direct = with_entry(
        r#"
brick entry(x: Int, flag: Bool) -> Packet { pack(x, flag) }
"#,
    );
    let access = with_entry(
        r#"
brick entry(x: Int, flag: Bool) -> Int {
    let p = pack(x, flag);
    match p.original {
        None => if (p.detail.active) { p.detail.amount } else { 1 / 0 },
        Some(d) => d.amount - p.detail.amount
    }
}
"#,
    );
    let mut inputs = Vec::new();
    for x in [i64::MIN, i64::MIN + 1, -1, 0, 1, 10, i64::MAX] {
        for flag in [false, true] {
            inputs.push(vec![Value::Int(x), Value::Bool(flag)]);
        }
    }
    vec![
        cases("nested-record", &direct, inputs.clone()),
        cases("nested-field", &access, inputs),
    ]
}

fn field_cases() -> Vec<JsonVal> {
    let mut program = compile(
        r#"
record Pair { z: Int, a: Int }
brick pair(x: Int, y: Int) -> Pair { Pair { a: -x, z: 12 / y } }
brick entry(x: Int, y: Int) -> Int { pair(x, y).z }
"#,
    );
    let mut inputs = Vec::new();
    for x in [i64::MIN, 0, i64::MAX] {
        for y in [-1, 0, 2] {
            inputs.push(vec![Value::Int(x), Value::Int(y)]);
        }
    }
    let mut groups = vec![cases("field-order", &program, inputs.clone())];
    let original = program["entry"].clone();
    for name in ["absent-field", "non-record"] {
        let mut entry = original.clone();
        let IrKind::FieldAccess { field, base } = &mut entry.body.kind else {
            panic!("expected field access")
        };
        if name == "absent-field" {
            *field = "missing".into();
        } else {
            **base = IrExpr::synth(Ty::Int, IrKind::Var(0));
        }
        replace_entry(&mut program, entry);
        groups.push(cases(name, &program, inputs.clone()));
    }
    for group in &groups {
        let name = group.get("name").unwrap().as_str().unwrap();
        for run in group.get("runs").unwrap().as_arr().unwrap() {
            let args = run.get("args").unwrap().as_arr().unwrap();
            let x = args[0].as_i64().unwrap();
            let y = args[1].as_i64().unwrap();
            let (cost, error) = match (name, x, y) {
                ("non-record", _, _) => (2, Some("E001_RUNTIME_TYPE")),
                (_, _, 0) => (8, Some("E006_DIV_ZERO")),
                (_, i64::MIN, _) => (10, Some("E003_OVERFLOW")),
                ("absent-field", _, _) => (10, Some("E004_FIELD")),
                _ => (10, None),
            };
            let result = run.get("outcome").unwrap();
            assert_eq!(
                result.get("error").and_then(JsonVal::as_str),
                error,
                "{name} {args:?}"
            );
            assert_eq!(run.get("fuel"), Some(&Int(cost)), "{name} {args:?}");
        }
    }
    groups
}

#[test]
fn rejected_record_sources() {
    for (ty, body, code) in [
        ("Pair", "Pair { z: 1 }", "T009_MISSING_FIELD"),
        ("Pair", "Pair { a: 2, z: 3, a: 4 }", "T008_DUP_FIELD"),
        ("Int", "Pair { z: 1, a: 2 }.missing", "T007_UNKNOWN_FIELD"),
        ("Int", "x.z", "T007_UNKNOWN_FIELD"),
    ] {
        let src =
            format!("record Pair {{ z: Int, a: Int }} brick entry(x: Int) -> {ty} {{ {body} }}");
        let err = check_source(&src, None, None, &CheckOptions::default()).unwrap_err();
        assert_eq!(err.code, code, "{body}");
    }
}

#[test]
fn decoded_call_cases() {
    let mut groups = dispatch_cases();
    groups.extend([mixed_cases(), fold_cases()]);
    groups.extend(variant_cases());
    groups.extend(enum_cases());
    groups.push(clause_cases());
    groups.extend(nested_record_cases());
    groups.extend(field_cases());
    groups.extend(builtins::groups());
    groups.extend(bytes::groups());
    groups.extend(maps::groups());
    let mut outcomes = BTreeMap::new();
    for group in &groups {
        for run in group.get("runs").unwrap().as_arr().unwrap() {
            let result = run.get("outcome").unwrap();
            let key = result
                .get("error")
                .and_then(JsonVal::as_str)
                .unwrap_or("value");
            *outcomes.entry(key).or_insert(0) += 1;
        }
    }
    assert_eq!(
        outcomes,
        BTreeMap::from([
            ("value", 1131),
            ("E001_RUNTIME_TYPE", 9),
            ("E003_OVERFLOW", 41),
            ("E004_FIELD", 4),
            ("E005_CALLEE_MISSING", 12),
            ("E006_DIV_ZERO", 98),
            ("E007_MATCH_FAIL", 2),
            ("E008_FUEL_EXCEEDED", 16),
            ("E009_BOUNDS", 100),
            ("E010_BUDGET_EXHAUSTED", 13),
            ("E012_REQUIRES_FAILED", 7),
            ("E013_ENSURES_FAILED", 4),
            ("T011_ARITY", 12),
        ])
    );
    if let Some(path) = std::env::var_os("MIRAGE_CALL_CASES") {
        let names = (u8::MIN..=u8::MAX)
            .filter_map(BuiltinOp::from_tag)
            .map(|op| Str(op.name().into()))
            .collect();
        let corpus = JsonVal::obj(vec![("builtins", Arr(names)), ("groups", Arr(groups))]);
        std::fs::write(path, corpus.to_compact_string()).unwrap();
    }
}
