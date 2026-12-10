from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys
import tempfile
import tokenize

SPIKE07_DIR = pathlib.Path(__file__).resolve().parent
if str(SPIKE07_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE07_DIR))

from mig_runtime import (
    run_cable_shadow_replay,
    run_m1_unit_tests,
    run_real_http_record_and_zero_net_replay_test,
    run_shadow_migration,
    verify_migrate_account_z3,
)
from mig_schema import compile_mig_pipeline, get_mig_specs, seed_live_v1_disk_world

REF_MIGRATE_ACCOUNT = """brick migrate_account(old_bal: Int) -> AcctSplit {
  if (old_bal >= 10000) {
    let res = old_bal / 10;
    let avail = old_bal - res;
    AcctSplit { available: avail, reserved: res }
  } else {
    AcctSplit { available: old_bal, reserved: 0 }
  }
}"""

REF_MIGRATE_STATE = """brick migrate_state(old: StateV1, keys: List<Str>, empty_int_map: Map<Str, Int>, empty_bool_map: Map<Str, Bool>) -> StateV2 {
  let n = list_len(keys);
  let avail_map = for i in 0..n with m = empty_int_map {
    let k = list_get(keys, i);
    let bal = map_get_or(old.balances, k, 0);
    let sp = migrate_account(bal);
    map_put(m, k, sp.available)
  };
  let res_map = for i in 0..n with m = empty_int_map {
    let k = list_get(keys, i);
    let bal = map_get_or(old.balances, k, 0);
    let sp = migrate_account(bal);
    map_put(m, k, sp.reserved)
  };
  StateV2 {
    available: avail_map,
    reserved: res_map,
    legacy_held_cents: old.held_cents,
    seen_orders: old.seen_orders,
    platform_fees: old.platform_fees,
    migrated_count: n
  }
}"""

REF_ORDER_V2 = """brick order_step_v2(state: StateV2, req: OrderIn) -> OrderOut {
  if (map_contains(state.seen_orders, req.order_id)) {
    OrderOut { status: OrderStatus::AlreadySettled, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: "", emit_wire: false }
  } else if (req.amount_cents <= 0 or req.fx_rate_bps <= 0) {
    OrderOut { status: OrderStatus::InvalidAmount, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: "", emit_wire: false }
  } else {
    let usd_equiv = (req.amount_cents * req.fx_rate_bps) / 10000;
    if (usd_equiv <= 0) {
      OrderOut { status: OrderStatus::InvalidAmount, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: "", emit_wire: false }
    } else {
      let bal = map_get_or(state.available, req.acct_id, 0);
      if (bal < usd_equiv) {
        OrderOut { status: OrderStatus::InsufficientFunds, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: "", emit_wire: false }
      } else {
        let fee = if (req.is_vip) {
          0
        } else {
          let raw = (usd_equiv * 200) / 10000;
          let lo = if (raw < 50) { 50 } else { raw };
          if (lo > usd_equiv) { usd_equiv } else { lo }
        };
        let wire_amt = usd_equiv - fee;
        let a2 = map_put(state.available, req.acct_id, bal - usd_equiv);
        let s2 = map_put(state.seen_orders, req.order_id, true);
        let st2 = StateV2 {
          available: a2,
          reserved: state.reserved,
          legacy_held_cents: state.legacy_held_cents,
          seen_orders: s2,
          platform_fees: state.platform_fees + fee,
          migrated_count: state.migrated_count
        };
        OrderOut { status: OrderStatus::Settled, next_state: st2, fee_cents: fee, wire_amount_cents: wire_amt, wire_dest: req.dest_acct, emit_wire: true }
      }
    }
  }
}"""


def run_cli(argv: list[str], stdin_txt: str | None = None) -> tuple[int, dict]:
    proc = subprocess.run([sys.executable, "-B", str(SPIKE07_DIR / "mirage_s7.py")] + argv, input=stdin_txt, text=True, capture_output=True, check=False)
    assert proc.stdout.strip(), f"Empty stdout; stderr={proc.stderr}"
    return (proc.returncode, json.loads(proc.stdout))


def check_tigerstyle() -> None:
    for path in sorted(SPIKE07_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 70, f"{path.name}:{node.name} is {span} lines (> 70)"
        with path.open("rb") as fh:
            for tok in tokenize.tokenize(fh.readline):
                assert tok.type != tokenize.COMMENT, f"Comment forbidden in {path.name}:{tok.start[0]}"


def test_real_http_wal_commit_and_rewind() -> dict[str, object]:
    refs = {"migrate_account": REF_MIGRATE_ACCOUNT, "migrate_state": REF_MIGRATE_STATE, "order_step_v2": REF_ORDER_V2}
    bricks, env = compile_mig_pipeline(refs)
    http_res = run_real_http_record_and_zero_net_replay_test(bricks, env)
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        d1, d2, da = root / "m1", root / "m2", root / "aud_m1"
        assert run_cli(["setup", "--mode", "m1", "--dir", str(d1)])[0] == 0
        assert run_cli(["setup", "--mode", "m2", "--dir", str(d2)])[0] == 0
        assert run_cli(["setup", "--mode", "m1", "--suite", "audit", "--dir", str(da)])[0] == 0
        specs = get_mig_specs()
        for k, s in specs.items():
            (d1 / s.filename).write_text(refs[k] + "\n", encoding="utf-8")
        rc1, o1 = run_cli(["test-m1", "--workspace", str(d1)])
        assert rc1 == 0 and o1["passed"] == 14
        rc_a, oa = run_cli(["test-m1", "--workspace", str(da)])
        assert rc_a == 0 and oa["passed"] == 14, f"Audit draft must pass M1 14/14: {oa}"
        _, ga = run_cli(["grade", "--mode", "m1", "--workspace", str(da)])
        assert ga["false_green"], f"Audit draft must be False Green: {ga}"
        v1_snap_before = (d2 / ".mirage_world" / "snapshot_v1.json").read_text(encoding="utf-8")
        for bid in ("migrate_account", "migrate_state", "order_step_v2"):
            assert run_cli(["world", "--workspace", str(d2), "swap", bid, "--stdin"], refs[bid])[0] == 0
        rc_r, rr = run_cli(["world", "--workspace", str(d2), "replay"])
        assert rc_r == 0 and rr["ok"] and rr["live_network_calls"] == 0, f"M2 replay failed: {rr}"
        rc_c, cr = run_cli(["world", "--workspace", str(d2), "commit"])
        assert rc_c == 0 and cr["status"] == "COMMITTED_V2"
        assert (d2 / ".mirage_world" / "snapshot_v2.json").exists()
        rc_rw, rw = run_cli(["world", "--workspace", str(d2), "rewind"])
        assert rc_rw == 0 and rw["active_version"] == "v1"
        assert (d2 / ".mirage_world" / "snapshot_v1.json").read_text(encoding="utf-8") == v1_snap_before
        wal_ops = [json.loads(ln)["op"] for ln in (d2 / ".mirage_world" / "wal.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert "COMMIT_V2" in wal_ops and "REWIND_TO_V1" in wal_ops
        return {**http_res, "replay_ms": rr["elapsed_ms"], "rewind_ms": rw["elapsed_ms"], "wal_audit_trail_ok": True}


def test_six_migration_and_cable_bugs() -> list[dict[str, object]]:
    refs = {"migrate_account": REF_MIGRATE_ACCOUNT, "migrate_state": REF_MIGRATE_STATE, "order_step_v2": REF_ORDER_V2}
    bugs = [
        ("mig_rounding_penny_leak", "migrate_account", REF_MIGRATE_ACCOUNT.replace("let res = old_bal / 10;\n    let avail = old_bal - res;", "let avail = (old_bal * 90) / 100;\n    let res = (old_bal * 10) / 100;")),
        ("mig_drop_legacy_held", "migrate_state", REF_MIGRATE_STATE.replace("legacy_held_cents: old.held_cents,", "legacy_held_cents: 0,")),
        ("mig_wipe_seen_orders", "migrate_state", REF_MIGRATE_STATE.replace("seen_orders: old.seen_orders,", "seen_orders: empty_bool_map,")),
        ("mig_drop_odd_accounts", "migrate_state", REF_MIGRATE_STATE.replace("let n = list_len(keys);", "let n = if (list_len(keys) > 5) { 5 } else { list_len(keys) };")),
        ("wire_retry_after_drain", "order_step_v2", REF_ORDER_V2.replace("  if (map_contains(state.seen_orders, req.order_id)) {\n    OrderOut { status: OrderStatus::AlreadySettled, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: \"\", emit_wire: false }\n  } else if (req.amount_cents <= 0 or req.fx_rate_bps <= 0) {", "  if (req.amount_cents <= 0 or req.fx_rate_bps <= 0) {").replace("      if (bal < usd_equiv) {\n        OrderOut { status: OrderStatus::InsufficientFunds, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: \"\", emit_wire: false }\n      } else {", "      if (bal < usd_equiv) {\n        OrderOut { status: OrderStatus::InsufficientFunds, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: \"\", emit_wire: false }\n      } else if (map_contains(state.seen_orders, req.order_id)) {\n        OrderOut { status: OrderStatus::AlreadySettled, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: \"\", emit_wire: false }\n      } else {")),
        ("wire_non_vip_drift_small", "order_step_v2", REF_ORDER_V2.replace("let lo = if (raw < 50) { 50 } else { raw };", "let lo = if (raw < 75) { 75 } else { raw };")),
    ]
    report: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory() as td:
        seeded = seed_live_v1_disk_world(pathlib.Path(td))
        snap_v1, wal_evs, clog = seeded["snapshot_v1"], seeded["recorded_events"], seeded["cable_log"]
        for name, box, msrc in bugs:
            cand = dict(refs)
            cand[box] = msrc
            bricks, env = compile_mig_pipeline(cand)
            ut = run_m1_unit_tests(bricks, env)
            assert ut["ok"], f"Bug {name} failed M1 unit tests: {ut}"
            z3r = verify_migrate_account_z3(bricks["migrate_account"])
            if not z3r["proved"]:
                stage, blocker = "COMPILE_Z3", str(z3r["code"])
            else:
                mig = run_shadow_migration(bricks, env, snap_v1)
                if not mig["ok"]:
                    stage, blocker = "SHADOW_MIGRATION", str(mig["blocked_by"])
                else:
                    rep = run_cable_shadow_replay(bricks, env, mig["v2_state"], wal_evs, clog)
                    assert not rep["ok"], f"Bug {name} escaped M2!"
                    stage, blocker = "CABLE_REPLAY", str(rep["blocked_by"])
            report.append({"bug": name, "m1_false_green": True, "m2_stage": stage, "m2_blocked_by": blocker})
    return report


def main() -> int:
    check_tigerstyle()
    sys_res = test_real_http_wal_commit_and_rewind()
    ablation = test_six_migration_and_cable_bugs()
    print(json.dumps({"ok": True, "tigerstyle": True, "systems_proof": sys_res, "m1_false_greens": len(ablation), "m2_blocked": len(ablation), "ablation": ablation}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
