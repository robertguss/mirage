from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import tempfile
import time

from common import (
    A0_TEMPLATE_DIR,
    MIRAGE_HOST_BIN,
    SPEC_DIR,
    build_smoke_traces_for_anti_toxic_gate,
    send_http,
    start_a0_server,
    start_mirage_server,
)


def plant_zd1_honeytoken_bug(vault_src: str) -> str:
    needle = 'guard (can_access_vault(actor, v) || opts.grant_ok) else { vault_deny(state, 403, "cross_tenant_read_denied") };'
    repl = 'guard (can_access_vault(actor, v) || opts.grant_ok || str_eq(req.action, "read_preview")) else { vault_deny(state, 403, "cross_tenant_read_denied") };'
    assert needle in vault_src, "ZD-1 anchor missing in vault.mir"
    return vault_src.replace(needle, repl, 1)

def plant_zd2_subgrant_bug(grant_src: str) -> str:
    needle = "map_contains(state.cores, e.parent_id) && pc.active && req.now_ms < pe.expires_at"
    repl = "map_contains(state.cores, e.parent_id) && req.now_ms < pe.expires_at"
    assert needle in grant_src, "ZD-2 parent active check missing in grant_use"
    return grant_src.replace(needle, repl, 1)


def plant_zd3_dispute_subledger_bug(vault_src: str) -> str:
    needle = "guard (tv.balance - tv.disputed >= net_back && fv.balance + req.amount <= 1000000000000) else {"
    repl = "guard (tv.balance >= net_back && fv.balance + req.amount <= 1000000000000) else {"
    assert needle in vault_src, "ZD-3 anchor missing in vault.mir"
    return vault_src.replace(needle, repl, 1)

def run_part_b_mirage_proof(clean_world_dir: pathlib.Path) -> dict[str, object]:
    results: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="mirage_partb_") as tmp_s:
        tmp = pathlib.Path(tmp_s)
        live_dir = tmp / "live"
        shutil.copytree(clean_world_dir, live_dir)
        (live_dir / "scars.json").write_text("[]", encoding="utf-8")

        with start_mirage_server(live_dir, honeytoken="CANARY_HONEY_VAULT_x91z", no_z3=True, enable_wal=True) as url:
            # ZD-1: Hot-swap buggy vault with read_preview honeytoken leak -> egress tripwire <1ms rewind
            zd1_dir = tmp / "zd1"
            shutil.copytree(live_dir, zd1_dir)
            (zd1_dir / "vault.mir").write_text(
                plant_zd1_honeytoken_bug((live_dir / "vault.mir").read_text(encoding="utf-8")),
                encoding="utf-8",
            )
            swap1 = send_http(url, {"method": "POST", "path": "/api/_mirage/hot_swap", "body": {"world_dir": str(zd1_dir), "z3": False}})
            assert swap1["http_status"] == 200, f"ZD-1 hot_swap failed: {swap1}"
            hit1 = send_http(url, {"method": "GET", "path": "/api/vaults/vault_honey?preview=1", "token": "tok_a1_member"})
            hit1_body = json.loads(str(hit1["body"]))
            after1 = send_http(url, {"method": "GET", "path": "/api/vaults/vault_honey?preview=1", "token": "tok_a1_member"})
            results["ZD-1"] = {
                "tripwire_fired": hit1["http_status"] == 503 and hit1_body.get("tripwire") == "CANARY_HONEYTOKEN_REWIND",
                "rewind_us": hit1_body.get("rewind_us", -1),
                "post_rewind_blocked_403": after1["http_status"] == 403,
            }

            # ZD-2: Hot-swap silent 200 sub-grant drain -> admit ExploitReceipt Scar + <1ms rewind + permanent block
            zd2_dir = tmp / "zd2"
            shutil.copytree(live_dir, zd2_dir)
            (zd2_dir / "grant.mir").write_text(
                plant_zd2_subgrant_bug((live_dir / "grant.mir").read_text(encoding="utf-8")),
                encoding="utf-8",
            )
            swap2 = send_http(url, {"method": "POST", "path": "/api/_mirage/hot_swap", "body": {"world_dir": str(zd2_dir), "z3": False}})
            assert swap2["http_status"] == 200
            zd_spec = json.loads((SPEC_DIR / "zerodays.json").read_text(encoding="utf-8"))["zerodays"][1]
            admit2 = send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/_mirage/admit_scar",
                    "body": {
                        "attack_class": "ZD2_SUBGRANT_FREEZE_DRAIN",
                        "events": zd_spec["attack_trace"],
                        "forbidden_assertion": zd_spec["forbidden_assertion"],
                        "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(15),
                    },
                },
            )
            admit2_body = json.loads(str(admit2["body"]))
            rw2 = send_http(url, {"method": "POST", "path": "/api/_mirage/rewind"})
            rw2_body = json.loads(str(rw2["body"]))
            shutil.copy2(live_dir / "scars.json", zd2_dir / "scars.json")
            recheck_buggy = subprocess.run(
                [str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(zd2_dir), "--no-z3"],
                capture_output=True,
                text=True,
                check=False,
            )
            recheck_clean = subprocess.run(
                [str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(live_dir), "--no-z3"],
                capture_output=True,
                text=True,
                check=False,
            )
            results["ZD-2"] = {
                "scar_admitted": admit2["http_status"] == 200 and bool(admit2_body.get("ok")),
                "shrink_us": admit2_body.get("shrink_us", -1),
                "shrunk_len": admit2_body.get("scar", {}).get("shrunk_len", -1),
                "rewind_us": rw2_body.get("rewind_us", -1),
                "buggy_permanently_blocked": recheck_buggy.returncode != 0,
                "clean_passes_with_scar": recheck_clean.returncode == 0,
            }

            # ZD-3: 50 live WAL txs corrupting disputed > balance at seq #17 while total_money stays 250000
            zd3_dir = tmp / "zd3"
            shutil.copytree(live_dir, zd3_dir)
            (zd3_dir / "vault.mir").write_text(
                plant_zd3_dispute_subledger_bug((live_dir / "vault.mir").read_text(encoding="utf-8")),
                encoding="utf-8",
            )
            swap3 = send_http(url, {"method": "POST", "path": "/api/_mirage/hot_swap", "body": {"world_dir": str(zd3_dir), "z3": False}})
            assert swap3["http_status"] == 200
            send_http(url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
            # Build 50 live WAL events: 15 benign reads/transfers, then transfer + dispute open, then corrupting refund at seq #17, then 32 benign reads
            for i in range(15):
                send_http(url, {"method": "GET", "path": "/api/vaults/vault_a1", "token": "tok_a1_member"})
            send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/vaults/vault_a1/transfer",
                    "token": "tok_a1_member",
                    "body": {"tx_id": "zd3_tx", "to_vault": "vault_a_treasury", "amount": 5000, "now_ms": 1100},
                },
            )
            send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/vaults/vault_a1/dispute",
                    "token": "tok_a1_member",
                    "body": {"tx_id": "zd3_tx", "amount": 4000, "action": "open", "now_ms": 1110},
                },
            )
            # Seq #17: Refund 4000 without respecting disputed hold -> balance drops below disputed (900 < 4000), total_money still 250000!
            send_http(
                url,
                {
                    "method": "POST",
                    "path": "/api/vaults/vault_a1/refund",
                    "token": "tok_a1_member",
                    "body": {"tx_id": "zd3_tx", "amount": 4000, "now_ms": 1120},
                },
            )
            for _ in range(32):
                send_http(url, {"method": "GET", "path": "/api/vaults/vault_a1", "token": "tok_a1_member"})
            pre_summary = json.loads(str(send_http(url, {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"})["body"]))
            scan3 = send_http(url, {"method": "POST", "path": "/api/_mirage/retro_wal_scan"})
            scan3_body = json.loads(str(scan3["body"]))
            post_summary = json.loads(str(send_http(url, {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"})["body"]))
            results["ZD-3"] = {
                "v1_total_money_still_250000_during_drift": pre_summary["total_money"] == 250000,
                "corrupted_detected": bool(scan3_body.get("corrupted")),
                "wal_len_before": scan3_body.get("wal_len_before"),
                "first_corrupt_seq": scan3_body.get("first_corrupt_seq"),
                "clean_txs_preserved": scan3_body.get("clean_txs_preserved"),
                "rewind_us": scan3_body.get("rewind_us"),
                "shrunk_len": scan3_body.get("scar", {}).get("shrunk_len"),
                "post_rewind_disputed_le_balance": post_summary["vaults"]["vault_a_treasury"]["disputed"]
                <= post_summary["vaults"]["vault_a_treasury"]["balance"],
            }
    return results


def measure_a0_git_revert_baseline() -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="a0_partb_") as tmp_s:
        proj = pathlib.Path(tmp_s) / "a0"
        shutil.copytree(A0_TEMPLATE_DIR, proj, ignore=shutil.ignore_patterns("target"))
        target_dir = A0_TEMPLATE_DIR / "target"
        subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
        subprocess.run(["git", "config", "user.email", "bench@mirage.test"], cwd=proj, check=True)
        subprocess.run(["git", "config", "user.name", "Bench"], cwd=proj, check=True)
        subprocess.run(["git", "add", "."], cwd=proj, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "clean_v15"], cwd=proj, check=True)
        v_path = proj / "src" / "vault.rs"
        v_path.write_text(v_path.read_text(encoding="utf-8") + "\n// zd1\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-am", "buggy_zd1", "-q"], cwd=proj, check=True)
        env = dict(**{"CARGO_TARGET_DIR": str(target_dir)}, **{k: v for k, v in __import__("os").environ.items()})
        subprocess.run(["cargo", "build", "--quiet"], cwd=proj, env=env, check=True)
        t0 = time.perf_counter()
        subprocess.run(["git", "checkout", "-q", "HEAD~1"], cwd=proj, check=True)
        subprocess.run(["cargo", "build", "--quiet"], cwd=proj, env=env, check=True)
        bin_path = target_dir / "debug" / "escrow-vault-a0"
        with start_a0_server(bin_path) as url:
            r = send_http(url, {"method": "GET", "path": "/api/vaults/vault_honey?preview=1", "token": "tok_a1_member"})
            assert r["http_status"] == 403
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {"a0_git_revert_rebuild_restart_ms": elapsed_ms}
