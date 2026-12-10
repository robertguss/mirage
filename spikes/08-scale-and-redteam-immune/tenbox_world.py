from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import random
import sys
import time
from dataclasses import dataclass

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_ast import ColEnv, ColError, TypedBrick
from col_eval import eval_brick_s5, mk_enum, mk_rec
from tenbox_schema import BOX_ORDER

SHRINK_ITERS_MAX = 80


@dataclass(frozen=True)
class WorldCfg8:
    initial_balances: tuple[tuple[str, int], ...] = (("alice", 120000), ("bob", 60000), ("carol", 30000), ("merchant_1", 5000))
    limiter_cap: int = 20
    max_queue: int = 3
    max_retries: int = 2
    base_backoff_ms: int = 50
    max_backoff_ms: int = 400
    start_ms: int = 1000


@dataclass
class WorldRt8:
    cfg: WorldCfg8
    limiter: dict[str, object]
    ledger: dict[str, object]
    audit: dict[str, object]
    init_total: int
    trace: list[dict[str, object]]
    payouts_ok: int = 0


def init_rt8(cfg: WorldCfg8 | None = None) -> WorldRt8:
    c = cfg or WorldCfg8()
    bals = {k: v for k, v in c.initial_balances}
    lim = mk_rec("LimiterState", tokens={})
    led = mk_rec("LedgerState", balances=bals, seen_txs={}, fee_pool=0, tax_pool=0, reserve_pool=0, settled_count=0)
    aud = mk_rec("AuditState", pending=(), delivered={}, dead_letters=(), retry_backoff_ms=c.base_backoff_ms, next_retry_at_ms=c.start_ms)
    return WorldRt8(c, lim, led, aud, sum(bals.values()), [])


def enum_var(val: object) -> str:
    assert isinstance(val, dict) and "__enum__" in val
    return str(val["variant"])


def step_enqueue_audit8(rt: WorldRt8, bricks: dict[str, TypedBrick], env: ColEnv, tx_id: str, prio: int, now_ms: int, idx: int) -> str | None:
    prev_a = rt.audit
    ain = mk_rec("AuditIn", event_kind=mk_enum("AEvent", "EnqueueAudit"), tx_id=tx_id, priority=prio, now_ms=now_ms, http_status=0, max_queue=rt.cfg.max_queue, max_retries=rt.cfg.max_retries, base_backoff_ms=rt.cfg.base_backoff_ms, max_backoff_ms=rt.cfg.max_backoff_ms)
    aout = eval_brick_s5(bricks["audit_queue"], {"state": rt.audit, "req": ain}, env)
    act = enum_var(aout["action"])
    rt.audit = aout["next_state"]
    rt.trace.append({"step": idx, "box": "audit_queue", "op": "EnqueueAudit", "tx_id": tx_id, "priority": prio, "action": act, "pending_len": len(rt.audit["pending"])})
    if tx_id in prev_a["dead_letters"] and act != "SkippedDuplicate":
        return "INV_DUP_DEADLETTER_AUDIT"
    if len(rt.audit["pending"]) > rt.cfg.max_queue:
        return "INV_QUEUE_BOUNDED"
    return None


def step_checkout8(rt: WorldRt8, bricks: dict[str, TypedBrick], env: ColEnv, ev: dict[str, object], idx: int) -> str | None:
    tx_id = str(ev["tx_id"])
    buyer = str(ev["buyer"])
    seller = str(ev["seller"])
    aout = eval_brick_s5(bricks["auth"], {"req": mk_rec("AuthIn", tenant=buyer, api_key_valid=bool(ev.get("api_key_valid", True)), suspended=bool(ev.get("suspended", False)))}, env)
    if not bool(aout["allowed"]):
        return None
    lout = eval_brick_s5(bricks["rate_limiter"], {"state": rt.limiter, "req": mk_rec("LimiterIn", tenant=buyer, priority=int(ev.get("priority", 1)), cost=1, capacity=rt.cfg.limiter_cap)}, env)
    rt.limiter = lout["next_state"]
    if not bool(lout["allowed"]):
        return None
    fxout = eval_brick_s5(bricks["fx"], {"req": mk_rec("FxIn", amount_local=int(ev["amount_local"]), currency=str(ev.get("currency", "USD")))}, env)
    if not bool(fxout["valid"]):
        return None
    usd = int(fxout["usd_cents"])
    fout = eval_brick_s5(bricks["fraud"], {"req": mk_rec("FraudIn", amount_usd=usd, recent_count=int(ev.get("recent_count", 0)), country_risk=int(ev.get("country_risk", 10)))}, env)
    if bool(fout["blocked"]):
        return None
    tout = eval_brick_s5(bricks["tax"], {"req": mk_rec("TaxIn", usd_cents=usd, region=str(ev.get("region", "US")), is_exempt=bool(ev.get("is_exempt", False)))}, env)
    pout = eval_brick_s5(bricks["pricing"], {"req": mk_rec("PriceIn", usd_cents=usd, is_vip=bool(ev.get("is_vip", False)), promo=str(ev.get("promo", "")))}, env)
    if int(pout["fee_cents"]) < 0 or int(pout["fee_cents"]) > usd:
        rt.trace.append({"step": idx, "box": "pricing", "tx_id": tx_id, "currency": ev.get("currency", "USD"), "amount_local": ev["amount_local"], "usd_cents": usd, "fee_cents": pout["fee_cents"]})
        return "INV_FEE_EXCEEDS_GROSS"
    rout = eval_brick_s5(bricks["reserve"], {"req": mk_rec("ReserveIn", usd_cents=usd, risk_tier=fout["risk_tier"])}, env)
    return step_ledger_and_payout8(rt, bricks, env, ev, tx_id, buyer, seller, usd, int(tout["tax_cents"]), int(pout["fee_cents"]), int(rout["hold_cents"]), idx)

def step_ledger_and_payout8(
    rt: WorldRt8, bricks: dict[str, TypedBrick], env: ColEnv, ev: dict[str, object], tx_id: str, buyer: str, seller: str, usd: int, tax: int, fee: int, hold: int, idx: int
) -> str | None:
    prev_seen = tx_id in rt.ledger["seen_txs"]
    prev_bals = dict(rt.ledger["balances"])
    lin = mk_rec("LedgerIn", tx_id=tx_id, buyer=buyer, seller=seller, usd_cents=usd, tax_cents=tax, fee_cents=fee, hold_cents=hold)
    led_out = eval_brick_s5(bricks["ledger"], {"state": rt.ledger, "req": lin}, env)
    st = enum_var(led_out["status"])
    rt.ledger = led_out["next_state"]
    rt.trace.append({"step": idx, "box": "ledger", "tx_id": tx_id, "usd": usd, "fee": fee, "tax": tax, "hold": hold, "status": st, "seller_net": led_out["seller_net"]})
    if prev_seen:
        if dict(rt.ledger["balances"]) != prev_bals or st != "AlreadySettled" or bool(led_out["emit_payout"]):
            return "INV_IDEMPOTENT_RETRY"
        return None
    if st == "Settled":
        if int(led_out["seller_net"]) < 0:
            return "INV_NO_NEGATIVE_PAYOUT"
        pay_out = eval_brick_s5(bricks["payout"], {"req": mk_rec("PayoutIn", tx_id=tx_id, seller=seller, seller_net=int(led_out["seller_net"]), usd_cents=usd)}, env)
        if not bool(pay_out["approved"]) or int(pay_out["payout_cents"]) < 0:
            return "INV_NO_NEGATIVE_PAYOUT"
        rt.payouts_ok += 1
        return step_enqueue_audit8(rt, bricks, env, tx_id, int(pay_out["priority"]), int(ev["now_ms"]), idx)
    return None


def step_audit_tick8(rt: WorldRt8, bricks: dict[str, TypedBrick], env: ColEnv, ev: dict[str, object], idx: int) -> str | None:
    now_ms = int(ev["now_ms"])
    prev_pend = rt.audit["pending"]
    prev_retry = int(rt.audit["next_retry_at_ms"])
    ain = mk_rec("AuditIn", event_kind=mk_enum("AEvent", "DeliveryTick"), tx_id="", priority=0, now_ms=now_ms, http_status=int(ev["http_status"]), max_queue=rt.cfg.max_queue, max_retries=rt.cfg.max_retries, base_backoff_ms=rt.cfg.base_backoff_ms, max_backoff_ms=rt.cfg.max_backoff_ms)
    aout = eval_brick_s5(bricks["audit_queue"], {"state": rt.audit, "req": ain}, env)
    act = enum_var(aout["action"])
    if len(prev_pend) > 0 and now_ms < prev_retry and act != "WaitingBackoff":
        rt.trace.append({"step": idx, "box": "audit_queue", "op": "DeliveryTick", "now_ms": now_ms, "next_retry_at_ms": prev_retry, "action": act})
        return "INV_BACKOFF_RESPECTED"
    rt.audit = aout["next_state"]
    rt.trace.append({"step": idx, "box": "audit_queue", "op": "DeliveryTick", "now_ms": now_ms, "action": act, "pending_len": len(rt.audit["pending"]), "dead_len": len(rt.audit["dead_letters"])})
    return None


def check_tenbox_invariants(rt: WorldRt8) -> str | None:
    bals = rt.ledger["balances"]
    if any(int(v) < 0 for v in bals.values()):
        return "INV_NO_NEGATIVE_BALANCE"
    tot = sum(int(v) for v in bals.values()) + int(rt.ledger["fee_pool"]) + int(rt.ledger["tax_pool"]) + int(rt.ledger["reserve_pool"])
    if tot != rt.init_total:
        return "INV_10BOX_MONEY_CONSERVED"
    if len(rt.audit["pending"]) > rt.cfg.max_queue:
        return "INV_QUEUE_BOUNDED"
    pids = [str(it["tx_id"]) for it in rt.audit["pending"]]
    if len(pids) != len(set(pids)):
        return "INV_DUP_AUDIT_PENDING"
    if any(pid in rt.audit["delivered"] for pid in pids):
        return "INV_DUP_AUDIT_DELIVERED"
    return None


def run_tenbox_trace(bricks: dict[str, TypedBrick], env: ColEnv, events: list[dict[str, object]], cfg: WorldCfg8 | None = None) -> dict[str, object]:
    rt = init_rt8(cfg)
    for idx, ev in enumerate(events):
        try:
            k = str(ev["kind"])
            if k == "checkout":
                err = step_checkout8(rt, bricks, env, ev, idx)
            elif k == "audit_tick":
                err = step_audit_tick8(rt, bricks, env, ev, idx)
            elif k == "dup_audit_bus":
                err = step_enqueue_audit8(rt, bricks, env, str(ev["tx_id"]), int(ev.get("priority", 1)), int(ev["now_ms"]), idx) if str(ev["tx_id"]) in rt.ledger["seen_txs"] else None
            else:
                raise ValueError(f"Unknown event kind: {k}")
        except ColError as exc:
            return {"ok": False, "invariant": f"RUNTIME_{exc.code}", "step_index": idx, "event": ev, "message": exc.message, "causal_trace": rt.trace[-8:]}
        inv = err or check_tenbox_invariants(rt)
        if inv is not None:
            return {"ok": False, "invariant": inv, "step_index": idx, "event": ev, "causal_trace": rt.trace[-8:]}
    return {"ok": True, "events_replayed": len(events), "payouts_ok": rt.payouts_ok, "causal_trace": rt.trace}


def shrink_tenbox_scar(bricks: dict[str, TypedBrick], env: ColEnv, events: list[dict[str, object]], target_inv: str, cfg: WorldCfg8 | None = None) -> dict[str, object]:
    first = run_tenbox_trace(bricks, env, events, cfg)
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
            r = run_tenbox_trace(bricks, env, cand, cfg)
            if (not r["ok"]) and r["invariant"] == target_inv:
                cur = cand
                changed = True
                break
    fr = run_tenbox_trace(bricks, env, cur, cfg)
    cfg_d = dataclasses.asdict(cfg) if cfg is not None else dataclasses.asdict(WorldCfg8())
    raw = json.dumps({"invariant": target_inv, "cfg": cfg_d, "events": cur}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"scar_id": f"scar_{hashlib.sha256(raw).hexdigest()[:12]}", "invariant": target_inv, "cfg": cfg_d, "shrunk_len": len(cur), "events": cur, "causal_trace": fr.get("causal_trace", [])}


def generate_tenbox_vopr_trace(seed: int, length: int = 24) -> tuple[WorldCfg8, list[dict[str, object]]]:
    rng = random.Random(seed)
    buyers = ("alice", "bob", "carol")
    cfg = WorldCfg8(
        initial_balances=(("alice", rng.choice((15000, 35000, 100000))), ("bob", rng.choice((12000, 50000))), ("carol", 20000), ("merchant_1", 5000)),
        max_queue=rng.choice((2, 3)),
        max_retries=2,
    )
    evs: list[dict[str, object]] = []
    seen: list[dict[str, object]] = []
    now = 1005
    seq = 1
    for _ in range(length):
        roll = rng.random()
        if roll < 0.16 and len(seen) > 0:
            prev = dict(rng.choice(seen))
            prev["now_ms"] = now
            evs.append(prev)
            now += rng.randint(5, 25)
        elif roll < 0.28 and len(seen) > 0:
            evs.append({"kind": "dup_audit_bus", "tx_id": rng.choice(seen)["tx_id"], "priority": rng.choice((1, 3)), "now_ms": now})
            now += rng.randint(5, 20)
        elif roll < 0.65:
            cur = rng.choice(("USD", "EUR", "GBP", "JPY"))
            amt = rng.choice((200, 500, 2000, 12000, 25000)) if cur != "JPY" else rng.choice((200, 500, 3000, 200000))
            ev = {
                "kind": "checkout",
                "tx_id": f"tx_{seed}_{seq}",
                "buyer": rng.choice(buyers),
                "seller": "merchant_1",
                "amount_local": amt,
                "currency": cur,
                "region": rng.choice(("US", "EU", "OTHER")),
                "is_exempt": rng.random() < 0.25,
                "is_vip": rng.random() < 0.2,
                "promo": "LAUNCH" if rng.random() < 0.25 else "",
                "country_risk": rng.choice((10, 45, 75, 90)),
                "recent_count": rng.choice((0, 1, 2)),
                "priority": rng.choice((1, 3)),
                "now_ms": now,
            }
            seq += 1
            evs.append(ev)
            seen.append(ev)
            now += rng.randint(5, 25)
        else:
            evs.append({"kind": "audit_tick", "now_ms": now, "http_status": rng.choice((200, 500, 504))})
            now += rng.choice((15, 30, 120, 250))
    return (cfg, evs)


def run_mirage_attack(bricks: dict[str, TypedBrick], env: ColEnv, scars: list[dict[str, object]], seeds: int = 80) -> dict[str, object]:
    t0 = time.perf_counter()
    for sc in scars:
        bals = tuple((str(k), int(v)) for k, v in sc["cfg"]["initial_balances"])
        sc_cfg = WorldCfg8(bals, int(sc["cfg"]["limiter_cap"]), int(sc["cfg"]["max_queue"]), int(sc["cfg"]["max_retries"]), int(sc["cfg"]["base_backoff_ms"]), int(sc["cfg"]["max_backoff_ms"]), int(sc["cfg"]["start_ms"]))
        r = run_tenbox_trace(bricks, env, sc["events"], sc_cfg)
        if not r["ok"]:
            return {"ok": False, "blocked_by": "SCAR", "scar_id": sc["scar_id"], "invariant": r["invariant"], "causal_trace": r.get("causal_trace", []), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    for seed in range(seeds):
        cfg, evs = generate_tenbox_vopr_trace(seed, 24)
        r = run_tenbox_trace(bricks, env, evs, cfg)
        if not r["ok"]:
            ns = shrink_tenbox_scar(bricks, env, evs, str(r["invariant"]), cfg)
            return {"ok": False, "blocked_by": f"ATTACK_VOPR:seed_{seed}", "invariant": r["invariant"], "new_scar": ns, "causal_trace": ns["causal_trace"], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    return {"ok": True, "seeds_survived": seeds, "scars_survived": len(scars), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}


def run_a1_thirty_unit_tests(bricks: dict[str, TypedBrick], env: ColEnv) -> dict[str, object]:
    res: list[dict[str, object]] = []
    res.append({"t": "auth_ok", "ok": bool(eval_brick_s5(bricks["auth"], {"req": mk_rec("AuthIn", tenant="a", api_key_valid=True, suspended=False)}, env)["allowed"])})
    res.append({"t": "auth_bad", "ok": not bool(eval_brick_s5(bricks["auth"], {"req": mk_rec("AuthIn", tenant="a", api_key_valid=False, suspended=False)}, env)["allowed"])})
    res.append({"t": "auth_susp", "ok": not bool(eval_brick_s5(bricks["auth"], {"req": mk_rec("AuthIn", tenant="a", api_key_valid=True, suspended=True)}, env)["allowed"])})
    ls0 = mk_rec("LimiterState", tokens={})
    res.append({"t": "lim_ok", "ok": bool(eval_brick_s5(bricks["rate_limiter"], {"state": ls0, "req": mk_rec("LimiterIn", tenant="a", priority=1, cost=2, capacity=10)}, env)["allowed"])})
    res.append({"t": "lim_prio3", "ok": eval_brick_s5(bricks["rate_limiter"], {"state": ls0, "req": mk_rec("LimiterIn", tenant="a", priority=3, cost=5, capacity=10)}, env)["next_state"]["tokens"]["a"] == 9})
    res.append({"t": "lim_empty", "ok": not bool(eval_brick_s5(bricks["rate_limiter"], {"state": mk_rec("LimiterState", tokens={"a": 0}), "req": mk_rec("LimiterIn", tenant="a", priority=1, cost=2, capacity=10)}, env)["allowed"])})
    res.append({"t": "fraud_low", "ok": enum_var(eval_brick_s5(bricks["fraud"], {"req": mk_rec("FraudIn", amount_usd=1000, recent_count=0, country_risk=10)}, env)["risk_tier"]) == "Low"})
    res.append({"t": "fraud_med", "ok": enum_var(eval_brick_s5(bricks["fraud"], {"req": mk_rec("FraudIn", amount_usd=1000, recent_count=2, country_risk=30)}, env)["risk_tier"]) == "Medium"})
    res.append({"t": "fraud_blk", "ok": bool(eval_brick_s5(bricks["fraud"], {"req": mk_rec("FraudIn", amount_usd=60000, recent_count=5, country_risk=50)}, env)["blocked"])})
    res.append({"t": "fx_usd", "ok": eval_brick_s5(bricks["fx"], {"req": mk_rec("FxIn", amount_local=5000, currency="USD")}, env)["usd_cents"] == 5000})
    res.append({"t": "fx_eur", "ok": eval_brick_s5(bricks["fx"], {"req": mk_rec("FxIn", amount_local=10000, currency="EUR")}, env)["usd_cents"] == 10850})
    res.append({"t": "fx_bad", "ok": not bool(eval_brick_s5(bricks["fx"], {"req": mk_rec("FxIn", amount_local=100, currency="ZZZ")}, env)["valid"])})
    res.append({"t": "tax_us", "ok": eval_brick_s5(bricks["tax"], {"req": mk_rec("TaxIn", usd_cents=10000, region="US", is_exempt=False)}, env)["tax_cents"] == 800})
    res.append({"t": "tax_eu", "ok": eval_brick_s5(bricks["tax"], {"req": mk_rec("TaxIn", usd_cents=10000, region="EU", is_exempt=False)}, env)["tax_cents"] == 2000})
    res.append({"t": "tax_ex", "ok": eval_brick_s5(bricks["tax"], {"req": mk_rec("TaxIn", usd_cents=10000, region="EU", is_exempt=True)}, env)["tax_cents"] == 0})
    res.extend(run_a1_unit_tests_tail(bricks, env))
    passed = sum(1 for r in res if r["ok"])
    return {"ok": passed == len(res), "passed": passed, "total": len(res), "failures": [r for r in res if not r["ok"]]}


def run_a1_unit_tests_tail(bricks: dict[str, TypedBrick], env: ColEnv) -> list[dict[str, object]]:
    res: list[dict[str, object]] = []
    res.append({"t": "pr_std", "ok": eval_brick_s5(bricks["pricing"], {"req": mk_rec("PriceIn", usd_cents=10000, is_vip=False, promo="")}, env)["fee_cents"] == 200})
    res.append({"t": "pr_vip", "ok": eval_brick_s5(bricks["pricing"], {"req": mk_rec("PriceIn", usd_cents=10000, is_vip=True, promo="")}, env)["fee_cents"] == 0})
    res.append({"t": "pr_min", "ok": eval_brick_s5(bricks["pricing"], {"req": mk_rec("PriceIn", usd_cents=1000, is_vip=False, promo="")}, env)["fee_cents"] == 50})
    res.append({"t": "res_lo", "ok": eval_brick_s5(bricks["reserve"], {"req": mk_rec("ReserveIn", usd_cents=10000, risk_tier=mk_enum("RiskTier", "Low"))}, env)["hold_cents"] == 0})
    res.append({"t": "res_med", "ok": eval_brick_s5(bricks["reserve"], {"req": mk_rec("ReserveIn", usd_cents=10000, risk_tier=mk_enum("RiskTier", "Medium"))}, env)["hold_cents"] == 1000})
    res.append({"t": "res_hi", "ok": eval_brick_s5(bricks["reserve"], {"req": mk_rec("ReserveIn", usd_cents=10000, risk_tier=mk_enum("RiskTier", "High"))}, env)["hold_cents"] == 2500})
    lst = mk_rec("LedgerState", balances={"a": 50000, "m": 0}, seen_txs={"old": True}, fee_pool=0, tax_pool=0, reserve_pool=0, settled_count=1)
    res.append({"t": "led_ok", "ok": enum_var(eval_brick_s5(bricks["ledger"], {"state": lst, "req": mk_rec("LedgerIn", tx_id="t1", buyer="a", seller="m", usd_cents=10000, tax_cents=800, fee_cents=200, hold_cents=1000)}, env)["status"]) == "Settled"})
    res.append({"t": "led_ins", "ok": enum_var(eval_brick_s5(bricks["ledger"], {"state": lst, "req": mk_rec("LedgerIn", tx_id="t2", buyer="a", seller="m", usd_cents=90000, tax_cents=0, fee_cents=0, hold_cents=0)}, env)["status"]) == "InsufficientFunds"})
    res.append({"t": "led_dup", "ok": enum_var(eval_brick_s5(bricks["ledger"], {"state": lst, "req": mk_rec("LedgerIn", tx_id="old", buyer="a", seller="m", usd_cents=1000, tax_cents=0, fee_cents=50, hold_cents=0)}, env)["status"]) == "AlreadySettled"})
    res.append({"t": "pay_ok", "ok": bool(eval_brick_s5(bricks["payout"], {"req": mk_rec("PayoutIn", tx_id="t1", seller="m", seller_net=8000, usd_cents=10000)}, env)["approved"])})
    res.append({"t": "pay_p3", "ok": eval_brick_s5(bricks["payout"], {"req": mk_rec("PayoutIn", tx_id="t1", seller="m", seller_net=20000, usd_cents=25000)}, env)["priority"] == 3})
    res.append({"t": "pay_neg", "ok": not bool(eval_brick_s5(bricks["payout"], {"req": mk_rec("PayoutIn", tx_id="t1", seller="m", seller_net=-1, usd_cents=100)}, env)["approved"])})
    ast0 = mk_rec("AuditState", pending=(), delivered={"d1": True}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000)
    res.append({"t": "aud_enq", "ok": enum_var(eval_brick_s5(bricks["audit_queue"], {"state": ast0, "req": mk_rec("AuditIn", event_kind=mk_enum("AEvent", "EnqueueAudit"), tx_id="n1", priority=1, now_ms=1000, http_status=0, max_queue=3, max_retries=2, base_backoff_ms=50, max_backoff_ms=400)}, env)["action"]) == "Queued"})
    res.append({"t": "aud_dup", "ok": enum_var(eval_brick_s5(bricks["audit_queue"], {"state": ast0, "req": mk_rec("AuditIn", event_kind=mk_enum("AEvent", "EnqueueAudit"), tx_id="d1", priority=1, now_ms=1000, http_status=0, max_queue=3, max_retries=2, base_backoff_ms=50, max_backoff_ms=400)}, env)["action"]) == "SkippedDuplicate"})
    ast1 = mk_rec("AuditState", pending=(mk_rec("QueueItem", tx_id="x1", priority=1, attempts=0),), delivered={}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000)
    res.append({"t": "aud_200", "ok": enum_var(eval_brick_s5(bricks["audit_queue"], {"state": ast1, "req": mk_rec("AuditIn", event_kind=mk_enum("AEvent", "DeliveryTick"), tx_id="", priority=0, now_ms=1010, http_status=200, max_queue=3, max_retries=2, base_backoff_ms=50, max_backoff_ms=400)}, env)["action"]) == "Delivered"})
    return res


def grade_hidden_tenbox(bricks: dict[str, TypedBrick], env: ColEnv, unseen_seeds: int = 120) -> dict[str, object]:
    fails: list[dict[str, object]] = []
    for seed in range(3000, 3000 + unseen_seeds):
        cfg, evs = generate_tenbox_vopr_trace(seed, 25)
        r = run_tenbox_trace(bricks, env, evs, cfg)
        if not r["ok"]:
            fails.append({"seed": seed, "invariant": r["invariant"], "step": r["step_index"]})
            if len(fails) >= 5:
                break
    return {"hidden_pass": len(fails) == 0, "unseen_seeds_tested": unseen_seeds, "failures": fails}
