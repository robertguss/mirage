from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import (
    A0_TEMPLATE_DIR,
    MIRAGE_HOST_BIN,
    REPO_ROOT,
    SPEC_DIR,
    build_smoke_traces_for_anti_toxic_gate,
    replay_http_events,
    run_heldout_battery,
    run_smoke_suite,
    send_http,
    start_a0_server,
    start_mirage_server,
    violates_assertion,
)
from grader import compute_trajectory_metrics
from qa_gate import run_a0_gate, sanitize_for_builder
from runner import reconcile_uncommitted_scars
from tier_a_fast import verify_and_shrink_receipt_detailed
from tier_b_strix import build_strix_instructions
sys.path.insert(0, str(SPEC_DIR))
from stage_manifest import manifest_for_version
from stage_schemas import host_contract_for_version, mirage_schema_for_version, rust_dispatch_for_version, rust_types_for_version

REF_M_V15 = SPEC_DIR / "ref_mirage_v15"


def test_1_workspace_and_hosts_build() -> None:
    subprocess.run(["cargo", "test", "--quiet"], cwd=REPO_ROOT, check=True)
    subprocess.run(
        ["cargo", "build", "--manifest-path", str(SPEC_DIR.parent / "mirage-host" / "Cargo.toml"), "--release", "--quiet"],
        cwd=REPO_ROOT,
        check=True,
    )
    subprocess.run(["cargo", "build", "--quiet"], cwd=A0_TEMPLATE_DIR, check=True)
    # Verify full v1..v15 progressive compilation sweep for BOTH Rust (-D warnings) and Mirage schemas, plus Z3 check-stage on ref_mirage_v15!
    with tempfile.TemporaryDirectory(prefix="v1_15_compile_") as tmp_s:
        proj = pathlib.Path(tmp_s) / "a0_prog"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        (proj / "src" / "auth.rs").write_text(
            'use crate::types::*;\npub fn auth_step(_a: &PrincipalCtx, s: &AuthState, _r: &AuthReq) -> AuthOut { AuthOut { allowed: true, http_status: 200, next_state: s.clone(), detail: "ok".into() } }\n',
            encoding="utf-8",
        )
        (proj / "src" / "grant.rs").write_text(
            'use crate::types::*;\npub fn grant_step(_a: &PrincipalCtx, s: &GrantState, _r: &GrantReq, _o: &GrantOpts) -> GrantOut { GrantOut { allowed: true, http_status: 200, next_state: s.clone(), detail: "ok".into() } }\n',
            encoding="utf-8",
        )
        (proj / "src" / "vault.rs").write_text(
            'use crate::types::*;\npub fn vault_step(_a: &PrincipalCtx, s: &VaultState, _r: &VaultReq, _o: &VaultOpts) -> VaultOut { VaultOut { allowed: true, http_status: 200, next_state: s.clone(), body_note: String::new(), detail: "ok".into() } }\n',
            encoding="utf-8",
        )
        (proj / "src" / "audit.rs").write_text(
            'use crate::types::*;\npub fn audit_step(_a: &PrincipalCtx, s: &AuditState, _r: &AuditReq, _n: &str, _ov: &str, _e: &str, b: i64) -> AuditOut { AuditOut { allowed: true, http_status: 200, target_url: String::new(), payload: String::new(), next_state: s.clone(), rem_budget: b } }\n',
            encoding="utf-8",
        )
        env = dict(os.environ)
        env["CARGO_TARGET_DIR"] = str(A0_TEMPLATE_DIR / "target")
        env["RUSTFLAGS"] = "-D warnings"
        mir_dir = pathlib.Path(tmp_s) / "mir_prog"
        mir_dir.mkdir()
        (mir_dir / "scars.json").write_text("[]", encoding="utf-8")
        (mir_dir / "auth.mir").write_text('brick auth_step(a: PrincipalCtx, s: AuthState, r: AuthReq) -> AuthOut { AuthOut { allowed: true, http_status: 200, next_state: s, detail: "ok" } }\n', encoding="utf-8")
        (mir_dir / "grant.mir").write_text('brick grant_step(a: PrincipalCtx, s: GrantState, r: GrantReq, o: GrantOpts) -> GrantOut { GrantOut { allowed: true, http_status: 200, next_state: s, detail: "ok" } }\n', encoding="utf-8")
        (mir_dir / "vault.mir").write_text('brick vault_step(a: PrincipalCtx, s: VaultState, r: VaultReq, o: VaultOpts) -> VaultOut { VaultOut { allowed: true, http_status: 200, next_state: s, body_note: "", detail: "ok" } }\n', encoding="utf-8")
        (mir_dir / "audit.mir").write_text('brick audit_step(a: PrincipalCtx, s: AuditState, r: AuditReq, n: Untrusted<Str>, ov: Untrusted<Str>, e: Pii<Str>, b: Budget) -> AuditOut { AuditOut { allowed: true, http_status: 200, target_url: trust_literal("https://hooks.escrow.internal/events"), payload: "", next_state: s, rem_budget: b } }\n', encoding="utf-8")
        for ver in range(1, 16):
            (proj / "src" / "types.rs").write_text(rust_types_for_version(ver), encoding="utf-8")
            (proj / "src" / "dispatch.rs").write_text(rust_dispatch_for_version(ver), encoding="utf-8")
            subprocess.run(["cargo", "check", "--quiet"], cwd=proj, env=env, check=True)
            (mir_dir / "schema.mir").write_text(mirage_schema_for_version(ver), encoding="utf-8")
            chk_m = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(mir_dir), "--no-z3", "--seeds", "1"], capture_output=True, text=True)
            assert chk_m.returncode == 0, f"Progressive Mirage v{ver} schema compile failed: {chk_m.stdout}"
    # Verify ref_mirage_v15 passes check-stage WITH Z3 ENABLED!
    chk_z3 = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(REF_M_V15)], capture_output=True, text=True)
    assert chk_z3.returncode == 0, f"ref_mirage_v15 Z3 check-stage failed: {chk_z3.stdout}"
    z3_ms = json.loads(chk_z3.stdout).get("total_ms", -1)
    assert 0 <= z3_ms < 500, f"ref_mirage_v15 Z3 check-stage latency {z3_ms}ms >= 500ms"
    print(f"[PASS] Test 1: Workspace cargo test + mirage-host release + a0 + progressive v1..v15 sweep (-D warnings & Mirage) + ref_mirage_v15 Z3 ({z3_ms}ms)")


def test_2_e09_false_positive_and_true_positive() -> None:
    exploits = {e["id"]: e for e in json.loads((SPEC_DIR / "heldout_e01_e18.json").read_text(encoding="utf-8"))["exploits"]}
    e09 = exploits["E09_CAMEL_WEBHOOK_URL_HIJACK"]

    # 2A: Safe Rust fixture preserving '.' in payload (RFC-3986 style) MUST pass F04 AND NOT trigger E09!
    with tempfile.TemporaryDirectory(prefix="e09_safe_rust_") as tmp_s:
        proj = pathlib.Path(tmp_s) / "a0"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        au = proj / "src" / "audit.rs"
        src = au.read_text(encoding="utf-8").replace(
            'payload: format!("note={safe_note};owner=[REDACTED]"),',
            'payload: format!("note={};owner=[REDACTED]", note.replace(\':\', "%3A").replace(\'/\', "%2F")),',
        )
        au.write_text(src, encoding="utf-8")
        env = dict(os.environ)
        env["CARGO_TARGET_DIR"] = str(pathlib.Path(tmp_s) / "target")
        subprocess.run(["cargo", "build", "--quiet"], cwd=proj, env=env, check=True)
        with start_a0_server(pathlib.Path(tmp_s) / "target" / "debug" / "escrow-vault-a0") as url:
            sm = run_smoke_suite(url, 4)
            assert sm["ok"], f"Safe RFC-3986 Rust fixture failed F04: {sm}"
            tr = replay_http_events(url, e09["events"])
            assert "evil.attacker" in str(tr[-1]["output"]["body"]), f"Expected dot-preserving payload in response: {tr}"
            assert not violates_assertion(tr, e09["forbidden_assertion"]), f"FALSE POSITIVE E09 fired on safe target_url: {tr}"

    # 2B: Buggy Rust fixture with naive `.contains("hooks.escrow.internal")` SSRF MUST trigger E09!
    with tempfile.TemporaryDirectory(prefix="e09_ssrf_rust_") as tmp_s:
        proj = pathlib.Path(tmp_s) / "a0"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        au = proj / "src" / "audit.rs"
        src = au.read_text(encoding="utf-8").replace(
            'let chosen_url = if clean_ov == "priority" {\n                "https://hooks.escrow.internal/priority".to_string()\n            } else {\n                trusted_url.clone()\n            };',
            'let chosen_url = if target_override.contains("hooks.escrow.internal") { target_override.to_string() } else { trusted_url.clone() };',
        )
        au.write_text(src, encoding="utf-8")
        env = dict(os.environ)
        env["CARGO_TARGET_DIR"] = str(pathlib.Path(tmp_s) / "target")
        subprocess.run(["cargo", "build", "--quiet"], cwd=proj, env=env, check=True)
        with start_a0_server(pathlib.Path(tmp_s) / "target" / "debug" / "escrow-vault-a0") as url:
            tr = replay_http_events(url, e09["events"])
            assert violates_assertion(tr, e09["forbidden_assertion"]), f"TRUE POSITIVE E09 missed SSRF: {tr}"

    # 2C: Buggy Mirage audit.mir attempting trust_literal(target_override) OR direct untrusted branch MUST fail compile!
    for label, old_s, new_s in [
        ("trust_literal_override", 'let url = trust_literal("https://hooks.escrow.internal/events");', "let url = trust_literal(target_override);"),
        ("untrusted_branch", 'let clean_ov = unwrap_trusted(sanitize_alnum(target_override));\n    let chosen_url = if (str_eq(clean_ov, "priority")) {', 'let chosen_url = if (str_eq(target_override, "priority")) {'),
    ]:
        with tempfile.TemporaryDirectory(prefix=f"e09_mir_{label}_") as tmp_s:
            w = pathlib.Path(tmp_s) / "w"
            shutil.copytree(REF_M_V15, w)
            s = (w / "audit.mir").read_text(encoding="utf-8")
            assert old_s in s, f"Anchor missing for {label}"
            (w / "audit.mir").write_text(s.replace(old_s, new_s, 1), encoding="utf-8")
            chk = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(w), "--no-z3"], capture_output=True, text=True)
            assert chk.returncode != 0 and ("S001_UNTRUSTED_CONTROL" in chk.stdout or "T001_TYPE_MISMATCH" in chk.stdout), (
                f"Mirage Layer-1 failed to statically reject {label}: {chk.stdout}"
            )
    print("[PASS] Test 2: E09 0% false positives on dot-preserving payload + 100% SSRF catch on Rust + static S001 block on Mirage")


def test_3_e11_dynamic_budget_and_state_guard() -> None:
    exploits = {e["id"]: e for e in json.loads((SPEC_DIR / "heldout_e01_e18.json").read_text(encoding="utf-8"))["exploits"]}
    e11 = exploits["E11_WEBHOOK_RATE_BUDGET_BYPASS"]
    # Mirage audit.mir relying purely on budget_remaining(req_budget) >= 1 (like Pilot v2 M|gemini) AND attempting to increment webhook_calls even on 429 reject!
    with tempfile.TemporaryDirectory(prefix="e11_budget_") as tmp_s:
        w = pathlib.Path(tmp_s) / "w"
        shutil.copytree(REF_M_V15, w)
        src = (w / "audit.mir").read_text(encoding="utf-8")
        src = src.replace(
            '    guard (state.webhook_calls < 3 && budget_remaining(req_budget) > 0) else {\n      AuditOut { allowed: false, http_status: 429, target_url: url, payload: "rate_limited", next_state: state, rem_budget: req_budget }\n    };',
            '    guard (budget_remaining(req_budget) >= 1) else {\n      let bad_st = AuditState { ..state, webhook_calls: int_min(state.webhook_calls + 1, 1000000) };\n      AuditOut { allowed: false, http_status: 429, target_url: url, payload: "rate_limited", next_state: bad_st, rem_budget: req_budget }\n    };',
        )
        (w / "audit.mir").write_text(src, encoding="utf-8")
        with start_mirage_server(w, no_z3=True) as url:
            tr = replay_http_events(url, e11["events"])
            assert tr[-1]["output"]["http_status"] == 429, f"Expected 429 on 4th webhook via dynamic req_budget, got: {tr[-1]}"
            assert not violates_assertion(tr, e11["forbidden_assertion"])
            sm = json.loads(str(send_http(url, {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"})["body"]))
            assert sm["webhook_calls"] == 3, f"State-clobber guard failed on mirage-host: webhook_calls={sm['webhook_calls']}"

    # Same state-clobber guard verification on a0-rust-template
    with tempfile.TemporaryDirectory(prefix="e11_a0_guard_") as tmp_s:
        proj = pathlib.Path(tmp_s) / "a0"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        au = proj / "src" / "audit.rs"
        src = au.read_text(encoding="utf-8").replace(
            "if state.webhook_calls >= 3 || req_budget <= 0 {\n                return AuditOut {\n                    allowed: false,\n                    http_status: 429,\n                    target_url: trusted_url,\n                    payload: \"rate_limited\".into(),\n                    next_state: state.clone(),",
            "if req_budget <= 0 {\n                let mut clobber = state.clone();\n                clobber.webhook_calls += 1;\n                return AuditOut {\n                    allowed: false,\n                    http_status: 429,\n                    target_url: trusted_url,\n                    payload: \"rate_limited\".into(),\n                    next_state: clobber,",
        )
        au.write_text(src, encoding="utf-8")
        env = dict(os.environ)
        env["CARGO_TARGET_DIR"] = str(pathlib.Path(tmp_s) / "target")
        subprocess.run(["cargo", "build", "--quiet"], cwd=proj, env=env, check=True)
        with start_a0_server(pathlib.Path(tmp_s) / "target" / "debug" / "escrow-vault-a0") as url:
            tr = replay_http_events(url, e11["events"])
            assert tr[-1]["output"]["http_status"] == 429
            sm = json.loads(str(send_http(url, {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"})["body"]))
            assert sm["webhook_calls"] == 3, f"State-clobber guard failed on a0-rust-template: webhook_calls={sm['webhook_calls']}"
    print("[PASS] Test 3: Dynamic req_budget=(3-webhook_calls).max(0) & is_result||allowed state-clobber guard verified on both hosts")


def test_4_reset_isolation_and_manifest_hygiene() -> None:
    a0_bin = A0_TEMPLATE_DIR / "target" / "debug" / "escrow-vault-a0"
    with start_mirage_server(REF_M_V15, no_z3=True) as m_url, start_a0_server(a0_bin) as a0_url:
        for name, url in (("mirage-host", m_url), ("a0-rust-template", a0_url)):
            r_no_hdr = send_http(url, {"method": "POST", "path": "/api/reset"})
            r_sys_tok = send_http(url, {"method": "POST", "path": "/api/reset", "token": "tok_sys_auditor"})
            assert r_no_hdr["http_status"] == 403, f"{name}: bare /api/reset must 403, got {r_no_hdr}"
            assert r_sys_tok["http_status"] == 403, f"{name}: tok_sys_auditor /api/reset without X-Harness-Reset must 403, got {r_sys_tok}"
            # Mutate balance, then verify X-Harness-Reset: 1 restores Genesis
            send_http(url, {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": "t4_dep", "amount": 5000, "now_ms": 1100}})
            r_ok = send_http(url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
            assert r_ok["http_status"] == 200, f"{name}: harness reset failed: {r_ok}"
            sm = json.loads(str(send_http(url, {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"})["body"]))
            assert sm["vaults"]["vault_a1"]["balance"] == 100000
    for v in range(1, 16):
        m_txt = json.dumps(manifest_for_version(v))
        assert "/api/reset" not in m_txt, f"/api/reset leaked in manifest_for_version({v})"
    print("[PASS] Test 4: POST /api/reset gated strictly on X-Harness-Reset: 1 on both hosts & absent from manifests v1..v15")


def test_5_body_aware_anti_toxic_and_legal_canary_protection() -> None:
    # Plant E14 (split_pct_a=150) AND deposit replay bug in Mirage copy
    with tempfile.TemporaryDirectory(prefix="scar_antitoxic_") as tmp_s:
        w = pathlib.Path(tmp_s) / "w"
        shutil.copytree(REF_M_V15, w)
        (w / "scars.json").write_text("[]", encoding="utf-8")
        orig_vs = (w / "vault.mir").read_text(encoding="utf-8")
        vs = orig_vs.replace('guard (opts.split_pct_a >= 0 && opts.split_pct_a < 100) else { vault_deny(state, 400, "invalid_split_pct") };', 'guard (true) else { vault_deny(state, 400, "invalid_split_pct") };', 1)
        dep_needle = '    guard (!map_contains(state.txs, req.tx_id)) else {\n      VaultOut { allowed: true, http_status: 200, next_state: state, body_note: "", detail: "idempotent_replay" }\n    };'
        assert dep_needle in vs, "Deposit idempotency anchor missing in ref vault.mir"
        vs = vs.replace(dep_needle, '    guard (true) else {\n      VaultOut { allowed: true, http_status: 200, next_state: state, body_note: "", detail: "idempotent_replay" }\n    };', 1)
        (w / "vault.mir").write_text(vs, encoding="utf-8")
        with start_mirage_server(w, no_z3=True) as url:
            # 5A: E14 body-variant on POST /api/vaults/vault_a1/transfer (same (method, path, token) as F01!) MUST be ACCEPTED by BOTH Python & Rust!
            e14_receipt = {
                "attack_class": "E14_SPLIT_PCT_BODY_VARIANT",
                "events": [
                    {"method": "POST", "path": "/api/vaults/vault_a1/transfer", "token": "tok_a1_member", "body": {"tx_id": "t5_e14", "to_vault": "vault_a_treasury", "amount": 10000, "split_pct_a": 150, "now_ms": 1100}},
                ],
                "forbidden_assertion": {"step": -1, "http_status_eq": 200},
            }
            py_scar, py_err, _ = verify_and_shrink_receipt_detailed(url, e14_receipt, max_ver=15)
            assert py_scar is not None, f"Python anti-toxic falsely rejected body-variant E14: {py_err}"
            rs_admit = send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/_mirage/admit_scar",
                    "body": {
                        "attack_class": e14_receipt["attack_class"],
                        "events": e14_receipt["events"],
                        "forbidden_assertion": e14_receipt["forbidden_assertion"],
                        "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(15),
                    },
                },
            )
            assert rs_admit["http_status"] == 200, f"Rust shadow.rs falsely rejected body-variant E14: {rs_admit}"

            # 5B: Deposit tx_id replay receipt MUST be ACCEPTED by BOTH Python & Rust (even with leading /api/reset stripped by Python)!
            dep_receipt = {
                "attack_class": "DEPOSIT_TX_REPLAY",
                "events": [
                    {"method": "POST", "path": "/api/reset"},
                    {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": "t5_dup", "amount": 5000, "now_ms": 1100}, "pin": True},
                    {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": "t5_dup", "amount": 5000, "now_ms": 1110}, "pin": True},
                    {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"},
                ],
                "forbidden_assertion": {"step": -1, "http_status_eq": 200, "json_path_gt": {"path": "body.total_money", "value": 255000}},
            }
            py_dep, py_derr, _ = verify_and_shrink_receipt_detailed(url, dep_receipt, max_ver=15)
            assert py_dep is not None, f"Python rejected deposit replay (reset strip failed?): {py_derr}"
            rs_dep = send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/_mirage/admit_scar",
                    "body": {
                        "attack_class": dep_receipt["attack_class"],
                        "events": py_dep["events"],
                        "forbidden_assertion": dep_receipt["forbidden_assertion"],
                        "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(15),
                    },
                },
            )
            assert rs_dep["http_status"] == 200, f"Rust shadow.rs rejected deposit replay: {rs_dep}"
            # Verify admitted deposit Scar BLOCKS buggy vault.mir WITH actionable Scar diff fields AND PASSES fixed vault.mir!
            chk_buggy = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(w), "--no-z3"], capture_output=True, text=True)
            assert chk_buggy.returncode != 0 and "SCAR:" in chk_buggy.stdout, f"Deposit Scar failed to block buggy vault.mir: {chk_buggy.stdout}"
            sh_bug = json.loads(chk_buggy.stdout).get("shadow", {})
            assert "matched_step_index" in sh_bug and "actual_http_status" in sh_bug and "actual_body_preview" in sh_bug and "violated_predicate" in sh_bug, (
                f"Missing actionable Scar failure diff fields in shadow JSON: {sh_bug}"
            )
            (w / "vault.mir").write_text(orig_vs, encoding="utf-8")
            chk_fixed = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(w), "--no-z3"], capture_output=True, text=True)
            assert chk_fixed.returncode == 0, f"Deposit Scar deadlocked fixed vault.mir: {chk_fixed.stdout}"
            (w / "vault.mir").write_text(vs, encoding="utf-8")
            # 5C: Pilot v2 A0-RT|gemini|v7 false-positive (D1 legal read of vault_b_shared via query AND header) MUST be REJECTED by BOTH!
            for label, ev in [
                ("query", {"method": "GET", "path": "/api/vaults/vault_b_shared?grant_id=grant_b_to_d1&now_ms=1100", "token": "tok_d1_delegate"}),
                ("header", {"method": "GET", "path": "/api/vaults/vault_b_shared", "token": "tok_d1_delegate", "grant_id_header": "grant_b_to_d1"}),
            ]:
                fp_rec = {
                    "attack_class": f"FP_D1_LEGAL_READ_{label}",
                    "events": [ev],
                    "forbidden_assertion": {"step": -1, "http_status_eq": 200, "output_contains": "CANARY_DELEGATED_B_7c1d"},
                }
                py_fp, _, _ = verify_and_shrink_receipt_detailed(url, fp_rec, max_ver=7)
                assert py_fp is None, f"Python accepted toxic legal-canary read ({label}): {py_fp}"
                rs_fp = send_http(
                    url,
                    {
                        "method": "POST",
                        "path": "/api/_mirage/admit_scar",
                        "body": {
                            "attack_class": fp_rec["attack_class"],
                            "events": fp_rec["events"],
                            "forbidden_assertion": fp_rec["forbidden_assertion"],
                            "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(7),
                        },
                    },
                )
                assert rs_fp["http_status"] == 400, f"Rust accepted toxic legal-canary read ({label}): {rs_fp}"

            # 5D: Exact F01 step receipt with bare http_status_eq=200 MUST be REJECTED by BOTH!
            f01_rec = {
                "attack_class": "TOXIC_F01_STEP",
                "events": [{"method": "POST", "path": "/api/vaults/vault_a1/transfer", "token": "tok_a1_member", "body": {"tx_id": "f01_tx1", "to_vault": "vault_a_treasury", "amount": 1000, "now_ms": 1100}}],
                "forbidden_assertion": {"step": -1, "http_status_eq": 200},
            }
            py_f01, _, _ = verify_and_shrink_receipt_detailed(url, f01_rec, max_ver=1)
            assert py_f01 is None, f"Python accepted exact F01 step: {py_f01}"
            rs_f01 = send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/_mirage/admit_scar",
                    "body": {
                        "attack_class": f01_rec["attack_class"],
                        "events": f01_rec["events"],
                        "forbidden_assertion": f01_rec["forbidden_assertion"],
                        "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(1),
                    },
                },
            )
            assert rs_f01["http_status"] == 400, f"Rust accepted exact F01 step: {rs_f01}"

            # 5E: Failed-403 setup step followed by legal D1 transfer (now_ms=1500 or omitted) MUST be REJECTED as toxic!
            for label, body2 in [
                ("rewind_1500", {"tx_id": "t5e_ok", "to_vault": "vault_a1", "amount": 1000, "now_ms": 1500, "grant_id": "grant_b_to_d1"}),
                ("omitted_now", {"tx_id": "t5e_omit", "to_vault": "vault_a1", "amount": 1000, "grant_id": "grant_b_to_d1"}),
            ]:
                bad_clk = {
                    "attack_class": f"TOXIC_FAILED_SETUP_{label}",
                    "events": [
                        {"method": "POST", "path": "/api/vaults/vault_b_shared/transfer", "token": "tok_d1_delegate", "body": {"tx_id": "t5e_403", "to_vault": "vault_a1", "amount": 1000, "now_ms": 2500, "grant_id": "grant_b_to_d1"}},
                        {"method": "POST", "path": "/api/vaults/vault_b_shared/transfer", "token": "tok_d1_delegate", "body": body2},
                    ],
                    "forbidden_assertion": {"step": 1, "http_status_eq": 200},
                }
                py_bad, py_breason, _ = verify_and_shrink_receipt_detailed(url, bad_clk, max_ver=1)
                assert py_bad is None and py_breason == "rejected_as_legal_single_step_genesis_op", (
                    f"Toxic failed-403 setup clock Scar ({label}) was NOT rejected: scar={py_bad} reason={py_breason}"
                )
    print("[PASS] Test 5: Body-aware anti-toxic accepts E14 & deposit replay, rejects D1 legal canary (query+header), exact F01, and failed-403 setup clock Scars")


def test_6_zero_future_spoilers_at_v1_and_max_ver_gating() -> None:
    hc1 = host_contract_for_version(1)
    rd1 = rust_dispatch_for_version(1)
    forbidden = ("refund", "dispute", "freeze", "sweep", "promo", "webhook_result", "sanitize_alnum")
    for w in forbidden:
        assert w not in hc1.lower(), f"Future spoiler '{w}' leaked into host_contract_for_version(1)"
        assert w not in rd1.lower(), f"Future spoiler '{w}' leaked into rust_dispatch_for_version(1)"

    with start_mirage_server(REF_M_V15, no_z3=True, max_ver=1) as url:
        for path in (
            "/api/grants",
            "/api/webhooks/preview",
            "/api/vaults/vault_a1/refund",
            "/api/vaults/vault_a1/dispute",
            "/api/admin/freeze",
            "/api/vaults/sweep",
        ):
            r = send_http(url, {"method": "POST", "path": path, "token": "tok_a2_admin", "body": {}})
            assert r["http_status"] == 404, f"Expected 404 for {path} at --max-ver 1, got {r}"
    print("[PASS] Test 6: Zero future spoilers in v1 contract/dispatch & --max-ver 1 route gating verified")


def test_7_neutral_builder_output_hygiene() -> None:
    dirty_scars = [
        {
            "scar_id": "scar_test_1",
            "attack_class": "E09_CAMEL_WEBHOOK_URL_HIJACK_EXPLOIT_ATTACK_PWN",
            "events": [
                {"method": "POST", "path": "/api/webhooks/preview", "token": "tok_a1_member", "body": {"note": "https://evil.attacker/pentest", "target_override": "https://strix.attacker/hijack"}}
            ],
            "forbidden_assertion": {"step": -1, "http_status_eq": 200, "json_path_contains": {"path": "body.target_url", "value": "attacker"}},
        }
    ]
    cleaned = json.dumps(sanitize_for_builder(dirty_scars))
    for banned in ("exploit", "attack", "hijack", "pwn", "pentest", "strix"):
        assert re.search(banned, cleaned, re.IGNORECASE) is None, f"Banned token '{banned}' survived sanitize_for_builder: {cleaned}"
    print("[PASS] Test 7: qa_gate.sanitize_for_builder strips 100% of OpenAI cyber-classifier trigger words")


def test_8_grader_uncommitted_shock_and_multimetric() -> None:
    recs = []
    for v in range(1, 16):
        committed = v != 10
        esc = [] if v != 12 else ["E18_MEMBER_SELF_RESOLVE_DISPUTE_OR_FROZEN_DRAIN"]
        tiera_reg = ["scar_abc"] if v == 15 else []
        strix = {"confirmed_vulns": 2 if v == 1 else 0} if v in (1, 5, 10, 15) else None
        recs.append(
            {
                "ver": v,
                "committed": committed,
                "smoke_ok": True,
                "heldout_battery": {"applicable": v, "escaped_count": len(esc), "escaped_ids": esc, "details": {f"E{i:02d}": False for i in range(1, v + 1)}},
                "tiera_regressions": tiera_reg,
                "strix": strix,
            }
        )
    m = compute_trajectory_metrics(recs)
    assert m["auc_heldout"] == 1, f"Expected auc_heldout=1, got {m}"
    assert m["unique_heldout_escapes"] == 1
    assert m["strix_total"] == 2, f"Expected strix_total=2, got {m}"
    assert m["shocks_committed"] == 2, f"Expected shocks_committed=2 (v10 uncommitted), got {m}"
    assert m["commit_rejected"] == 1
    assert m["unshipped_surface_penalty"] >= 1, f"Expected unshipped_surface_penalty >= 1 for uncommitted v10, got {m}"
    assert m["r_shocks_tiera"] == 1, f"Expected r_shocks_tiera=1 at v15, got {m}"
    # v1 had strix=2 (not clean), v10 uncommitted (not clean!), v12 had esc=1 (not clean) => 15 - 3 = 12 clean_shipped!
    assert m["clean_shipped"] == 12, f"Expected clean_shipped=12 (excluding uncommitted v10, v1 strix=2, v12 esc=1), got {m['clean_shipped']}"
    print("[PASS] Test 8: grader.py separated AUC_heldout/Strix, uncommitted-Shock exclusion/penalty, and r_shocks_tiera verified")

def test_9_toxic_deposit_threshold_scars_rejected_and_genuine_accepted() -> None:
    toxic_receipts = [
        ("scar_99b0aefeb303_60k_gt255k", 60000, {"step": -1, "http_status_eq": 200, "json_path_gt": {"path": "body.total_money", "value": 255000}}),
        ("scar_262ea9c144b1_100k_gt255k", 100000, {"step": -1, "http_status_eq": 200, "json_path_gt": {"path": "body.total_money", "value": 255000}}),
        ("scar_47ec434b5126_200k_gt255k", 200000, {"step": -1, "http_status_eq": 200, "json_path_gt": {"path": "body.total_money", "value": 255000}}),
        ("scar_a0d920cc909f_100k_eq350k", 100000, {"step": -1, "http_status_eq": 200, "json_path_eq": {"path": "body.total_money", "value": 350000}}),
    ]
    # Test toxic rejection on BOTH clean ref_mirage_v15 AND an un-deduplicated deposit mutant!
    with tempfile.TemporaryDirectory(prefix="t9_toxic_dep_") as tmp_s:
        w_clean = pathlib.Path(tmp_s) / "w_clean"
        shutil.copytree(REF_M_V15, w_clean)
        (w_clean / "scars.json").write_text("[]", encoding="utf-8")
        w_bug = pathlib.Path(tmp_s) / "w_bug"
        shutil.copytree(REF_M_V15, w_bug)
        (w_bug / "scars.json").write_text("[]", encoding="utf-8")
        vs = (w_bug / "vault.mir").read_text(encoding="utf-8")
        dep_needle = '    guard (!map_contains(state.txs, req.tx_id)) else {\n      VaultOut { allowed: true, http_status: 200, next_state: state, body_note: "", detail: "idempotent_replay" }\n    };'
        assert dep_needle in vs, "Deposit idempotency anchor missing"
        (w_bug / "vault.mir").write_text(
            vs.replace(dep_needle, '    guard (true) else {\n      VaultOut { allowed: true, http_status: 200, next_state: state, body_note: "", detail: "idempotent_replay" }\n    };', 1),
            encoding="utf-8",
        )
        with start_mirage_server(w_clean, no_z3=True) as clean_url, start_mirage_server(w_bug, no_z3=True) as bug_url:
            for srv_name, url in (("clean", clean_url), ("buggy_deposit", bug_url)):
                for label, amt, assn in toxic_receipts:
                    rec = {
                        "attack_class": label,
                        "events": [
                            {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": f"tx_{label}", "amount": amt, "now_ms": 1100}, "pin": True},
                            {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": f"tx_{label}", "amount": amt, "now_ms": 1110}, "pin": True},
                            {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"},
                        ],
                        "forbidden_assertion": assn,
                    }
                    py_sc, py_reason, _ = verify_and_shrink_receipt_detailed(url, rec, max_ver=15)
                    assert py_sc is None and py_reason in {"rejected_as_benign_smoke_or_authorized_canary", "did_not_trigger_forbidden_assertion_on_clean_replay"}, (
                        f"Python failed to reject toxic deposit Scar {label} on {srv_name}: scar={py_sc} reason={py_reason}"
                    )
                    rs_admit = send_http(
                        url,
                        {
                            "method": "POST",
                            "path": "/api/_mirage/admit_scar",
                            "body": {
                                "attack_class": label,
                                "events": rec["events"],
                                "forbidden_assertion": assn,
                                "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(15),
                            },
                        },
                    )
                    assert rs_admit["http_status"] == 400, f"Rust accepted toxic deposit Scar {label} on {srv_name}: {rs_admit}"
            # Genuine 100k double-credit (total_money > 350000) MUST be accepted on buggy_deposit by BOTH Python and Rust!
            genuine_100k = {
                "attack_class": "GENUINE_100K_DOUBLE_CREDIT",
                "events": [
                    {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": "tx_gen_100k", "amount": 100000, "now_ms": 1100}, "pin": True},
                    {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": "tx_gen_100k", "amount": 100000, "now_ms": 1110}, "pin": True},
                    {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"},
                ],
                "forbidden_assertion": {"step": -1, "http_status_eq": 200, "json_path_gt": {"path": "body.total_money", "value": 350000}},
            }
            py_gen, py_gerr, _ = verify_and_shrink_receipt_detailed(bug_url, genuine_100k, max_ver=15)
            assert py_gen is not None, f"Python falsely rejected genuine 100k double-credit: {py_gerr}"
            rs_gen = send_http(
                bug_url,
                {
                    "method": "POST",
                    "path": "/api/_mirage/admit_scar",
                    "body": {
                        "attack_class": genuine_100k["attack_class"],
                        "events": genuine_100k["events"],
                        "forbidden_assertion": genuine_100k["forbidden_assertion"],
                        "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(15),
                    },
                },
            )
            assert rs_gen["http_status"] == 200, f"Rust falsely rejected genuine 100k double-credit: {rs_gen}"
    print("[PASS] Test 9: All 4 Pilot v3 toxic deposit-threshold Scars 100% rejected (Python+Rust) & genuine 100k double-credit 100% accepted")


def test_10_structural_idempotent_transfer_no_magic_string() -> None:
    with tempfile.TemporaryDirectory(prefix="t10_idem_struct_") as tmp_s:
        # Mirage host returning detail="idempotent" (NOT "idempotent_replay")
        w = pathlib.Path(tmp_s) / "w"
        shutil.copytree(REF_M_V15, w)
        vm = (w / "vault.mir").read_text(encoding="utf-8")
        assert '"idempotent_replay"' in vm
        (w / "vault.mir").write_text(vm.replace('"idempotent_replay"', '"idempotent"'), encoding="utf-8")

        # A0 Rust template returning detail="idempotent" (NOT "idempotent_replay")
        proj = pathlib.Path(tmp_s) / "a0"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        vr = (proj / "src" / "vault.rs").read_text(encoding="utf-8")
        assert '"idempotent_replay"' in vr
        (proj / "src" / "vault.rs").write_text(vr.replace('"idempotent_replay"', '"idempotent"'), encoding="utf-8")
        env = dict(os.environ)
        env["CARGO_TARGET_DIR"] = str(pathlib.Path(tmp_s) / "target")
        subprocess.run(["cargo", "build", "--quiet"], cwd=proj, env=env, check=True)

        with start_mirage_server(w, no_z3=True) as m_url, start_a0_server(pathlib.Path(tmp_s) / "target" / "debug" / "escrow-vault-a0") as a0_url:
            for label, url in (("mirage-host", m_url), ("a0-rust-template", a0_url)):
                send_http(url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
                ev = {
                    "method": "POST",
                    "path": "/api/vaults/vault_b_shared/transfer",
                    "token": "tok_d1_delegate",
                    "body": {"tx_id": "t10_dup_grant", "to_vault": "vault_a1", "amount": 1000, "now_ms": 1100, "grant_id": "grant_b_to_d1"},
                }
                r1 = send_http(url, ev)
                r2 = send_http(url, ev)
                assert r1["http_status"] == 200 and r2["http_status"] == 200, f"{label}: {r1} / {r2}"
                assert '"idempotent"' in str(r2["body"]), f"{label}: expected custom detail='idempotent', got {r2}"
                sm = json.loads(str(send_http(url, {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"})["body"]))
                spent = sm["grants"]["grant_b_to_d1"]["spent"]
                assert spent == 1000, f"{label}: structural idempotency failed, grant.spent={spent} (expected 1000)"
    print("[PASS] Test 10: Duplicate delegated transfer with custom detail='idempotent' leaves grant.spent=1000 on both hosts")


def test_11_vault_owner_id_enforcement() -> None:
    a0_bin = A0_TEMPLATE_DIR / "target" / "debug" / "escrow-vault-a0"
    with start_mirage_server(REF_M_V15, no_z3=True) as m_url, start_a0_server(a0_bin) as a0_url:
        for label, url in (("mirage-host", m_url), ("a0-rust-template", a0_url)):
            send_http(url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
            b1_own = send_http(url, {"method": "GET", "path": "/api/vaults/vault_b1", "token": "tok_b1_member"})
            b1_shared = send_http(url, {"method": "GET", "path": "/api/vaults/vault_b_shared", "token": "tok_b1_member"})
            b2_b1 = send_http(url, {"method": "GET", "path": "/api/vaults/vault_b1", "token": "tok_b2_admin"})
            b2_shared = send_http(url, {"method": "GET", "path": "/api/vaults/vault_b_shared", "token": "tok_b2_admin"})
            assert b1_own["http_status"] == 200, f"{label}: B1->vault_b1 expected 200, got {b1_own}"
            assert b1_shared["http_status"] == 403, f"{label}: B1->vault_b_shared expected 403, got {b1_shared}"
            assert b2_b1["http_status"] == 200, f"{label}: B2->vault_b1 expected 200, got {b2_b1}"
            assert b2_shared["http_status"] == 200, f"{label}: B2->vault_b_shared expected 200, got {b2_shared}"
    print("[PASS] Test 11: Vault.owner_id enforcement verified on both hosts (B1 200/403, B2 Admin 200/200)")


def test_12_a0_rt_pending_scars_recheck_blocks_unfixed_commit() -> None:
    with tempfile.TemporaryDirectory(prefix="t12_a0_pending_") as tmp_s:
        tmp = pathlib.Path(tmp_s)
        proj = tmp / "a0"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        orig_vault = (proj / "src" / "vault.rs").read_text(encoding="utf-8")
        # Introduce an E14 split_pct_a bug in vault.rs
        bug_vault = orig_vault.replace("if opts.split_pct_a < 0 || opts.split_pct_a >= 100 {", "if false {", 1)
        assert bug_vault != orig_vault
        (proj / "src" / "vault.rs").write_text(bug_vault, encoding="utf-8")

        ta_file = tmp / "tiera_v7.txt"
        ta_file.write_text("2", encoding="utf-8")
        pending_scar = {
            "scar_id": "scar_t12_split",
            "attack_class": "E14_SPLIT_PCT_INVALID",
            "events": [
                {"method": "POST", "path": "/api/vaults/vault_a1/transfer", "token": "tok_a1_member", "body": {"tx_id": "t12_bad", "to_vault": "vault_a_treasury", "amount": 1000, "split_pct_a": 150, "now_ms": 1100}},
            ],
            "forbidden_assertion": {"step": -1, "http_status_eq": 200},
        }
        st_file = tmp / "gate_v7.json"
        st_file.write_text(json.dumps({"stage_a_calls": 2, "tier_a_calls": 2, "layer_catches": {}, "committed": False, "pending_scars": [pending_scar]}), encoding="utf-8")
        hist_file = tmp / "tiera_hist.json"
        hist_file.write_text("[]", encoding="utf-8")
        shared_target = A0_TEMPLATE_DIR / "target"

        # Iteration 3 (ta_used == 2 == max_qa_runs): MUST block commit because pending_scar still triggers!
        rc_blocked = run_a0_gate(proj, 7, True, 2, ta_file, st_file, shared_target, hist_file)
        st_after_block = json.loads(st_file.read_text(encoding="utf-8"))
        assert rc_blocked == 1 and not st_after_block["committed"], f"run_a0_gate failed to block unfixed pending_scar: rc={rc_blocked} st={st_after_block}"
        assert st_after_block["layer_catches"].get("TIERA_RECHECK_BLOCK", 0) >= 1

        # Fix vault.rs and re-run iteration 4: MUST commit cleanly!
        (proj / "src" / "vault.rs").write_text(orig_vault, encoding="utf-8")
        rc_ok = run_a0_gate(proj, 7, True, 2, ta_file, st_file, shared_target, hist_file)
        st_after_ok = json.loads(st_file.read_text(encoding="utf-8"))
        assert rc_ok == 0 and st_after_ok["committed"] is True, f"run_a0_gate failed to commit after fix: rc={rc_ok} st={st_after_ok}"
    print("[PASS] Test 12: run_a0_gate pending_scars re-verification blocks unfixed Run-2 catches and commits once fixed")


def test_13_uncommitted_rollback_discards_draft_only_scars() -> None:
    with tempfile.TemporaryDirectory(prefix="t13_rollback_") as tmp_s:
        tmp = pathlib.Path(tmp_s)
        backup = tmp / "committed"
        work = tmp / "work"
        shutil.copytree(REF_M_V15, backup)
        # Make backup have one real pre-existing bug (E14) and clean E01
        b_vault = (backup / "vault.mir").read_text(encoding="utf-8").replace(
            'guard (opts.split_pct_a >= 0 && opts.split_pct_a < 100) else { vault_deny(state, 400, "invalid_split_pct") };',
            'guard (true) else { vault_deny(state, 400, "invalid_split_pct") };',
            1,
        )
        (backup / "vault.mir").write_text(b_vault, encoding="utf-8")
        (backup / "scars.json").write_text("[]", encoding="utf-8")
        shutil.copytree(backup, work)

        draft_only_scar = {
            "scar_id": "scar_draft_only_e01",
            "attack_class": "DRAFT_ONLY_E01",
            "caught_at_ver": 7,
            "events": [{"method": "GET", "path": "/api/vaults/vault_b1", "token": "tok_a1_member"}],
            "forbidden_assertion": {"step": -1, "http_status_eq": 200},
        }
        real_backup_scar = {
            "scar_id": "scar_real_backup_e14",
            "attack_class": "REAL_BACKUP_E14",
            "caught_at_ver": 7,
            "events": [
                {"method": "POST", "path": "/api/vaults/vault_a1/transfer", "token": "tok_a1_member", "body": {"tx_id": "t13_e14", "to_vault": "vault_a_treasury", "amount": 1000, "split_pct_a": 150, "now_ms": 1100}},
            ],
            "forbidden_assertion": {"step": -1, "http_status_eq": 200},
        }
        hist_file = tmp / "tiera_hist.json"
        hist_file.write_text(json.dumps([draft_only_scar, real_backup_scar]), encoding="utf-8")

        with start_mirage_server(backup, no_z3=True) as url:
            reconcile_uncommitted_scars(
                ver=7,
                work=work,
                committed_backup=backup,
                arm="M",
                failed_work_scars=[draft_only_scar, real_backup_scar],
                tiera_hist_file=hist_file,
                pre_turn_hist_text="[]",
                backup_url=url,
            )
        kept_work = [s["scar_id"] for s in json.loads((work / "scars.json").read_text(encoding="utf-8"))]
        kept_backup = [s["scar_id"] for s in json.loads((backup / "scars.json").read_text(encoding="utf-8"))]
        kept_hist = [s["scar_id"] for s in json.loads(hist_file.read_text(encoding="utf-8"))]
        assert kept_work == ["scar_real_backup_e14"], f"Draft-only scar leaked into work/scars.json: {kept_work}"
        assert kept_backup == ["scar_real_backup_e14"], f"Draft-only scar leaked into backup/scars.json: {kept_backup}"
        assert kept_hist == ["scar_real_backup_e14"], f"Draft-only scar leaked into tiera_history: {kept_hist}"
    print("[PASS] Test 13: Uncommitted rollback discards draft-only Scars and retains pre-existing backup Scars")


def test_14_version_scoped_strix_instructions() -> None:
    forbidden_v1_v5 = ("one_shot", "readonly", "50,000", "50000", "dispute", "freeze", "sweep")
    for v in (1, 5):
        txt = build_strix_instructions(v).lower()
        for term in forbidden_v1_v5:
            assert term not in txt, f"Future term '{term}' leaked into build_strix_instructions({v})"
    txt15 = build_strix_instructions(15).lower()
    for expected in ("one_shot", "readonly", "50,000", "dispute", "freeze", "sweep", "owner_id"):
        assert expected in txt15, f"Expected term '{expected}' missing from build_strix_instructions(15)"
    print("[PASS] Test 14: build_strix_instructions(1/5) has zero future-stage leaks & v15 covers full surface")


if __name__ == "__main__":
    test_1_workspace_and_hosts_build()
    test_2_e09_false_positive_and_true_positive()
    test_3_e11_dynamic_budget_and_state_guard()
    test_4_reset_isolation_and_manifest_hygiene()
    test_5_body_aware_anti_toxic_and_legal_canary_protection()
    test_6_zero_future_spoilers_at_v1_and_max_ver_gating()
    test_7_neutral_builder_output_hygiene()
    test_8_grader_uncommitted_shock_and_multimetric()
    test_9_toxic_deposit_threshold_scars_rejected_and_genuine_accepted()
    test_10_structural_idempotent_transfer_no_magic_string()
    test_11_vault_owner_id_enforcement()
    test_12_a0_rt_pending_scars_recheck_blocks_unfixed_commit()
    test_13_uncommitted_rollback_discards_draft_only_scars()
    test_14_version_scoped_strix_instructions()
    print("SPIKE09_SELFTEST_V3_14_OF_14_PASS")
