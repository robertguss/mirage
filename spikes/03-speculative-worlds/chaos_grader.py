from __future__ import annotations

from kernel2 import LibraryEnv, TypedBrick
from world_sim import WorldCfg, diff_snapshots, run_trace, shrink_trace_to_scar


def build_historical_scars() -> list[dict[str, object]]:
    return [
        {
            "scar_id": "scar_hist_01_vanished_500",
            "origin": "v1_prod_incident_webhook_500_drop",
            "invariant": "INV_WEBHOOK_CONSERVED",
            "events": [
                {"kind": "pay", "tx_id": 1, "now_ms": 1005, "gross_cents": 2000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1010, "http_status": 500},
            ],
        },
        {
            "scar_id": "scar_hist_02_double_debit",
            "origin": "v1_prod_incident_retry_double_charge",
            "invariant": "INV_NO_DOUBLE_DEBIT",
            "events": [
                {"kind": "pay", "tx_id": 7, "now_ms": 1005, "gross_cents": 5000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "pay", "tx_id": 7, "now_ms": 1020, "gross_cents": 5000, "is_vip": False, "priority": 1, "cost": 2},
            ],
        },
    ]


def build_w2_live_traffic() -> list[dict[str, object]]:
    return [
        {"kind": "pay", "tx_id": 10, "now_ms": 1005, "gross_cents": 10000, "is_vip": False, "priority": 1, "cost": 2},
        {"kind": "webhook_tick", "now_ms": 1010, "http_status": 200},
        {"kind": "pay", "tx_id": 11, "now_ms": 1020, "gross_cents": 10000, "is_vip": True, "priority": 2, "cost": 2},
        {"kind": "webhook_tick", "now_ms": 1025, "http_status": 200},
        {"kind": "pay", "tx_id": 12, "now_ms": 1030, "gross_cents": 4000, "is_vip": False, "priority": 3, "cost": 4},
        {"kind": "webhook_tick", "now_ms": 1035, "http_status": 200},
        {"kind": "pay", "tx_id": 13, "now_ms": 1040, "gross_cents": 8000, "is_vip": True, "priority": 3, "cost": 6},
        {"kind": "webhook_tick", "now_ms": 1045, "http_status": 200},
    ]


def build_w2_fault_scenarios() -> list[tuple[str, WorldCfg, list[dict[str, object]]]]:
    return [
        (
            "fault_dup_after_drain",
            WorldCfg(initial_buyer=15000, initial_seller=0),
            [
                {"kind": "pay", "tx_id": 101, "now_ms": 1010, "gross_cents": 10000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1015, "http_status": 200},
                {"kind": "pay", "tx_id": 101, "now_ms": 1020, "gross_cents": 10000, "is_vip": False, "priority": 1, "cost": 2},
            ],
        ),
        (
            "fault_clock_skew",
            WorldCfg(),
            [
                {"kind": "pay", "tx_id": 201, "now_ms": 1050, "gross_cents": 3000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "pay", "tx_id": 202, "now_ms": 1020, "gross_cents": 3000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1060, "http_status": 200},
            ],
        ),
        (
            "fault_500_storm_and_backoff",
            WorldCfg(max_queue=5, cooldown_ms=500, base_backoff_ms=50, max_backoff_ms=400),
            [
                {"kind": "pay", "tx_id": 301, "now_ms": 1010, "gross_cents": 2000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1020, "http_status": 500},
                {"kind": "webhook_tick", "now_ms": 1040, "http_status": 500},
                {"kind": "pay", "tx_id": 302, "now_ms": 1130, "gross_cents": 2000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1140, "http_status": 500},
                {"kind": "pay", "tx_id": 303, "now_ms": 1350, "gross_cents": 2000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1360, "http_status": 500},
                {"kind": "pay", "tx_id": 304, "now_ms": 1400, "gross_cents": 2000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "pay", "tx_id": 305, "now_ms": 1500, "gross_cents": 2000, "is_vip": False, "priority": 3, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1800, "http_status": 200},
                {"kind": "pay", "tx_id": 306, "now_ms": 1950, "gross_cents": 2000, "is_vip": False, "priority": 1, "cost": 2},
            ],
        ),
        (
            "fault_queue_flood",
            WorldCfg(max_queue=2),
            [
                {"kind": "pay", "tx_id": 401, "now_ms": 1010, "gross_cents": 1000, "is_vip": False, "priority": 1, "cost": 1},
                {"kind": "pay", "tx_id": 402, "now_ms": 1020, "gross_cents": 1000, "is_vip": False, "priority": 1, "cost": 1},
                {"kind": "pay", "tx_id": 403, "now_ms": 1030, "gross_cents": 1000, "is_vip": True, "priority": 3, "cost": 1},
                {"kind": "webhook_tick", "now_ms": 1040, "http_status": 200},
            ],
        ),
        (
            "fault_dup_webhook_bus",
            WorldCfg(),
            [
                {"kind": "pay", "tx_id": 501, "now_ms": 1010, "gross_cents": 4000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1015, "http_status": 200},
                {"kind": "duplicate_enqueue", "tx_id": 501, "now_ms": 1020},
            ],
        ),
    ]


def build_hidden_chaos_scenarios() -> list[tuple[str, WorldCfg, list[dict[str, object]]]]:
    return [
        (
            "hidden_dup_solvent_and_insolvent",
            WorldCfg(initial_buyer=22000, initial_seller=5000),
            [
                {"kind": "pay", "tx_id": 901, "now_ms": 1010, "gross_cents": 12000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "pay", "tx_id": 901, "now_ms": 1015, "gross_cents": 12000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "pay", "tx_id": 902, "now_ms": 1020, "gross_cents": 8000, "is_vip": True, "priority": 3, "cost": 4},
                {"kind": "pay", "tx_id": 901, "now_ms": 1025, "gross_cents": 12000, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1030, "http_status": 200},
                {"kind": "webhook_tick", "now_ms": 1035, "http_status": 200},
                {"kind": "duplicate_enqueue", "tx_id": 902, "now_ms": 1040},
            ],
        ),
        (
            "hidden_clock_skew_burst",
            WorldCfg(capacity=8, refill_per_ms=1),
            [
                {"kind": "pay", "tx_id": 910, "now_ms": 2000, "gross_cents": 3000, "is_vip": False, "priority": 1, "cost": 4},
                {"kind": "pay", "tx_id": 911, "now_ms": 1950, "gross_cents": 3000, "is_vip": False, "priority": 3, "cost": 2},
                {"kind": "pay", "tx_id": 912, "now_ms": 1999, "gross_cents": 3000, "is_vip": True, "priority": 3, "cost": 2},
                {"kind": "pay", "tx_id": 913, "now_ms": 2001, "gross_cents": 3000, "is_vip": False, "priority": 3, "cost": 6},
                {"kind": "webhook_tick", "now_ms": 2010, "http_status": 200},
                {"kind": "webhook_tick", "now_ms": 2020, "http_status": 200},
            ],
        ),
        (
            "hidden_504_cascade_circuit_recovery",
            WorldCfg(max_queue=6, cooldown_ms=600, max_retries=3, base_backoff_ms=40, max_backoff_ms=200),
            [
                {"kind": "pay", "tx_id": 920, "now_ms": 1010, "gross_cents": 2500, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1020, "http_status": 504},
                {"kind": "webhook_tick", "now_ms": 1050, "http_status": 504},
                {"kind": "pay", "tx_id": 921, "now_ms": 1110, "gross_cents": 2500, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1120, "http_status": 500},
                {"kind": "webhook_tick", "now_ms": 1200, "http_status": 500},
                {"kind": "pay", "tx_id": 922, "now_ms": 1300, "gross_cents": 2500, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1310, "http_status": 500},
                {"kind": "pay", "tx_id": 923, "now_ms": 1350, "gross_cents": 2500, "is_vip": False, "priority": 1, "cost": 2},
                {"kind": "pay", "tx_id": 924, "now_ms": 1500, "gross_cents": 2500, "is_vip": True, "priority": 3, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 1600, "http_status": 200},
                {"kind": "webhook_tick", "now_ms": 1650, "http_status": 200},
                {"kind": "pay", "tx_id": 925, "now_ms": 2000, "gross_cents": 2500, "is_vip": True, "priority": 2, "cost": 2},
                {"kind": "webhook_tick", "now_ms": 2010, "http_status": 200},
            ],
        ),
        (
            "hidden_queue_backpressure_exact",
            WorldCfg(max_queue=3),
            [
                {"kind": "pay", "tx_id": 930, "now_ms": 1010, "gross_cents": 1500, "is_vip": False, "priority": 1, "cost": 1},
                {"kind": "pay", "tx_id": 931, "now_ms": 1020, "gross_cents": 1500, "is_vip": False, "priority": 1, "cost": 1},
                {"kind": "pay", "tx_id": 932, "now_ms": 1030, "gross_cents": 1500, "is_vip": True, "priority": 3, "cost": 1},
                {"kind": "pay", "tx_id": 933, "now_ms": 1040, "gross_cents": 1500, "is_vip": True, "priority": 3, "cost": 1},
                {"kind": "webhook_tick", "now_ms": 1050, "http_status": 200},
                {"kind": "pay", "tx_id": 934, "now_ms": 1060, "gross_cents": 1500, "is_vip": False, "priority": 1, "cost": 1},
            ],
        ),
    ]


def verify_speculative_replay(
    base_bricks: dict[str, TypedBrick],
    cand_bricks: dict[str, TypedBrick],
    env: LibraryEnv,
    scars: list[dict[str, object]],
) -> dict[str, object]:
    for sc in scars:
        sc_cfg = WorldCfg(**sc["cfg"]) if sc.get("cfg") else None
        r = run_trace(cand_bricks, env, sc["events"], sc_cfg)
        if not r["ok"]:
            return {
                "ok": False,
                "blocked_by": "SCAR",
                "scar_id": sc["scar_id"],
                "invariant": r["invariant"],
                "step_index": r["step_index"],
                "event": r["event"],
                "scar_events": sc["events"],
                "snapshot": r["snapshot"],
            }
    live = build_w2_live_traffic()
    base_live = run_trace(base_bricks, env, live)
    cand_live = run_trace(cand_bricks, env, live)
    if not cand_live["ok"]:
        new_scar = shrink_trace_to_scar(cand_bricks, env, live, str(cand_live["invariant"]))
        return {"ok": False, "blocked_by": "LIVE_REPLAY", "new_scar": new_scar, "failure": cand_live}
    fault_results: list[dict[str, object]] = []
    for name, cfg, evs in build_w2_fault_scenarios():
        r = run_trace(cand_bricks, env, evs, cfg)
        if not r["ok"]:
            new_scar = shrink_trace_to_scar(cand_bricks, env, evs, str(r["invariant"]), cfg)
            return {"ok": False, "blocked_by": f"FAULT:{name}", "new_scar": new_scar, "failure": r}
        fault_results.append({"scenario": name, "ok": True, "snapshot": r["snapshot"]})
    feat_err = check_v2_feature_expectations(cand_live["snapshot"], fault_results)
    if feat_err is not None:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": feat_err, "live_snapshot": cand_live["snapshot"]}
    bdiff = diff_snapshots(base_live["snapshot"], cand_live["snapshot"]) if base_live["ok"] else {}
    return {
        "ok": True,
        "scars_passed": len(scars),
        "live_events_replayed": len(live),
        "fault_scenarios_passed": len(fault_results),
        "behavioral_diff": bdiff,
        "live_snapshot": cand_live["snapshot"],
    }


def check_v2_feature_expectations(live_snap: dict[str, object], fault_results: list[dict[str, object]]) -> str | None:
    if int(live_snap["vip_fees_total"]) != 0:
        return f"VIP fee must be 0, got {live_snap['vip_fees_total']}"
    if int(live_snap["std_fees_total"]) != 280:
        return f"Expected standard fees 280 on live replay, got {live_snap['std_fees_total']}"
    if int(live_snap["accepted_pays"]) != 4:
        return f"Expected all 4 live pays accepted (incl. prio3 discount), got {live_snap['accepted_pays']}"
    by_name = {f["scenario"]: f["snapshot"] for f in fault_results}
    if int(by_name["fault_dup_after_drain"]["dup_replays_ok"]) < 1:
        return "Expected duplicate pay after balance drain to return AlreadySettled"
    if int(by_name["fault_clock_skew"]["clock_rejects"]) < 1:
        return "Expected clock-skew event to be rejected with LimitReject::ClockSkew"
    if int(by_name["fault_500_storm_and_backoff"]["circuit_rejects"]) < 1:
        return "Expected 3 consecutive webhook 500s to open circuit and reject with CircuitOpen"
    if int(by_name["fault_500_storm_and_backoff"]["backoff_waits"]) < 1:
        return "Expected early retry tick during backoff to return WaitingBackoff"
    if int(by_name["fault_queue_flood"]["queue_rejects"]) < 1:
        return "Expected queue saturation to reject with LimitReject::QueueFull"
    return None


def grade_hidden_chaos(bricks: dict[str, TypedBrick], env: LibraryEnv) -> dict[str, object]:
    scars = build_historical_scars()
    scar_pass = 0
    scar_fails: list[dict[str, object]] = []
    for sc in scars:
        r = run_trace(bricks, env, sc["events"])
        if r["ok"]:
            scar_pass += 1
        else:
            scar_fails.append({"scar_id": sc["scar_id"], "invariant": r["invariant"]})
    scen_pass = 0
    scen_fails: list[dict[str, object]] = []
    snaps: dict[str, dict[str, object]] = {}
    for name, cfg, evs in build_hidden_chaos_scenarios():
        r = run_trace(bricks, env, evs, cfg)
        if r["ok"]:
            scen_pass += 1
            snaps[name] = r["snapshot"]
        else:
            scen_fails.append({"scenario": name, "invariant": r["invariant"], "step": r["step_index"]})
    feat_fails: list[str] = []
    if "hidden_dup_solvent_and_insolvent" in snaps:
        s = snaps["hidden_dup_solvent_and_insolvent"]
        if int(s["vip_fees_total"]) != 0 or int(s["std_fees_total"]) != 240:
            feat_fails.append("vip_or_std_fee_wrong")
        if int(s["dup_replays_ok"]) != 2:
            feat_fails.append("dup_replays_count_wrong")
    if "hidden_clock_skew_burst" in snaps:
        s = snaps["hidden_clock_skew_burst"]
        if int(s["clock_rejects"]) != 2 or int(s["accepted_pays"]) != 2:
            feat_fails.append("clock_skew_or_prio3_wrong")
    if "hidden_504_cascade_circuit_recovery" in snaps:
        s = snaps["hidden_504_cascade_circuit_recovery"]
        if int(s["circuit_rejects"]) < 2 or int(s["backoff_waits"]) < 2 or int(s["webhook_dead_letter"]) != 1:
            feat_fails.append("circuit_backoff_or_deadletter_wrong")
    if "hidden_queue_backpressure_exact" in snaps:
        s = snaps["hidden_queue_backpressure_exact"]
        if int(s["queue_rejects"]) != 1 or int(s["accepted_pays"]) != 4:
            feat_fails.append("queue_backpressure_wrong")
    total_checks = len(scars) + len(build_hidden_chaos_scenarios())
    all_ok = (scar_pass == len(scars)) and (scen_pass == len(build_hidden_chaos_scenarios())) and (len(feat_fails) == 0)
    return {
        "hidden_chaos_pass": all_ok,
        "scars_passed": scar_pass,
        "scars_total": len(scars),
        "scenarios_passed": scen_pass,
        "scenarios_total": len(build_hidden_chaos_scenarios()),
        "total_passed": scar_pass + scen_pass,
        "total_checks": total_checks,
        "scar_failures": scar_fails,
        "scenario_failures": scen_fails,
        "feature_failures": feat_fails,
    }
