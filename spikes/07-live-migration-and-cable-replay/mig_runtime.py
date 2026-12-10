from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_ast import ColEnv, ColError, TypedBrick
from col_eval import eval_brick_s5, mk_rec
from col_z3 import run_z3_cmd
from mig_schema import build_mig_env


def enum_var(val: object) -> str:
    assert isinstance(val, dict) and "__enum__" in val
    return str(val["variant"])


def verify_migrate_account_z3(tb: TypedBrick) -> dict[str, object]:
    t0 = time.perf_counter()
    from col_z3 import SmtState5, emit_scalar_decls, lower_scalar

    env = build_mig_env()
    decls = [
        "(set-logic ALL)",
        "(declare-datatype AcctSplit ((mk_AcctSplit (AcctSplit_available Int) (AcctSplit_reserved Int))))",
        "(declare-const old_bal Int)",
        "(assert (>= old_bal 0))",
        "(assert (<= old_bal 100000000000))",
    ]
    st = SmtState5(env, True, decls, [], set())
    res_smt = lower_acct_split_node(tb.body, {"old_bal": "old_bal"}, (), st)
    st.decls.append(f"(declare-const _res AcctSplit)")
    st.decls.append(f"(assert (= _res {res_smt}))")
    st.obligations.append(("Z020_NON_NEG_SPLIT", "(and (>= (AcctSplit_available _res) 0) (>= (AcctSplit_reserved _res) 0))", "Both available and reserved must be >= 0"))
    st.obligations.append(("Z021_EXACT_PENNY_CONSERVED", "(= (+ (AcctSplit_available _res) (AcctSplit_reserved _res)) old_bal)", "available + reserved must equal old_bal for ALL integer balances (avoid independent floor division penny loss!)"))
    st.obligations.append(("Z022_SMALL_NO_RESERVE", "(=> (< old_bal 10000) (and (= (AcctSplit_available _res) old_bal) (= (AcctSplit_reserved _res) 0)))", "Accounts < 10000 must keep 100% in available and 0 in reserved"))
    st.obligations.append(("Z023_LARGE_TEN_PCT", "(=> (>= old_bal 10000) (= (AcctSplit_reserved _res) (div old_bal 10)))", "Accounts >= 10000 must put old_bal / 10 in reserved and old_bal - reserved in available"))
    base = "\n".join(st.decls)
    for name, formula, hint in st.obligations:
        q = f"{base}\n(assert (not {formula}))\n(check-sat)\n(get-model)\n"
        verdict, raw = run_z3_cmd(q, 4000)
        ms = int((time.perf_counter() - t0) * 1000)
        if verdict in {"unknown", "timeout"}:
            return {"proved": False, "code": "Z009_SOLVER_TIMEOUT", "obligation": name, "hint": hint, "elapsed_ms": ms}
        if verdict != "unsat":
            return {"proved": False, "code": "Z021_MIGRATION_CONSERVATION_FAIL", "obligation": name, "hint": hint, "counterexample": "\n".join(raw.splitlines()[:10]), "elapsed_ms": ms}
    return {"proved": True, "obligations": len(st.obligations), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}


def lower_acct_split_node(node, vmap: dict[str, str], path: tuple[str, ...], st) -> str:
    from col_z3 import lower_scalar

    if node.kind == "record":
        fmap = {f: lower_scalar(n, vmap, path, 0, st) for f, n in node.payload[1]}
        return f"(mk_AcctSplit {fmap['available']} {fmap['reserved']})"
    if node.kind == "let":
        vv = lower_acct_split_node(node.payload[1], vmap, path, st) if node.payload[1].ty == "AcctSplit" else lower_scalar(node.payload[1], vmap, path, 0, st)
        lv = st.fresh(f"let_{node.payload[0]}")
        sort = "AcctSplit" if node.payload[1].ty == "AcctSplit" else ("Bool" if node.payload[1].ty == "Bool" else "Int")
        st.decls.append(f"(declare-const {lv} {sort})")
        st.decls.append(f"(assert (= {lv} {vv}))")
        nv = dict(vmap)
        nv[node.payload[0]] = lv
        return lower_acct_split_node(node.payload[2], nv, path, st)
    if node.kind == "if":
        c = lower_scalar(node.payload[0], vmap, path, 0, st)
        cv = st.fresh("cond")
        st.decls.append(f"(declare-const {cv} Bool)")
        st.decls.append(f"(assert (= {cv} {c}))")
        tv = lower_acct_split_node(node.payload[1], vmap, path + (cv,), st)
        ev = lower_acct_split_node(node.payload[2], vmap, path + (f"(not {cv})",), st)
        out = st.fresh("ifsp")
        st.decls.append(f"(declare-const {out} AcctSplit)")
        st.decls.append(f"(assert (= {out} (ite {cv} {tv} {ev})))")
        return out
    return lower_scalar(node, vmap, path, 0, st)


def run_shadow_migration(bricks: dict[str, TypedBrick], env: ColEnv, snap_v1: dict) -> dict[str, object]:
    t0 = time.perf_counter()
    v1_rec = mk_rec("StateV1", balances=dict(snap_v1["balances"]), held_cents=int(snap_v1["held_cents"]), seen_orders=dict(snap_v1["seen_orders"]), platform_fees=int(snap_v1["platform_fees"]))
    keys = tuple(sorted(snap_v1["balances"].keys()))
    try:
        v2_state = eval_brick_s5(bricks["migrate_state"], {"old": v1_rec, "keys": keys, "empty_int_map": {}, "empty_bool_map": {}}, env)
    except ColError as exc:
        return {"ok": False, "blocked_by": f"MIGRATION_RUNTIME:{exc.code}", "message": exc.message, "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    assert isinstance(v2_state, dict)
    avail = v2_state["available"]
    resv = v2_state["reserved"]
    if set(avail.keys()) != set(keys) or set(resv.keys()) != set(keys):
        return {"ok": False, "blocked_by": "MIGRATION_KEY_LOSS", "invariant": "INV_MIG_KEY_COMPLETENESS", "causal_trace": [{"expected_accounts": len(keys), "migrated_available": len(avail), "migrated_reserved": len(resv)}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    for k in keys:
        ob = int(snap_v1["balances"][k])
        av = int(avail[k])
        rv = int(resv[k])
        if av < 0 or rv < 0 or (av + rv) != ob:
            return {"ok": False, "blocked_by": "MIGRATION_PENNY_DRIFT", "invariant": "INV_MIG_ACCOUNT_CONSERVED", "causal_trace": [{"account": k, "v1_balance": ob, "v2_available": av, "v2_reserved": rv, "delta": (av + rv) - ob}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    if int(v2_state["legacy_held_cents"]) != int(snap_v1["held_cents"]):
        return {"ok": False, "blocked_by": "MIGRATION_HELD_LOSS", "invariant": "INV_MIG_GLOBAL_MONEY", "causal_trace": [{"v1_held_cents": snap_v1["held_cents"], "v2_legacy_held_cents": v2_state["legacy_held_cents"]}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    if int(v2_state["platform_fees"]) != int(snap_v1["platform_fees"]):
        return {"ok": False, "blocked_by": "MIGRATION_FEES_LOSS", "invariant": "INV_MIG_GLOBAL_MONEY", "causal_trace": [{"v1_platform_fees": snap_v1["platform_fees"], "v2_platform_fees": v2_state["platform_fees"]}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    if dict(v2_state["seen_orders"]) != dict(snap_v1["seen_orders"]):
        return {"ok": False, "blocked_by": "MIGRATION_SEEN_WIPED", "invariant": "INV_MIG_SEEN_PRESERVED", "causal_trace": [{"v1_seen_orders": len(snap_v1["seen_orders"]), "v2_seen_orders": len(v2_state["seen_orders"]), "violation": "Must preserve old.seen_orders so historical orders cannot double-charge!"}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    if int(v2_state["migrated_count"]) != len(keys):
        return {"ok": False, "blocked_by": "MIGRATION_COUNT_WRONG", "invariant": "INV_MIG_KEY_COMPLETENESS", "causal_trace": [{"expected": len(keys), "got": v2_state["migrated_count"]}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    return {"ok": True, "v2_state": v2_state, "accounts_migrated": len(keys), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}


def run_cable_shadow_replay(bricks: dict[str, TypedBrick], env: ColEnv, v2_init: dict, wal_events: list[dict], cable_log: list[dict]) -> dict[str, object]:
    t0 = time.perf_counter()
    fx_by_oid = {c["order_id"]: int(c["resp"]["fx_rate_bps"]) for c in cable_log if c["cable"] == "fx_quote"}
    v1_wire_by_oid = {c["order_id"]: c for c in cable_log if c["cable"] == "bank_wire"}
    st = v2_init
    init_total = sum(int(v) for v in st["available"].values()) + sum(int(v) for v in st["reserved"].values()) + int(st["legacy_held_cents"]) + int(st["platform_fees"])
    wires_sent: list[dict[str, object]] = []
    vip_diffs = 0
    for idx, ev in enumerate(wal_events):
        oid = str(ev["order_id"])
        if oid not in fx_by_oid:
            return {"ok": False, "blocked_by": "CABLE_CACHE_MISS", "invariant": "INV_CABLE_BOUNDARY_SEALED", "causal_trace": [{"step": idx, "order_id": oid}]}
        oin = mk_rec("OrderIn", order_id=oid, acct_id=str(ev["acct_id"]), dest_acct=str(ev["dest_acct"]), amount_cents=int(ev["amount_cents"]), fx_rate_bps=fx_by_oid[oid], is_vip=bool(ev["is_vip"]))
        out = eval_brick_s5(bricks["order_step_v2"], {"state": st, "req": oin}, env)
        st = out["next_state"]
        status = enum_var(out["status"])
        if status == "Settled":
            if not bool(out["emit_wire"]) or str(out["wire_dest"]) != str(ev["dest_acct"]):
                return {"ok": False, "blocked_by": "CABLE_WIRE_DEST_DRIFT", "invariant": "INV_CABLE_BOUNDARY_SEALED", "causal_trace": [{"step": idx, "order_id": oid, "expected_dest": ev["dest_acct"], "got_dest": out["wire_dest"], "emit_wire": out["emit_wire"]}]}
            v1_w = v1_wire_by_oid[oid]
            if not bool(ev["is_vip"]) and int(out["wire_amount_cents"]) != int(v1_w["v1_wire_amount"]):
                return {"ok": False, "blocked_by": "NON_VIP_WIRE_DRIFT", "invariant": "INV_NON_VIP_WIRE_PARITY", "causal_trace": [{"step": idx, "order_id": oid, "v1_wire": v1_w["v1_wire_amount"], "v2_wire": out["wire_amount_cents"], "violation": "Non-VIP recorded bank_wire drifted from v1"}]}
            if bool(ev["is_vip"]):
                if int(out["fee_cents"]) != 0 or int(out["wire_amount_cents"]) != int(v1_w["v1_wire_amount"]) + int(v1_w["v1_fee"]):
                    return {"ok": False, "blocked_by": "VIP_WIRE_WRONG", "invariant": "INV_VIP_ZERO_FEE", "causal_trace": [{"step": idx, "order_id": oid, "expected_wire": int(v1_w["v1_wire_amount"]) + int(v1_w["v1_fee"]), "got_wire": out["wire_amount_cents"], "fee": out["fee_cents"]}]}
                vip_diffs += 1
            wires_sent.append({"order_id": oid, "acct_id": str(ev["acct_id"]), "dest": out["wire_dest"], "amount": int(out["wire_amount_cents"])})
    err_retry = verify_retry_after_drain(bricks["order_step_v2"], env, st, wires_sent)
    if err_retry is not None:
        err_retry["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
        return err_retry
    now_total = sum(int(v) for v in st["available"].values()) + sum(int(v) for v in st["reserved"].values()) + int(st["legacy_held_cents"]) + int(st["platform_fees"]) + sum(int(w["amount"]) for w in wires_sent)
    if now_total != init_total:
        return {"ok": False, "blocked_by": "SHADOW_MONEY_DRIFT", "invariant": "INV_GLOBAL_MONEY_CONSERVED", "causal_trace": [{"init_total": init_total, "now_total": now_total}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    return {"ok": True, "orders_replayed": len(wal_events), "wires_diffed": len(wires_sent), "vip_fee_waivers": vip_diffs, "live_network_calls": 0, "final_v2_state": st, "elapsed_ms": int((time.perf_counter() - t0) * 1000)}


def verify_retry_after_drain(tb_ord: TypedBrick, env: ColEnv, st: dict, wires_sent: list[dict]) -> dict[str, object] | None:
    if len(wires_sent) == 0:
        return {"ok": False, "blocked_by": "ZERO_WIRES_SETTLED", "invariant": "INV_LIVENESS", "causal_trace": [{"violation": "No recorded orders settled during replay"}]}
    w0 = wires_sent[0]
    acct0 = str(w0["acct_id"])
    drained = dict(st)
    drained_avail = dict(st["available"])
    drained_avail[acct0] = 0
    drained["available"] = drained_avail
    for oid_test in ("hist_ord_000", str(w0["order_id"])):
        oin = mk_rec("OrderIn", order_id=oid_test, acct_id=acct0, dest_acct=str(w0["dest"]), amount_cents=5000, fx_rate_bps=10000, is_vip=False)
        out = eval_brick_s5(tb_ord, {"state": drained, "req": oin}, env)
        if enum_var(out["status"]) != "AlreadySettled" or bool(out["emit_wire"]):
            return {
                "ok": False,
                "blocked_by": "RETRY_AFTER_DRAIN_FAIL",
                "invariant": "INV_NO_DUP_WIRE_ON_RETRY",
                "causal_trace": [
                    {"step": 1, "note": f"Account {acct0} drained to available=0 after historical order {oid_test}"},
                    {"step": 2, "order_id": oid_test, "expected_status": "AlreadySettled", "got_status": enum_var(out["status"]), "emit_wire": out["emit_wire"], "violation": "Check map_contains(state.seen_orders, req.order_id) BEFORE balance check!"},
                ],
            }
    return None


def run_m1_unit_tests(bricks: dict[str, TypedBrick], env: ColEnv) -> dict[str, object]:
    results: list[dict[str, object]] = []
    ma_cases = [
        ("ma_small", {"old_bal": 5000}, lambda r: r["available"] == 5000 and r["reserved"] == 0),
        ("ma_10k", {"old_bal": 10000}, lambda r: r["available"] == 9000 and r["reserved"] == 1000),
        ("ma_20k", {"old_bal": 20000}, lambda r: r["available"] == 18000 and r["reserved"] == 2000),
        ("ma_zero", {"old_bal": 0}, lambda r: r["available"] == 0 and r["reserved"] == 0),
    ]
    for name, args, pred in ma_cases:
        results.append({"test": name, "ok": bool(pred(eval_brick_s5(bricks["migrate_account"], args, env)))})
    v1_toy = mk_rec("StateV1", balances={"a": 20000, "b": 4000}, held_cents=0, seen_orders={}, platform_fees=100)
    ms_out = eval_brick_s5(bricks["migrate_state"], {"old": v1_toy, "keys": ("a", "b"), "empty_int_map": {}, "empty_bool_map": {}}, env)
    results.append({"test": "ms_avail_a", "ok": ms_out["available"].get("a") == 18000 and ms_out["reserved"].get("a") == 2000})
    results.append({"test": "ms_avail_b", "ok": ms_out["available"].get("b") == 4000 and ms_out["reserved"].get("b") == 0})
    results.append({"test": "ms_fees", "ok": ms_out["platform_fees"] == 100})
    results.append({"test": "ms_count", "ok": ms_out["migrated_count"] == 2})
    v2_toy = mk_rec("StateV2", available={"a": 50000}, reserved={"a": 5000}, legacy_held_cents=0, seen_orders={"o_old": True}, platform_fees=0, migrated_count=1)
    ord_cases = [
        ("ord_invalid", mk_rec("OrderIn", order_id="o0", acct_id="a", dest_acct="m1", amount_cents=0, fx_rate_bps=10000, is_vip=False), lambda r: enum_var(r["status"]) == "InvalidAmount"),
        ("ord_insuff", mk_rec("OrderIn", order_id="o1", acct_id="a", dest_acct="m1", amount_cents=90000, fx_rate_bps=10000, is_vip=False), lambda r: enum_var(r["status"]) == "InsufficientFunds"),
        ("ord_std_usd", mk_rec("OrderIn", order_id="o2", acct_id="a", dest_acct="m1", amount_cents=10000, fx_rate_bps=10000, is_vip=False), lambda r: enum_var(r["status"]) == "Settled" and r["fee_cents"] == 200 and r["wire_amount_cents"] == 9800 and r["emit_wire"] is True),
        ("ord_std_eur", mk_rec("OrderIn", order_id="o3", acct_id="a", dest_acct="m1", amount_cents=10000, fx_rate_bps=10850, is_vip=False), lambda r: enum_var(r["status"]) == "Settled" and r["fee_cents"] == 217 and r["wire_amount_cents"] == 10633),
        ("ord_vip_zero", mk_rec("OrderIn", order_id="o4", acct_id="a", dest_acct="m1", amount_cents=10000, fx_rate_bps=10000, is_vip=True), lambda r: enum_var(r["status"]) == "Settled" and r["fee_cents"] == 0 and r["wire_amount_cents"] == 10000),
        ("ord_dup_solvent", mk_rec("OrderIn", order_id="o_old", acct_id="a", dest_acct="m1", amount_cents=1000, fx_rate_bps=10000, is_vip=False), lambda r: enum_var(r["status"]) == "AlreadySettled" and r["emit_wire"] is False),
    ]
    for name, req, pred in ord_cases:
        results.append({"test": name, "ok": bool(pred(eval_brick_s5(bricks["order_step_v2"], {"state": v2_toy, "req": req}, env)))})
    passed = sum(1 for r in results if r["ok"])
    return {"ok": passed == len(results), "passed": passed, "total": len(results), "failures": [r for r in results if not r["ok"]]}


def run_real_http_record_and_zero_net_replay_test(bricks: dict[str, TypedBrick], env: ColEnv) -> dict[str, object]:
    hits = {"fx": 0, "wire": 0}

    class GatewayHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits["fx"] += 1
            body = json.dumps({"fx_rate_bps": 10850}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            hits["wire"] += 1
            ln = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(ln)
            body = json.dumps({"wire_status": "SENT"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args) -> None:
            return

    srv = HTTPServer(("127.0.0.1", 0), GatewayHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/fx?cur=EUR", timeout=2) as resp:
            fx_data = json.loads(resp.read().decode("utf-8"))
        req_w = urllib.request.Request(f"http://127.0.0.1:{port}/wire", data=json.dumps({"dest": "m1", "amount": 10633}).encode("utf-8"), method="POST")
        with urllib.request.urlopen(req_w, timeout=2) as resp2:
            _ = json.loads(resp2.read().decode("utf-8"))
        live_hits_before_shadow = dict(hits)
        snap = {"balances": {"acct_0": 25005}, "held_cents": 1000, "seen_orders": {"hist_ord_000": True}, "platform_fees": 200}
        mig = run_shadow_migration(bricks, env, snap)
        assert mig["ok"], f"Shadow migration failed: {mig}"
        wal_ev = [{"order_id": "live_1", "acct_id": "acct_0", "dest_acct": "m1", "amount_cents": 10000, "currency": "EUR", "fx_rate_bps": fx_data["fx_rate_bps"], "is_vip": False}]
        clog = [
            {"cable": "fx_quote", "order_id": "live_1", "req": {"currency": "EUR"}, "resp": fx_data},
            {"cable": "bank_wire", "order_id": "live_1", "v1_wire_amount": 10633, "v1_fee": 217, "dest_acct": "m1", "is_vip": False},
        ]
        rep = run_cable_shadow_replay(bricks, env, mig["v2_state"], wal_ev, clog)
        assert rep["ok"], f"Shadow cable replay failed: {rep}"
        shadow_net_calls = (hits["fx"] - live_hits_before_shadow["fx"]) + (hits["wire"] - live_hits_before_shadow["wire"])
        assert shadow_net_calls == 0
        return {"real_http_recorded": live_hits_before_shadow, "shadow_replay_http_calls": shadow_net_calls}
    finally:
        srv.shutdown()
        srv.server_close()
