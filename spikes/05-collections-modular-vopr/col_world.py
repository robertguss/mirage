from __future__ import annotations

import dataclasses
import hashlib
import json
import random
from dataclasses import dataclass

from col_ast import ColEnv, ColError, TypedBrick
from col_eval import eval_brick_s5, mk_enum, mk_rec

SHRINK_ITERS_MAX = 80


@dataclass(frozen=True)
class WorldCfg5:
    initial_balances: tuple[tuple[str, int], ...] = (("alice", 40000), ("bob", 20000), ("carol", 15000), ("dave", 10000))
    max_queue: int = 3
    max_retries: int = 3
    base_backoff_ms: int = 50
    max_backoff_ms: int = 400
    start_ms: int = 1000


@dataclass
class WorldRuntime5:
    cfg: WorldCfg5
    ledger: dict[str, object]
    queue: dict[str, object]
    initial_total: int
    trace_log: list[dict[str, object]]
    settled_ok: int = 0
    dup_ok: int = 0
    self_rejects: int = 0
    queue_full_rejects: int = 0
    backoff_waits: int = 0
    prio3_delivered_before_prio1: int = 0
    promo_fees_seen: int = 0


def init_world5(cfg: WorldCfg5 | None = None) -> WorldRuntime5:
    c = cfg or WorldCfg5()
    bals = {k: v for k, v in c.initial_balances}
    ledger = mk_rec("LedgerState", balances=bals, seen_txs={}, platform_fees=0, settled_count=0)
    queue = mk_rec("QueueState", pending=(), delivered={}, dead_letters=(), retry_backoff_ms=c.base_backoff_ms, next_retry_at_ms=c.start_ms, consec_5xx=0)
    return WorldRuntime5(c, ledger, queue, sum(bals.values()), [])


def enum_var(val: object) -> str:
    assert isinstance(val, dict) and "__enum__" in val
    return str(val["variant"])


def step_enqueue(rt: WorldRuntime5, bricks: dict[str, TypedBrick], env: ColEnv, tx_id: str, prio: int, now_ms: int, idx: int) -> str | None:
    prev_q = rt.queue
    qin = mk_rec("QueueIn", event_kind=mk_enum("QEvent", "EnqueuePaid"), tx_id=tx_id, priority=prio, now_ms=now_ms, http_status=0, max_queue=rt.cfg.max_queue, max_retries=rt.cfg.max_retries, base_backoff_ms=rt.cfg.base_backoff_ms, max_backoff_ms=rt.cfg.max_backoff_ms)
    qout = eval_brick_s5(bricks["queue"], {"state": rt.queue, "req": qin}, env)
    assert isinstance(qout, dict)
    act = enum_var(qout["action"])
    rt.queue = qout["next_state"]
    rt.trace_log.append({"step": idx, "box": "queue", "op": "EnqueuePaid", "tx_id": tx_id, "priority": prio, "action": act, "pending_len": len(rt.queue["pending"]), "delivered_len": len(rt.queue["delivered"])})
    if act == "QueueFull":
        rt.queue_full_rejects += 1
        return "INV_ENQUEUE_DROPPED_PAID_TX"
    if tx_id in prev_q["delivered"] and act != "SkippedDuplicate":
        return "INV_DUP_DELIVERED_ENQUEUE"
    if any(it["tx_id"] == tx_id for it in prev_q["pending"]) and act != "SkippedDuplicate":
        return "INV_DUP_PENDING_ENQUEUE"
    return None


def step_pay(rt: WorldRuntime5, bricks: dict[str, TypedBrick], env: ColEnv, ev: dict[str, object], idx: int) -> str | None:
    tx_id = str(ev["tx_id"])
    buyer = str(ev["buyer"])
    seller = str(ev["seller"])
    gross = int(ev["gross_cents"])
    prio = int(ev.get("priority", 1))
    now_ms = int(ev["now_ms"])
    prev_seen = tx_id in rt.ledger["seen_txs"]
    prev_bals = dict(rt.ledger["balances"])
    prev_fees = int(rt.ledger["platform_fees"])
    lin = mk_rec("LedgerIn", tx_id=tx_id, buyer=buyer, seller=seller, gross_cents=gross, is_vip=bool(ev.get("is_vip", False)), promo_code=str(ev.get("promo_code", "")), queue_depth=len(rt.queue["pending"]), max_queue=rt.cfg.max_queue)
    lout = eval_brick_s5(bricks["ledger"], {"state": rt.ledger, "req": lin}, env)
    assert isinstance(lout, dict)
    st = enum_var(lout["status"])
    rt.ledger = lout["next_state"]
    rt.trace_log.append({"step": idx, "box": "ledger", "tx_id": tx_id, "buyer": buyer, "seller": seller, "gross": gross, "priority": prio, "status": st, "fee": lout["fee_cents"], "emit_webhook": lout["emit_webhook"], "queue_depth": len(rt.queue["pending"])})
    if prev_seen:
        changed = dict(rt.ledger["balances"]) != prev_bals or int(rt.ledger["platform_fees"]) != prev_fees or bool(lout["emit_webhook"])
        if changed or st != "AlreadySettled":
            return "INV_NO_DOUBLE_DEBIT"
        rt.dup_ok += 1
        return None
    if buyer == seller and st == "Settled":
        return "INV_NO_SELF_TRANSFER"
    if st == "SelfTransfer":
        rt.self_rejects += 1
        return None
    if st == "QueueFull":
        rt.queue_full_rejects += 1
        return None
    if st == "Settled":
        if len(rt.queue["pending"]) >= rt.cfg.max_queue:
            return "INV_QUEUE_BOUNDED"
        rt.settled_ok += 1
        if str(ev.get("promo_code", "")) == "LAUNCH26" and not bool(ev.get("is_vip", False)):
            rt.promo_fees_seen += int(lout["fee_cents"])
        if not bool(lout["emit_webhook"]):
            return "INV_MISSING_WEBHOOK_EMIT"
        return step_enqueue(rt, bricks, env, tx_id, prio, now_ms, idx)
    return None


def step_tick(rt: WorldRuntime5, bricks: dict[str, TypedBrick], env: ColEnv, ev: dict[str, object], idx: int) -> str | None:
    now_ms = int(ev["now_ms"])
    http_st = int(ev["http_status"])
    prev_pend = rt.queue["pending"]
    prev_retry_at = int(rt.queue["next_retry_at_ms"])
    had_prio1_behind_prio3 = len(prev_pend) >= 2 and int(prev_pend[0]["priority"]) >= 3 and any(int(x["priority"]) < 3 for x in prev_pend[1:])
    qin = mk_rec("QueueIn", event_kind=mk_enum("QEvent", "DeliveryTick"), tx_id="", priority=0, now_ms=now_ms, http_status=http_st, max_queue=rt.cfg.max_queue, max_retries=rt.cfg.max_retries, base_backoff_ms=rt.cfg.base_backoff_ms, max_backoff_ms=rt.cfg.max_backoff_ms)
    qout = eval_brick_s5(bricks["queue"], {"state": rt.queue, "req": qin}, env)
    assert isinstance(qout, dict)
    act = enum_var(qout["action"])
    if len(prev_pend) > 0 and now_ms < prev_retry_at and act != "WaitingBackoff":
        rt.trace_log.append({"step": idx, "box": "queue", "op": "DeliveryTick", "now_ms": now_ms, "next_retry_at_ms": prev_retry_at, "action": act})
        return "INV_BACKOFF_RESPECTED"
    rt.queue = qout["next_state"]
    rt.trace_log.append({"step": idx, "box": "queue", "op": "DeliveryTick", "now_ms": now_ms, "http_status": http_st, "action": act, "pending_len": len(rt.queue["pending"]), "delivered_len": len(rt.queue["delivered"]), "dead_len": len(rt.queue["dead_letters"])})
    if act == "WaitingBackoff":
        rt.backoff_waits += 1
    if act == "Delivered" and had_prio1_behind_prio3:
        rt.prio3_delivered_before_prio1 += 1
    return None


def check_world5_invariants(rt: WorldRuntime5) -> str | None:
    bals = rt.ledger["balances"]
    assert isinstance(bals, dict)
    if any(int(v) < 0 for v in bals.values()):
        return "INV_NO_NEGATIVE_BALANCE"
    tot = sum(int(v) for v in bals.values()) + int(rt.ledger["platform_fees"])
    if tot != rt.initial_total:
        return "INV_MULTI_ACCOUNT_CONSERVED"
    pend = rt.queue["pending"]
    deliv = rt.queue["delivered"]
    dead = rt.queue["dead_letters"]
    assert isinstance(pend, tuple) and isinstance(deliv, dict) and isinstance(dead, tuple)
    if len(pend) > rt.cfg.max_queue:
        return "INV_QUEUE_BOUNDED"
    pend_ids = [str(it["tx_id"]) for it in pend]
    if len(pend_ids) != len(set(pend_ids)):
        return "INV_DUP_PENDING_ENQUEUE"
    if any(tid in deliv for tid in pend_ids):
        return "INV_DUP_DELIVERED_ENQUEUE"
    if len(pend) + len(deliv) + len(dead) != len(rt.ledger["seen_txs"]):
        return "INV_WEBHOOK_CONSERVED"
    return None


def run_trace5(bricks: dict[str, TypedBrick], env: ColEnv, events: list[dict[str, object]], cfg: WorldCfg5 | None = None) -> dict[str, object]:
    rt = init_world5(cfg)
    for idx, ev in enumerate(events):
        try:
            k = str(ev["kind"])
            if k == "pay":
                err = step_pay(rt, bricks, env, ev, idx)
            elif k == "tick":
                err = step_tick(rt, bricks, env, ev, idx)
            elif k == "dup_bus":
                if str(ev["tx_id"]) in rt.ledger["seen_txs"]:
                    err = step_enqueue(rt, bricks, env, str(ev["tx_id"]), int(ev.get("priority", 1)), int(ev["now_ms"]), idx)
                else:
                    err = None
            else:
                raise ValueError(f"Unknown event kind: {k}")
        except ColError as exc:
            return {"ok": False, "invariant": f"RUNTIME_{exc.code}", "step_index": idx, "event": ev, "message": exc.message, "causal_trace": rt.trace_log[-8:]}
        inv = err or check_world5_invariants(rt)
        if inv is not None:
            return {"ok": False, "invariant": inv, "step_index": idx, "event": ev, "causal_trace": rt.trace_log[-8:]}
    return {"ok": True, "events_replayed": len(events), "snapshot": snap5(rt), "causal_trace": rt.trace_log}


def snap5(rt: WorldRuntime5) -> dict[str, object]:
    return {
        "total_balances": sum(int(v) for v in rt.ledger["balances"].values()),
        "platform_fees": int(rt.ledger["platform_fees"]),
        "settled_count": int(rt.ledger["settled_count"]),
        "seen_txs": len(rt.ledger["seen_txs"]),
        "pending_len": len(rt.queue["pending"]),
        "delivered_len": len(rt.queue["delivered"]),
        "dead_len": len(rt.queue["dead_letters"]),
        "dup_ok": rt.dup_ok,
        "self_rejects": rt.self_rejects,
        "queue_full_rejects": rt.queue_full_rejects,
        "backoff_waits": rt.backoff_waits,
        "prio3_before_prio1": rt.prio3_delivered_before_prio1,
        "promo_fees_seen": rt.promo_fees_seen,
    }


def shrink_to_scar5(
    bricks: dict[str, TypedBrick], env: ColEnv, events: list[dict[str, object]], target_inv: str, cfg: WorldCfg5 | None = None
) -> dict[str, object]:
    first = run_trace5(bricks, env, events, cfg)
    assert not first["ok"] and first["invariant"] == target_inv
    cur = list(events[: int(first["step_index"]) + 1])
    iters = 0
    changed = True
    while changed and iters < SHRINK_ITERS_MAX:
        changed = False
        for i in range(len(cur) - 1, -1, -1):
            if iters >= SHRINK_ITERS_MAX or len(cur) <= 1:
                break
            iters += 1
            cand = cur[:i] + cur[i + 1 :]
            r = run_trace5(bricks, env, cand, cfg)
            if (not r["ok"]) and r["invariant"] == target_inv:
                cur = cand
                changed = True
                break
    final_run = run_trace5(bricks, env, cur, cfg)
    cfg_d = dataclasses.asdict(cfg) if cfg is not None else dataclasses.asdict(WorldCfg5())
    raw = json.dumps({"invariant": target_inv, "cfg": cfg_d, "events": cur}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "scar_id": f"scar_{hashlib.sha256(raw).hexdigest()[:12]}",
        "invariant": target_inv,
        "cfg": cfg_d,
        "original_len": len(events),
        "shrunk_len": len(cur),
        "events": cur,
        "causal_trace": final_run.get("causal_trace", []),
    }


def generate_vopr_trace(seed: int, length: int = 22) -> tuple[WorldCfg5, list[dict[str, object]]]:
    rng = random.Random(seed)
    accts = ("alice", "bob", "carol", "dave")
    cfg = WorldCfg5(
        initial_balances=(("alice", rng.choice((12000, 25000, 60000))), ("bob", rng.choice((8000, 20000))), ("carol", 15000), ("dave", 10000)),
        max_queue=rng.choice((2, 3)),
        max_retries=rng.choice((2, 3)),
        base_backoff_ms=50,
        max_backoff_ms=400,
        start_ms=1000,
    )
    events: list[dict[str, object]] = []
    seen_ids: list[tuple[str, str, str, int, bool, str, int]] = []
    now = 1005
    tx_seq = 1
    for _ in range(length):
        roll = rng.random()
        if roll < 0.16 and len(seen_ids) > 0:
            tid, b, s, amt, vip, pr, prio = rng.choice(seen_ids)
            events.append({"kind": "pay", "tx_id": tid, "buyer": b, "seller": s, "gross_cents": amt, "is_vip": vip, "promo_code": pr, "priority": prio, "now_ms": now})
            now += rng.randint(5, 25)
        elif roll < 0.28 and len(seen_ids) > 0:
            tid = rng.choice(seen_ids)[0]
            events.append({"kind": "dup_bus", "tx_id": tid, "priority": rng.choice((1, 3)), "now_ms": now})
            now += rng.randint(5, 20)
        elif roll < 0.62:
            b = rng.choice(accts)
            s = b if rng.random() < 0.1 else rng.choice(accts)
            amt = rng.choice((0, -100, 1500, 8000, 12000, 22000, 55000))
            vip = rng.random() < 0.25
            pr = "LAUNCH26" if rng.random() < 0.3 else ""
            prio = 3 if rng.random() < 0.35 else 1
            tid = f"tx_{seed}_{tx_seq}"
            tx_seq += 1
            events.append({"kind": "pay", "tx_id": tid, "buyer": b, "seller": s, "gross_cents": amt, "is_vip": vip, "promo_code": pr, "priority": prio, "now_ms": now})
            if amt > 0 and b != s:
                seen_ids.append((tid, b, s, amt, vip, pr, prio))
            now += rng.randint(5, 25)
        else:
            st = rng.choice((200, 200, 500, 503, 504))
            events.append({"kind": "tick", "now_ms": now, "http_status": st})
            now += rng.choice((10, 20, 40, 120, 250))
    return (cfg, events)
