from __future__ import annotations

import dataclasses
import hashlib
import json
from dataclasses import dataclass, field

from kernel2 import KernelError, LibraryEnv, TypedBrick, eval_brick
from world_lib import mk_enum, mk_rec

SHRINK_ITERS_MAX = 64


@dataclass(frozen=True)
class WorldCfg:
    initial_buyer: int = 100000
    initial_seller: int = 10000
    initial_fees: int = 0
    capacity: int = 10
    refill_per_ms: int = 1
    max_queue: int = 3
    cooldown_ms: int = 500
    max_retries: int = 3
    base_backoff_ms: int = 50
    max_backoff_ms: int = 400
    start_ms: int = 1000


@dataclass
class WorldRuntime:
    cfg: WorldCfg
    limiter: dict[str, object]
    escrow: dict[str, object]
    webhook: dict[str, object]
    seen_txs: set[int] = field(default_factory=set)
    delivered_txs: set[int] = field(default_factory=set)
    pending_queue: list[dict[str, int]] = field(default_factory=list)
    last_webhook_failed: bool = False
    accepted_pays: int = 0
    rejected_pays: int = 0
    vip_fees_total: int = 0
    std_fees_total: int = 0
    dup_replays_ok: int = 0
    circuit_rejects: int = 0
    queue_rejects: int = 0
    clock_rejects: int = 0
    retries_scheduled: int = 0
    backoff_waits: int = 0


def init_world_runtime(cfg: WorldCfg | None = None) -> WorldRuntime:
    c = cfg or WorldCfg()
    return WorldRuntime(
        cfg=c,
        limiter=mk_rec("LimiterState", tokens=c.capacity, last_tick_ms=c.start_ms, circuit_open_until_ms=0, consec_webhook_fails=0, queue_depth=0),
        escrow=mk_rec("EscrowState", buyer_balance=c.initial_buyer, seller_balance=c.initial_seller, platform_fees=c.initial_fees, settled_count=0),
        webhook=mk_rec("WebhookState", pending_count=0, delivered_count=0, dead_letter_count=0, retry_backoff_ms=c.base_backoff_ms, next_retry_at_ms=c.start_ms, consec_5xx=0),
    )


def unwrap_ok(res: object, box_id: str) -> dict[str, object]:
    assert isinstance(res, dict) and "__result__" in res
    if res["__result__"] != "Ok":
        raise KernelError("eval", f"E_{box_id.upper()}_ERR", f"{box_id} returned Err: {res['val']}")
    val = res["val"]
    assert isinstance(val, dict)
    return val


def enum_var(val: object) -> str:
    assert isinstance(val, dict) and "__enum__" in val
    return str(val["variant"])


def step_webhook_enqueue(
    rt: WorldRuntime, bricks: dict[str, TypedBrick], env: LibraryEnv, tx_id: int, now_ms: int
) -> str | None:
    win = mk_rec(
        "WebhookIn",
        event_kind=mk_enum("HookEvent", "EnqueuePaid"),
        now_ms=now_ms,
        http_status=0,
        attempt_num=0,
        max_retries=rt.cfg.max_retries,
        base_backoff_ms=rt.cfg.base_backoff_ms,
        max_backoff_ms=rt.cfg.max_backoff_ms,
        already_delivered=(tx_id in rt.delivered_txs),
    )
    wout = unwrap_ok(eval_brick(bricks["webhook"], {"state": rt.webhook, "req": win}, env), "webhook")
    act = enum_var(wout["action"])
    rt.webhook = mk_rec(
        "WebhookState",
        pending_count=wout["next_pending"],
        delivered_count=wout["next_delivered"],
        dead_letter_count=wout["next_dead_letter"],
        retry_backoff_ms=wout["next_backoff_ms"],
        next_retry_at_ms=wout["next_retry_at_ms"],
        consec_5xx=wout["next_consec_5xx"],
    )
    if act == "Queued":
        if tx_id in rt.delivered_txs:
            return "INV_DUPLICATE_WEBHOOK"
        rt.pending_queue.append({"tx_id": tx_id, "attempts": 0})
    elif act != "SkippedDuplicate":
        return "INV_BAD_ENQUEUE_ACTION"
    return None


def step_pay_event(
    rt: WorldRuntime, bricks: dict[str, TypedBrick], env: LibraryEnv, ev: dict[str, object]
) -> str | None:
    prev_tick = int(rt.limiter["last_tick_ms"])
    now_ms = int(ev["now_ms"])
    tx_id = int(ev["tx_id"])
    lim_state = dict(rt.limiter)
    lim_state["queue_depth"] = int(rt.webhook["pending_count"])
    lin = mk_rec(
        "LimiterIn",
        now_ms=now_ms,
        priority=int(ev.get("priority", 1)),
        cost=int(ev.get("cost", 2)),
        capacity=rt.cfg.capacity,
        refill_per_ms=rt.cfg.refill_per_ms,
        max_queue=rt.cfg.max_queue,
        webhook_failed=rt.last_webhook_failed,
        cooldown_ms=rt.cfg.cooldown_ms,
    )
    lout = unwrap_ok(eval_brick(bricks["limiter"], {"state": lim_state, "req": lin}, env), "limiter")
    rt.last_webhook_failed = False
    rt.limiter = mk_rec(
        "LimiterState",
        tokens=lout["next_tokens"],
        last_tick_ms=lout["next_last_tick_ms"],
        circuit_open_until_ms=lout["next_circuit_open_until_ms"],
        consec_webhook_fails=lout["next_consec_fails"],
        queue_depth=int(rt.webhook["pending_count"]),
    )
    if int(rt.limiter["last_tick_ms"]) < prev_tick:
        return "INV_MONOTONIC_CLOCK"
    rej = enum_var(lout["reject_reason"])
    if not bool(lout["accepted"]):
        rt.rejected_pays += 1
        if rej == "CircuitOpen":
            rt.circuit_rejects += 1
        elif rej == "QueueFull":
            rt.queue_rejects += 1
        elif rej == "ClockSkew":
            rt.clock_rejects += 1
        return None
    if now_ms < prev_tick:
        return "INV_CLOCK_SKEW_ACCEPTED"
    rt.accepted_pays += 1
    return step_escrow_and_enqueue(rt, bricks, env, ev, tx_id, now_ms)


def step_escrow_and_enqueue(
    rt: WorldRuntime, bricks: dict[str, TypedBrick], env: LibraryEnv, ev: dict[str, object], tx_id: int, now_ms: int
) -> str | None:
    is_dup = tx_id in rt.seen_txs
    prev_esc = dict(rt.escrow)
    ein = mk_rec("EscrowIn", gross_cents=int(ev["gross_cents"]), is_vip=bool(ev.get("is_vip", False)), is_duplicate=is_dup)
    eout = unwrap_ok(eval_brick(bricks["escrow"], {"state": rt.escrow, "req": ein}, env), "escrow")
    rt.escrow = mk_rec(
        "EscrowState",
        buyer_balance=eout["next_buyer_balance"],
        seller_balance=eout["next_seller_balance"],
        platform_fees=eout["next_platform_fees"],
        settled_count=eout["next_settled_count"],
    )
    st = enum_var(eout["status"])
    if is_dup:
        changed = (
            rt.escrow["buyer_balance"] != prev_esc["buyer_balance"]
            or rt.escrow["seller_balance"] != prev_esc["seller_balance"]
            or rt.escrow["platform_fees"] != prev_esc["platform_fees"]
            or bool(eout["emit_webhook"])
        )
        if changed or st != "AlreadySettled":
            return "INV_NO_DOUBLE_DEBIT"
        rt.dup_replays_ok += 1
        return None
    if st == "Settled":
        if bool(ev.get("is_vip", False)):
            rt.vip_fees_total += int(eout["fee_cents"])
        else:
            rt.std_fees_total += int(eout["fee_cents"])
        rt.seen_txs.add(tx_id)
        if not bool(eout["emit_webhook"]):
            return "INV_MISSING_WEBHOOK_EMIT"
        return step_webhook_enqueue(rt, bricks, env, tx_id, now_ms)
    return None


def step_webhook_tick(
    rt: WorldRuntime, bricks: dict[str, TypedBrick], env: LibraryEnv, ev: dict[str, object]
) -> str | None:
    now_ms = int(ev["now_ms"])
    http_status = int(ev["http_status"])
    prev_retry_at = int(rt.webhook["next_retry_at_ms"])
    prev_pending = int(rt.webhook["pending_count"])
    att = (rt.pending_queue[0]["attempts"] + 1) if len(rt.pending_queue) > 0 else 0
    win = mk_rec(
        "WebhookIn",
        event_kind=mk_enum("HookEvent", "DeliveryTick"),
        now_ms=now_ms,
        http_status=http_status,
        attempt_num=att,
        max_retries=rt.cfg.max_retries,
        base_backoff_ms=rt.cfg.base_backoff_ms,
        max_backoff_ms=rt.cfg.max_backoff_ms,
        already_delivered=False,
    )
    wout = unwrap_ok(eval_brick(bricks["webhook"], {"state": rt.webhook, "req": win}, env), "webhook")
    act = enum_var(wout["action"])
    if prev_pending > 0 and now_ms < prev_retry_at and act != "WaitingBackoff":
        return "INV_BACKOFF_RESPECTED"
    rt.webhook = mk_rec(
        "WebhookState",
        pending_count=wout["next_pending"],
        delivered_count=wout["next_delivered"],
        dead_letter_count=wout["next_dead_letter"],
        retry_backoff_ms=wout["next_backoff_ms"],
        next_retry_at_ms=wout["next_retry_at_ms"],
        consec_5xx=wout["next_consec_5xx"],
    )
    if act == "Delivered" and len(rt.pending_queue) > 0:
        item = rt.pending_queue.pop(0)
        rt.delivered_txs.add(item["tx_id"])
        rt.last_webhook_failed = bool(wout["notify_limiter_fail"])
    elif act == "DeadLettered" and len(rt.pending_queue) > 0:
        rt.pending_queue.pop(0)
        rt.last_webhook_failed = bool(wout["notify_limiter_fail"])
    elif act == "RetryScheduled" and len(rt.pending_queue) > 0:
        rt.pending_queue[0]["attempts"] += 1
        rt.retries_scheduled += 1
        rt.last_webhook_failed = bool(wout["notify_limiter_fail"])
    elif act == "WaitingBackoff":
        rt.backoff_waits += 1
    return None


def check_global_invariants(rt: WorldRuntime) -> str | None:
    tot_init = rt.cfg.initial_buyer + rt.cfg.initial_seller + rt.cfg.initial_fees
    tot_now = int(rt.escrow["buyer_balance"]) + int(rt.escrow["seller_balance"]) + int(rt.escrow["platform_fees"])
    if tot_now != tot_init:
        return "INV_MONEY_CONSERVED"
    if int(rt.webhook["pending_count"]) > rt.cfg.max_queue:
        return "INV_QUEUE_BOUNDED"
    hook_tot = int(rt.webhook["delivered_count"]) + int(rt.webhook["pending_count"]) + int(rt.webhook["dead_letter_count"])
    if hook_tot != len(rt.seen_txs) or int(rt.webhook["pending_count"]) != len(rt.pending_queue):
        return "INV_WEBHOOK_CONSERVED"
    return None


def run_trace(
    bricks: dict[str, TypedBrick],
    env: LibraryEnv,
    events: list[dict[str, object]],
    cfg: WorldCfg | None = None,
) -> dict[str, object]:
    rt = init_world_runtime(cfg)
    for idx, ev in enumerate(events):
        try:
            kind = str(ev["kind"])
            if kind == "pay":
                err = step_pay_event(rt, bricks, env, ev)
            elif kind == "webhook_tick":
                err = step_webhook_tick(rt, bricks, env, ev)
            elif kind == "duplicate_enqueue":
                err = step_webhook_enqueue(rt, bricks, env, int(ev["tx_id"]), int(ev["now_ms"]))
            else:
                raise ValueError(f"Unknown event kind: {kind}")
        except KernelError as exc:
            return {"ok": False, "invariant": f"RUNTIME_{exc.code}", "step_index": idx, "event": ev, "message": exc.message, "snapshot": snapshot_summary(rt)}
        inv = err or check_global_invariants(rt)
        if inv is not None:
            return {"ok": False, "invariant": inv, "step_index": idx, "event": ev, "snapshot": snapshot_summary(rt)}
    return {"ok": True, "events_replayed": len(events), "snapshot": snapshot_summary(rt)}


def snapshot_summary(rt: WorldRuntime) -> dict[str, object]:
    return {
        "buyer_balance": rt.escrow["buyer_balance"],
        "seller_balance": rt.escrow["seller_balance"],
        "platform_fees": rt.escrow["platform_fees"],
        "settled_count": rt.escrow["settled_count"],
        "unique_settled_txs": len(rt.seen_txs),
        "webhook_pending": rt.webhook["pending_count"],
        "webhook_delivered": rt.webhook["delivered_count"],
        "webhook_dead_letter": rt.webhook["dead_letter_count"],
        "limiter_tokens": rt.limiter["tokens"],
        "limiter_last_tick_ms": rt.limiter["last_tick_ms"],
        "limiter_circuit_open_until_ms": rt.limiter["circuit_open_until_ms"],
        "accepted_pays": rt.accepted_pays,
        "rejected_pays": rt.rejected_pays,
        "vip_fees_total": rt.vip_fees_total,
        "std_fees_total": rt.std_fees_total,
        "dup_replays_ok": rt.dup_replays_ok,
        "circuit_rejects": rt.circuit_rejects,
        "queue_rejects": rt.queue_rejects,
        "clock_rejects": rt.clock_rejects,
        "retries_scheduled": rt.retries_scheduled,
        "backoff_waits": rt.backoff_waits,
    }


def shrink_trace_to_scar(
    bricks: dict[str, TypedBrick],
    env: LibraryEnv,
    events: list[dict[str, object]],
    target_inv: str,
    cfg: WorldCfg | None = None,
) -> dict[str, object]:
    first_res = run_trace(bricks, env, events, cfg)
    assert not first_res["ok"] and first_res["invariant"] == target_inv
    cur = list(events[: int(first_res["step_index"]) + 1])
    iters = 0
    changed = True
    while changed and iters < SHRINK_ITERS_MAX:
        changed = False
        for i in range(len(cur) - 1, -1, -1):
            if iters >= SHRINK_ITERS_MAX or len(cur) <= 1:
                break
            iters += 1
            cand = cur[:i] + cur[i + 1 :]
            r = run_trace(bricks, env, cand, cfg)
            if (not r["ok"]) and r["invariant"] == target_inv:
                cur = cand
                changed = True
                break
    cfg_dict = dataclasses.asdict(cfg) if cfg is not None else dataclasses.asdict(WorldCfg())
    raw = json.dumps({"invariant": target_inv, "cfg": cfg_dict, "events": cur}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    scar_id = f"scar_{hashlib.sha256(raw).hexdigest()[:12]}"
    return {"scar_id": scar_id, "invariant": target_inv, "cfg": cfg_dict, "original_len": len(events), "shrunk_len": len(cur), "events": cur}


def diff_snapshots(base: dict[str, object], cand: dict[str, object]) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    for k in sorted(set(base.keys()) | set(cand.keys())):
        if base.get(k) != cand.get(k):
            out[k] = {"baseline": base.get(k), "candidate": cand.get(k)}
    return out
