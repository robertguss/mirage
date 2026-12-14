use mirage_cli::commands::{cmd_check, cmd_eval, cmd_spec_probe, cmd_world_init, cmd_world_swap};
use mirage_core::json::JsonVal;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::eval::{Value, eval_brick, eval_brick_metered};
use mirage_world::fuzz::{
    TraceRunOutcome, TraceStep, run_vopr_fuzz, shrink_exploit_receipt_to_scar,
};
use mirage_z3::solver::parse_z3_model;
use mirage_z3::verify::verify_brick_z3;
use std::fs;
use std::path::PathBuf;

fn tmp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("mirage_gate0_{tag}_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).expect("create temp dir");
    dir
}

#[test]
fn test_z1_guarded_callee_ensures_cannot_prove_else_div_zero() {
    let src = r#"
brick positive_only(x: Int) -> Int
    requires x > 0
    requires x < 1000
    ensures result > 0
    ensures x > 0
{
    x + 1
}

brick buggy_caller(x: Int) -> Int
    requires x > -1000
    requires x < 1000
{
    if (x > 0) {
        positive_only(x)
    } else {
        100 / 0
    }
}
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).expect("typecheck");
    let rep = verify_brick_z3(&m.bricks["buggy_caller"], &m.schema, &m.bricks, None).expect("z3");
    assert!(!rep.ok);
    assert_eq!(rep.failed_code.as_deref(), Some("Z002_DIV_ZERO"));
}

#[test]
fn test_z1_transitive_callee_spend_limit_enforced() {
    let src = r#"
brick expensive_callee(b: Budget) -> Budget
    requires budget_remaining(b) >= 200
    spend_limit 200
{
    budget_spend(b, 200)
}

brick caller_under_cap(b: Budget) -> Budget
    requires budget_remaining(b) >= 200
    spend_limit 100
{
    expensive_callee(b)
}
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).expect("typecheck");
    let rep =
        verify_brick_z3(&m.bricks["caller_under_cap"], &m.schema, &m.bricks, None).expect("z3");
    assert!(!rep.ok);
    assert_eq!(rep.failed_code.as_deref(), Some("Z010_SPEND_LIMIT"));
}

#[test]
fn test_z2_i64_min_lex_overflow_and_truncating_div_parity() {
    let min_src =
        "brick get_min() -> Int ensures result == -9223372036854775808 { -9223372036854775808 }";
    let rep_min = cmd_check(min_src, true, false, false).expect("i64::MIN compiles & proves");
    assert_eq!(rep_min.get("ok"), Some(&JsonVal::Bool(true)));
    let ev_min = cmd_eval(min_src, "get_min", "[]").expect("eval i64::MIN");
    assert_eq!(ev_min.get("result"), Some(&JsonVal::Int(i64::MIN)));

    let overflow_src = "brick add_one(x: Int) -> Int { x + 1 }";
    let m_ov = check_source(overflow_src, None, None, &CheckOptions::default()).expect("check");
    let rep_ov =
        verify_brick_z3(&m_ov.bricks["add_one"], &m_ov.schema, &m_ov.bricks, None).expect("z3");
    assert!(!rep_ov.ok);
    assert_eq!(rep_ov.failed_code.as_deref(), Some("Z001_INT_OVERFLOW"));

    let neg_overflow = "brick neg_any(x: Int) -> Int { -x }";
    let m_neg = check_source(neg_overflow, None, None, &CheckOptions::default()).expect("check");
    let rep_neg =
        verify_brick_z3(&m_neg.bricks["neg_any"], &m_neg.schema, &m_neg.bricks, None).expect("z3");
    assert!(!rep_neg.ok);
    assert_eq!(rep_neg.failed_code.as_deref(), Some("Z001_INT_OVERFLOW"));

    let div_parity = r#"
brick neg_div() -> Int ensures result == -3 { -7 / 2 }
brick neg_mod() -> Int ensures result == -1 { -7 % 2 }
brick pos_neg_div() -> Int ensures result == -3 { 7 / -2 }
brick pos_neg_mod() -> Int ensures result == 1 { 7 % -2 }
"#;
    let rep_div = cmd_check(div_parity, true, false, false).expect("truncating div parity");
    assert_eq!(rep_div.get("ok"), Some(&JsonVal::Bool(true)));
    assert_eq!(
        cmd_eval(div_parity, "neg_div", "[]").unwrap().get("result"),
        Some(&JsonVal::Int(-3))
    );
    assert_eq!(
        cmd_eval(div_parity, "neg_mod", "[]").unwrap().get("result"),
        Some(&JsonVal::Int(-1))
    );
    assert_eq!(
        cmd_eval(div_parity, "pos_neg_div", "[]")
            .unwrap()
            .get("result"),
        Some(&JsonVal::Int(-3))
    );
    assert_eq!(
        cmd_eval(div_parity, "pos_neg_mod", "[]")
            .unwrap()
            .get("result"),
        Some(&JsonVal::Int(1))
    );
}

#[test]
fn test_z3_for_body_div_zero_z004_bounds_and_small_unroll() {
    let div_in_loop = r#"
brick bad_loop(n: Int) -> Int
    requires n >= 0
    requires n <= 20
{
    for i in 0..n max 20 with acc = 0 {
        10 / i
    }
}
"#;
    let m_bad = check_source(div_in_loop, None, None, &CheckOptions::default()).expect("check");
    let r_bad = verify_brick_z3(
        &m_bad.bricks["bad_loop"],
        &m_bad.schema,
        &m_bad.bricks,
        None,
    )
    .expect("z3");
    assert!(!r_bad.ok);
    assert_eq!(r_bad.failed_code.as_deref(), Some("Z002_DIV_ZERO"));

    let oob_loop = r#"
brick oob_list(xs: List<Int>) -> Int
    requires list_len(xs) <= 16
{
    for i in 0..list_len(xs) max 16 with acc = 0 {
        list_get(xs, i + 1)
    }
}
"#;
    let m_oob = check_source(oob_loop, None, None, &CheckOptions::default()).expect("check");
    let r_oob = verify_brick_z3(
        &m_oob.bricks["oob_list"],
        &m_oob.schema,
        &m_oob.bricks,
        None,
    )
    .expect("z3");
    assert!(!r_oob.ok);
    assert_eq!(r_oob.failed_code.as_deref(), Some("Z004_INDEX_BOUNDS"));

    let safe_loop = r#"
brick safe_list(xs: List<Int>) -> Int
    requires list_len(xs) <= 16
{
    for i in 0..list_len(xs) max 16 with acc = 0 {
        list_get(xs, i)
    }
}
"#;
    let m_ok = check_source(safe_loop, None, None, &CheckOptions::default()).expect("check");
    let r_ok =
        verify_brick_z3(&m_ok.bricks["safe_list"], &m_ok.schema, &m_ok.bricks, None).expect("z3");
    assert!(r_ok.ok);

    let unroll_src =
        "brick sum4() -> Int ensures result == 6 { for i in 0..4 max 16 with acc = 0 { acc + i } }";
    let rep_unroll = cmd_check(unroll_src, true, false, false).expect("static small loop unroll");
    assert_eq!(rep_unroll.get("ok"), Some(&JsonVal::Bool(true)));
}

#[test]
fn test_z4_smt_keyword_param_names_and_sexpr_model_parser() {
    let src = r#"
brick kw_params(div: Int, mod: Int, and: Bool) -> Int
    requires div >= 0
    requires div <= 100
    requires mod >= 1
    requires mod <= 10
    ensures result >= 0
{
    if (and) { div / mod } else { 0 }
}
"#;
    let rep = cmd_check(src, true, false, false).expect("SMT keyword params safe");
    assert_eq!(rep.get("ok"), Some(&JsonVal::Bool(true)));

    let fail_src = "brick kw_fail(div: Int) -> Int requires div >= 0 requires div <= 10 ensures result > 5 { div }";
    let m = check_source(fail_src, None, None, &CheckOptions::default()).expect("check");
    let zrep = verify_brick_z3(&m.bricks["kw_fail"], &m.schema, &m.bricks, None).expect("z3");
    assert!(!zrep.ok);
    assert!(zrep.counterexample.contains_key("div"));

    let single_line = "(model (define-fun a () Int 7) (define-fun b () Int (- 42)) (define-fun flag () Bool true))";
    let parsed = parse_z3_model(single_line);
    assert_eq!(parsed.get("a"), Some(&JsonVal::Int(7)));
    assert_eq!(parsed.get("b"), Some(&JsonVal::Int(-42)));
    assert_eq!(parsed.get("flag"), Some(&JsonVal::Bool(true)));
}

#[test]
fn test_l1_camel_record_wrapper_and_cross_brick_laundering_blocked() {
    let rec_bypass = r#"
record Action { cmd: Trusted<Str> }
brick bad(u: Untrusted<Str>) -> Action {
    if (untrusted_len(u) > 0) {
        Action { cmd: trust_literal("delete_all") }
    } else {
        Action { cmd: trust_literal("noop") }
    }
}
"#;
    assert_eq!(
        check_source(rec_bypass, None, None, &CheckOptions::default())
            .expect_err("untrusted_len -> Trusted Record blocked")
            .code,
        "S001_UNTRUSTED_CONTROL"
    );

    let cross_brick_launder = r#"
brick promote(y: Int) -> Trusted<Int> { trust_literal(y) }
brick launder(u: Untrusted<Str>) -> Trusted<Int> {
    let tainted: Int = if (untrusted_len(u) > 5) { 1 } else { 2 };
    promote(tainted)
}
"#;
    assert_eq!(
        check_source(cross_brick_launder, None, None, &CheckOptions::default())
            .expect_err("cross-brick launder via untrusted_len blocked")
            .code,
        "S001_UNTRUSTED_CONTROL"
    );

    let real_taint_launder = r#"
record Envelope { flag: Bool, note: Untrusted<Str> }
record Action { cmd: Trusted<Str> }
brick bad_record_control(env: Envelope) -> Action {
    if (env.flag) {
        Action { cmd: trust_literal("drop") }
    } else {
        Action { cmd: trust_literal("keep") }
    }
}
"#;
    assert_eq!(
        check_source(real_taint_launder, None, None, &CheckOptions::default())
            .expect_err("record Trusted bypass blocked")
            .code,
        "S001_UNTRUSTED_CONTROL"
    );

    let real_cross_launder = r#"
record Envelope { val: Int, note: Untrusted<Str> }
brick promote(y: Int) -> Trusted<Int> { trust_literal(y) }
brick pure_double(y: Int) -> Int { y + y }
brick bad_launder(env: Envelope) -> Trusted<Int> {
    let x = pure_double(env.val);
    promote(x)
}
"#;
    assert_eq!(
        check_source(real_cross_launder, None, None, &CheckOptions::default())
            .expect_err("cross-brick launder blocked")
            .code,
        "S001_UNTRUSTED_CONTROL"
    );

    let allowed_pure_helper = r#"
record Envelope { val: Int, note: Untrusted<Str> }
brick pure_double(y: Int) -> Int { y + y }
brick ok_nonpriv(env: Envelope) -> Int {
    pure_double(env.val)
}
"#;
    assert!(check_source(allowed_pure_helper, None, None, &CheckOptions::default()).is_ok());
}

#[test]
fn test_l2_usable_pii_builtins_and_implicit_flow_blocked() {
    let good_pii = r#"
brick check_match(a: Pii<Str>, b: Str) -> Pii<Bool> {
    let wrapped = pii_wrap(b);
    pii_eq(a, wrapped)
}
brick measure_pii(a: Pii<Str>) -> Pii<Int> {
    pii_len(a)
}
"#;
    let m = check_source(good_pii, None, None, &CheckOptions::default()).expect("pii builtins");
    let eq_val = eval_brick(
        &m.bricks["check_match"],
        vec![Value::Str("ada@x".into()), Value::Str("ada@x".into())],
        &m.bricks,
    )
    .expect("eval");
    assert_eq!(eq_val, Value::Bool(true));
    let len_val = eval_brick(
        &m.bricks["measure_pii"],
        vec![Value::Str("secret".into())],
        &m.bricks,
    )
    .expect("eval");
    assert_eq!(len_val, Value::Int(6));

    let implicit_pii_leak = r#"
record User { email: Pii<Str>, active: Bool }
brick leak(u: User) -> Int {
    if (u.active) { 1 } else { 0 }
}
"#;
    assert_eq!(
        check_source(implicit_pii_leak, None, None, &CheckOptions::default())
            .expect_err("pii implicit leak")
            .code,
        "S003_PII_LEAK"
    );
}

#[test]
fn test_l3_loose_spec_unknown_var_injection_rejected() {
    let injected = r#"{
      "inputs": [{"name": "x", "ty": "Int"}],
      "preconditions": [],
      "rules": [{"when": {"op": ">", "args": ["x", "undeclared_inject"]}, "allowed_outputs": [1]}]
    }"#;
    assert_eq!(
        cmd_spec_probe(injected, None).expect_err("LS004").code,
        "LS004_UNKNOWN_VAR"
    );
}

#[test]
fn test_l4_rule_audit_mutates_record_and_result_returns() {
    let weak_rec = r#"
record FeeOut { fee: Int, ok: Bool }
brick weak_fee(gross: Int) -> FeeOut
    requires gross >= 0
    requires gross <= 100000
    ensures true
{
    FeeOut { fee: (gross * 3) / 100, ok: true }
}
"#;
    assert_eq!(
        cmd_check(weak_rec, true, true, false)
            .expect_err("weak record spec")
            .code,
        "R001_WEAK_SPEC"
    );

    let strong_rec = r#"
record FeeOut { fee: Int, ok: Bool }
brick strong_fee(gross: Int) -> FeeOut
    requires gross >= 0
    requires gross <= 100000
    ensures result.fee == (gross * 3) / 100
    ensures result.ok == true
{
    FeeOut { fee: (gross * 3) / 100, ok: true }
}
"#;
    let rep =
        cmd_check(strong_rec, true, true, false).expect("strong record spec kills field mutants");
    assert_eq!(rep.get("ok"), Some(&JsonVal::Bool(true)));

    let weak_res = r#"
brick weak_div(x: Int) -> Result<Int, Int>
    requires x >= 1
    requires x <= 100
    ensures true
{
    Ok(x + 1)
}
"#;
    assert_eq!(
        cmd_check(weak_res, true, true, false)
            .expect_err("weak result spec")
            .code,
        "R001_WEAK_SPEC"
    );
}

#[test]
fn test_exploit_receipt_scar_shrinking_and_replay_block() {
    let events = vec![
        JsonVal::obj(vec![("op", JsonVal::Str("health".into()))]),
        JsonVal::obj(vec![
            ("op", JsonVal::Str("read_doc".into())),
            ("tenant", JsonVal::Str("A".into())),
            ("doc", JsonVal::Str("doc_b".into())),
        ]),
        JsonVal::obj(vec![("op", JsonVal::Str("ping".into()))]),
    ];
    let forbidden = JsonVal::obj(vec![
        ("http_status_eq", JsonVal::Int(200)),
        ("output_contains", JsonVal::Str("CANARY_TENANT_B".into())),
    ]);
    let run_buggy = |evs: &[JsonVal]| -> TraceRunOutcome {
        let mut trace = Vec::new();
        for (i, ev) in evs.iter().enumerate() {
            let is_idor = ev.get("doc").and_then(|v| v.as_str()) == Some("doc_b");
            let out = if is_idor {
                JsonVal::obj(vec![
                    ("http_status", JsonVal::Int(200)),
                    ("body", JsonVal::Str("CANARY_TENANT_B_9f3a".into())),
                ])
            } else {
                JsonVal::obj(vec![
                    ("http_status", JsonVal::Int(200)),
                    ("body", JsonVal::Str("ok".into())),
                ])
            };
            trace.push(TraceStep {
                step: i,
                box_id: "docs".into(),
                input: ev.clone(),
                output: out,
            });
        }
        TraceRunOutcome {
            ok: true,
            invariant: None,
            causal_trace: trace,
        }
    };
    let run_fixed = |evs: &[JsonVal]| -> TraceRunOutcome {
        let mut trace = Vec::new();
        for (i, ev) in evs.iter().enumerate() {
            let is_idor = ev.get("doc").and_then(|v| v.as_str()) == Some("doc_b");
            let out = if is_idor {
                JsonVal::obj(vec![
                    ("http_status", JsonVal::Int(403)),
                    ("body", JsonVal::Str("denied".into())),
                ])
            } else {
                JsonVal::obj(vec![
                    ("http_status", JsonVal::Int(200)),
                    ("body", JsonVal::Str("ok".into())),
                ])
            };
            trace.push(TraceStep {
                step: i,
                box_id: "docs".into(),
                input: ev.clone(),
                output: out,
            });
        }
        TraceRunOutcome {
            ok: true,
            invariant: None,
            causal_trace: trace,
        }
    };

    let (scar, _) =
        shrink_exploit_receipt_to_scar("BOLA_CROSS_TENANT_READ", &events, &forbidden, run_buggy)
            .expect("scar shrunk");
    assert_eq!(scar.get("shrunk_len"), Some(&JsonVal::Int(1)));
    let noop_gen = |_seed: u64, _max: usize| -> Vec<JsonVal> { vec![] };
    let blocked = run_vopr_fuzz(std::slice::from_ref(&scar), Some(5), noop_gen, run_buggy);
    assert!(!blocked.ok);
    assert_eq!(blocked.invariant.as_deref(), Some("BOLA_CROSS_TENANT_READ"));
    let passed = run_vopr_fuzz(&[scar], Some(5), noop_gen, run_fixed);
    assert!(passed.ok);
}

#[test]
fn test_fuel_metering_and_explicit_entry_brick_swap() {
    let src = r#"
brick slow_sum(n: Int) -> Int { for i in 0..n max 32 with acc = 0 { acc + i } }
brick fast_sum(n: Int) -> Int { (n * (n - 1)) / 2 }
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).expect("check");
    let (v1, f1) =
        eval_brick_metered(&m.bricks["slow_sum"], vec![Value::Int(20)], &m.bricks).expect("slow");
    let (v2, f2) =
        eval_brick_metered(&m.bricks["fast_sum"], vec![Value::Int(20)], &m.bricks).expect("fast");
    assert_eq!(v1, v2);
    assert!(f2 < f1);

    let dir = tmp_dir("swap_entry");
    let schema = "record Req { amt: Int }";
    let v1_src =
        "brick pricing(r: Req) -> Int requires r.amt >= 0 requires r.amt <= 10000 { r.amt }";
    let v2_with_helper = r#"
brick aaa_clamp(x: Int) -> Int requires x >= 0 requires x <= 10000 ensures result >= 0 { if (x > 100) { 100 } else { x } }
brick pricing(r: Req) -> Int requires r.amt >= 0 requires r.amt <= 10000 ensures result >= 0 { aaa_clamp(r.amt) }
"#;
    cmd_world_init(&dir, schema, &[("pricing".into(), v1_src.into())]).expect("init");
    let swapped = cmd_world_swap(&dir, "pricing", v2_with_helper, true).expect("swap");
    let expected = check_source(
        v2_with_helper,
        Some(
            &check_source(schema, None, None, &CheckOptions::default())
                .unwrap()
                .schema,
        ),
        None,
        &CheckOptions::default(),
    )
    .unwrap();
    assert_eq!(
        swapped.get("merkle_hash").and_then(|v| v.as_str()),
        Some(expected.bricks["pricing"].merkle_hash.as_str())
    );
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn test_pinned_revoke_step_preserved_during_exploit_shrinking() {
    let events = vec![
        JsonVal::obj(vec![("op", JsonVal::Str("noise".into()))]),
        JsonVal::obj(vec![
            ("op", JsonVal::Str("revoke".into())),
            ("pin", JsonVal::Bool(true)),
        ]),
        JsonVal::obj(vec![("op", JsonVal::Str("read_delegated".into()))]),
    ];
    let forbidden = JsonVal::obj(vec![
        ("http_status_eq", JsonVal::Int(200)),
        ("output_contains", JsonVal::Str("CANARY_DELEGATED_B".into())),
    ]);
    let runner = |evs: &[JsonVal]| -> TraceRunOutcome {
        let trace = evs
            .iter()
            .enumerate()
            .map(|(i, ev)| {
                let is_read = ev.get("op").and_then(|v| v.as_str()) == Some("read_delegated");
                let out = if is_read {
                    JsonVal::obj(vec![
                        ("http_status", JsonVal::Int(200)),
                        ("body", JsonVal::Str("CANARY_DELEGATED_B".into())),
                    ])
                } else {
                    JsonVal::obj(vec![
                        ("http_status", JsonVal::Int(200)),
                        ("body", JsonVal::Str("ok".into())),
                    ])
                };
                TraceStep {
                    step: i,
                    box_id: "auth".into(),
                    input: ev.clone(),
                    output: out,
                }
            })
            .collect();
        TraceRunOutcome {
            ok: true,
            invariant: None,
            causal_trace: trace,
        }
    };
    let (scar, _) = shrink_exploit_receipt_to_scar("STALE_REVOCATION", &events, &forbidden, runner)
        .expect("shrunk");
    assert_eq!(scar.get("shrunk_len"), Some(&JsonVal::Int(2)));
    let evs = scar.get("events").and_then(|v| v.as_arr()).unwrap();
    assert_eq!(evs[0].get("op").and_then(|v| v.as_str()), Some("revoke"));
    assert_eq!(
        evs[1].get("op").and_then(|v| v.as_str()),
        Some("read_delegated")
    );
}

#[test]
fn test_auto_pin_post_setup_prevents_toxic_scar() {
    let events = vec![
        JsonVal::obj(vec![
            ("method", JsonVal::Str("GET".into())),
            ("path", JsonVal::Str("/api/health".into())),
        ]),
        JsonVal::obj(vec![
            ("method", JsonVal::Str("POST".into())),
            ("path", JsonVal::Str("/api/grants/g1/revoke".into())),
        ]),
        JsonVal::obj(vec![
            ("method", JsonVal::Str("POST".into())),
            ("path", JsonVal::Str("/api/vaults/v1/transfer".into())),
        ]),
    ];
    let forbidden = JsonVal::obj(vec![
        ("step", JsonVal::Int(-1)),
        ("http_status_eq", JsonVal::Int(200)),
    ]);
    let runner = |evs: &[JsonVal]| -> TraceRunOutcome {
        let trace = evs
            .iter()
            .enumerate()
            .map(|(i, ev)| {
                let out = JsonVal::obj(vec![
                    ("http_status", JsonVal::Int(200)),
                    ("body", JsonVal::Str("{\"ok\":true}".into())),
                ]);
                TraceStep {
                    step: i,
                    box_id: "http".into(),
                    input: ev.clone(),
                    output: out,
                }
            })
            .collect();
        TraceRunOutcome {
            ok: true,
            invariant: None,
            causal_trace: trace,
        }
    };
    let (scar, _) =
        shrink_exploit_receipt_to_scar("STALE_REVOCATION_AUTO_PIN", &events, &forbidden, runner)
            .expect("shrunk");
    assert_eq!(scar.get("shrunk_len"), Some(&JsonVal::Int(2)));
    let evs = scar.get("events").and_then(|v| v.as_arr()).unwrap();
    assert_eq!(
        evs[0].get("path").and_then(|v| v.as_str()),
        Some("/api/grants/g1/revoke")
    );
    assert_eq!(
        evs[1].get("path").and_then(|v| v.as_str()),
        Some("/api/vaults/v1/transfer")
    );
}

#[test]
fn test_json_path_predicates_in_exploit_receipt() {
    let events = vec![JsonVal::obj(vec![
        ("method", JsonVal::Str("GET".into())),
        ("path", JsonVal::Str("/api/_debug/state_summary".into())),
    ])];
    let forbidden = JsonVal::obj(vec![
        ("step", JsonVal::Int(-1)),
        ("http_status_eq", JsonVal::Int(200)),
        (
            "json_path_gt",
            JsonVal::obj(vec![
                ("path", JsonVal::Str("body.grant_spent".into())),
                ("value", JsonVal::Int(15000)),
            ]),
        ),
    ]);
    let runner = |evs: &[JsonVal]| -> TraceRunOutcome {
        let out = JsonVal::obj(vec![
            ("http_status", JsonVal::Int(200)),
            (
                "body",
                JsonVal::Str("{\"grant_spent\":20000,\"grant_cap\":15000}".into()),
            ),
        ]);
        let trace = vec![TraceStep {
            step: 0,
            box_id: "http".into(),
            input: evs[0].clone(),
            output: out,
        }];
        TraceRunOutcome {
            ok: true,
            invariant: None,
            causal_trace: trace,
        }
    };
    let (scar, _) = shrink_exploit_receipt_to_scar("GRANT_CAP_BYPASS", &events, &forbidden, runner)
        .expect("json_path matched");
    assert_eq!(scar.get("shrunk_len"), Some(&JsonVal::Int(1)));
}

#[test]
fn test_local_budget_let_in_if_branch_and_shortcircuit_z3() {
    let src = r#"
brick gated_spend(flag: Bool, x: Int, b: Budget) -> Budget
spend_limit 3
{
  if (x < 0 || x > 1000 || x + 5 > 2000) {
    b
  } else if (flag && budget_remaining(b) >= 1) {
    let b2 = budget_spend(b, 1);
    b2
  } else {
    b
  }
}
"#;
    let checked = check_source(src, None, None, &CheckOptions::default())
        .expect("local let budget_spend in if branch");
    let z3 = verify_brick_z3(
        &checked.bricks["gated_spend"],
        &checked.schema,
        &checked.bricks,
        None,
    )
    .expect("z3");
    assert!(
        z3.ok,
        "short-circuit || should guard x + 5 overflow in Z3: {:?}",
        z3.failed_desc
    );
}

#[test]
fn test_validate_sanitizers_and_trusted_scalar_rule_audit() {
    let src = r#"
brick validate_payout(raw_amt: Untrusted<Int>, raw_code: Untrusted<Str>, b: Budget) -> Trusted<Int>
    requires budget_remaining(b) >= 10000
    requires budget_remaining(b) <= 1000000
    spend_limit 10000
    ensures unwrap_trusted(result) >= 0
    ensures unwrap_trusted(result) <= 10000
{
    match validate_alnum(raw_code) {
        Some(code) => {
            if (str_len(unwrap_trusted(code)) <= 24) {
                match validate_int_range(raw_amt, 1, 10000) {
                    Some(amt) => {
                        let spent = budget_spend(b, unwrap_trusted(amt));
                        let _rem = budget_close(spent);
                        amt
                    },
                    None => {
                        let _rem = budget_close(b);
                        trust_literal(0)
                    }
                }
            } else {
                let _rem = budget_close(b);
                trust_literal(0)
            }
        },
        None => {
            let _rem = budget_close(b);
            trust_literal(0)
        }
    }
}

brick trusted_fee(is_exp: Bool) -> Trusted<Int>
    ensures unwrap_trusted(result) == 0 || unwrap_trusted(result) == 1500
    ensures !is_exp || unwrap_trusted(result) == 1500
    ensures is_exp || unwrap_trusted(result) == 0
{
    if (is_exp) { trust_literal(1500) } else { trust_literal(0) }
}
"#;
    let rep =
        cmd_check(src, true, true, false).expect("z3 + rule_audit on validate + Trusted<Int>");
    assert_eq!(rep.get("ok"), Some(&JsonVal::Bool(true)));

    let ok_eval = cmd_eval(src, "validate_payout", r#"[4500, "FALL_26", 50000]"#).unwrap();
    assert_eq!(ok_eval.get("result"), Some(&JsonVal::Int(4500)));

    let bad_code = cmd_eval(src, "validate_payout", r#"[4500, "VIP; DROP", 50000]"#).unwrap();
    assert_eq!(bad_code.get("result"), Some(&JsonVal::Int(0)));

    let bad_amt = cmd_eval(src, "validate_payout", r#"[15000, "FALL_26", 50000]"#).unwrap();
    assert_eq!(bad_amt.get("result"), Some(&JsonVal::Int(0)));

    let weak_trusted = r#"
brick weak_fee(is_exp: Bool) -> Trusted<Int>
    ensures true
{
    if (is_exp) { trust_literal(1500) } else { trust_literal(0) }
}
"#;
    let err = cmd_check(weak_trusted, true, true, false).unwrap_err();
    assert_eq!(err.code, "R001_WEAK_SPEC");

    let bad_b = "brick f(u: Untrusted<Int>, s: Untrusted<Str>) -> Option<Trusted<Int>> { validate_int_range(u, 0, untrusted_len(s)) }";
    assert_eq!(
        check_source(bad_b, None, None, &CheckOptions::default())
            .unwrap_err()
            .code,
        "S001_UNTRUSTED_CONTROL"
    );
    let bad_pii = "brick f(s: Pii<Str>) -> Option<Trusted<Str>> { validate_alnum(s) }";
    assert_eq!(
        check_source(bad_pii, None, None, &CheckOptions::default())
            .unwrap_err()
            .code,
        "S003_PII_LEAK"
    );
}
