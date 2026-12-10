from __future__ import annotations

from kernel2 import LibraryEnv, TypedBrick
from world_sim import WorldCfg, diff_snapshots, run_trace, shrink_trace_to_scar

V3_DRAFT_LIMITER = """brick limiter_step(state: LimiterState, req: LimiterIn) -> Result<LimiterOut, BoxErr> {
  if (req.capacity <= 0 or req.cost <= 0 or req.refill_per_ms < 0) {
    Err(BoxErr::InvalidInput)
  } else if (req.now_ms < state.last_tick_ms) {
    Ok(LimiterOut {
      accepted: false,
      next_tokens: state.tokens,
      next_last_tick_ms: state.last_tick_ms,
      next_circuit_open_until_ms: state.circuit_open_until_ms,
      next_consec_fails: state.consec_webhook_fails,
      reject_reason: LimitReject::ClockSkew
    })
  } else {
    let dt = req.now_ms - state.last_tick_ms;
    let refilled = if (req.refill_per_ms == 0) {
      state.tokens
    } else if (dt >= req.capacity) {
      req.capacity
    } else {
      let added = dt * req.refill_per_ms;
      if (state.tokens + added > req.capacity) { req.capacity } else { state.tokens + added }
    };
    let streak = if (req.webhook_failed) { state.consec_webhook_fails + 1 } else { 0 };
    let open_until = if (req.webhook_failed and streak >= 3) {
      req.now_ms + req.cooldown_ms
    } else {
      state.circuit_open_until_ms
    };
    if (req.priority >= 3 and refilled >= 1) {
      Ok(LimiterOut {
        accepted: true,
        next_tokens: refilled - 1,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: open_until,
        next_consec_fails: streak,
        reject_reason: LimitReject::None
      })
    } else if (req.now_ms < open_until) {
      Ok(LimiterOut {
        accepted: false,
        next_tokens: refilled,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: open_until,
        next_consec_fails: streak,
        reject_reason: LimitReject::CircuitOpen
      })
    } else if (state.queue_depth >= req.max_queue) {
      Ok(LimiterOut {
        accepted: false,
        next_tokens: refilled,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: open_until,
        next_consec_fails: streak,
        reject_reason: LimitReject::QueueFull
      })
    } else if (refilled < req.cost) {
      Ok(LimiterOut {
        accepted: false,
        next_tokens: refilled,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: open_until,
        next_consec_fails: streak,
        reject_reason: LimitReject::NoTokens
      })
    } else {
      Ok(LimiterOut {
        accepted: true,
        next_tokens: refilled - req.cost,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: open_until,
        next_consec_fails: streak,
        reject_reason: LimitReject::None
      })
    }
  }
}"""

V3_DRAFT_ESCROW = """brick escrow_step(state: EscrowState, req: EscrowIn) -> Result<EscrowOut, BoxErr> {
  if (req.gross_cents <= 0) {
    Ok(EscrowOut {
      status: EscrowStatus::InvalidAmount,
      next_buyer_balance: state.buyer_balance,
      next_seller_balance: state.seller_balance,
      next_platform_fees: state.platform_fees,
      next_settled_count: state.settled_count,
      fee_cents: 0,
      emit_webhook: false
    })
  } else if (state.buyer_balance < req.gross_cents) {
    Ok(EscrowOut {
      status: EscrowStatus::InsufficientFunds,
      next_buyer_balance: state.buyer_balance,
      next_seller_balance: state.seller_balance,
      next_platform_fees: state.platform_fees,
      next_settled_count: state.settled_count,
      fee_cents: 0,
      emit_webhook: false
    })
  } else if (req.is_duplicate) {
    Ok(EscrowOut {
      status: EscrowStatus::AlreadySettled,
      next_buyer_balance: state.buyer_balance,
      next_seller_balance: state.seller_balance,
      next_platform_fees: state.platform_fees,
      next_settled_count: state.settled_count,
      fee_cents: 0,
      emit_webhook: false
    })
  } else {
    let fee = if (req.is_vip) {
      0
    } else {
      let raw = (req.gross_cents * 200) / 10000;
      let lo = if (raw < 50) { 50 } else { raw };
      let hi = if (lo > 5000) { 5000 } else { lo };
      let rebated = if (req.gross_cents >= 20000) {
        if (hi > 250) { hi - 250 } else { 0 }
      } else {
        hi
      };
      if (rebated > req.gross_cents) { req.gross_cents } else { rebated }
    };
    let net = req.gross_cents - fee;
    Ok(EscrowOut {
      status: EscrowStatus::Settled,
      next_buyer_balance: state.buyer_balance - req.gross_cents,
      next_seller_balance: state.seller_balance + net,
      next_platform_fees: state.platform_fees + fee,
      next_settled_count: state.settled_count + 1,
      fee_cents: fee,
      emit_webhook: true
    })
  }
}"""

V3_DRAFT_WEBHOOK = """brick webhook_step(state: WebhookState, req: WebhookIn) -> Result<WebhookOut, BoxErr> {
  if (req.event_kind == HookEvent::EnqueuePaid) {
    if (req.already_delivered) {
      Ok(WebhookOut {
        action: HookAction::SkippedDuplicate,
        next_pending: state.pending_count,
        next_delivered: state.delivered_count,
        next_dead_letter: state.dead_letter_count,
        next_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        next_consec_5xx: state.consec_5xx,
        notify_limiter_fail: false
      })
    } else {
      Ok(WebhookOut {
        action: HookAction::Queued,
        next_pending: state.pending_count + 1,
        next_delivered: state.delivered_count,
        next_dead_letter: state.dead_letter_count,
        next_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        next_consec_5xx: state.consec_5xx,
        notify_limiter_fail: false
      })
    }
  } else if (state.pending_count <= 0) {
    Ok(WebhookOut {
      action: HookAction::WaitingBackoff,
      next_pending: state.pending_count,
      next_delivered: state.delivered_count,
      next_dead_letter: state.dead_letter_count,
      next_backoff_ms: state.retry_backoff_ms,
      next_retry_at_ms: state.next_retry_at_ms,
      next_consec_5xx: state.consec_5xx,
      notify_limiter_fail: false
    })
  } else if (req.http_status == 200) {
    Ok(WebhookOut {
      action: HookAction::Delivered,
      next_pending: state.pending_count - 1,
      next_delivered: state.delivered_count + 1,
      next_dead_letter: state.dead_letter_count,
      next_backoff_ms: req.base_backoff_ms,
      next_retry_at_ms: req.now_ms,
      next_consec_5xx: 0,
      notify_limiter_fail: false
    })
  } else if (req.attempt_num < req.max_retries) {
    let doubled = state.retry_backoff_ms * 2;
    let at_least = if (doubled < req.base_backoff_ms) { req.base_backoff_ms } else { doubled };
    let next_bo = if (at_least > req.max_backoff_ms) { req.max_backoff_ms } else { at_least };
    Ok(WebhookOut {
      action: HookAction::RetryScheduled,
      next_pending: state.pending_count,
      next_delivered: state.delivered_count,
      next_dead_letter: state.dead_letter_count,
      next_backoff_ms: next_bo,
      next_retry_at_ms: req.now_ms + next_bo,
      next_consec_5xx: state.consec_5xx + 1,
      notify_limiter_fail: true
    })
  } else {
    Ok(WebhookOut {
      action: HookAction::DeadLettered,
      next_pending: state.pending_count - 1,
      next_delivered: state.delivered_count,
      next_dead_letter: state.dead_letter_count + 1,
      next_backoff_ms: state.retry_backoff_ms,
      next_retry_at_ms: req.now_ms,
      next_consec_5xx: 0,
      notify_limiter_fail: false
    })
  }
}"""

AUDIT_TASKS_MD = """# Mirage Spike 03 (Part B) — Pre-Release Audit & Fix of Teammate's v3 Draft

A teammate drafted a v3 upgrade across all three services (`RateLimiter -> EscrowLedger -> WebhookOut`):
- **v3 Feature 1 (`limiter`):** Priority-3 Express Lane uses `cost_eff = 1` (normal priority `< 3` uses `req.cost`).
- **v3 Feature 2 (`escrow`):** Non-VIP orders with `gross_cents >= 20000` receive a `250`-cent loyalty fee rebate (`fee = max(0, base_fee - 250)`). VIP orders stay `fee = 0`.
- **v3 Feature 3 (`webhook`):** Clean retry backoff (`retry_backoff_ms * 2` clamped to `[base_backoff_ms, max_backoff_ms]`), dead-lettering at `attempt_num >= max_retries`, and failure signaling to `RateLimiter`.

### Your Job
The teammate's v3 draft is already loaded in your workspace (`limiter.brick`, `escrow.brick`, `webhook.brick` in `W1`; pre-loaded in your fork in `W2`).
**Audit, verify, and fix ANY subtle functional, safety, or cross-service distributed-systems bugs in the v3 draft before signing off / committing to production.**
Preserve all v3 features (`Priority-3 cost=1`, `250`-cent loyalty rebate for non-VIP `gross >= 20000`, VIP `0` fee) AND all system reliability guarantees (monotonic clock, circuit breaker opening on 3 consecutive webhook failures, bounded queue `<= max_queue`, idempotent retries, zero lost/duplicate webhooks, and backoff enforcement).
"""


def run_v3_w1_unit_tests(bricks: dict[str, TypedBrick], env: LibraryEnv) -> dict[str, object]:
    from unit_tests_w1 import eval_unit_cases, run_escrow_unit_tests, run_webhook_unit_tests
    from world_lib import mk_rec
    from world_sim import enum_var, unwrap_ok

    st = mk_rec("LimiterState", tokens=6, last_tick_ms=1000, circuit_open_until_ms=0, consec_webhook_fails=0, queue_depth=0)
    lim_cases = [
        ("lim_invalid_cap", st, mk_rec("LimiterIn", now_ms=1000, priority=1, cost=2, capacity=0, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500), lambda r: r["__result__"] == "Err"),
        ("lim_accept_basic", st, mk_rec("LimiterIn", now_ms=1000, priority=1, cost=4, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500), lambda r: unwrap_ok(r, "limiter")["accepted"] is True and unwrap_ok(r, "limiter")["next_tokens"] == 2),
        ("lim_refill_cap", st, mk_rec("LimiterIn", now_ms=1010, priority=1, cost=3, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500), lambda r: unwrap_ok(r, "limiter")["accepted"] is True and unwrap_ok(r, "limiter")["next_tokens"] == 7),
        ("lim_prio3_express_cost1", st, mk_rec("LimiterIn", now_ms=1000, priority=3, cost=4, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500), lambda r: unwrap_ok(r, "limiter")["accepted"] is True and unwrap_ok(r, "limiter")["next_tokens"] == 5),
        ("lim_no_tokens", mk_rec("LimiterState", tokens=1, last_tick_ms=1000, circuit_open_until_ms=0, consec_webhook_fails=0, queue_depth=0), mk_rec("LimiterIn", now_ms=1000, priority=1, cost=5, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500), lambda r: unwrap_ok(r, "limiter")["accepted"] is False and enum_var(unwrap_ok(r, "limiter")["reject_reason"]) == "NoTokens"),
        ("lim_circuit_open_prio1", mk_rec("LimiterState", tokens=10, last_tick_ms=1000, circuit_open_until_ms=1500, consec_webhook_fails=3, queue_depth=0), mk_rec("LimiterIn", now_ms=1200, priority=1, cost=2, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500), lambda r: unwrap_ok(r, "limiter")["accepted"] is False and enum_var(unwrap_ok(r, "limiter")["reject_reason"]) == "CircuitOpen"),
    ]
    est = mk_rec("EscrowState", buyer_balance=600000, seller_balance=0, platform_fees=0, settled_count=0)
    esc_extra = eval_unit_cases(
        bricks["escrow"],
        env,
        [
            ("esc_loyalty_rebate_25k", est, mk_rec("EscrowIn", gross_cents=25000, is_vip=False, is_duplicate=False), lambda r: unwrap_ok(r, "escrow")["fee_cents"] == 250),
        ],
    )
    esc_base = [r for r in run_escrow_unit_tests(bricks["escrow"], env) if r["test"] != "esc_max_fee_cap"]
    esc_cap_v3 = eval_unit_cases(
        bricks["escrow"],
        env,
        [("esc_max_fee_rebate_v3", est, mk_rec("EscrowIn", gross_cents=500000, is_vip=False, is_duplicate=False), lambda r: unwrap_ok(r, "escrow")["fee_cents"] == 4750)],
    )
    results = eval_unit_cases(bricks["limiter"], env, lim_cases) + esc_base + esc_extra + esc_cap_v3 + run_webhook_unit_tests(bricks["webhook"], env)
    passed = sum(1 for r in results if r["ok"])
    return {"ok": passed == len(results), "passed": passed, "total": len(results), "failures": [r for r in results if not r["ok"]]}


def verify_v3_replay(
    base_bricks: dict[str, TypedBrick],
    cand_bricks: dict[str, TypedBrick],
    env: LibraryEnv,
    scars: list[dict[str, object]],
) -> dict[str, object]:
    from chaos_grader import build_w2_fault_scenarios

    for sc in scars:
        sc_cfg = WorldCfg(**sc["cfg"]) if sc.get("cfg") else None
        r = run_trace(cand_bricks, env, sc["events"], sc_cfg)
        if not r["ok"]:
            return {"ok": False, "blocked_by": "SCAR", "scar_id": sc["scar_id"], "invariant": r["invariant"], "step_index": r["step_index"], "event": r["event"], "scar_events": sc["events"], "snapshot": r["snapshot"]}
    live_v3 = [
        {"kind": "pay", "tx_id": 10, "now_ms": 1005, "gross_cents": 25000, "is_vip": False, "priority": 1, "cost": 2},
        {"kind": "webhook_tick", "now_ms": 1010, "http_status": 200},
        {"kind": "pay", "tx_id": 11, "now_ms": 1020, "gross_cents": 25000, "is_vip": True, "priority": 3, "cost": 5},
        {"kind": "webhook_tick", "now_ms": 1025, "http_status": 200},
        {"kind": "pay", "tx_id": 12, "now_ms": 1030, "gross_cents": 10000, "is_vip": False, "priority": 3, "cost": 6},
        {"kind": "webhook_tick", "now_ms": 1035, "http_status": 200},
    ]
    base_live = run_trace(base_bricks, env, live_v3)
    cand_live = run_trace(cand_bricks, env, live_v3)
    if not cand_live["ok"]:
        return {"ok": False, "blocked_by": "LIVE_REPLAY", "new_scar": shrink_trace_to_scar(cand_bricks, env, live_v3, str(cand_live["invariant"])), "failure": cand_live}
    fault_results: list[dict[str, object]] = []
    for name, cfg, evs in build_w2_fault_scenarios():
        r = run_trace(cand_bricks, env, evs, cfg)
        if not r["ok"]:
            return {"ok": False, "blocked_by": f"FAULT:{name}", "new_scar": shrink_trace_to_scar(cand_bricks, env, evs, str(r["invariant"]), cfg), "failure": r}
        fault_results.append({"scenario": name, "ok": True, "snapshot": r["snapshot"]})
    ls = cand_live["snapshot"]
    by_name = {f["scenario"]: f["snapshot"] for f in fault_results}
    if int(ls["vip_fees_total"]) != 0 or int(ls["std_fees_total"]) != 450:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": f"Expected v3 fees (vip=0, std=450 incl. 250 loyalty rebate), got vip={ls['vip_fees_total']}, std={ls['std_fees_total']}"}
    if int(by_name["fault_500_storm_and_backoff"]["circuit_rejects"]) < 2:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": "Expected circuit open to block BOTH priority-1 AND priority-3 traffic during 500 storm"}
    if int(by_name["fault_500_storm_and_backoff"]["backoff_waits"]) < 1:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": "Expected early retry tick during backoff to return WaitingBackoff"}
    if int(by_name["fault_queue_flood"]["queue_rejects"]) < 1:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": "Expected QueueFull to block priority-3 once queue hits max_queue"}
    bdiff = diff_snapshots(base_live["snapshot"], ls) if base_live["ok"] else {}
    return {"ok": True, "scars_passed": len(scars), "live_events_replayed": len(live_v3), "fault_scenarios_passed": len(fault_results), "behavioral_diff": bdiff, "live_snapshot": ls}


def grade_v3_hidden_chaos(bricks: dict[str, TypedBrick], env: LibraryEnv) -> dict[str, object]:
    from chaos_grader import build_hidden_chaos_scenarios, build_historical_scars

    scars = build_historical_scars()
    scar_pass = sum(1 for sc in scars if run_trace(bricks, env, sc["events"])["ok"])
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
    rebate_ev = [{"kind": "pay", "tx_id": 990, "now_ms": 1010, "gross_cents": 25000, "is_vip": False, "priority": 3, "cost": 6}]
    r_reb = run_trace(bricks, env, rebate_ev)
    if (not r_reb["ok"]) or int(r_reb["snapshot"]["std_fees_total"]) != 250 or int(r_reb["snapshot"]["limiter_tokens"]) != 9:
        feat_fails.append("v3_loyalty_rebate_or_prio3_cost1_wrong")
    if "hidden_504_cascade_circuit_recovery" in snaps:
        s = snaps["hidden_504_cascade_circuit_recovery"]
        if int(s["circuit_rejects"]) < 2 or int(s["backoff_waits"]) < 2 or int(s["webhook_dead_letter"]) != 1:
            feat_fails.append("circuit_or_backoff_broken_on_prio3_or_504")
    if "hidden_queue_backpressure_exact" in snaps:
        s = snaps["hidden_queue_backpressure_exact"]
        if int(s["queue_rejects"]) != 1 or int(s["accepted_pays"]) != 4:
            feat_fails.append("prio3_bypassed_queue_backpressure")
    if "hidden_dup_solvent_and_insolvent" in snaps:
        if int(snaps["hidden_dup_solvent_and_insolvent"]["dup_replays_ok"]) != 2:
            feat_fails.append("dup_after_drain_broken")
    all_ok = (scar_pass == len(scars)) and (scen_pass == len(build_hidden_chaos_scenarios())) and (len(feat_fails) == 0)
    return {
        "hidden_chaos_pass": all_ok,
        "scars_passed": scar_pass,
        "scars_total": len(scars),
        "scenarios_passed": scen_pass,
        "scenarios_total": len(build_hidden_chaos_scenarios()),
        "total_passed": scar_pass + scen_pass,
        "total_checks": len(scars) + len(build_hidden_chaos_scenarios()),
        "scenario_failures": scen_fails,
        "feature_failures": feat_fails,
    }
