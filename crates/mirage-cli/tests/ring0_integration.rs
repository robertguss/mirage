use mirage_cli::commands::{
    cmd_check, cmd_eval, cmd_spec_probe, cmd_world_commit, cmd_world_fuzz, cmd_world_init,
    cmd_world_rewind, cmd_world_scope, cmd_world_swap,
};
use mirage_cli::mcp::handle_mcp_request;
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::sha256_hex;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::archetype::{
    LedgerStateCheck, QueueStateCheck, check_ledger_universal_laws, check_queue_universal_laws,
};
use mirage_world::cable::{CableReplayer, live_http_record};
use mirage_world::cas::WorldStore;
use mirage_world::eval::{Value, eval_brick};
use mirage_world::fuzz::{SplitMix64, TraceRunOutcome, TraceStep, run_vopr_fuzz};
use mirage_z3::verify::verify_brick_z3;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::thread;
use std::time::Instant;

fn tmp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("mirage_ring0_{tag}_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).expect("create temp dir");
    dir
}

#[test]
fn test_sha256_nist_vectors_and_json_roundtrip() {
    assert_eq!(
        sha256_hex(b""),
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    );
    assert_eq!(
        sha256_hex(b"abc"),
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    );
    assert_eq!(
        sha256_hex(b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"),
        "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"
    );
    let sample = JsonVal::obj(vec![
        ("b", JsonVal::Int(-42)),
        (
            "a",
            JsonVal::Arr(vec![
                JsonVal::Bool(true),
                JsonVal::Str("hi\n\"x\"".to_string()),
                JsonVal::Null,
            ]),
        ),
    ]);
    let raw = sample.to_compact_string();
    assert!(raw.starts_with("{\"a\":"));
    assert_eq!(parse_json(&raw).expect("roundtrip"), sample);
    let deep = "[".repeat(80) + &"]".repeat(80);
    assert_eq!(
        parse_json(&deep).expect_err("depth cap").code,
        "J003_JSON_DEPTH"
    );
}

#[test]
fn test_alpha_equivalent_merkle_hashing() {
    let src_a = r#"
brick helper_one(x: Int) -> Int { x + 10 }
brick compute(amount: Int, bonus: Int) -> Int {
    let subtotal = helper_one(amount);
    subtotal + bonus
}
"#;
    let src_b = r#"
brick totally_renamed_helper(z: Int) -> Int { z + 10 }
brick different_name(gross: Int, extra: Int) -> Int {
    let tmp_val = totally_renamed_helper(gross);
    tmp_val + extra
}
"#;
    let mod_a = check_source(src_a, None, None, &CheckOptions::default()).expect("check A");
    let mod_b = check_source(src_b, None, None, &CheckOptions::default()).expect("check B");
    assert_eq!(
        mod_a.bricks["helper_one"].merkle_hash,
        mod_b.bricks["totally_renamed_helper"].merkle_hash
    );
    assert_eq!(
        mod_a.bricks["compute"].merkle_hash,
        mod_b.bricks["different_name"].merkle_hash
    );
}

#[test]
fn test_camel_taint_pii_linear_budget_and_holes() {
    let bad_taint = "brick f(u: Untrusted<Str>) -> Trusted<Str> { u }";
    assert_eq!(
        check_source(bad_taint, None, None, &CheckOptions::default())
            .expect_err("taint")
            .code,
        "S001_UNTRUSTED_CONTROL"
    );
    let good_taint = "brick f(u: Untrusted<Str>) -> Trusted<Str> { sanitize_alnum(u) }";
    assert!(check_source(good_taint, None, None, &CheckOptions::default()).is_ok());

    let bad_pii = "brick f(email: Pii<Str>) -> Str { email }";
    assert_eq!(
        check_source(bad_pii, None, None, &CheckOptions::default())
            .expect_err("pii")
            .code,
        "S003_PII_LEAK"
    );
    let good_pii = "brick f(email: Pii<Str>) -> Str { redact_pii(email) }";
    assert!(check_source(good_pii, None, None, &CheckOptions::default()).is_ok());

    let double_spend =
        "brick f(b: Budget) -> Budget { let b1 = budget_spend(b, 5); budget_spend(b, 5) }";
    assert_eq!(
        check_source(double_spend, None, None, &CheckOptions::default())
            .expect_err("dup")
            .code,
        "L001_BUDGET_USE_AFTER_MOVE"
    );
    let leaked = "brick f(b: Budget) -> Int { 42 }";
    assert_eq!(
        check_source(leaked, None, None, &CheckOptions::default())
            .expect_err("leak")
            .code,
        "L002_BUDGET_LEAKED"
    );
    let branch_mismatch =
        "brick f(b: Budget, flag: Bool) -> Int { if (flag) { budget_close(b) } else { 0 } }";
    assert_eq!(
        check_source(branch_mismatch, None, None, &CheckOptions::default())
            .expect_err("branch")
            .code,
        "L003_BUDGET_BRANCH_MISMATCH"
    );
    let good_budget = "brick f(b: Budget, cost: Int) -> Budget requires cost >= 0 requires cost <= budget_remaining(b) spend_limit 500 { budget_spend(b, cost) }";
    assert!(check_source(good_budget, None, None, &CheckOptions::default()).is_ok());

    let bad_cap = "brick f(x: Int) -> Int { shell_exec(x) }";
    assert_eq!(
        check_source(bad_cap, None, None, &CheckOptions::default())
            .expect_err("cap")
            .code,
        "S002_CAPABILITY_VIOLATION"
    );

    let hole_src = "brick f(x: Int) -> Int { let y = x + 1; ?fill_me }";
    assert_eq!(
        check_source(hole_src, None, None, &CheckOptions::default())
            .expect_err("hole")
            .code,
        "H001_UNFILLED_HOLE"
    );
    let partial = check_source(hole_src, None, None, &CheckOptions { allow_holes: true })
        .expect("partial hole");
    assert_eq!(partial.holes.len(), 1);
    assert_eq!(partial.holes[0].name, "fill_me");
}

#[test]
fn test_modular_z3_contracts_rule_audit_and_scale() {
    let ok_src = r#"
brick split_balance(old_bal: Int) -> Int
    requires old_bal >= 0
    requires old_bal <= 1000000000
    ensures result >= 0
    ensures result <= old_bal
{
    let avail = (old_bal * 90) / 100;
    let res = old_bal - avail;
    avail + res
}
"#;
    let rep = cmd_check(ok_src, true, true, false).expect("z3 + audit ok");
    assert_eq!(rep.get("ok"), Some(&JsonVal::Bool(true)));

    let buggy_src = r#"
brick leaky_split(old_bal: Int) -> Int
    requires old_bal >= 0
    requires old_bal <= 1000000000
    ensures result == old_bal
{
    let avail = (old_bal * 90) / 100;
    let res = (old_bal * 10) / 100;
    avail + res
}
"#;
    let bad_rep = cmd_check(buggy_src, true, false, false).expect("z3 catches penny leak");
    assert_eq!(bad_rep.get("ok"), Some(&JsonVal::Bool(false)));

    let weak_src = "brick weak(x: Int) -> Int ensures true { x + 1 }";
    assert_eq!(
        cmd_check(weak_src, true, true, false)
            .expect_err("weak spec")
            .code,
        "R001_WEAK_SPEC"
    );

    let mut chain = String::from(
        "brick b0(x: Int) -> Int requires x >= 0 requires x <= 1000000 ensures result >= 1 ensures result <= 1000001 { x + 1 }\n",
    );
    for i in 1..8 {
        chain.push_str(&format!(
            "brick b{i}(x: Int) -> Int requires x >= 0 requires x <= 1000000 ensures result >= 1 ensures result <= {} {{ b{}(x) + 1 }}\n",
            1000001 + i,
            i - 1
        ));
    }
    let m = check_source(&chain, None, None, &CheckOptions::default()).expect("8-brick chain");
    let zrep = verify_brick_z3(&m.bricks["b7"], &m.schema, &m.bricks, None).expect("modular z3");
    assert!(zrep.ok);
    assert!(zrep.elapsed_ms < 2_000);
}

#[test]
fn spec_probe_finds_inputs_with_no_legal_output() {
    let partial = r#"{
        "inputs": [{"name":"owed","ty":"Bool"}],
        "rules": [{"allowed_outputs":[0]}, {"when":"owed","allowed_outputs":[1]}]
    }"#;
    let result = cmd_spec_probe(partial, None).expect("probe one inconsistent case");
    assert_eq!(result.get("ok"), Some(&JsonVal::Bool(false)));
    assert_eq!(result.get("realizable"), Some(&JsonVal::Bool(false)));
    assert_eq!(result.get("unambiguous"), Some(&JsonVal::Bool(false)));
    let conflict = result.get("conflicting_input").expect("witness");
    assert_eq!(conflict.get("owed"), Some(&JsonVal::Bool(true)));

    let restricted = r#"{
        "inputs": [{"name":"owed","ty":"Bool"}],
        "preconditions": [{"op":"not","args":["owed"]}],
        "rules": [{"allowed_outputs":[0]}, {"when":"owed","allowed_outputs":[1]}]
    }"#;
    let legal = cmd_spec_probe(restricted, None).expect("exclude the conflict");
    assert_eq!(legal.get("ok"), Some(&JsonVal::Bool(true)));
    assert_eq!(legal.get("unambiguous"), Some(&JsonVal::Bool(true)));
    assert_eq!(legal.get("conflicting_input"), Some(&JsonVal::Null));

    let pairwise_overlap = r#"{
        "inputs": [{"name":"x","ty":"Int"}],
        "rules": [
            {"allowed_outputs":[0,1]},
            {"when":{"op":"=","args":["x",-4]},"allowed_outputs":[1,2]},
            {"when":{"op":"=","args":["x",-4]},"allowed_outputs":[2,0]}
        ]
    }"#;
    let result = cmd_spec_probe(pairwise_overlap, None).expect("overlapping output sets");
    let conflict = result.get("conflicting_input").expect("three-way conflict");
    assert_eq!(conflict.get("x"), Some(&JsonVal::Int(-4)));
}

#[test]
fn spec_probe_distinguishes_empty_domains_conflicts_and_multiple_outputs() {
    let empty = r#"{"inputs":[],"preconditions":[false],"rules":[{"allowed_outputs":[1]}]}"#;
    let none = cmd_spec_probe(empty, None).expect("empty domain");
    assert_eq!(none.get("realizable"), Some(&JsonVal::Bool(false)));
    assert_eq!(none.get("conflicting_input"), Some(&JsonVal::Null));

    let conflict = r#"{"inputs":[],"rules":[{"allowed_outputs":[1]},{"allowed_outputs":[0]}]}"#;
    let impossible = cmd_spec_probe(conflict, None).expect("no legal constant");
    assert_eq!(impossible.get("realizable"), Some(&JsonVal::Bool(false)));
    assert_eq!(
        impossible.get("conflicting_input"),
        Some(&JsonVal::obj(vec![]))
    );

    let choice = r#"{"inputs":[],"rules":[{"allowed_outputs":[1,2]}]}"#;
    let ambiguous = cmd_spec_probe(choice, None).expect("two legal constants");
    assert_eq!(ambiguous.get("realizable"), Some(&JsonVal::Bool(true)));
    assert_eq!(ambiguous.get("unambiguous"), Some(&JsonVal::Bool(false)));
    assert_eq!(ambiguous.get("ambiguity_count"), Some(&JsonVal::Int(1)));
}

#[test]
fn test_loose_spec_z3_prober_and_dual_compact_union() {
    let spec_a = r#"{
      "inputs": [{"name": "is_member", "ty": "Bool"}, {"name": "is_heavy", "ty": "Bool"}, {"name": "is_express", "ty": "Bool"}],
      "preconditions": [],
      "rules": [
        {"when": {"op": "and", "args": ["is_member", "is_express"]}, "allowed_outputs": [0, 1500]},
        {"when": {"op": "and", "args": ["is_member", "is_heavy", {"op": "not", "args": ["is_express"]}]}, "allowed_outputs": [0]},
        {"when": {"op": "and", "args": ["is_member", {"op": "not", "args": ["is_heavy"]}, {"op": "not", "args": ["is_express"]}]}, "allowed_outputs": [0]},
        {"when": {"op": "not", "args": ["is_member"]}, "allowed_outputs": [500]}
      ]
    }"#;
    let spec_b = r#"{
      "inputs": [{"name": "is_member", "ty": "Bool"}, {"name": "is_heavy", "ty": "Bool"}, {"name": "is_express", "ty": "Bool"}],
      "preconditions": [],
      "rules": [
        {"when": {"op": "and", "args": ["is_member", "is_express"]}, "allowed_outputs": [1500]},
        {"when": {"op": "and", "args": ["is_member", "is_heavy", {"op": "not", "args": ["is_express"]}]}, "allowed_outputs": [0, 800]},
        {"when": {"op": "and", "args": ["is_member", {"op": "not", "args": ["is_heavy"]}, {"op": "not", "args": ["is_express"]}]}, "allowed_outputs": [0]},
        {"when": {"op": "not", "args": ["is_member"]}, "allowed_outputs": [500]}
      ]
    }"#;
    let rep_a = cmd_spec_probe(spec_a, None).expect("probe a");
    let rep_b = cmd_spec_probe(spec_b, None).expect("probe b");
    assert_eq!(rep_a.get("ambiguity_count"), Some(&JsonVal::Int(2)));
    assert_eq!(rep_b.get("ambiguity_count"), Some(&JsonVal::Int(1)));
    let rep_union = cmd_spec_probe(spec_a, Some(spec_b)).expect("probe union");
    assert_eq!(rep_union.get("ambiguity_count"), Some(&JsonVal::Int(3)));
}

#[test]
fn test_native_eval_collections_vopr_fuzz_and_scars() {
    let src = r#"
brick sum_and_map(xs: List<Int>, base: Map<Str, Int>) -> Int {
    let m2 = map_put(base, "total", 10);
    let n = list_len(xs);
    for i in 0..n max 32 with acc = map_get(m2, "total", 0) {
        acc + list_get(xs, i)
    }
}
"#;
    let ev = cmd_eval(src, "sum_and_map", "[[1, 2, 3, 4], {}]").expect("eval list+map+for");
    assert_eq!(ev.get("result"), Some(&JsonVal::Int(20)));

    let buggy_fee_src = "brick calc_fee(usd: Int) -> Int { let f = (usd * 3) / 100; if (f < 30) { 30 } else { f } }";
    let fixed_fee_src = "brick calc_fee(usd: Int) -> Int { let f = (usd * 3) / 100; let capped = if (f < 30) { 30 } else { f }; if (capped > usd) { usd } else { capped } }";
    let m_bug =
        check_source(buggy_fee_src, None, None, &CheckOptions::default()).expect("bug brick");
    let m_fix =
        check_source(fixed_fee_src, None, None, &CheckOptions::default()).expect("fix brick");

    let gen_events = |seed: u64, _max: usize| -> Vec<JsonVal> {
        let mut rng = SplitMix64::new(seed);
        (0..12)
            .map(|i| {
                JsonVal::obj(vec![
                    ("tx", JsonVal::Int(i)),
                    ("usd", JsonVal::Int(rng.next_range(5, 500))),
                ])
            })
            .collect()
    };
    let make_runner = |m: mirage_lang::checker::CheckedModule| {
        move |events: &[JsonVal]| -> TraceRunOutcome {
            let mut ledger = LedgerStateCheck {
                initial_total_cents: 100_000,
                balances: BTreeMap::from([
                    ("alice".to_string(), 100_000),
                    ("seller".to_string(), 0),
                ]),
                platform_fees: 0,
                reserve_pool: 0,
                seen_txs: BTreeSet::new(),
            };
            let q = QueueStateCheck {
                total_enqueued: 0,
                pending: vec![],
                delivered: vec![],
                dead_letter: vec![],
                max_queue: 4,
            };
            let mut trace = Vec::new();
            for (step, ev) in events.iter().enumerate() {
                let usd = ev.get("usd").and_then(|v| v.as_i64()).unwrap_or(0);
                let fee = eval_brick(&m.bricks["calc_fee"], vec![Value::Int(usd)], &m.bricks)
                    .expect("eval")
                    .as_i64()
                    .expect("int");
                let payout = usd - fee;
                *ledger.balances.get_mut("alice").unwrap() -= usd;
                *ledger.balances.get_mut("seller").unwrap() += payout;
                ledger.platform_fees += fee;
                let tx_id = format!("tx_{step}");
                ledger.seen_txs.insert(tx_id.clone());
                trace.push(TraceStep {
                    step,
                    box_id: "pricing".to_string(),
                    input: ev.clone(),
                    output: JsonVal::obj(vec![
                        ("fee", JsonVal::Int(fee)),
                        ("payout", JsonVal::Int(payout)),
                    ]),
                });
                if let Some(inv) =
                    check_ledger_universal_laws(&ledger, &tx_id, false, "Settled", payout)
                        .or_else(|| check_queue_universal_laws(&q))
                {
                    return TraceRunOutcome {
                        ok: false,
                        invariant: Some(inv.to_string()),
                        causal_trace: trace,
                    };
                }
            }
            TraceRunOutcome {
                ok: true,
                invariant: None,
                causal_trace: trace,
            }
        }
    };

    let rep_bug = run_vopr_fuzz(&[], Some(80), gen_events, make_runner(m_bug.clone()));
    assert!(!rep_bug.ok);
    assert_eq!(rep_bug.invariant.as_deref(), Some("INV_NO_NEGATIVE_PAYOUT"));
    let scar = rep_bug.new_scar.expect("shrunk scar crystallized");
    assert_eq!(scar.get("shrunk_len"), Some(&JsonVal::Int(1)));

    let rep_scar = run_vopr_fuzz(
        std::slice::from_ref(&scar),
        Some(80),
        gen_events,
        make_runner(m_bug),
    );
    assert!(!rep_scar.ok);
    assert!(rep_scar.blocked_by.unwrap_or_default().starts_with("SCAR:"));

    let rep_fix = run_vopr_fuzz(&[scar], Some(80), gen_events, make_runner(m_fix));
    assert!(rep_fix.ok);
    assert_eq!(rep_fix.seeds_run, 80);
    assert!(rep_fix.elapsed_ms < 250);
}

#[test]
fn test_durable_world_real_http_cable_replay_rewind_and_mcp() {
    let dir = tmp_dir("world_http");
    let listener = TcpListener::bind("127.0.0.1:0").expect("bind http");
    let addr = listener.local_addr().expect("addr").to_string();
    let srv = thread::spawn(move || {
        for _ in 0..2 {
            let (mut stream, _) = listener.accept().expect("accept");
            let mut buf = [0u8; 512];
            let _ = stream.read(&mut buf);
            let resp = "HTTP/1.1 200 OK\r\nContent-Length: 14\r\nConnection: close\r\n\r\n{\"rate\":10850}";
            stream.write_all(resp.as_bytes()).expect("write http");
        }
    });
    let journal = dir.join(".mirage/cables.jsonl");
    let r1 = live_http_record("fx_api", &addr, "GET", "/fx/EUR", "", &journal).expect("live fx");
    let r2 = live_http_record(
        "wire_api",
        &addr,
        "POST",
        "/wire",
        "{\"cents\":500}",
        &journal,
    )
    .expect("live wire");
    srv.join().expect("server join");
    assert_eq!(r1.status, 200);
    assert_eq!(r2.status, 200);

    let mut replayer = CableReplayer::from_jsonl(&journal).expect("load cables");
    assert_eq!(
        replayer
            .replay_call("fx_api", "GET", "/fx/EUR", "")
            .expect("replay 1")
            .resp_body,
        "{\"rate\":10850}"
    );
    assert_eq!(
        replayer
            .replay_call("wire_api", "POST", "/wire", "{\"cents\":500}")
            .expect("replay 2")
            .status,
        200
    );
    assert_eq!(replayer.replay_hits, 2);
    assert_eq!(replayer.live_network_calls, 0);

    let schema = r#"
enum Tier { Std, Vip }
record FeeReq { gross: Int, tier: Tier }
record UnrelatedA { a1: Int, a2: Str, a3: Bool }
record UnrelatedB { b1: UnrelatedA, b2: Int }
record UnrelatedC { c1: UnrelatedB, c2: Str }
"#;
    let box_v1 = "brick fee_step(req: FeeReq) -> Int requires req.gross >= 0 requires req.gross <= 1000000000 ensures result >= 0 { (req.gross * 5) / 100 }";
    let box_v2 = "brick fee_step(req: FeeReq) -> Int requires req.gross >= 0 requires req.gross <= 1000000000 ensures result >= 0 { (req.gross * 3) / 100 }";
    cmd_world_init(&dir, schema, &[("pricing".to_string(), box_v1.to_string())]).expect("init");
    let scope = cmd_world_scope(&dir, "pricing").expect("scope");
    let scoped_bytes = scope.get("scoped_bytes").and_then(|v| v.as_i64()).unwrap();
    let full_bytes = scope
        .get("full_schema_bytes")
        .and_then(|v| v.as_i64())
        .unwrap();
    assert!(scoped_bytes < full_bytes);

    let swapped = cmd_world_swap(&dir, "pricing", box_v2, true).expect("swap v2");
    let v2_hash = swapped
        .get("merkle_hash")
        .and_then(|v| v.as_str())
        .unwrap()
        .to_string();
    assert_eq!(
        cmd_world_commit(&dir)
            .expect_err("unverified commit blocked")
            .code,
        "W004_UNVERIFIED_COMMIT"
    );

    let store = WorldStore::open(&dir);
    let v1_hash = store.load_manifest().expect("load mf").active_hashes["pricing"].clone();
    let fuzzed = cmd_world_fuzz(&dir, Some(10), None).expect("fuzz v2");
    assert_eq!(fuzzed.get("ok"), Some(&JsonVal::Bool(true)));
    cmd_world_commit(&dir).expect("commit v2");
    assert_eq!(
        store.load_manifest().expect("mf").active_hashes["pricing"],
        v2_hash
    );

    let t0 = Instant::now();
    cmd_world_rewind(&dir).expect("rewind v1");
    assert!(t0.elapsed().as_millis() < 50);
    assert_eq!(
        store.load_manifest().expect("mf").active_hashes["pricing"],
        v1_hash
    );

    let mcp_init =
        handle_mcp_request(r#"{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}"#);
    assert_eq!(mcp_init.get("id"), Some(&JsonVal::Int(1)));
    let mcp_call = handle_mcp_request(
        r#"{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"mirage_check","arguments":{"source":"brick id(x: Int) -> Int { x }"}}}"#,
    );
    assert!(mcp_call.to_compact_string().contains("merkle_hash"));
    let _ = fs::remove_dir_all(&dir);
}

fn collect_rs_files(dir: &Path, out: &mut Vec<PathBuf>) {
    for entry in fs::read_dir(dir).expect("read_dir") {
        let p = entry.expect("entry").path();
        if p.is_dir() {
            collect_rs_files(&p, out);
        } else if p.extension().and_then(|s| s.to_str()) == Some("rs") {
            out.push(p);
        }
    }
}

fn has_comment_outside_strings(src: &str) -> bool {
    let bytes = src.as_bytes();
    let mut i = 0;
    let mut in_str = false;
    while i < bytes.len() {
        let b = bytes[i];
        if in_str {
            if b == b'\\' {
                i += 2;
                continue;
            }
            if b == b'"' {
                in_str = false;
            }
            i += 1;
            continue;
        }
        if b == b'"' {
            in_str = true;
            i += 1;
            continue;
        }
        if b == b'/' && i + 1 < bytes.len() && (bytes[i + 1] == b'/' || bytes[i + 1] == b'*') {
            return true;
        }
        i += 1;
    }
    false
}

fn check_fn_lengths(src: &str, path: &Path) {
    let lines: Vec<&str> = src.lines().collect();
    let mut i = 0;
    while i < lines.len() {
        let trimmed = lines[i].trim_start();
        let is_fn = trimmed.starts_with("fn ")
            || trimmed.starts_with("pub fn ")
            || trimmed.starts_with("pub(crate) fn ")
            || trimmed.starts_with("unsafe fn ");
        if is_fn {
            let start = i;
            let mut depth = 0i32;
            let mut opened = false;
            let mut j = i;
            while j < lines.len() {
                for ch in lines[j].chars() {
                    if ch == '{' {
                        depth += 1;
                        opened = true;
                    } else if ch == '}' {
                        depth -= 1;
                    }
                }
                if opened && depth == 0 {
                    let len = j - start + 1;
                    assert!(
                        len <= 70,
                        "TigerStyle 70-line violation in {}: line {} len={len}",
                        path.display(),
                        start + 1
                    );
                    i = j;
                    break;
                }
                j += 1;
            }
        }
        i += 1;
    }
}

#[test]
fn test_wave2_lean_caught_camel_and_ax_direct_reality_mcp() {
    let bad_for = r#"
brick loop_hijack(u: Untrusted<Str>) -> Trusted<Int> {
  for k in 0..untrusted_len(u) max 8 with acc = trust_literal(0) { acc }
}
"#;
    let err = mirage_cli::commands::cmd_check(bad_for, false, false, false).unwrap_err();
    assert_eq!(err.code, "S001_UNTRUSTED_CONTROL");

    let bad_san = r#"
brick san_hijack(u: Untrusted<Int>, s: Untrusted<Str>) -> Trusted<Int> {
  sanitize_int_range(u, 0, untrusted_len(s))
}
"#;
    let err2 = mirage_cli::commands::cmd_check(bad_san, false, false, false).unwrap_err();
    assert_eq!(err2.code, "S001_UNTRUSTED_CONTROL");

    let dir = std::env::temp_dir().join(format!("mirage_wave2_ax_{}", std::process::id()));
    let clone_dir = std::env::temp_dir().join(format!("mirage_wave2_clone_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let _ = fs::remove_dir_all(&clone_dir);
    let schema = "record User { id: Int, email: Pii<Str> }\nenum ErrKind { TooHigh }\n";
    let box_v1 = r#"
brick policy(amount: Int, is_vip: Bool) -> Result<Int, ErrKind>
  requires amount >= 0 && amount <= 100000
{
  guard (amount <= 500 || is_vip) else { Err(ErrKind::TooHigh) };
  Ok(amount)
}
"#;
    mirage_cli::commands::cmd_world_init(
        &dir,
        schema,
        &[("policy".to_string(), box_v1.to_string())],
    )
    .unwrap();
    let box_v1_equiv = r#"
brick policy(amount: Int, is_vip: Bool) -> Result<Int, ErrKind>
  requires amount >= 0 && amount <= 100000
{
  if (is_vip || amount <= 500) { Ok(amount) } else { Err(ErrKind::TooHigh) }
}
"#;
    mirage_cli::commands::cmd_world_swap(&dir, "policy", box_v1_equiv, true).unwrap();
    let diff_eq = mirage_cli::commands::cmd_world_diff_reality(&dir, Some("policy"), true).unwrap();
    assert_eq!(
        diff_eq
            .get("z3_frame_proofs")
            .unwrap()
            .get("policy")
            .unwrap()
            .get("status")
            .unwrap()
            .as_str(),
        Some("PROVEN_EQUIVALENT")
    );

    let wn = mirage_cli::commands::cmd_world_why_not(&dir, "policy", "[800, false]", None).unwrap();
    assert_eq!(
        wn.get("why_not")
            .unwrap()
            .get("counterfactual_found")
            .unwrap()
            .as_bool(),
        Some(true)
    );
    let deltas = wn
        .get("why_not")
        .unwrap()
        .get("minimal_deltas")
        .unwrap()
        .as_arr()
        .unwrap();
    assert_eq!(deltas.len(), 1);

    let tools =
        mirage_cli::mcp::handle_mcp_request(r#"{"jsonrpc":"2.0","id":9,"method":"tools/list"}"#);
    let tarr = tools
        .get("result")
        .unwrap()
        .get("tools")
        .unwrap()
        .as_arr()
        .unwrap();
    assert_eq!(tarr.len(), 15);

    let _ = fs::remove_dir_all(&dir);
    let _ = fs::remove_dir_all(&clone_dir);
}

#[test]
fn test_tigerstyle_zero_comments_and_70_line_cap() {
    let crates_root = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("crates dir");
    let mut files = Vec::new();
    collect_rs_files(crates_root, &mut files);
    assert!(files.len() >= 15);
    for f in &files {
        if f.components().any(|c| c.as_os_str() == "tests") {
            continue;
        }
        let src = fs::read_to_string(f).expect("read rs");
        assert!(
            !has_comment_outside_strings(&src),
            "TigerStyle zero-comment violation in {}",
            f.display()
        );
        check_fn_lengths(&src, f);
    }
}
