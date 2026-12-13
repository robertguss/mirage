use mirage_cli::commands::{
    cmd_world_clone, cmd_world_commit, cmd_world_diff_reality, cmd_world_fuzz, cmd_world_init,
    cmd_world_rollback, cmd_world_swap,
};
use mirage_cli::serve::validate_bind_auth;
use mirage_core::json::JsonVal;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::eval::{Value, eval_brick};
use mirage_world::organism::{CallRequest, OrganismRuntime};
use mirage_z3::rule_audit::audit_brick_rules;
use mirage_z3::verify::{VerifyReport, verify_brick_z3};
use std::fs;
use std::path::{Path, PathBuf};

fn committed_world(tag: &str) -> (PathBuf, OrganismRuntime, String) {
    let dir = std::env::temp_dir().join(format!("mirage_rewind_{tag}_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let old = "brick f(x: Int) -> Int { 1 }";
    cmd_world_init(&dir, "enum Color { Red }", &[("f".into(), old.into())]).unwrap();
    let mut rt = OrganismRuntime::open(&dir, 50, None).unwrap();
    let hash = rt.active_bricks["f"].merkle_hash.clone();
    rt.set_state_key("sample".into(), JsonVal::Int(10)).unwrap();
    cmd_world_swap(&dir, "f", "brick f(x: Int) -> Int { 2 }", true).unwrap();
    rt.emit_trace("STAGE", JsonVal::obj(vec![])).unwrap();
    cmd_world_fuzz(&dir, Some(8), None).unwrap();
    rt.emit_trace("FUZZ_PASS", JsonVal::obj(vec![])).unwrap();
    rt.commit_live().unwrap();
    rt.set_state_key("sample".into(), JsonVal::Int(20)).unwrap();
    assert_ne!(rt.active_bricks["f"].merkle_hash, hash);
    (dir, rt, hash)
}

fn call_f(rt: &mut OrganismRuntime, record: bool) -> JsonVal {
    rt.call_slot(&CallRequest {
        slot_id: "f".into(),
        args: vec![JsonVal::Int(0)],
        cred_id: None,
        budget_cost: if record { 3 } else { 0 },
        state_key: None,
        read_keys: vec![],
        write_keys: vec![],
        state_arg_index: None,
        record_wal: record,
    })
    .unwrap()
    .output
}

fn assert_restored(rt: &mut OrganismRuntime, hash: &str) {
    let m = rt.store.load_manifest().unwrap();
    assert_eq!(m.active_hashes["f"], hash);
    assert_eq!(m.candidate_hashes, m.active_hashes);
    assert!(m.prev_active_hashes.is_none());
    assert!(m.fuzz_passed_hashes.is_none() && m.fuzz_passed_scars.is_none());
    assert_eq!(rt.active_bricks["f"].merkle_hash, hash);
    assert_eq!(rt.all_active_bricks["f"].merkle_hash, hash);
    assert_eq!(call_f(rt, false), JsonVal::Int(1));
    assert_eq!(rt.biz_state["sample"], JsonVal::Int(10));
    assert_eq!(rt.base_biz_state, rt.biz_state);
    assert_eq!(
        rt.store.load_snapshot().unwrap().get("sample"),
        Some(&JsonVal::Int(10))
    );
    assert!(rt.wal.is_empty());
    assert_eq!(rt.sector2.spent_budget, 3);
    assert!(rt.sector2.revoked_creds.contains("retired"));
    assert_eq!(rt.store.current_scar_ids().unwrap(), vec!["remember"]);
}

fn reopen(dir: &Path, rt: OrganismRuntime) -> OrganismRuntime {
    drop(rt);
    OrganismRuntime::open(dir, 50, None).unwrap()
}

#[test]
fn rewind_restores_code_and_snapshot_across_restarts() {
    for restart in [false, true] {
        let (dir, mut rt, hash) = committed_world(if restart { "restart" } else { "live" });
        assert_eq!(call_f(&mut rt, true), JsonVal::Int(2));
        rt.revoke_cred("retired").unwrap();
        rt.store
            .append_scar_if_new(JsonVal::obj(vec![(
                "scar_id",
                JsonVal::Str("remember".into()),
            )]))
            .unwrap();
        rt.emit_trace("ADMIT_SCAR", JsonVal::obj(vec![])).unwrap();
        if restart {
            rt = reopen(&dir, rt);
        }
        rt.rewind_live().unwrap();
        assert_restored(&mut rt, &hash);
        rt = reopen(&dir, rt);
        assert_restored(&mut rt, &hash);
        if let Some(validator) = std::env::var_os("MIRAGE_TLC_VALIDATOR") {
            let status = std::process::Command::new("python3")
                .arg(validator)
                .arg(&rt.trace_path)
                .status()
                .unwrap();
            assert!(status.success());
        }
        fs::remove_dir_all(dir).unwrap();
    }
}

#[test]
fn failed_commit_and_rewind_preserve_live_state() {
    let (dir, mut rt, hash) = committed_world("failure");
    cmd_world_swap(&dir, "f", "brick f(x: Int) -> Int { 3 }", true).unwrap();
    assert_eq!(rt.commit_live().unwrap_err().code, "W004_UNVERIFIED_COMMIT");
    rt.rewind_live().unwrap();
    assert_eq!(rt.active_bricks["f"].merkle_hash, hash);
    assert_eq!(call_f(&mut rt, true), JsonVal::Int(1));
    assert_eq!(rt.rewind_live().unwrap_err().code, "W005_NO_REWIND");
    assert_eq!(rt.wal.len(), 1);
    assert_eq!(rt.rewind_count, 1);
    assert_eq!(rt.biz_state["sample"], JsonVal::Int(10));
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn incomplete_checkpoint_is_rejected_before_switching() {
    let (dir, mut rt, hash) = committed_world("incomplete");
    let checkpoint = rt.store.dir().join("snapshot_prev.json");
    let original = fs::read(&checkpoint).unwrap();
    fs::remove_file(&checkpoint).unwrap();
    assert_eq!(call_f(&mut rt, true), JsonVal::Int(2));
    assert!(rt.rewind_live().is_err());
    fs::write(&checkpoint, &original).unwrap();
    let path = rt.store.dir().join("cas").join(format!("{hash}.mirb"));
    let brick = fs::read(&path).unwrap();
    fs::remove_file(&path).unwrap();
    assert!(rt.rewind_live().is_err());
    assert_eq!(rt.wal.len(), 1);
    assert_eq!(call_f(&mut rt, false), JsonVal::Int(2));
    assert_eq!(
        rt.store.load_snapshot().unwrap().get("sample"),
        Some(&JsonVal::Int(20))
    );
    assert_eq!(
        rt.store.load_manifest().unwrap().active_hashes["f"],
        rt.active_bricks["f"].merkle_hash
    );
    fs::write(&path, brick).unwrap();
    rt.rewind_live().unwrap();
    assert_eq!(call_f(&mut rt, false), JsonVal::Int(1));
    fs::remove_dir_all(dir).unwrap();
}

fn verify(src: &str) -> VerifyReport {
    let m = check_source(src, None, None, &CheckOptions::default()).unwrap();
    verify_brick_z3(&m.bricks["f"], &m.schema, &m.bricks, None).unwrap()
}

#[test]
fn utf8_literal_and_parameter_lengths_match_rust() {
    let edges = "\u{7f}\u{80}\u{7ff}\u{800}\u{d7ff}\u{e000}\u{ffff}\u{10000}\u{10ffff}";
    for s in ["é", "界", "🦀", "e\u{301}", "aé界🦀", "", "abc", edges] {
        let good = format!(
            "brick f() -> Int ensures result == {} {{ str_len(\"{s}\") }}",
            s.len()
        );
        let report = verify(&good);
        assert!(
            report.ok && report.obligations_checked == 1,
            "{good} {report:?}"
        );
        let bad = format!(
            "brick f(s: Str) -> Int requires s == \"{s}\" ensures result == {} {{ str_len(s) }}",
            s.len() + 1
        );
        let report = verify(&bad);
        assert_eq!(report.failed_code.as_deref(), Some("Z020_POSTCONDITION"));
        assert_eq!(report.counterexample["s"], JsonVal::Str(s.into()));
    }
    let false_claim = r#"brick f() -> Int ensures result == 1 { str_len("é") }"#;
    assert_eq!(
        verify(false_claim).failed_code.as_deref(),
        Some("Z020_POSTCONDITION")
    );
}

#[test]
fn utf8_symbolic_operations_and_witnesses() {
    let src = r#"brick f(s: Str) -> Bool
        requires s == "é"
        ensures result == true
    {
        let t = str_concat(s, "界");
        str_len(t) == 5 && str_contains(t, "é界") && str_starts_with(t, s) && str_ends_with(t, "界")
    }"#;
    assert!(verify(src).ok);
    let mismatch = r#"brick f(s: Str) -> Int requires s == "é" ensures result == 1 { str_len(s) }"#;
    let report = verify(mismatch);
    assert_eq!(report.failed_code.as_deref(), Some("Z020_POSTCONDITION"));
    assert_eq!(report.counterexample["s"], JsonVal::Str("é".into()));
    let escaped =
        r#"brick f(s: Str) -> Bool requires s == "é\n\"\\u{ff}" ensures result == false { true }"#;
    assert_eq!(
        verify(escaped).counterexample["s"],
        JsonVal::Str("é\n\"\\u{ff}".into())
    );
}

#[test]
fn sanitize_range_requires_ordered_bounds() {
    let src = "brick f(u: Untrusted<Int>, lo: Int, hi: Int) -> Int { unwrap_trusted(sanitize_int_range(u, lo, hi)) }";
    assert_eq!(verify(src).failed_code.as_deref(), Some("Z023_CLAMP_RANGE"));
    assert!(verify(&src.replace("Int {", "Int requires lo <= hi {")).ok);
    let m = check_source(src, None, None, &CheckOptions::default()).unwrap();
    let run = |x, lo, hi| {
        eval_brick(
            &m.bricks["f"],
            vec![Value::Int(x), Value::Int(lo), Value::Int(hi)],
            &m.bricks,
        )
    };
    assert_eq!(run(3, 6, 2).unwrap_err().code, "E009_BOUNDS");
    for (x, lo, hi, expected) in [(3, 4, 4, 4), (1, 2, 4, 2), (3, 2, 4, 3), (5, 2, 4, 4)] {
        assert_eq!(run(x, lo, hi).unwrap(), Value::Int(expected));
    }
}

#[test]
fn wrapped_string_lengths_preserve_utf8_witnesses() {
    for src in [
        "brick f(s: Untrusted<Str>) -> Int { untrusted_len(s) }",
        "brick f(s: Pii<Str>) -> Pii<Int> { pii_len(s) }",
    ] {
        let m = check_source(src, None, None, &CheckOptions::default()).unwrap();
        let input = JsonVal::Str("é".into());
        let rep = mirage_z3::why_not::analyze_why_not_z3(
            &m.bricks["f"],
            std::slice::from_ref(&input),
            Some(&JsonVal::Int(2)),
            &m.schema,
            &m.bricks,
            None,
        )
        .unwrap();
        assert!(rep.counterfactual_found && rep.deltas.is_empty(), "{rep:?}");
        assert_eq!(rep.counterfactual_inputs["s"], input);
        let value = eval_brick(&m.bricks["f"], vec![Value::Str("é".into())], &m.bricks).unwrap();
        assert_eq!(value, Value::Int(2));
    }
}

fn frame(old: &str, new: &str) -> mirage_z3::frame_proof::FrameProofReport {
    let parse = |src| check_source(src, None, None, &CheckOptions::default()).unwrap();
    let a = parse(old);
    let b = parse(new);
    mirage_z3::frame_proof::prove_frame_equivalence_z3(
        &a.bricks["f"],
        &b.bricks["f"],
        &a.schema,
        &a.bricks,
        None,
    )
    .unwrap()
}

#[test]
fn frame_checks_both_domains_and_definedness() {
    let old = "brick f(x: Int) -> Int requires x >= 0 { x }";
    let narrower = "brick f(x: Int) -> Int requires x > 0 { x }";
    let disjoint = "brick f(x: Int) -> Int requires x < 0 { 2 }";
    for (a, b) in [(old, narrower), (narrower, old), (old, disjoint)] {
        let report = frame(a, b);
        assert!(!report.proven_equivalent);
        assert_eq!(report.status, "DOMAIN_CHANGED");
        assert!(report.witness.contains_key("x"));
    }
    let empty = "brick f(x: Int) -> Int requires x > 0 && x < 0 { x }";
    assert_eq!(frame(empty, old).status, "EMPTY_OLD_DOMAIN");
    let overflow = "brick f(x: Int) -> Int requires x >= 0 { (x + 1) - 1 }";
    assert_eq!(frame(old, overflow).status, "FAILED_OBLIGATION");
    assert_eq!(frame(old, old).status, "IDENTICAL_MERKLE_HASH");
    let equivalent = "brick f(x: Int) -> Int requires 0 <= x { x + 0 }";
    assert_eq!(frame(old, equivalent).status, "PROVEN_EQUIVALENT");
}

#[test]
fn frame_rejects_length_only_sequence_comparisons() {
    for src in [
        "brick f(xs: List<Int>) -> List<Int> { list_push(xs, 1) }",
        "brick f(xs: List<Int>) -> Option<List<Int>> { Some(list_push(xs, 1)) }",
    ] {
        let report = frame(src, &src.replace(", 1", ", 2"));
        assert!(!report.proven_equivalent);
        assert_eq!(report.status, "UNSUPPORTED_OPAQUE");
    }
}

#[cfg(unix)]
#[test]
fn unknown_does_not_certify_uniqueness_or_kill_mutants() {
    use std::os::unix::fs::PermissionsExt;
    use std::process::Command;
    let dir = std::env::temp_dir().join(format!("mirage_unknown_{}", std::process::id()));
    fs::create_dir_all(&dir).unwrap();
    let z3 = dir.join("z3");
    fs::write(
        &z3,
        r#"#!/bin/sh
query=$(cat)
case "$query" in
  *mirage_o2*) echo unknown ;;
  *exists*) echo unsat ;;
  *MIRAGE_I64*) echo unknown ;;
  *) echo sat ;;
esac
"#,
    )
    .unwrap();
    fs::set_permissions(&z3, fs::Permissions::from_mode(0o755)).unwrap();
    let file = dir.join("input");
    for (cmd, opts, src) in [
        (
            "check",
            vec!["--audit-rules"],
            "brick f(x: Int) -> Int ensures result == x { x }",
        ),
        (
            "spec-probe",
            vec![],
            r#"{"inputs":[],"rules":[{"allowed_outputs":[1]}]}"#,
        ),
    ] {
        fs::write(&file, src).unwrap();
        let out = Command::new(env!("CARGO_BIN_EXE_mirage"))
            .arg(cmd)
            .arg(&file)
            .args(opts)
            .env("PATH", format!("{}:/usr/bin:/bin", dir.display()))
            .output()
            .unwrap();
        assert!(!out.status.success());
        let stdout = String::from_utf8(out.stdout).unwrap();
        assert!(stdout.contains("Z009_SOLVER_TIMEOUT"), "{stdout}");
        let (tool, args) = if cmd == "check" {
            (
                "mirage_check",
                JsonVal::obj(vec![
                    ("source", JsonVal::Str(src.into())),
                    ("audit_rules", JsonVal::Bool(true)),
                ]),
            )
        } else {
            (
                "mirage_spec_probe",
                JsonVal::obj(vec![("spec_a", JsonVal::Str(src.into()))]),
            )
        };
        let request = JsonVal::obj(vec![
            ("jsonrpc", JsonVal::Str("2.0".into())),
            ("id", JsonVal::Int(1)),
            ("method", JsonVal::Str("tools/call".into())),
            (
                "params",
                JsonVal::obj(vec![
                    ("name", JsonVal::Str(tool.into())),
                    ("arguments", args),
                ]),
            ),
        ]);
        fs::write(&file, request.to_compact_string()).unwrap();
        let mcp = Command::new(env!("CARGO_BIN_EXE_mirage"))
            .arg("mcp")
            .env("PATH", format!("{}:/usr/bin:/bin", dir.display()))
            .stdin(fs::File::open(&file).unwrap())
            .output()
            .unwrap();
        assert!(mcp.status.success());
        let response = String::from_utf8(mcp.stdout).unwrap();
        assert!(response.contains("Z009_SOLVER_TIMEOUT"), "{response}");
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn charge_at_maximum_quota_cannot_wrap() {
    let (dir, mut rt, _) = committed_world("charge");
    rt.sector2.max_budget = i64::MAX;
    rt.sector2.spent_budget = i64::MAX;
    let err = rt
        .call_slot(&CallRequest {
            slot_id: "f".into(),
            args: vec![JsonVal::Int(0)],
            cred_id: None,
            budget_cost: 1,
            state_key: None,
            read_keys: vec![],
            write_keys: vec![],
            state_arg_index: None,
            record_wal: true,
        })
        .unwrap_err();
    assert_eq!(err.code, "E021_BUDGET_QUOTA");
    assert_eq!(rt.sector2.spent_budget, i64::MAX);
    assert!(rt.wal.is_empty());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn excision_rule_blocks_the_observed_result_after_restart() {
    let (dir, mut rt, _) = committed_world("excise_rule");
    assert_eq!(call_f(&mut rt, true), JsonVal::Int(2));
    let seq = rt.wal[0].seq;
    let rule = |value: &str| JsonVal::obj(vec![("output_contains", JsonVal::Str(value.into()))]);
    let before = rt.store.load_wal().unwrap();
    let err = rt.excise_with_assertion(seq, Some(&rule("7"))).unwrap_err();
    assert_eq!(err.code, "W003_SCARS");
    assert_eq!(rt.wal.len(), 1);
    assert_eq!(before, rt.store.load_wal().unwrap());
    assert!(rt.store.load_scars().unwrap().is_empty());
    let ex = rt.excise_with_assertion(seq, Some(&rule("2"))).unwrap();
    let id = ex.get("scar_id").unwrap().as_str().unwrap();
    assert!(rt.wal.is_empty());
    rt = reopen(&dir, rt);
    assert_eq!(rt.sector2.spent_budget, 3);
    assert_eq!(rt.commit_live().unwrap_err().code, "W004_UNVERIFIED_COMMIT");
    let blocked = cmd_world_fuzz(&dir, Some(8), None).unwrap();
    assert_eq!(blocked.get("ok"), Some(&JsonVal::Bool(false)));
    assert_eq!(
        blocked.get("blocked_by"),
        Some(&JsonVal::Str(format!("SCAR:{id}")))
    );
    cmd_world_swap(&dir, "f", "brick f(x: Int) -> Int { 3 }", true).unwrap();
    rt.emit_trace("STAGE", JsonVal::obj(vec![])).unwrap();
    let repaired = cmd_world_fuzz(&dir, Some(8), None).unwrap();
    assert_eq!(repaired.get("ok"), Some(&JsonVal::Bool(true)));
    assert_eq!(repaired.get("scars_checked"), Some(&JsonVal::Int(1)));
    rt.emit_trace("FUZZ_PASS", JsonVal::obj(vec![])).unwrap();
    rt.commit_live().unwrap();
    assert_eq!(call_f(&mut rt, false), JsonVal::Int(3));
    if let Some(validator) = std::env::var_os("MIRAGE_TLC_VALIDATOR") {
        let status = std::process::Command::new("python3")
            .arg(validator)
            .arg(&rt.trace_path)
            .status()
            .unwrap();
        assert!(status.success());
    }
    fs::remove_dir_all(dir).unwrap();
}

fn state_call(key: &str) -> CallRequest {
    CallRequest {
        slot_id: "f".into(),
        args: vec![JsonVal::Int(2)],
        cred_id: None,
        budget_cost: 1,
        state_key: Some(key.into()),
        read_keys: vec![],
        write_keys: vec![],
        state_arg_index: None,
        record_wal: true,
    }
}

#[test]
fn bound_inputs_complete_cross_key_dependencies() {
    use mirage_world::organism::StateInput;
    let (dir, mut rt, _) = committed_world("bound_inputs");
    let root = rt.call_slot(&state_call("sample")).unwrap();
    let mut derived = state_call("copy");
    derived.args.clear();
    derived.write_keys.push("external".into());
    let input = StateInput {
        index: 0,
        key: "sample".into(),
    };
    let result = rt.call_slot_with_inputs(&derived, &[input]).unwrap();
    assert_eq!(
        result.dependencies.get("inferred_reads"),
        Some(&JsonVal::Arr(vec![JsonVal::Str("sample".into())]))
    );
    let mut indirect = state_call("leaf");
    indirect.read_keys.push("external".into());
    rt.call_slot(&indirect).unwrap();
    let independent = rt.call_slot(&state_call("independent")).unwrap();
    let ex = rt.excise_event(root.seq.unwrap()).unwrap();
    assert_eq!(
        ex.get("dropped_seqs"),
        Some(&mirage_core::json::parse_json("[1,2,3]").unwrap())
    );
    assert_eq!(rt.wal.len(), 1);
    assert_eq!(rt.wal[0].seq, independent.seq.unwrap());
    assert_eq!(rt.biz_state["sample"], JsonVal::Int(20));
    assert_eq!(rt.biz_state["independent"], JsonVal::Int(2));
    assert!(!rt.biz_state.contains_key("copy") && !rt.biz_state.contains_key("leaf"));
    assert_eq!(rt.sector2.spent_budget, 4);
    if let Some(validator) = std::env::var_os("MIRAGE_TLC_VALIDATOR") {
        assert!(
            std::process::Command::new("python3")
                .arg(validator)
                .arg(&rt.trace_path)
                .status()
                .unwrap()
                .success()
        );
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn same_value_writes_cannot_disappear_from_history() {
    for logged in [true, false] {
        let (dir, mut rt, _) = committed_world(&format!("same_value_{logged}"));
        let mut req = state_call("sample");
        rt.call_slot(&req).unwrap();
        req.record_wal = logged;
        let second = rt.call_slot(&req).unwrap();
        assert_eq!(
            second.dependencies.get("inferred_writes"),
            Some(&JsonVal::Arr(vec![JsonVal::Str("sample".into())]))
        );
        assert_eq!(rt.biz_state["sample"], JsonVal::Int(2));
        if logged {
            rt.excise_event(1).unwrap();
            assert!(rt.wal.is_empty());
            assert_eq!(rt.biz_state["sample"], JsonVal::Int(20));
        } else {
            assert_eq!(rt.excise_event(1).unwrap_err().code, "W013_EXCISE_STATE");
            assert!(rt.store.load_scars().unwrap().is_empty());
            assert_eq!(
                rt.store.load_snapshot().unwrap().get("sample"),
                Some(&JsonVal::Int(2))
            );
            rt.reset_biz_state(rt.biz_state.clone()).unwrap();
            req.record_wal = true;
            let fresh = rt.call_slot(&req).unwrap();
            rt.excise_event(fresh.seq.unwrap()).unwrap();
        }
        fs::remove_dir_all(dir).unwrap();
    }
}

#[test]
fn invalid_state_inputs_do_not_charge_and_bad_replay_cannot_publish() {
    use mirage_world::organism::StateInput;
    let (dir, mut rt, _) = committed_world("bad_inputs");
    let mut req = state_call("copy");
    req.args.clear();
    for (index, key) in [(0, "missing"), (1, "sample")] {
        let bad = StateInput {
            index,
            key: key.into(),
        };
        let err = rt.call_slot_with_inputs(&req, &[bad]).unwrap_err();
        assert_eq!(err.code, "W014_DEPENDENCY");
    }
    assert_eq!(rt.sector2.spent_budget, 0);
    assert!(rt.wal.is_empty());
    let binding = StateInput {
        index: 0,
        key: "sample".into(),
    };
    rt.call_slot_with_inputs(&req, &[binding]).unwrap();
    rt.wal[0].args[0] = JsonVal::Int(999);
    let before = rt.store.load_snapshot().unwrap();
    assert_eq!(rt.excise_event(1).unwrap_err().code, "W013_EXCISE_STATE");
    assert_eq!(rt.store.load_snapshot().unwrap(), before);
    assert!(rt.store.load_scars().unwrap().is_empty());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn draft_fuzz_scar_does_not_leak_on_rollback_and_promotes_on_commit() {
    let dir = std::env::temp_dir().join(format!("mirage_draft_scar_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let schema = "record Input { x: Int[0..=20] }";
    let safe = "brick calc(inp: Input) -> Int { guard (inp.x > 0) else { 0 }; 100 / inp.x }";
    let buggy = "brick calc(inp: Input) -> Int { 100 / inp.x }";
    cmd_world_init(&dir, schema, &[("calc".into(), safe.into())]).unwrap();

    cmd_world_swap(&dir, "calc", buggy, false).unwrap();
    let fail = cmd_world_fuzz(&dir, Some(80), None).unwrap();
    assert_eq!(fail.get("ok"), Some(&JsonVal::Bool(false)));
    let store = mirage_world::cas::WorldStore::open(&dir);
    assert!(store.load_scars().unwrap().is_empty());
    assert_eq!(store.load_draft_scars().unwrap().len(), 1);

    cmd_world_rollback(&dir).unwrap();
    assert!(store.load_scars().unwrap().is_empty());
    assert!(store.load_draft_scars().unwrap().is_empty());

    cmd_world_swap(&dir, "calc", buggy, false).unwrap();
    let fail2 = cmd_world_fuzz(&dir, Some(80), None).unwrap();
    assert_eq!(fail2.get("ok"), Some(&JsonVal::Bool(false)));
    assert_eq!(store.load_draft_scars().unwrap().len(), 1);
    assert!(store.load_scars().unwrap().is_empty());

    let fixed = "brick calc(inp: Input) -> Int { guard (inp.x > 0) else { 1 }; 100 / inp.x }";
    cmd_world_swap(&dir, "calc", fixed, true).unwrap();
    let pass = cmd_world_fuzz(&dir, Some(40), None).unwrap();
    assert_eq!(pass.get("ok"), Some(&JsonVal::Bool(true)));
    cmd_world_commit(&dir).unwrap();
    assert_eq!(store.load_scars().unwrap().len(), 1);
    assert!(store.load_draft_scars().unwrap().is_empty());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn post_restart_excision_replays_reloaded_wal_and_persists() {
    use mirage_world::organism::StateInput;
    let dir = std::env::temp_dir().join(format!("mirage_wal_restart_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let schema = "enum Color { Red }";
    let set_b = "brick set_v(v: Int) -> Int { v }";
    let add_b = "brick add_v(cur: Int, d: Int) -> Int { cur + d }";
    cmd_world_init(
        &dir,
        schema,
        &[
            ("set_v".into(), set_b.into()),
            ("add_v".into(), add_b.into()),
        ],
    )
    .unwrap();
    let mut rt = OrganismRuntime::open(&dir, 50, None).unwrap();
    rt.set_state_key("a".into(), JsonVal::Int(1)).unwrap();
    rt.set_state_key("b".into(), JsonVal::Int(10)).unwrap();

    let mk = |slot: &str, args: Vec<JsonVal>, key: &str| CallRequest {
        slot_id: slot.into(),
        args,
        cred_id: None,
        budget_cost: 0,
        state_key: Some(key.into()),
        read_keys: vec![],
        write_keys: vec![],
        state_arg_index: None,
        record_wal: true,
    };
    let s1 = rt
        .call_slot(&mk("set_v", vec![JsonVal::Int(5)], "a"))
        .unwrap();
    let s2 = rt
        .call_slot_with_inputs(
            &mk("add_v", vec![JsonVal::Int(2)], "c"),
            &[StateInput {
                index: 0,
                key: "a".into(),
            }],
        )
        .unwrap();
    let s3 = rt
        .call_slot(&mk("set_v", vec![JsonVal::Int(99)], "b"))
        .unwrap();
    assert_eq!((s1.seq, s2.seq, s3.seq), (Some(1), Some(2), Some(3)));

    rt = reopen(&dir, rt);
    assert_eq!(rt.wal.len(), 3);
    assert_eq!(rt.next_seq, 4);
    rt.excise_event(1).unwrap();
    assert_eq!(rt.biz_state.get("a"), Some(&JsonVal::Int(1)));
    assert_eq!(rt.biz_state.get("c"), None);
    assert_eq!(rt.biz_state.get("b"), Some(&JsonVal::Int(99)));
    assert_eq!(rt.wal.len(), 1);
    assert_eq!(rt.wal[0].seq, 3);

    rt = reopen(&dir, rt);
    assert_eq!(rt.wal.len(), 1);
    assert_eq!(rt.wal[0].seq, 3);
    assert_eq!(rt.next_seq, 4);
    assert_eq!(rt.biz_state.get("b"), Some(&JsonVal::Int(99)));
    if let Some(validator) = std::env::var_os("MIRAGE_TLC_VALIDATOR") {
        let status = std::process::Command::new("python3")
            .arg(validator)
            .arg(&rt.trace_path)
            .status()
            .unwrap();
        assert!(status.success());
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn serve_enforces_non_loopback_auth_and_admin_token() {
    use std::io::{Read, Write};
    use std::net::TcpStream;

    assert_eq!(
        validate_bind_auth("0.0.0.0", None).unwrap_err().code,
        "SRV003_AUTH_REQUIRED"
    );
    assert!(validate_bind_auth("0.0.0.0", Some("topsecret")).is_ok());
    assert!(validate_bind_auth("127.0.0.1", None).is_ok());

    let dir = std::env::temp_dir().join(format!("mirage_serve_auth_{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    cmd_world_init(
        &dir,
        "enum Color { Red }",
        &[("f".into(), "brick f(x: Int) -> Int { x }".into())],
    )
    .unwrap();
    let probe = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let port = probe.local_addr().unwrap().port();
    drop(probe);

    let srv_dir = dir.clone();
    let handle = std::thread::spawn(move || {
        mirage_cli::serve::run_serve_with_auth(
            &srv_dir,
            "127.0.0.1",
            port,
            100,
            None,
            Some("secret-token".into()),
        )
    });
    let mut connected = None;
    for _ in 0..50 {
        if let Ok(s) = TcpStream::connect(("127.0.0.1", port)) {
            connected = Some(s);
            break;
        }
        std::thread::sleep(std::time::Duration::from_millis(10));
    }
    let send = |mut stream: TcpStream, raw: &str| -> String {
        stream.write_all(raw.as_bytes()).unwrap();
        let mut resp = String::new();
        stream.read_to_string(&mut resp).unwrap();
        resp
    };
    let unauth = send(
        connected.expect("connect"),
        "GET /api/_mirage/status HTTP/1.1\r\nHost: localhost\r\n\r\n",
    );
    assert!(unauth.starts_with("HTTP/1.1 401"));
    assert!(unauth.contains("SRV401_UNAUTHORIZED"));

    let authed = send(
        TcpStream::connect(("127.0.0.1", port)).unwrap(),
        "GET /api/_mirage/status HTTP/1.1\r\nHost: localhost\r\nX-Mirage-Admin-Token: secret-token\r\n\r\n",
    );
    assert!(authed.starts_with("HTTP/1.1 200"));

    let stop = send(
        TcpStream::connect(("127.0.0.1", port)).unwrap(),
        "POST /api/_mirage/shutdown HTTP/1.1\r\nHost: localhost\r\nX-Mirage-Admin-Token: secret-token\r\nContent-Length: 0\r\n\r\n",
    );
    assert!(stop.starts_with("HTTP/1.1 200"));
    handle.join().unwrap().unwrap();
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn rule_audit_rejects_vacuous_ensures_without_overflow_false_kill() {
    let weak = "brick f(x: Int) -> Int ensures true { x }";
    let m_weak = check_source(weak, None, None, &CheckOptions::default()).unwrap();
    let err = audit_brick_rules(&m_weak.bricks["f"], &m_weak.schema, &m_weak.bricks).unwrap_err();
    assert_eq!(err.code, "R001_WEAK_SPEC");
    assert!(err.message.contains("M_OFF_BY_ONE"));

    let strong = "brick f(x: Int) -> Int ensures result == x { x }";
    let m_strong = check_source(strong, None, None, &CheckOptions::default()).unwrap();
    let rep = audit_brick_rules(&m_strong.bricks["f"], &m_strong.schema, &m_strong.bricks).unwrap();
    assert!(rep.ok);
    assert_eq!(rep.mutants_killed, rep.mutants_total);
}

#[test]
fn clone_scrub_pii_preserves_int_bounds_and_replayability() {
    let src = std::env::temp_dir().join(format!("mirage_scrub_src_{}", std::process::id()));
    let dst = std::env::temp_dir().join(format!("mirage_scrub_dst_{}", std::process::id()));
    let _ = fs::remove_dir_all(&src);
    let _ = fs::remove_dir_all(&dst);
    let schema = "record Age { years: Int[18..=99] } record Patient { ssn: Pii<Int>, age: Pii<Age>, name: Pii<Str>, vip: Pii<Bool>, ward: Int }";
    let brick = "brick admit(p: Patient) -> Str { redact_pii(p.name) }";
    cmd_world_init(&src, schema, &[("admit".into(), brick.into())]).unwrap();

    let patient = JsonVal::obj(vec![
        ("ssn", JsonVal::Int(123456789)),
        ("age", JsonVal::obj(vec![("years", JsonVal::Int(42))])),
        ("name", JsonVal::Str("Alice Secret".into())),
        ("vip", JsonVal::Bool(true)),
        ("ward", JsonVal::Int(7)),
    ]);
    let mut rt = OrganismRuntime::open(&src, 100, None).unwrap();
    rt.set_state_key("p1".into(), patient.clone()).unwrap();
    rt.call_slot(&CallRequest {
        slot_id: "admit".into(),
        args: vec![patient],
        cred_id: None,
        budget_cost: 0,
        state_key: None,
        read_keys: vec![],
        write_keys: vec![],
        state_arg_index: None,
        record_wal: true,
    })
    .unwrap();
    drop(rt);

    let rep = cmd_world_clone(&src, &dst, true).unwrap();
    assert_eq!(rep.get("ok"), Some(&JsonVal::Bool(true)));
    let dst_store = mirage_world::cas::WorldStore::open(&dst);
    let snap = dst_store.load_snapshot().unwrap();
    let p1 = snap.get("p1").unwrap();
    let ssn = p1
        .get("ssn")
        .and_then(JsonVal::as_i64)
        .expect("Pii<Int> stays Int");
    assert_ne!(ssn, 123456789);
    let years = p1
        .get("age")
        .and_then(|a| a.get("years"))
        .and_then(JsonVal::as_i64)
        .expect("bounded nested Pii<Age>.years stays Int");
    assert!((18..=99).contains(&years));
    let name = p1
        .get("name")
        .and_then(JsonVal::as_str)
        .expect("Pii<Str> stays Str");
    assert!(name.starts_with("[SCRUBBED_PII_"));
    assert!(p1.get("vip").and_then(JsonVal::as_bool).is_some());
    assert_eq!(p1.get("ward"), Some(&JsonVal::Int(7)));

    let diff = cmd_world_diff_reality(&dst, Some("admit"), false).unwrap();
    let wal_diff = diff.get("wal_diff").unwrap();
    assert_eq!(wal_diff.get("total_replayed"), Some(&JsonVal::Int(1)));
    assert_eq!(wal_diff.get("changed"), Some(&JsonVal::Int(0)));
    let mut dst_rt = OrganismRuntime::open(&dst, 100, None).unwrap();
    assert_eq!(dst_rt.wal.len(), 1);
    let scrubbed_args = dst_rt.wal[0].args.clone();
    let replayed = dst_rt
        .call_slot(&CallRequest {
            slot_id: "admit".into(),
            args: scrubbed_args,
            cred_id: None,
            budget_cost: 0,
            state_key: None,
            read_keys: vec![],
            write_keys: vec![],
            state_arg_index: None,
            record_wal: false,
        })
        .unwrap();
    assert_eq!(replayed.output, JsonVal::Str("[REDACTED]".into()));
    let _ = fs::remove_dir_all(&src);
    let _ = fs::remove_dir_all(&dst);
}
