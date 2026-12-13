use mirage_core::json::JsonVal;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::eval::{Value, eval_brick_metered};
use mirage_world::organism::eval_slot_args;

#[test]
fn nested_slot_contracts_stop_at_the_first_failure() {
    let src = r#"
brick leaf(x: Int) -> Int
    requires x >= 0
    requires 20 / (x + 1) >= 0
    ensures result > 0
    ensures 10 / result > 0
{ 10 / x }
brick middle(x: Int) -> Int { leaf(x) }
brick entry(x: Int) -> Int { middle(x) }
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).unwrap();
    for name in ["entry", "middle", "leaf"] {
        let run = |n| eval_slot_args(&m.bricks[name], &[JsonVal::Int(n)], &m.schema, &m.bricks);
        for (input, code) in [
            (-1, "E012_REQUIRES_FAILED"),
            (0, "E006_DIV_ZERO"),
            (11, "E013_ENSURES_FAILED"),
            (i64::MAX, "E003_OVERFLOW"),
        ] {
            let error = run(input).unwrap_err();
            assert_eq!(error.code, code);
            if code.starts_with("E01") {
                assert!(error.message.contains("leaf"));
            }
        }
        let fuel = match name {
            "leaf" => 3,
            "middle" => 5,
            _ => 7,
        };
        assert_eq!(run(2).unwrap(), (Value::Int(5), fuel));
    }
    let raw = eval_brick_metered(&m.bricks["entry"], vec![Value::Int(-1)], &m.bricks).unwrap();
    assert_eq!(raw, (Value::Int(-10), 7));
}

#[test]
fn repeated_shadowing_and_call_arguments_preserve_the_caller() {
    let src = r#"
brick difference(x: Int, y: Int) -> Int
    ensures result == x - y
{ x - y }
brick inner(x: Int) -> Int {
    let x = x + 3;
    let x = x * 2;
    difference(x, 5)
}
brick outer(x: Int) -> Int
    requires x >= -100
    requires x <= 100
    ensures result == x + 1
{ inner(x) - x }
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).unwrap();
    for x in -100..=100 {
        let out =
            eval_slot_args(&m.bricks["outer"], &[JsonVal::Int(x)], &m.schema, &m.bricks).unwrap();
        assert_eq!(out, (Value::Int(x + 1), 18));
    }
}

#[test]
fn failed_nested_call_cannot_publish_state_or_pass_world_fuzz() {
    use mirage_cli::commands::{cmd_world_fuzz, cmd_world_init};
    use mirage_world::organism::{CallRequest, OrganismRuntime};

    let dir = std::env::temp_dir().join(format!("mirage_call_scope_{}", std::process::id()));
    let src = "brick leaf(x: Int) -> Int requires x > 0 { x } brick entry() -> Int { leaf(0) }";
    cmd_world_init(&dir, "enum Color { Red }", &[("entry".into(), src.into())]).unwrap();
    let mut rt = OrganismRuntime::open(&dir, 10, None).unwrap();
    rt.set_state_key("answer".into(), JsonVal::Int(9)).unwrap();
    let req = CallRequest {
        slot_id: "entry".into(),
        args: vec![],
        cred_id: None,
        budget_cost: 3,
        state_key: Some("answer".into()),
        state_arg_index: None,
        read_keys: vec![],
        write_keys: vec![],
        record_wal: true,
    };
    let prior_seq = rt.next_seq;
    assert_eq!(rt.call_slot(&req).unwrap_err().code, "E012_REQUIRES_FAILED");
    assert_eq!(rt.next_seq, prior_seq);
    assert!(rt.wal.is_empty());
    assert_eq!(rt.biz_state["answer"], JsonVal::Int(9));
    assert_eq!(rt.sector2.spent_budget, 0);
    drop(rt);
    let reopened = OrganismRuntime::open(&dir, 10, None).unwrap();
    assert_eq!(reopened.biz_state["answer"], JsonVal::Int(9));
    assert_eq!(reopened.sector2.spent_budget, 0);
    let report = cmd_world_fuzz(&dir, Some(1), Some("entry")).unwrap();
    assert_eq!(
        report.get("invariant").and_then(JsonVal::as_str),
        Some("E012_REQUIRES_FAILED")
    );
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn calls_inside_clauses_enforce_contracts_without_charging_body_fuel() {
    let src = r#"
brick guarded(x: Int) -> Int requires x > 0 { x }
brick pre(x: Int) -> Int requires guarded(x) > 0 { x }
brick post(x: Int) -> Int ensures guarded(result) > 0 { x }
brick skip(x: Int) -> Int { if (x == 0) { 7 } else { guarded(x) } }
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).unwrap();
    let run =
        |name: &str, n| eval_slot_args(&m.bricks[name], &[JsonVal::Int(n)], &m.schema, &m.bricks);
    for name in ["pre", "post"] {
        assert_eq!(run(name, 1).unwrap(), (Value::Int(1), 1));
        let error = run(name, 0).unwrap_err();
        assert_eq!(error.code, "E012_REQUIRES_FAILED");
        assert!(error.message.contains("guarded"));
    }
    assert_eq!(run("skip", 0).unwrap(), (Value::Int(7), 5));
    assert_eq!(run("skip", -1).unwrap_err().code, "E012_REQUIRES_FAILED");
}

#[test]
fn world_fuzz_distinguishes_false_entry_conditions_from_clause_errors() {
    use mirage_cli::commands::{cmd_world_fuzz, cmd_world_init};
    for (name, clause, expected) in [
        ("false_pre", "requires false", None),
        ("false_post", "ensures false", Some("INV_ENSURES_entry")),
        (
            "bad_pre",
            "requires leaf(0) > 0",
            Some("E012_REQUIRES_FAILED"),
        ),
        (
            "bad_post",
            "ensures leaf(result) > 0",
            Some("E012_REQUIRES_FAILED"),
        ),
    ] {
        let dir =
            std::env::temp_dir().join(format!("mirage_clauses_{name}_{}", std::process::id()));
        let src = format!(
            "brick leaf(x: Int) -> Int requires x > 0 {{ x }} brick entry() -> Int {clause} {{ 0 }}"
        );
        cmd_world_init(&dir, "enum Color { Red }", &[("entry".into(), src)]).unwrap();
        let report = cmd_world_fuzz(&dir, Some(1), Some("entry")).unwrap();
        std::fs::remove_dir_all(dir).unwrap();
        assert_eq!(
            report.get("invariant").and_then(JsonVal::as_str),
            expected,
            "{name}"
        );
    }
}
