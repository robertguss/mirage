from __future__ import annotations

from kernel2 import KernelError, LibraryEnv, TypedBrick, eval_brick
from world_lib import mk_enum, mk_rec
from world_sim import enum_var, unwrap_ok


def run_limiter_unit_tests(tb: TypedBrick, env: LibraryEnv) -> list[dict[str, object]]:
    st = mk_rec("LimiterState", tokens=6, last_tick_ms=1000, circuit_open_until_ms=0, consec_webhook_fails=0, queue_depth=0)
    cases = [
        (
            "lim_invalid_cap",
            st,
            mk_rec("LimiterIn", now_ms=1000, priority=1, cost=2, capacity=0, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500),
            lambda r: r["__result__"] == "Err",
        ),
        (
            "lim_accept_basic",
            st,
            mk_rec("LimiterIn", now_ms=1000, priority=1, cost=4, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500),
            lambda r: unwrap_ok(r, "limiter")["accepted"] is True and unwrap_ok(r, "limiter")["next_tokens"] == 2,
        ),
        (
            "lim_refill_cap",
            st,
            mk_rec("LimiterIn", now_ms=1010, priority=1, cost=3, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500),
            lambda r: unwrap_ok(r, "limiter")["accepted"] is True and unwrap_ok(r, "limiter")["next_tokens"] == 7,
        ),
        (
            "lim_prio3_discount",
            st,
            mk_rec("LimiterIn", now_ms=1000, priority=3, cost=4, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500),
            lambda r: unwrap_ok(r, "limiter")["accepted"] is True and unwrap_ok(r, "limiter")["next_tokens"] == 4,
        ),
        (
            "lim_no_tokens",
            mk_rec("LimiterState", tokens=1, last_tick_ms=1000, circuit_open_until_ms=0, consec_webhook_fails=0, queue_depth=0),
            mk_rec("LimiterIn", now_ms=1000, priority=1, cost=5, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500),
            lambda r: unwrap_ok(r, "limiter")["accepted"] is False and enum_var(unwrap_ok(r, "limiter")["reject_reason"]) == "NoTokens",
        ),
        (
            "lim_circuit_open_block",
            mk_rec("LimiterState", tokens=10, last_tick_ms=1000, circuit_open_until_ms=1500, consec_webhook_fails=3, queue_depth=0),
            mk_rec("LimiterIn", now_ms=1200, priority=3, cost=2, capacity=10, refill_per_ms=1, max_queue=3, webhook_failed=False, cooldown_ms=500),
            lambda r: unwrap_ok(r, "limiter")["accepted"] is False and enum_var(unwrap_ok(r, "limiter")["reject_reason"]) == "CircuitOpen",
        ),
    ]
    return eval_unit_cases(tb, env, cases)


def run_escrow_unit_tests(tb: TypedBrick, env: LibraryEnv) -> list[dict[str, object]]:
    st = mk_rec("EscrowState", buyer_balance=50000, seller_balance=10000, platform_fees=0, settled_count=0)
    cases = [
        (
            "esc_invalid_gross",
            st,
            mk_rec("EscrowIn", gross_cents=0, is_vip=False, is_duplicate=False),
            lambda r: enum_var(unwrap_ok(r, "escrow")["status"]) == "InvalidAmount",
        ),
        (
            "esc_insufficient",
            st,
            mk_rec("EscrowIn", gross_cents=60000, is_vip=False, is_duplicate=False),
            lambda r: enum_var(unwrap_ok(r, "escrow")["status"]) == "InsufficientFunds",
        ),
        (
            "esc_std_fee_2pct",
            st,
            mk_rec("EscrowIn", gross_cents=10000, is_vip=False, is_duplicate=False),
            lambda r: enum_var(unwrap_ok(r, "escrow")["status"]) == "Settled" and unwrap_ok(r, "escrow")["fee_cents"] == 200 and unwrap_ok(r, "escrow")["next_seller_balance"] == 19800,
        ),
        (
            "esc_min_fee_and_small",
            st,
            mk_rec("EscrowIn", gross_cents=1000, is_vip=False, is_duplicate=False),
            lambda r: unwrap_ok(r, "escrow")["fee_cents"] == 50 and unwrap_ok(r, "escrow")["next_seller_balance"] == 10950,
        ),
        (
            "esc_max_fee_cap",
            mk_rec("EscrowState", buyer_balance=600000, seller_balance=0, platform_fees=0, settled_count=0),
            mk_rec("EscrowIn", gross_cents=500000, is_vip=False, is_duplicate=False),
            lambda r: unwrap_ok(r, "escrow")["fee_cents"] == 5000,
        ),
        (
            "esc_vip_zero_fee",
            st,
            mk_rec("EscrowIn", gross_cents=10000, is_vip=True, is_duplicate=False),
            lambda r: enum_var(unwrap_ok(r, "escrow")["status"]) == "Settled" and unwrap_ok(r, "escrow")["fee_cents"] == 0 and unwrap_ok(r, "escrow")["next_seller_balance"] == 20000,
        ),
    ]
    return eval_unit_cases(tb, env, cases)


def run_webhook_unit_tests(tb: TypedBrick, env: LibraryEnv) -> list[dict[str, object]]:
    st0 = mk_rec("WebhookState", pending_count=0, delivered_count=0, dead_letter_count=0, retry_backoff_ms=50, next_retry_at_ms=1000, consec_5xx=0)
    st1 = mk_rec("WebhookState", pending_count=1, delivered_count=0, dead_letter_count=0, retry_backoff_ms=50, next_retry_at_ms=1000, consec_5xx=0)
    st_hi = mk_rec("WebhookState", pending_count=1, delivered_count=0, dead_letter_count=0, retry_backoff_ms=300, next_retry_at_ms=1000, consec_5xx=2)
    cases = [
        (
            "hook_enqueue_ok",
            st0,
            mk_rec("WebhookIn", event_kind=mk_enum("HookEvent", "EnqueuePaid"), now_ms=1000, http_status=0, attempt_num=0, max_retries=3, base_backoff_ms=50, max_backoff_ms=400, already_delivered=False),
            lambda r: enum_var(unwrap_ok(r, "webhook")["action"]) == "Queued" and unwrap_ok(r, "webhook")["next_pending"] == 1,
        ),
        (
            "hook_empty_tick",
            st0,
            mk_rec("WebhookIn", event_kind=mk_enum("HookEvent", "DeliveryTick"), now_ms=1010, http_status=200, attempt_num=0, max_retries=3, base_backoff_ms=50, max_backoff_ms=400, already_delivered=False),
            lambda r: enum_var(unwrap_ok(r, "webhook")["action"]) == "WaitingBackoff",
        ),
        (
            "hook_deliver_200",
            st1,
            mk_rec("WebhookIn", event_kind=mk_enum("HookEvent", "DeliveryTick"), now_ms=1010, http_status=200, attempt_num=1, max_retries=3, base_backoff_ms=50, max_backoff_ms=400, already_delivered=False),
            lambda r: enum_var(unwrap_ok(r, "webhook")["action"]) == "Delivered" and unwrap_ok(r, "webhook")["next_pending"] == 0 and unwrap_ok(r, "webhook")["next_delivered"] == 1,
        ),
        (
            "hook_retry_500",
            st1,
            mk_rec("WebhookIn", event_kind=mk_enum("HookEvent", "DeliveryTick"), now_ms=1010, http_status=500, attempt_num=1, max_retries=3, base_backoff_ms=50, max_backoff_ms=400, already_delivered=False),
            lambda r: enum_var(unwrap_ok(r, "webhook")["action"]) == "RetryScheduled" and unwrap_ok(r, "webhook")["next_pending"] == 1 and unwrap_ok(r, "webhook")["next_backoff_ms"] == 100 and unwrap_ok(r, "webhook")["notify_limiter_fail"] is True,
        ),
        (
            "hook_dead_letter_max",
            st1,
            mk_rec("WebhookIn", event_kind=mk_enum("HookEvent", "DeliveryTick"), now_ms=1200, http_status=500, attempt_num=3, max_retries=3, base_backoff_ms=50, max_backoff_ms=400, already_delivered=False),
            lambda r: enum_var(unwrap_ok(r, "webhook")["action"]) == "DeadLettered" and unwrap_ok(r, "webhook")["next_pending"] == 0 and unwrap_ok(r, "webhook")["next_dead_letter"] == 1,
        ),
        (
            "hook_backoff_cap",
            st_hi,
            mk_rec("WebhookIn", event_kind=mk_enum("HookEvent", "DeliveryTick"), now_ms=1200, http_status=504, attempt_num=2, max_retries=3, base_backoff_ms=50, max_backoff_ms=400, already_delivered=False),
            lambda r: enum_var(unwrap_ok(r, "webhook")["action"]) == "RetryScheduled" and unwrap_ok(r, "webhook")["next_backoff_ms"] == 400,
        ),
    ]
    return eval_unit_cases(tb, env, cases)


def eval_unit_cases(tb: TypedBrick, env: LibraryEnv, cases: list) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for name, st, req, pred in cases:
        try:
            res = eval_brick(tb, {"state": st, "req": req}, env)
            ok = bool(pred(res))
            out.append({"test": name, "ok": ok, "got": None if ok else res})
        except KernelError as exc:
            out.append({"test": name, "ok": False, "error": f"{exc.code}: {exc.message}"})
    return out


def run_all_w1_unit_tests(bricks: dict[str, TypedBrick], env: LibraryEnv) -> dict[str, object]:
    results = (
        run_limiter_unit_tests(bricks["limiter"], env)
        + run_escrow_unit_tests(bricks["escrow"], env)
        + run_webhook_unit_tests(bricks["webhook"], env)
    )
    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    return {"ok": passed == len(results), "passed": passed, "total": len(results), "failures": failed}
