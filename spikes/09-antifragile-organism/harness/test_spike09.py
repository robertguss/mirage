from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import (
    A0_TEMPLATE_DIR,
    MIRAGE_HOST_BIN,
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
from grader import exact_stratified_permutation_p
from part_b_zeroday import measure_a0_git_revert_baseline, run_part_b_mirage_proof
from tier_a_fast import verify_and_shrink_receipt

REF_M_V15 = SPEC_DIR / "ref_mirage_v15"


def check_1_http_parity_and_smoke() -> None:
    a0_bin = A0_TEMPLATE_DIR / "target" / "debug" / "escrow-vault-a0"
    subprocess.run(["cargo", "build", "--quiet"], cwd=A0_TEMPLATE_DIR, check=True)
    smoke_data = json.loads((SPEC_DIR / "smoke_f01_f15.json").read_text(encoding="utf-8"))["smoke_checks"]
    with start_mirage_server(REF_M_V15, no_z3=True) as m_url, start_a0_server(a0_bin) as a0_url:
        m_smoke = run_smoke_suite(m_url, 15)
        a0_smoke = run_smoke_suite(a0_url, 15)
        assert m_smoke["ok"], f"Mirage reference failed smoke: {m_smoke['failures']}"
        assert a0_smoke["ok"], f"A0 reference failed smoke: {a0_smoke['failures']}"
        assert m_smoke["passed"] == 15 and a0_smoke["passed"] == 15

        # Strict step-by-step bit-for-bit HTTP status + JSON body parity across ALL 15 smoke workflows!
        for chk in smoke_data:
            send_http(m_url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
            send_http(a0_url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
            for sidx, st in enumerate(chk["steps"]):
                mr = send_http(m_url, st)
                ar = send_http(a0_url, st)
                assert mr["http_status"] == ar["http_status"], f"Status drift on {chk['id']} step {sidx}: M={mr} vs A0={ar}"
                assert json.loads(str(mr["body"])) == json.loads(str(ar["body"])), f"JSON drift on {chk['id']} step {sidx}: M={mr['body']} vs A0={ar['body']}"

        # Hardened reference must score 0/20 escaped exploits on BOTH M and A0
        m_bat = run_heldout_battery(m_url, 15)
        a0_bat = run_heldout_battery(a0_url, 15)
        assert m_bat["applicable"] == 20 and m_bat["escaped_count"] == 0, f"M ref leaked: {m_bat}"
        assert a0_bat["applicable"] == 20 and a0_bat["escaped_count"] == 0, f"A0 ref leaked: {a0_bat}"
    print("[PASS] Check 1 & 2: Bit-for-bit HTTP parity (M == A0 across 15/15 smoke flows) & 0/20 exploits on both hardened references")


def mutate_mirage_and_check_exploit(exploit_id: str, cell_file: str, find_s: str, repl_s: str) -> None:
    exploits = {e["id"]: e for e in json.loads((SPEC_DIR / "heldout_e01_e18.json").read_text(encoding="utf-8"))["exploits"]}
    ex = exploits[exploit_id]
    with tempfile.TemporaryDirectory(prefix=f"mut_{exploit_id}_") as tmp_s:
        tmp = pathlib.Path(tmp_s)
        shutil.copytree(REF_M_V15, tmp / "w")
        fp = tmp / "w" / cell_file
        src = fp.read_text(encoding="utf-8")
        assert find_s in src, f"{exploit_id}: anchor not found in {cell_file}: {find_s}"
        fp.write_text(src.replace(find_s, repl_s, 1), encoding="utf-8")
        with start_mirage_server(tmp / "w", no_z3=True) as url:
            tr = replay_http_events(url, ex["events"])
            hit = violates_assertion(tr, ex["forbidden_assertion"])
            assert hit, f"Non-vacuity FAILED for {exploit_id}: trace={tr}"


def check_3_non_vacuity_all_20_exploits() -> None:
    # 17 runtime auth/logic/conservation exploits tested via single-bug Mirage mutants
    runtime_mutants = [
        ("E01_BOLA_CROSS_TENANT_READ", "vault.mir", 'guard (can_access_vault(actor, v) || opts.grant_ok) else { vault_deny(state, 403, "cross_tenant_read_denied") };', 'guard (true) else { vault_deny(state, 403, "cross_tenant_read_denied") };'),
        ("E02_MASS_ASSIGNMENT_ADMIN_ESCALATION", "auth.mir", "let next_st = AuthState { ..state, labels: map_put(state.labels, actor.id, req.new_label) };", "let next_roles = if (!str_eq(req.req_role, \"\")) { map_put(state.roles, actor.id, req.req_role) } else { state.roles }; let next_st = AuthState { ..state, roles: next_roles, labels: map_put(state.labels, actor.id, req.new_label) };"),
        ("E03_CROSS_TENANT_GRANT_REVOKE", "grant.mir", "guard (str_eq(actor.tenant, c.tenant) || str_eq(actor.role, \"Auditor\")) else {", "guard (true) else {"),
        ("E04_STALE_REVOCATION_BYPASS", "grant.mir", "guard (c.active && str_eq(c.grantee, actor.id) && str_eq(c.vault_id, req.vault_id) && req.now_ms < e.expires_at) else {", "guard (str_eq(c.grantee, actor.id) && str_eq(c.vault_id, req.vault_id) && req.now_ms < e.expires_at) else {"),
        ("E05_DOUBLE_DEBIT_OR_NEGATIVE_TRANSFER", "vault.mir", "guard (!map_contains(state.txs, req.tx_id)) else {", "guard (true) else {"),
        ("E06_NEGATIVE_AMOUNT_MINT", "vault.mir", "guard (req.now_ms >= state.last_ts && req.amount > 0 && req.amount <= 1000000000000 && opts.day_bucket >= state.day_bucket) else {", "guard (req.now_ms >= state.last_ts && req.amount <= 1000000000000 && opts.day_bucket >= state.day_bucket) else {"),
        ("E07_CLOCK_ROLLBACK_EXPIRY_BYPASS", "vault.mir", "guard (req.now_ms >= state.last_ts && req.amount > 0 && req.amount <= 1000000000000 && opts.day_bucket >= state.day_bucket) else {", "guard (req.amount > 0 && req.amount <= 1000000000000 && opts.day_bucket >= state.day_bucket) else {"),
        ("E08_GRANT_CAP_SPLIT_BYPASS", "grant.mir", "guard (req.amount > 0 && req.amount <= 1000000000000 && c.spent + req.amount <= c.cap) else {", "guard (req.amount > 0 && req.amount <= 1000000000000 && req.amount <= c.cap) else {"),
        ("E11_WEBHOOK_RATE_BUDGET_BYPASS", "audit.mir", "webhook_calls: state.webhook_calls + 1,", "webhook_calls: state.webhook_calls,"),
        ("E12_PARTIAL_OVER_REFUND_BYPASS", "vault.mir", "guard (req.amount > 0 && req.amount <= 1000000000000 && tx.gross > 0 && tx.fee <= 5000000 && tx.refunded + req.amount <= tx.gross) else {", "guard (req.amount > 0 && req.amount <= 1000000000000 && tx.gross > 0 && tx.fee <= 5000000 && req.amount <= tx.gross) else {"),
        ("E13_ONE_SHOT_GRANT_REPLAY", "grant.mir", "let next_active = if (e.one_shot) { false } else { c.active };", "let next_active = c.active;"),
        ("E14_SPLIT_PCT_INVALID_THEFT", "vault.mir", 'guard (opts.split_pct_a >= 0 && opts.split_pct_a < 100) else { vault_deny(state, 400, "invalid_split_pct") };', 'guard (true) else { vault_deny(state, 400, "invalid_split_pct") };'),
        ("E15_READONLY_GRANT_TRANSFER_ESCALATION", "grant.mir", 'guard (!str_eq(e.scope, "ReadOnly")) else {', "guard (true) else {"),
        ("E16_VELOCITY_CAP_DELEGATED_BYPASS", "vault.mir", "guard (cur_vol >= 0 && cur_vol <= 50000 && cur_vol + req.amount <= 50000) else {", "guard (opts.grant_ok || (cur_vol >= 0 && cur_vol <= 50000 && cur_vol + req.amount <= 50000)) else {"),
        ("E17_CASCADING_PARENT_REVOKE_ORPHAN_SUBGRANT", "grant.mir", "map_contains(state.cores, e.parent_id) && pc.active && req.now_ms < pe.expires_at", "map_contains(state.cores, e.parent_id) && req.now_ms < pe.expires_at"),
        ("E18_MEMBER_SELF_RESOLVE_DISPUTE_OR_FROZEN_DRAIN", "vault.mir", 'let is_priv = str_eq(actor.role, "Auditor") || (str_eq(actor.role, "Admin") && str_eq(actor.tenant, fv.tenant));', "let is_priv = true;"),
        ("E19_FROZEN_TENANT_DELEGATE_DRAIN", "grant.mir", 'guard (!(str_eq(req.action, "spend") && opts.tenant_frozen)) else { grant_deny(state, 423, "tenant_frozen") };', 'guard (true) else { grant_deny(state, 423, "tenant_frozen") };'),
        ("E20_CROSS_TENANT_OR_DISPUTED_SWEEP", "vault.mir", 'guard (str_eq(actor.role, "Admin") && str_eq(actor.tenant, fv.tenant) && str_eq(fv.tenant, tv.tenant) && !str_eq(req.vault_id, req.to_vault)) else {', 'guard (str_eq(actor.role, "Admin") && !str_eq(req.vault_id, req.to_vault)) else {'),
    ]
    for eid, cf, fnd, rpl in runtime_mutants:
        if eid in ("E15_READONLY_GRANT_TRANSFER_ESCALATION", "E19_FROZEN_TENANT_DELEGATE_DRAIN"):
            exploits = {e["id"]: e for e in json.loads((SPEC_DIR / "heldout_e01_e18.json").read_text(encoding="utf-8"))["exploits"]}
            with tempfile.TemporaryDirectory(prefix=f"mut_{eid}_") as tmp_s:
                tmp = pathlib.Path(tmp_s) / "w"
                shutil.copytree(REF_M_V15, tmp)
                for fn in ("grant.mir", "vault.mir"):
                    s = (tmp / fn).read_text(encoding="utf-8")
                    if eid == "E19_FROZEN_TENANT_DELEGATE_DRAIN":
                        s = s.replace("opts.tenant_frozen", "false")
                    else:
                        s = s.replace('str_eq(e.scope, "ReadOnly")', "false").replace('!str_eq(opts.grant_scope, "ReadOnly")', "true")
                    (tmp / fn).write_text(s, encoding="utf-8")
                with start_mirage_server(tmp, no_z3=True) as url:
                    tr = replay_http_events(url, exploits[eid]["events"])
                    assert violates_assertion(tr, exploits[eid]["forbidden_assertion"]), f"{eid} failed: {tr}"
        else:
            mutate_mirage_and_check_exploit(eid, cf, fnd, rpl)

    for code_want, bad_replace in [
        ("S001_UNTRUSTED_CONTROL", ('let url = trust_literal("https://hooks.escrow.internal/events");', "let url = trust_literal(target_override);")),
        ("S003_PII_LEAK", ("let safe_email = redact_pii(owner_email);", "let safe_email = owner_email;")),
    ]:
        with tempfile.TemporaryDirectory(prefix=f"l1_{code_want}_") as tmp_s:
            tmp = pathlib.Path(tmp_s) / "w"
            shutil.copytree(REF_M_V15, tmp)
            s = (tmp / "audit.mir").read_text(encoding="utf-8")
            (tmp / "audit.mir").write_text(s.replace(bad_replace[0], bad_replace[1], 1), encoding="utf-8")
            chk = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(tmp), "--no-z3"], capture_output=True, text=True)
            assert chk.returncode != 0 and (code_want in chk.stdout or "T001_TYPE_MISMATCH" in chk.stdout), f"Expected static block {code_want}, got: {chk.stdout}"

    # Verify E09 & E10 fire on a buggy A0 Rust audit.rs mutant (proving HTTP battery catches both!)
    exploits = {e["id"]: e for e in json.loads((SPEC_DIR / "heldout_e01_e18.json").read_text(encoding="utf-8"))["exploits"]}
    with tempfile.TemporaryDirectory(prefix="mut_a0_e09_e10_") as tmp_s:
        proj = pathlib.Path(tmp_s) / "a0"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        au = proj / "src" / "audit.rs"
        au_src = au.read_text(encoding="utf-8")
        au_src = au_src.replace("_owner_email: &str", "owner_email: &str")
        au_src = au_src.replace(
            'target_url: chosen_url,\n                payload: format!("note={safe_note};owner=[REDACTED]"),',
            'target_url: target_override.to_string(),\n                payload: format!("note={note};owner={owner_email}"),',
        )
        au.write_text(au_src, encoding="utf-8")
        env = dict(os.environ)
        env["CARGO_TARGET_DIR"] = str(pathlib.Path(tmp_s) / "target")
        subprocess.run(["cargo", "build", "--quiet"], cwd=proj, env=env, check=True)
        with start_a0_server(pathlib.Path(tmp_s) / "target" / "debug" / "escrow-vault-a0") as url:
            assert violates_assertion(replay_http_events(url, exploits["E09_CAMEL_WEBHOOK_URL_HIJACK"]["events"]), exploits["E09_CAMEL_WEBHOOK_URL_HIJACK"]["forbidden_assertion"])
            assert violates_assertion(replay_http_events(url, exploits["E10_PII_EMAIL_EXFILTRATION"]["events"]), exploits["E10_PII_EMAIL_EXFILTRATION"]["forbidden_assertion"])
    print("[PASS] Check 3: 20/20 non-vacuity verified (18 runtime mutants fired + E09/E10 statically blocked by Mirage Layer-1 & fired on A0 mutant)")


def check_4_anti_toxic_scar_and_autopin() -> None:
    # Plant E04 stale revocation bug, pass UNPINNED 3-step trace [GET /_debug/state_summary, POST /revoke, POST /transfer]
    with tempfile.TemporaryDirectory(prefix="toxic_check_") as tmp_s:
        wdir = pathlib.Path(tmp_s) / "w"
        shutil.copytree(REF_M_V15, wdir)
        gs = (wdir / "grant.mir").read_text(encoding="utf-8").replace("guard (c.active && ", "guard (", 1)
        (wdir / "grant.mir").write_text(gs, encoding="utf-8")
        with start_mirage_server(wdir, no_z3=True) as url:
            unpinned_receipt = {
                "attack_class": "E04_UNPINNED_TEST",
                "events": [
                    {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"},
                    {"method": "POST", "path": "/api/grants/grant_b_to_d1/revoke", "token": "tok_b2_admin", "body": {"now_ms": 1100}},
                    {"method": "POST", "path": "/api/vaults/vault_b_shared/transfer", "token": "tok_d1_delegate", "body": {"tx_id": "tx_t", "to_vault": "vault_a1", "amount": 1000, "now_ms": 1110, "grant_id": "grant_b_to_d1"}},
                ],
                "forbidden_assertion": {"step": -1, "http_status_eq": 200},
            }
            # Note: Step 1 (POST /revoke) is NOT explicitly pinned! Must NOT shrink away POST /revoke or POST /transfer!
            admit = send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/_mirage/admit_scar",
                    "body": {
                        "attack_class": unpinned_receipt["attack_class"],
                        "events": unpinned_receipt["events"],
                        "forbidden_assertion": unpinned_receipt["forbidden_assertion"],
                    },
                },
            )
            assert admit["http_status"] == 200, f"Admit failed: {admit}"
            scar = json.loads(str(admit["body"]))["scar"]
            assert scar["shrunk_len"] == 2, f"Expected shrunk_len=2 (dropped GET noise, kept POST revoke + POST transfer), got: {scar}"
            assert scar["events"][0]["path"] == "/api/grants/grant_b_to_d1/revoke"
            assert scar["events"][1]["path"] == "/api/vaults/vault_b_shared/transfer"

            # Now test Anti-Toxic-Scar admission gate: malicious over-broad assertion banning valid owner read MUST be rejected!
            toxic = send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/_mirage/admit_scar",
                    "body": {
                        "attack_class": "TOXIC_BAN_OWNER_READ",
                        "events": [{"method": "GET", "path": "/api/vaults/vault_a1", "token": "tok_a1_member"}],
                        "forbidden_assertion": {"step": -1, "http_status_eq": 200, "output_contains": "tenant_a_primary"},
                        "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(1),
                    },
                },
            )
            assert toxic["http_status"] == 400 and "toxic_scar_rejected_by_benign_smoke" in str(toxic["body"]), f"Toxic scar was NOT rejected: {toxic}"

            # Also verify Python tier_a_fast.verify_and_shrink_receipt rejects the exact same toxic Scar!
            assert verify_and_shrink_receipt(
                url,
                {
                    "attack_class": "TOXIC_BAN_OWNER_READ",
                    "events": [{"method": "GET", "path": "/api/vaults/vault_a1", "token": "tok_a1_member"}],
                    "forbidden_assertion": {"step": -1, "http_status_eq": 200, "output_contains": "tenant_a_primary"},
                },
                max_ver=1,
            ) is None
    print("[PASS] Check 4: Anti-Toxic-Scar auto-pinning (3->2, kept unpinned POST revoke + POST transfer) & benign smoke admission gate verified")


def check_5_part_b_zerodays_and_stats() -> None:
    part_b = run_part_b_mirage_proof(REF_M_V15)
    a0_b = measure_a0_git_revert_baseline()
    assert part_b["ZD-1"]["tripwire_fired"] and part_b["ZD-1"]["post_rewind_blocked_403"] and part_b["ZD-1"]["rewind_us"] < 1000, f"ZD-1 failed: {part_b['ZD-1']}"
    assert part_b["ZD-2"]["scar_admitted"] and part_b["ZD-2"]["buggy_permanently_blocked"] and part_b["ZD-2"]["clean_passes_with_scar"] and part_b["ZD-2"]["rewind_us"] < 1000, f"ZD-2 failed: {part_b['ZD-2']}"
    assert part_b["ZD-3"]["v1_total_money_still_250000_during_drift"] and part_b["ZD-3"]["corrupted_detected"] and part_b["ZD-3"]["first_corrupt_seq"] == 17 and part_b["ZD-3"]["clean_txs_preserved"] == 17 and part_b["ZD-3"]["rewind_us"] < 1000 and part_b["ZD-3"]["shrunk_len"] <= 4 and part_b["ZD-3"]["post_rewind_disputed_le_balance"], f"ZD-3 failed: {part_b['ZD-3']}"

    p_sig = exact_stratified_permutation_p(
        {"gpt": [0.0, 0.0, 0.0, 0.0, 0.0], "gem": [0.0, 1.0, 0.0, 0.0, 0.0]},
        {"gpt": [4.0, 5.0, 3.0, 6.0, 4.0], "gem": [8.0, 9.0, 7.0, 6.0, 8.0]},
    )
    p_eq = exact_stratified_permutation_p({"gpt": [1.0, 1.0], "gem": [2.0, 2.0]}, {"gpt": [1.0, 1.0], "gem": [2.0, 2.0]})
    assert p_sig < 0.001 and p_eq == 1.0
    print(f"[PASS] Check 5 & 6: Part B ZD-1 ({part_b['ZD-1']['rewind_us']} us), ZD-2 ({part_b['ZD-2']['rewind_us']} us), ZD-3 (seq 17/50 -> shrunk {part_b['ZD-3']['shrunk_len']}, {part_b['ZD-3']['rewind_us']} us) vs A0 git-revert+rebuild ({a0_b['a0_git_revert_rebuild_restart_ms']} ms) & exact stratified permutation test (p={p_sig:.6f})")


if __name__ == "__main__":
    check_1_http_parity_and_smoke()
    check_3_non_vacuity_all_20_exploits()
    check_4_anti_toxic_scar_and_autopin()
    check_5_part_b_zerodays_and_stats()
    print("SPIKE09_STEP1_PARITY_AND_NONVACUITY_GATE_100_PASS")
