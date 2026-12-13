use mirage_core::json::JsonVal;
use mirage_ir::hash::compute_schema_hash;
use mirage_ir::types::Ty;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::eval::{Value, eval_brick};
use mirage_world::fuzz::{
    SplitMix64, TraceRunOutcome, TraceStep, gen_random_value_for_ty, run_vopr_fuzz_opts,
};
use mirage_z3::verify::verify_brick_z3;

#[test]
fn test_stage3_guard_merkle_parity_depth_and_soundness() {
    let guarded = r#"
brick check_pos(x: Int, y: Int) -> Int {
    guard (x > 0) else { 0 };
    guard y > 0 else { -1 };
    x + y
}
"#;
    let nested = r#"
brick check_pos(x: Int, y: Int) -> Int {
    if (x > 0) {
        if (y > 0) {
            x + y
        } else {
            -1
        }
    } else {
        0
    }
}
"#;
    let mg = check_source(guarded, None, None, &CheckOptions::default()).expect("guarded compiles");
    let mn = check_source(nested, None, None, &CheckOptions::default()).expect("nested compiles");
    assert_eq!(
        mg.bricks["check_pos"].merkle_hash,
        mn.bricks["check_pos"].merkle_hash
    );

    let mut chain =
        String::from("brick long_chain(x: Int) -> Int requires x >= 0 requires x <= 1000 {\n");
    for i in 0..30 {
        chain.push_str(&format!("    let v{i} = x + {i};\n"));
        chain.push_str(&format!("    guard (v{i} >= 0) else {{ -1 }};\n"));
    }
    chain.push_str("    v29\n}\n");
    let mc = check_source(&chain, None, None, &CheckOptions::default())
        .expect("60-step let/guard chain compiles");
    let out =
        eval_brick(&mc.bricks["long_chain"], vec![Value::Int(10)], &mc.bricks).expect("eval chain");
    assert_eq!(out, Value::Int(39));

    let z3_div = r#"
brick safe_div(x: Int) -> Int
requires x >= -1000
requires x <= 1000
{
    guard (x > 0) else { 0 };
    100 / x
}
"#;
    let md = check_source(z3_div, None, None, &CheckOptions::default()).expect("safe_div check");
    let rd = verify_brick_z3(&md.bricks["safe_div"], &md.schema, &md.bricks, None).expect("z3");
    assert!(
        rd.ok,
        "guard path condition should prove x != 0: {:?}",
        rd.failed_desc
    );

    let untrusted_guard = r#"
brick bad_taint(u: Untrusted<Str>) -> Trusted<Str> {
    guard (untrusted_len(u) > 0) else { trust_literal("empty") };
    trust_literal("nonempty")
}
"#;
    assert_eq!(
        check_source(untrusted_guard, None, None, &CheckOptions::default())
            .expect_err("S001")
            .code,
        "S001_UNTRUSTED_CONTROL"
    );

    let pii_guard = r#"
brick bad_pii(p: Pii<Str>) -> Int {
    guard (pii_len(p) == pii_len(p)) else { 0 };
    1
}
"#;
    assert_eq!(
        check_source(pii_guard, None, None, &CheckOptions::default())
            .expect_err("S003")
            .code,
        "S003_PII_LEAK"
    );

    let bad_budget = r#"
brick bad_bud(b: Budget, ok: Bool) -> Int {
    guard (ok) else { 0 };
    budget_close(b)
}
"#;
    assert_eq!(
        check_source(bad_budget, None, None, &CheckOptions::default())
            .expect_err("L003")
            .code,
        "L003_BUDGET_BRANCH_MISMATCH"
    );
}

#[test]
fn test_stage4_record_spread_leading_trailing_and_budget_safety() {
    let src = r#"
record Pt { x: Int, y: Int, tag: Str }
brick move_both(p: Pt, dx: Int) -> Pt {
    let shift = dx + 1;
    let p1 = Pt { ..p, x: p.x + shift };
    Pt { y: p1.y + shift, ..p1 }
}
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).expect("spread check");
    let rec_in = Value::from_json(
        &JsonVal::obj(vec![
            ("x", JsonVal::Int(3)),
            ("y", JsonVal::Int(7)),
            ("tag", JsonVal::Str("ok".into())),
        ]),
        &Ty::Record("Pt".into()),
        &m.schema,
    )
    .expect("decode");
    let out = eval_brick(
        &m.bricks["move_both"],
        vec![rec_in, Value::Int(4)],
        &m.bricks,
    )
    .expect("eval");
    let j = out.to_json();
    assert_eq!(j.get("x"), Some(&JsonVal::Int(8)));
    assert_eq!(j.get("y"), Some(&JsonVal::Int(12)));
    assert_eq!(j.get("tag"), Some(&JsonVal::Str("ok".into())));

    let dup_spread = r#"
record Pt { x: Int, y: Int }
brick bad(a: Pt, b: Pt) -> Pt { Pt { ..a, ..b } }
"#;
    assert_eq!(
        check_source(dup_spread, None, None, &CheckOptions::default())
            .expect_err("dup spread")
            .code,
        "P003_PARSE"
    );

    let overwrite_budget = r#"
record Boxed { tag: Str, bud: Budget }
brick leak(w: Boxed, b2: Budget) -> Boxed {
    Boxed { ..w, bud: b2 }
}
"#;
    assert_eq!(
        check_source(overwrite_budget, None, None, &CheckOptions::default())
            .expect_err("budget overwrite")
            .code,
        "L002_BUDGET_LEAKED"
    );

    let keep_budget = r#"
record Boxed { tag: Str, bud: Budget }
brick retag(w: Boxed) -> Boxed {
    Boxed { ..w, tag: "renamed" }
}
"#;
    assert!(check_source(keep_budget, None, None, &CheckOptions::default()).is_ok());

    let reuse_budget = r#"
record Boxed { tag: Str, bud: Budget }
brick double_use(w: Boxed) -> Boxed {
    let w1 = Boxed { ..w, tag: "a" };
    Boxed { ..w, tag: w1.tag }
}
"#;
    assert_eq!(
        check_source(reuse_budget, None, None, &CheckOptions::default())
            .expect_err("reuse")
            .code,
        "L001_BUDGET_USE_AFTER_MOVE"
    );
}

#[test]
fn test_stage5a_field_bounds_z3_json_schema_hash_and_vopr() {
    let src_a = r#"
record Acc { id: Str, bal: Int[0..=1000] }
brick empty_acc() -> Acc { Acc { id: "", bal: 0 } }
brick read_and_inc(m: Map<Str, Acc>, k: Str) -> Int {
    let a = map_get(m, k, empty_acc());
    a.bal + 1
}
brick bad_build(a: Acc) -> Acc {
    Acc { ..a, bal: a.bal + 1 }
}
brick good_build(a: Acc) -> Acc {
    guard (a.bal < 1000) else { a };
    Acc { ..a, bal: a.bal + 1 }
}
"#;
    let src_b = "record Acc { id: Str, bal: Int[0..=2000] }\n";
    let ma = check_source(src_a, None, None, &CheckOptions::default()).expect("check a");
    let mb = check_source(src_b, None, None, &CheckOptions::default()).expect("check b");
    assert_ne!(
        compute_schema_hash(&ma.schema),
        compute_schema_hash(&mb.schema)
    );
    assert!(ma.schema.render_r4().contains("bal: Int[0..=1000]"));
    let sjson = ma.schema.to_json().to_compact_string();
    assert!(sjson.contains("\"bounds\":[0,1000]"));

    let r_inc =
        verify_brick_z3(&ma.bricks["read_and_inc"], &ma.schema, &ma.bricks, None).expect("z3 inc");
    assert!(
        r_inc.ok,
        "map_get bounded field should prove overflow-free: {:?}",
        r_inc.failed_desc
    );

    let r_bad =
        verify_brick_z3(&ma.bricks["bad_build"], &ma.schema, &ma.bricks, None).expect("z3 bad");
    assert!(!r_bad.ok);
    assert_eq!(r_bad.failed_code.as_deref(), Some("Z023_FIELD_RANGE"));
    assert!(r_bad.failed_span.is_some());

    let r_good =
        verify_brick_z3(&ma.bricks["good_build"], &ma.schema, &ma.bricks, None).expect("z3 good");
    assert!(
        r_good.ok,
        "guarded build should prove Z023_FIELD_RANGE: {:?}",
        r_good.failed_desc
    );

    let bad_neg = JsonVal::obj(vec![
        ("id", JsonVal::Str("x".into())),
        ("bal", JsonVal::Int(-1)),
    ]);
    let bad_hi = JsonVal::obj(vec![
        ("id", JsonVal::Str("x".into())),
        ("bal", JsonVal::Int(1001)),
    ]);
    let ok_edge = JsonVal::obj(vec![
        ("id", JsonVal::Str("x".into())),
        ("bal", JsonVal::Int(1000)),
    ]);
    assert_eq!(
        Value::from_json(&bad_neg, &Ty::Record("Acc".into()), &ma.schema)
            .expect_err("neg")
            .code,
        "E011_FIELD_RANGE"
    );
    assert_eq!(
        Value::from_json(&bad_hi, &Ty::Record("Acc".into()), &ma.schema)
            .expect_err("hi")
            .code,
        "E011_FIELD_RANGE"
    );
    assert!(Value::from_json(&ok_edge, &Ty::Record("Acc".into()), &ma.schema).is_ok());

    let inv_range = "record Bad { x: Int[10..=5] }";
    assert_eq!(
        check_source(inv_range, None, None, &CheckOptions::default())
            .expect_err("inv")
            .code,
        "T012_INVALID_RANGE"
    );
    let non_int_range = "record Bad { x: Str[0..=5] }";
    assert_eq!(
        check_source(non_int_range, None, None, &CheckOptions::default())
            .expect_err("str")
            .code,
        "T012_INVALID_RANGE"
    );

    let neg_schema = check_source(
        "record Temp { c: Int[-50..=-10] }",
        None,
        None,
        &CheckOptions::default(),
    )
    .expect("neg schema");
    let mut rng = SplitMix64::new(42);
    for _ in 0..200 {
        let jv = gen_random_value_for_ty(&mut rng, &Ty::Record("Temp".into()), &neg_schema.schema);
        let c = jv.get("c").and_then(|v| v.as_i64()).expect("c int");
        assert!((-50..=-10).contains(&c));
    }
}

#[test]
fn test_stage5b_math_and_string_builtins() {
    let src = r#"
brick math_ops(x: Int, y: Int) -> Int
ensures result >= 0
ensures result <= 100
{
    let lo = int_min(x, y);
    let hi = int_max(x, y);
    int_clamp(lo + 0, 0, int_min(int_max(hi, 0), 100))
}
brick bad_clamp(x: Int) -> Int { int_clamp(x, 10, 5) }
brick str_ops(s: Str) -> Bool {
    str_starts_with(s, "https://") && str_ends_with(s, "/events")
}
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).expect("check builtins");
    let rm = verify_brick_z3(&m.bricks["math_ops"], &m.schema, &m.bricks, None).expect("z3 math");
    assert!(
        rm.ok,
        "int_min/max/clamp should prove postconditions: {:?}",
        rm.failed_desc
    );

    let rb =
        verify_brick_z3(&m.bricks["bad_clamp"], &m.schema, &m.bricks, None).expect("z3 bad clamp");
    assert!(!rb.ok);
    assert_eq!(rb.failed_code.as_deref(), Some("Z023_CLAMP_RANGE"));

    assert_eq!(
        eval_brick(&m.bricks["bad_clamp"], vec![Value::Int(7)], &m.bricks)
            .expect_err("runtime bad clamp")
            .code,
        "E009_BOUNDS"
    );
    assert_eq!(
        eval_brick(
            &m.bricks["str_ops"],
            vec![Value::Str("https://hooks.escrow.internal/events".into())],
            &m.bricks
        )
        .expect("str_ops true"),
        Value::Bool(true)
    );
    assert_eq!(
        eval_brick(
            &m.bricks["str_ops"],
            vec![Value::Str("http://evil.test/x".into())],
            &m.bricks
        )
        .expect("str_ops false"),
        Value::Bool(false)
    );
}

#[test]
fn test_stage6_z3_span_pinpointing_merkle_invariance_and_scar_diffs() {
    let s1 = "brick add1(x: Int) -> Int {\n    x + 1\n}\n";
    let s2 = "\n\n\nbrick add1(x: Int) -> Int {\n\n    x + 1\n}\n";
    let m1 = check_source(s1, None, None, &CheckOptions::default()).expect("m1");
    let m2 = check_source(s2, None, None, &CheckOptions::default()).expect("m2");
    assert_eq!(m1.bricks["add1"].merkle_hash, m2.bricks["add1"].merkle_hash);

    let r1 = verify_brick_z3(&m1.bricks["add1"], &m1.schema, &m1.bricks, None).expect("r1");
    let r2 = verify_brick_z3(&m2.bricks["add1"], &m2.schema, &m2.bricks, None).expect("r2");
    assert!(!r1.ok && !r2.ok);
    assert_eq!(r1.failed_span.map(|s| s.line), Some(2));
    assert_eq!(r2.failed_span.map(|s| s.line), Some(6));
    assert!(
        r1.failed_desc
            .as_deref()
            .unwrap_or("")
            .contains("at line 2:")
    );
    assert!(
        r2.failed_desc
            .as_deref()
            .unwrap_or("")
            .contains("at line 6:")
    );
    let j2 = r2.to_json();
    assert_eq!(
        j2.get("failed_span").and_then(|s| s.get("line")),
        Some(&JsonVal::Int(6))
    );

    let long_body = format!("{{\"ok\":true,\"detail\":\"{}\"}}", "A".repeat(400));
    let scar = JsonVal::obj(vec![
        ("kind", JsonVal::Str("exploit_receipt".into())),
        ("scar_id", JsonVal::Str("scar_diff_test".into())),
        ("attack_class", JsonVal::Str("TEST_DIFF_CLASS".into())),
        (
            "events",
            JsonVal::Arr(vec![
                JsonVal::obj(vec![
                    ("method", JsonVal::Str("POST".into())),
                    ("path", JsonVal::Str("/step0".into())),
                ]),
                JsonVal::obj(vec![
                    ("method", JsonVal::Str("GET".into())),
                    ("path", JsonVal::Str("/step1".into())),
                ]),
            ]),
        ),
        (
            "forbidden_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(-1)),
                ("http_status_eq", JsonVal::Int(200)),
            ]),
        ),
    ]);
    let rep = run_vopr_fuzz_opts(
        &[scar],
        Some(1),
        |_, _| vec![],
        |evs, _| TraceRunOutcome {
            ok: true,
            invariant: None,
            causal_trace: evs
                .iter()
                .enumerate()
                .map(|(i, e)| TraceStep {
                    step: i,
                    box_id: "http".into(),
                    input: e.clone(),
                    output: JsonVal::obj(vec![
                        ("http_status", JsonVal::Int(200)),
                        ("body", JsonVal::Str(long_body.clone())),
                    ]),
                })
                .collect(),
        },
    );
    assert!(!rep.ok);
    let rj = rep.to_json();
    assert_eq!(rj.get("matched_step_index"), Some(&JsonVal::Int(1)));
    assert_eq!(rj.get("actual_http_status"), Some(&JsonVal::Int(200)));
    let prev = rj
        .get("actual_body_preview")
        .and_then(|v| v.as_str())
        .expect("preview");
    assert_eq!(prev.chars().count(), 300);
    assert!(rj.get("violated_predicate").is_some());
}
