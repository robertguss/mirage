use mirage_cli::commands::{
    cmd_check, cmd_eval, cmd_world_admit_scar, cmd_world_commit, cmd_world_fuzz, cmd_world_init,
    cmd_world_rewind, cmd_world_rollback, cmd_world_scope, cmd_world_status, cmd_world_swap,
};
use mirage_cli::mcp::handle_mcp_request;
use mirage_core::json::{JsonVal, parse_json};
use mirage_ir::codec::{
    decode_canonical_brick, decode_ir, decode_schema_bytes, decode_ty, encode_brick_bytes,
    encode_schema_bytes,
};
use mirage_ir::ir::BrickLabels;
use mirage_ir::project::project_brick_r4;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::cas::WorldStore;
use mirage_world::eval::{Value, eval_brick};
use mirage_world::trace::validate_lifecycle_wal;
use mirage_z3::verify::verify_brick_z3;
use std::fs;
use std::path::PathBuf;

fn tmp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("mirage_wave1b_{tag}_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).expect("create temp dir");
    dir
}

#[test]
fn test_option_type_eval_z3_and_membranes() {
    let src = r#"
record Vault { owner: Str, bal: Int[0..=1000000] }

brick lookup_bal(m: Map<Str, Vault>, id: Str) -> Int
    ensures result >= 0
{
    match map_lookup(m, id) {
        Some(v) => v.bal,
        None => 0
    }
}

brick safe_head(xs: List<Int>) -> Option<Int>
    ensures option_is_some(result) == (list_len(xs) > 0)
{
    list_get_opt(xs, 0)
}

brick fallback_val(opt: Option<Int>) -> Int
    requires true
{
    option_unwrap_or(opt, 42)
}

brick branch_none_first(flag: Bool, x: Int) -> Option<Int> {
    let out = if (flag) { None } else { Some(x) };
    out
}
"#;
    let rep = cmd_check(src, true, false, false).expect("option bricks verify with Z3");
    assert_eq!(
        rep.get("ok"),
        Some(&JsonVal::Bool(true)),
        "z3 report: {}",
        rep.to_pretty_string()
    );

    let ev1 = cmd_eval(
        src,
        "lookup_bal",
        r#"[{"a":{"owner":"alice","bal":500}},"a"]"#,
    )
    .expect("eval hit");
    assert_eq!(ev1.get("result"), Some(&JsonVal::Int(500)));
    let ev2 = cmd_eval(
        src,
        "lookup_bal",
        r#"[{"a":{"owner":"alice","bal":500}},"missing"]"#,
    )
    .expect("eval miss");
    assert_eq!(ev2.get("result"), Some(&JsonVal::Int(0)));

    let ev3 = cmd_eval(src, "safe_head", "[[9, 8]]").expect("head some");
    assert_eq!(
        ev3.get("result"),
        Some(&JsonVal::obj(vec![("some", JsonVal::Int(9))]))
    );
    let ev4 = cmd_eval(src, "safe_head", "[[]]").expect("head none");
    assert_eq!(ev4.get("result"), Some(&JsonVal::Null));

    let ev5 = cmd_eval(src, "fallback_val", "[null]").expect("unwrap_or none");
    assert_eq!(ev5.get("result"), Some(&JsonVal::Int(42)));
    let ev6 = cmd_eval(src, "fallback_val", "[7]").expect("unwrap_or flat json some");
    assert_eq!(ev6.get("result"), Some(&JsonVal::Int(7)));

    let non_exhaustive = "brick bad(o: Option<Int>) -> Int { match o { Some(x) => x } }";
    assert_eq!(
        check_source(non_exhaustive, None, None, &CheckOptions::default())
            .expect_err("T005")
            .code,
        "T005_NON_EXHAUSTIVE"
    );

    let budget_leak = "brick bad(o: Option<Budget>) -> Int { match o { Some(b) => 1, None => 0 } }";
    assert_eq!(
        check_source(budget_leak, None, None, &CheckOptions::default())
            .expect_err("L002")
            .code,
        "L002_BUDGET_LEAKED"
    );

    let budget_is_some = "brick bad(o: Option<Budget>) -> Bool { option_is_some(o) }";
    assert_eq!(
        check_source(budget_is_some, None, None, &CheckOptions::default())
            .expect_err("L002")
            .code,
        "L002_BUDGET_LEAKED"
    );

    let budget_good = "brick good(o: Option<Budget>) -> Int { match o { Some(b) => budget_close(b), None => 0 } }";
    assert!(check_source(budget_good, None, None, &CheckOptions::default()).is_ok());

    let pii_leak =
        "brick bad(o: Option<Pii<Str>>) -> Str { match o { Some(p) => p, None => \"\" } }";
    assert_eq!(
        check_source(pii_leak, None, None, &CheckOptions::default())
            .expect_err("S003")
            .code,
        "S003_PII_LEAK"
    );

    let untrusted_ctrl = "brick bad(o: Option<Untrusted<Str>>) -> Trusted<Str> { match o { Some(u) => trust_literal(\"yes\"), None => trust_literal(\"no\") } }";
    assert_eq!(
        check_source(untrusted_ctrl, None, None, &CheckOptions::default())
            .expect_err("S001")
            .code,
        "S001_UNTRUSTED_CONTROL"
    );
}

#[test]
fn test_str_eq_z3_soundness_and_string_theory() {
    let div_under_str_eq = r#"
brick sneaky(role: Str) -> Int {
    if (role == "admin") {
        100 / 0
    } else {
        1
    }
}
"#;
    let m = check_source(div_under_str_eq, None, None, &CheckOptions::default()).expect("check");
    let r = verify_brick_z3(&m.bricks["sneaky"], &m.schema, &m.bricks, None).expect("z3");
    assert!(!r.ok, "Z3 must NOT skip div-zero under Str == branch");
    assert_eq!(r.failed_code.as_deref(), Some("Z002_DIV_ZERO"));
    assert_eq!(
        r.counterexample.get("role"),
        Some(&JsonVal::Str("admin".to_string()))
    );

    let bad_post = r#"
brick wrong_tag(flag: Bool) -> Str
    ensures result == "ok"
{
    if (flag) { "ok" } else { "err" }
}
"#;
    let m2 = check_source(bad_post, None, None, &CheckOptions::default()).expect("check");
    let r2 = verify_brick_z3(&m2.bricks["wrong_tag"], &m2.schema, &m2.bricks, None).expect("z3");
    assert!(!r2.ok, "Z3 must reject violated Str == postcondition");
    assert_eq!(r2.failed_code.as_deref(), Some("Z020_POSTCONDITION"));

    let good_str = r#"
brick prefix_ok(url: Str) -> Bool
    requires str_starts_with(url, "https://")
    ensures result == true
{
    str_starts_with(str_concat(url, "/v1"), "https://") && url != "http://evil"
}
"#;
    let m3 = check_source(good_str, None, None, &CheckOptions::default()).expect("check");
    let r3 = verify_brick_z3(&m3.bricks["prefix_ok"], &m3.schema, &m3.bricks, None).expect("z3");
    assert!(
        r3.ok,
        "Z3 string theory proof should succeed: {:?}",
        r3.failed_desc
    );
}

#[test]
fn test_canonical_ir_codec_roundtrip_projection_and_corruption_detection() {
    let src = r#"
enum Status { Active, Frozen }
record Account { id: Str, bal: Int[0..=1000000], status: Status }

brick helper_fee(x: Int) -> Int
    requires x >= 0
    requires x <= 1000000
    ensures result >= 0
{
    (x * 3) / 100
}

brick process(acc: Account, m: Map<Str, Int>, xs: List<Int>, opt: Option<Int>) -> Int
    requires acc.bal >= 0
    ensures result >= 0
{
    let x = acc.bal;
    let x = x + 1;
    let fee = helper_fee(acc.bal);
    let extra = match opt {
        Some(v) => v,
        None => 0
    };
    let tag_bonus = match acc.status {
        Status::Active => 1,
        Status::Frozen => 0
    };
    let s = if (acc.id == "vip") { 0 } else { fee };
    let empty_xs: List<Int> = list_empty();
    let _n = list_len(empty_xs) + map_len(m) + list_len(xs) + x + extra + tag_bonus + s;
    for i in 0..3 max 8 with acc_sum = 0 {
        acc_sum + i
    }
}
"#;
    let m = check_source(src, None, None, &CheckOptions::default()).expect("compile");
    let schema_bytes = encode_schema_bytes(&m.schema);
    let decoded_schema = decode_schema_bytes(&schema_bytes).expect("decode schema");
    assert_eq!(decoded_schema, m.schema);

    let orig = &m.bricks["process"];
    let bytes = encode_brick_bytes(
        &orig.param_types,
        &orig.return_ty,
        &orig.contract,
        &orig.body,
    );
    let labels = BrickLabels::from_brick(orig);
    let lbl_rt = BrickLabels::from_json(&labels.to_json()).expect("labels json rt");
    let decoded = decode_canonical_brick(&bytes, &orig.merkle_hash, &lbl_rt).expect("decode brick");
    assert_eq!(decoded.merkle_hash, orig.merkle_hash);
    assert_eq!(decoded.body, orig.body);

    let mut corrupted = bytes.clone();
    corrupted[0] ^= 0xff;
    assert_eq!(
        decode_canonical_brick(&corrupted, &orig.merkle_hash, &lbl_rt)
            .expect_err("hash mismatch")
            .code,
        "C012_HASH_MISMATCH"
    );

    let projected = project_brick_r4(&decoded);
    let mut peers = std::collections::BTreeMap::new();
    peers.insert("helper_fee".to_string(), m.bricks["helper_fee"].clone());
    let rechecked = check_source(
        &projected,
        Some(&decoded_schema),
        Some(&peers),
        &CheckOptions::default(),
    )
    .unwrap_or_else(|e| panic!("projected R4 failed recheck: {e:?}\n{projected}"));
    assert_eq!(
        rechecked.bricks["process"].merkle_hash, orig.merkle_hash,
        "projected R4 must preserve exact Merkle hash!\nProjected:\n{projected}"
    );

    for junk in [
        &[][..],
        &[255u8][..],
        &[12, 0, 0, 0, 5, b'a'][..],
        &[1, 7, 1, 1, 1][..],
        &[255, 255, 255, 255, 255, 255, 255, 255][..],
    ] {
        let _ = decode_ty(junk);
        let _ = decode_ir(junk);
        let _ = decode_schema_bytes(junk);
    }
}

#[test]
fn test_tla_stale_scar_race_blocked_and_wal_trace_verified() {
    let dir = tmp_dir("tla_scar_race");
    let schema = "record Req { amt: Int[0..=1000] }";
    let v1 = "brick handle(r: Req) -> Int requires r.amt >= 0 ensures result >= 0 { r.amt }";
    let v2 = "brick handle(r: Req) -> Int requires r.amt >= 0 ensures result >= 0 { if (r.amt == 77) { 9999 } else { r.amt } }";
    let v3 = "brick handle(r: Req) -> Int requires r.amt >= 0 ensures result >= 0 { r.amt + 1 }";

    cmd_world_init(&dir, schema, &[("handler".to_string(), v1.to_string())]).expect("init");

    let world_json_raw =
        fs::read_to_string(dir.join(".mirage/world.json")).expect("read world.json");
    assert!(
        !world_json_raw.contains("active_sources"),
        "world.json must not persist raw text sources"
    );
    assert!(
        !world_json_raw.contains("candidate_sources"),
        "world.json must not persist candidate text sources"
    );
    assert!(
        !world_json_raw.contains("schema_src"),
        "world.json must not persist raw schema_src"
    );

    cmd_world_swap(&dir, "handler", v2, true).expect("swap v2");
    let fuzz_ok = cmd_world_fuzz(&dir, Some(10), None).expect("fuzz v2 before scar");
    assert_eq!(fuzz_ok.get("ok"), Some(&JsonVal::Bool(true)));

    let scar_json = r#"{
        "kind": "exploit_receipt",
        "scar_id": "scar_magic_77",
        "attack_class": "MAGIC_77_BYPASS",
        "events": [{"box": "handler", "args": [{"amt": 77}]}],
        "forbidden_assertion": {"step": 0, "output_contains": "9999"}
    }"#;
    cmd_world_admit_scar(&dir, scar_json).expect("admit live scar");

    let stale_err = cmd_world_commit(&dir)
        .expect_err("stale fuzz_passed MUST be rejected after Scar admission");
    assert_eq!(stale_err.code, "W004_UNVERIFIED_COMMIT");

    let fuzz_blocked = cmd_world_fuzz(&dir, Some(10), None).expect("refuzz v2 hits scar");
    assert_eq!(fuzz_blocked.get("ok"), Some(&JsonVal::Bool(false)));
    assert_eq!(
        fuzz_blocked.get("blocked_by"),
        Some(&JsonVal::Str("SCAR:scar_magic_77".to_string()))
    );

    cmd_world_swap(&dir, "handler", v3, true).expect("swap v3");
    let fuzz_v3 = cmd_world_fuzz(&dir, Some(10), None).expect("fuzz v3 passes scar");
    assert_eq!(fuzz_v3.get("ok"), Some(&JsonVal::Bool(true)));
    cmd_world_commit(&dir).expect("commit v3");

    cmd_world_swap(&dir, "handler", v2, true).expect("stage v2 draft");
    cmd_world_rollback(&dir).expect("rollback draft");

    cmd_world_rewind(&dir).expect("rewind to v1");
    let status = cmd_world_status(&dir).expect("status after rewind");
    assert_eq!(
        status.get("scars_count"),
        Some(&JsonVal::Int(1)),
        "Sector 2 Scar MUST survive rewind"
    );

    let store = WorldStore::open(&dir);
    let wal = store.load_wal().expect("load wal");
    let tcheck = validate_lifecycle_wal(&wal).expect("validate wal");
    assert!(
        tcheck.ok,
        "TLA+ WAL trace check failed: {:?}",
        tcheck.violation
    );
    assert!(tcheck.steps_checked >= 8);
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn test_h36_atomic_per_action_slots_relinking_and_mcp_schemas() {
    let dir = tmp_dir("h36_slots");
    let schema = r#"
record Vault { bal: Int[0..=1000000] }
record Unrelated { noise: Str }
"#;
    let vault_cell = r#"
brick Vault.fee(amt: Int) -> Int
    requires amt >= 0
    requires amt <= 100000
    ensures result >= 0
    ensures result <= amt
{
    (amt * 2) / 100
}

brick Vault.deposit(v: Vault, amt: Int) -> Vault
    requires amt >= 0
    requires v.bal + amt <= 1000000
{
    Vault { bal: v.bal + amt }
}

brick Vault.transfer(v: Vault, amt: Int) -> Int
    requires amt >= 0
    requires amt <= 100000
    requires amt <= v.bal
    ensures result >= 0
{
    amt - Vault.fee(amt)
}
"#;
    cmd_world_init(
        &dir,
        schema,
        &[("Vault".to_string(), vault_cell.to_string())],
    )
    .expect("init cell");
    let store = WorldStore::open(&dir);
    let m0 = store.load_manifest().expect("manifest");
    assert_eq!(
        m0.cells.get("Vault"),
        Some(&vec![
            "Vault.fee".to_string(),
            "Vault.deposit".to_string(),
            "Vault.transfer".to_string()
        ])
    );
    let dep_hash_0 = m0.candidate_hashes["Vault.deposit"].clone();
    let xfer_hash_0 = m0.candidate_hashes["Vault.transfer"].clone();

    let scope = cmd_world_scope(&dir, "Vault.transfer").expect("scope atomic slot");
    assert_eq!(scope.get("cell"), Some(&JsonVal::Str("Vault".to_string())));
    let sibs = scope
        .get("sibling_signatures")
        .and_then(|v| v.as_arr())
        .expect("sibling sigs");
    assert_eq!(sibs.len(), 2);
    let src_proj = scope
        .get("source")
        .and_then(|v| v.as_str())
        .expect("projected src");
    assert!(src_proj.contains("brick Vault.transfer"));
    assert!(!src_proj.contains("Vault.deposit"));

    let new_fee = r#"
brick Vault.fee(amt: Int) -> Int
    requires amt >= 0
    requires amt <= 100000
    ensures result >= 0
    ensures result <= amt
{
    (amt * 5) / 100
}
"#;
    cmd_world_swap(&dir, "Vault.fee", new_fee, true).expect("swap fee");
    let m1 = store.load_manifest().expect("manifest after fee swap");
    assert_eq!(
        m1.candidate_hashes["Vault.deposit"], dep_hash_0,
        "Sibling Vault.deposit untouched"
    );
    assert_ne!(
        m1.candidate_hashes["Vault.transfer"], xfer_hash_0,
        "Caller Vault.transfer auto-relinked"
    );

    let all_bricks = store
        .load_bricks_map(&m1.candidate_hashes)
        .expect("load relinked bricks");
    let schema_loaded = store.load_schema(&m1.schema_hash).expect("load schema");
    let vault_val = Value::from_json(
        &JsonVal::obj(vec![("bal", JsonVal::Int(1000))]),
        &mirage_ir::types::Ty::Record("Vault".into()),
        &schema_loaded,
    )
    .expect("vault val");
    let out = eval_brick(
        &all_bricks["Vault.transfer"],
        vec![vault_val, Value::Int(100)],
        &all_bricks,
    )
    .expect("eval relinked transfer");
    assert_eq!(
        out,
        Value::Int(95),
        "Relinked Vault.transfer must execute new 5% Vault.fee"
    );

    let bad_fee = "brick Vault.fee(amt: Int, extra: Int) -> Int { amt + extra }";
    assert!(
        cmd_world_swap(&dir, "Vault.fee", bad_fee, false).is_err(),
        "Breaking signature must fail atomically"
    );

    let list_resp =
        handle_mcp_request(r#"{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}"#);
    let tools = list_resp
        .get("result")
        .and_then(|r| r.get("tools"))
        .and_then(|t| t.as_arr())
        .expect("tools list");
    assert_eq!(tools.len(), 15);
    for t in tools {
        let schema = t.get("inputSchema").expect("inputSchema");
        assert!(
            schema
                .get("properties")
                .and_then(|p| p.as_obj())
                .is_some_and(|m| !m.is_empty())
        );
        assert!(
            schema
                .get("required")
                .and_then(|r| r.as_arr())
                .is_some_and(|a| !a.is_empty())
        );
    }

    let notif = handle_mcp_request(r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#);
    assert_eq!(notif, JsonVal::Null);

    let fuzz_mcp = handle_mcp_request(&format!(
        r#"{{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{{"name":"mirage_world_fuzz","arguments":{{"world_dir":"{}","seeds":10}}}}}}"#,
        dir.display()
    ));
    let txt = fuzz_mcp
        .get("result")
        .and_then(|r| r.get("content"))
        .and_then(|c| c.as_arr())
        .and_then(|a| a.first())
        .and_then(|o| o.get("text"))
        .and_then(|t| t.as_str())
        .expect("mcp text");
    let fjson = parse_json(txt).expect("parse mcp fuzz body");
    assert_eq!(fjson.get("ok"), Some(&JsonVal::Bool(true)));
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn test_mirage_fuzz_catches_runtime_bug_and_crystallizes_scar() {
    let dir = tmp_dir("fuzz_bug");
    let schema = "record Input { x: Int[0..=50] }";
    let buggy = "brick bad_div(inp: Input) -> Int { 100 / inp.x }";
    cmd_world_init(&dir, schema, &[("calc".to_string(), buggy.to_string())]).expect("init");

    let rep = cmd_world_fuzz(&dir, Some(80), None).expect("fuzz finds div-zero");
    assert_eq!(rep.get("ok"), Some(&JsonVal::Bool(false)));
    assert_eq!(
        rep.get("invariant"),
        Some(&JsonVal::Str("E006_DIV_ZERO".to_string()))
    );
    assert!(rep.get("new_scar").is_some_and(|v| *v != JsonVal::Null));
    assert_eq!(
        cmd_world_commit(&dir).expect_err("blocked after scar").code,
        "W004_UNVERIFIED_COMMIT"
    );

    let fixed = "brick bad_div(inp: Input) -> Int { guard (inp.x > 0) else { 0 }; 100 / inp.x }";
    cmd_world_swap(&dir, "calc", fixed, true).expect("swap fixed");
    let rep_ok = cmd_world_fuzz(&dir, Some(40), None).expect("fuzz fixed passes scar");
    assert_eq!(rep_ok.get("ok"), Some(&JsonVal::Bool(true)));
    cmd_world_commit(&dir).expect("commit fixed");
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn pii_derived_collection_metadata_requires_private_output() {
    for body in ["map_len(m)", "let n = map_len(m); n + 1"] {
        let src = format!("brick size(m: Map<Str, Pii<Int>>) -> Int {{ {body} }}");
        let err = check_source(&src, None, None, &CheckOptions::default()).unwrap_err();
        assert_eq!(err.code, "S003_PII_LEAK");
    }
    for src in [
        "brick size(m: Map<Str, Int>) -> Int { map_len(m) }",
        "brick size(m: Map<Str, Pii<Int>>) -> Pii<Int> { pii_wrap(map_len(m)) }",
        "brick size(m: Map<Str, Pii<Int>>) -> Int { let ignored = map_len(m); 0 }",
    ] {
        check_source(src, None, None, &CheckOptions::default()).unwrap();
    }
}

#[test]
fn map_keys_preserve_text_order_and_declared_type() {
    let src = r#"
brick ints(m: Map<Int, Int>) -> List<Int> { map_keys(m) }
brick strings(m: Map<Str, Int>) -> List<Str> { map_keys(m) }
brick add_one() -> Int {
    let m: Map<Int, Int> = map_empty();
    list_get(map_keys(map_put(m, 42, 7)), 0) + 1
}
brick reuse(m: Map<Int, Int>) -> Int {
    let updated = map_put(m, 10, 99);
    map_get(updated, list_get(map_keys(updated), 1), 0)
}
"#;
    let args = r#"[{"2":1,"-2":2,"10":3,"-10":4,"0":5}]"#;
    for (name, expected) in [
        ("ints", r#"[-10,-2,0,10,2]"#),
        ("strings", r#"["-10","-2","0","10","2"]"#),
    ] {
        let result = cmd_eval(src, name, args).unwrap();
        assert_eq!(result.get("result"), Some(&parse_json(expected).unwrap()));
        assert_eq!(
            cmd_eval(src, name, "[{}]").unwrap().get("result"),
            Some(&JsonVal::Arr(vec![]))
        );
    }
    assert_eq!(
        cmd_eval(src, "add_one", "[]").unwrap().get("result"),
        Some(&JsonVal::Int(43))
    );
    let reused = cmd_eval(src, "reuse", r#"[{"2":0,"10":3,"0":4}]"#).unwrap();
    assert_eq!(reused.get("result"), Some(&JsonVal::Int(99)));
}

#[test]
fn integer_map_inputs_require_canonical_i64_keys() {
    let src = r#"
brick ints(m: Map<Int, Int>) -> List<Int> { map_keys(m) }
brick strings(m: Map<Str, Int>) -> List<Str> { map_keys(m) }
"#;
    for key in [
        "",
        "hello",
        "01",
        "-0",
        "+1",
        " 1",
        "1 ",
        "1.0",
        "9223372036854775808",
        "-9223372036854775809",
    ] {
        let args = format!(r#"[{{"{key}":5}}]"#);
        assert_eq!(
            cmd_eval(src, "ints", &args).unwrap_err().code,
            "E002_JSON_DECODE",
            "{key}"
        );
        let result = cmd_eval(src, "strings", &args).unwrap();
        assert_eq!(
            result.get("result"),
            Some(&JsonVal::Arr(vec![JsonVal::Str(key.into())]))
        );
    }
    let args = r#"[{"9223372036854775807":5,"-9223372036854775808":0}]"#;
    let result = cmd_eval(src, "ints", args).unwrap();
    let bounds = JsonVal::Arr(vec![JsonVal::Int(i64::MIN), JsonVal::Int(i64::MAX)]);
    assert_eq!(result.get("result"), Some(&bounds));
}
