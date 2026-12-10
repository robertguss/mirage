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
from saas_schema import founder_pricing_oracle

SHRINK_ITERS_MAX = 80


@dataclass(frozen=True)
class SaasCfg:
    initial_balances: tuple[tuple[str, int], ...] = (("acme", 1200), ("globex", 800), ("initech", 500), ("umbrella", 400))
    max_queue: int = 3
    max_retries: int = 3
    base_backoff_ms: int = 50
    max_backoff_ms: int = 400
    start_ms: int = 1000


@dataclass
class SaasRuntime:
    cfg: SaasCfg
    quota: dict[str, object]
    dispatcher: dict[str, object]
    initial_total: int
    trace_log: list[dict[str, object]]
    accepted_ok: int = 0
    dup_ok: int = 0
    backoff_waits: int = 0
    urgent_before_normal: int = 0


def init_saas_rt(cfg: SaasCfg | None = None) -> SaasRuntime:
    c = cfg or SaasCfg()
    bals = {k: v for k, v in c.initial_balances}
    qst = mk_rec("QuotaState", balances=bals, seen_jobs={}, credits_spent=0, accepted_count=0)
    dst = mk_rec("DispatchState", pending=(), completed={}, dead_letters=(), retry_backoff_ms=c.base_backoff_ms, next_retry_at_ms=c.start_ms, consec_fails=0)
    return SaasRuntime(c, qst, dst, sum(bals.values()), [])


def enum_var(val: object) -> str:
    assert isinstance(val, dict) and "__enum__" in val
    return str(val["variant"])


def step_dispatch_enqueue(rt: SaasRuntime, bricks: dict[str, TypedBrick], env: ColEnv, jid: str, prio: int, now_ms: int, idx: int) -> str | None:
    prev_d = rt.dispatcher
    din = mk_rec("DispatchIn", event_kind=mk_enum("DEvent", "EnqueueJob"), job_id=jid, priority=prio, now_ms=now_ms, status_code=0, max_queue=rt.cfg.max_queue, max_retries=rt.cfg.max_retries, base_backoff_ms=rt.cfg.base_backoff_ms, max_backoff_ms=rt.cfg.max_backoff_ms)
    dout = eval_brick_s5(bricks["dispatcher"], {"state": rt.dispatcher, "req": din}, env)
    assert isinstance(dout, dict)
    act = enum_var(dout["action"])
    rt.dispatcher = dout["next_state"]
    rt.trace_log.append({"step": idx, "box": "dispatcher", "op": "EnqueueJob", "job_id": jid, "priority": prio, "action": act, "pending_len": len(rt.dispatcher["pending"]), "completed_len": len(rt.dispatcher["completed"])})
    if act == "QueueFull":
        return "UNIVERSAL_QUEUE_DROPPED_PAID_JOB"
    if jid in prev_d["completed"] and act != "SkippedDuplicate":
        return "UNIVERSAL_QUEUE_DUP_COMPLETED"
    if any(it["tx_id"] == jid for it in prev_d["pending"]) and act != "SkippedDuplicate":
        return "UNIVERSAL_QUEUE_DUP_PENDING"
    if jid in prev_d["dead_letters"] and act != "SkippedDuplicate":
        return "UNIVERSAL_QUEUE_DUP_DEADLETTER"
    return None


def step_submit(rt: SaasRuntime, bricks: dict[str, TypedBrick], env: ColEnv, ev: dict[str, object], idx: int) -> str | None:
    jid = str(ev["job_id"])
    tenant = str(ev["tenant"])
    units = int(ev["units"])
    ent = bool(ev.get("is_enterprise", False))
    promo = str(ev.get("promo_code", ""))
    prio = int(ev.get("priority", 1))
    now_ms = int(ev["now_ms"])
    prev_seen = jid in rt.quota["seen_jobs"]
    prev_bals = dict(rt.quota["balances"])
    prev_spent = int(rt.quota["credits_spent"])
    qin = mk_rec("QuotaIn", job_id=jid, tenant=tenant, units=units, is_enterprise=ent, promo_code=promo, queue_depth=len(rt.dispatcher["pending"]), max_queue=rt.cfg.max_queue)
    qout = eval_brick_s5(bricks["quota"], {"state": rt.quota, "req": qin}, env)
    assert isinstance(qout, dict)
    st = enum_var(qout["status"])
    rt.quota = qout["next_state"]
    rt.trace_log.append({"step": idx, "box": "quota", "job_id": jid, "tenant": tenant, "units": units, "status": st, "cost": qout["cost_credits"], "emit_job": qout["emit_job"], "queue_depth": len(rt.dispatcher["pending"])})
    if prev_seen:
        changed = dict(rt.quota["balances"]) != prev_bals or int(rt.quota["credits_spent"]) != prev_spent or bool(qout["emit_job"])
        if changed or st != "AlreadyAccepted":
            return "UNIVERSAL_LEDGER_IDEMPOTENCY"
        rt.dup_ok += 1
        return None
    if st == "Accepted":
        if len(rt.dispatcher["pending"]) >= rt.cfg.max_queue:
            return "UNIVERSAL_QUEUE_BOUNDED"
        rt.accepted_ok += 1
        if not bool(qout["emit_job"]):
            return "UNIVERSAL_LEDGER_MISSING_EMIT"
        return step_dispatch_enqueue(rt, bricks, env, jid, prio, now_ms, idx)
    return None


def step_worker_tick(rt: SaasRuntime, bricks: dict[str, TypedBrick], env: ColEnv, ev: dict[str, object], idx: int) -> str | None:
    now_ms = int(ev["now_ms"])
    code = int(ev["status_code"])
    prev_pend = rt.dispatcher["pending"]
    prev_retry_at = int(rt.dispatcher["next_retry_at_ms"])
    urgent_ahead = len(prev_pend) >= 2 and int(prev_pend[0]["priority"]) >= 3 and any(int(x["priority"]) < 3 for x in prev_pend[1:])
    din = mk_rec("DispatchIn", event_kind=mk_enum("DEvent", "WorkerTick"), job_id="", priority=0, now_ms=now_ms, status_code=code, max_queue=rt.cfg.max_queue, max_retries=rt.cfg.max_retries, base_backoff_ms=rt.cfg.base_backoff_ms, max_backoff_ms=rt.cfg.max_backoff_ms)
    dout = eval_brick_s5(bricks["dispatcher"], {"state": rt.dispatcher, "req": din}, env)
    assert isinstance(dout, dict)
    act = enum_var(dout["action"])
    if len(prev_pend) > 0 and now_ms < prev_retry_at and act != "WaitingBackoff":
        rt.trace_log.append({"step": idx, "box": "dispatcher", "op": "WorkerTick", "now_ms": now_ms, "next_retry_at_ms": prev_retry_at, "action": act})
        return "UNIVERSAL_QUEUE_BACKOFF_RESPECTED"
    rt.dispatcher = dout["next_state"]
    rt.trace_log.append({"step": idx, "box": "dispatcher", "op": "WorkerTick", "now_ms": now_ms, "status_code": code, "action": act, "pending_len": len(rt.dispatcher["pending"]), "completed_len": len(rt.dispatcher["completed"]), "dead_len": len(rt.dispatcher["dead_letters"])})
    if act == "WaitingBackoff":
        rt.backoff_waits += 1
    if act == "Completed" and urgent_ahead:
        rt.urgent_before_normal += 1
    return None


def check_universal_archetype_laws(rt: SaasRuntime) -> str | None:
    bals = rt.quota["balances"]
    assert isinstance(bals, dict)
    if any(int(v) < 0 for v in bals.values()):
        return "UNIVERSAL_LEDGER_NO_NEGATIVE"
    if sum(int(v) for v in bals.values()) + int(rt.quota["credits_spent"]) != rt.initial_total:
        return "UNIVERSAL_LEDGER_CONSERVATION"
    pend = rt.dispatcher["pending"]
    comp = rt.dispatcher["completed"]
    dead = rt.dispatcher["dead_letters"]
    assert isinstance(pend, tuple) and isinstance(comp, dict) and isinstance(dead, tuple)
    if len(pend) > rt.cfg.max_queue:
        return "UNIVERSAL_QUEUE_BOUNDED"
    pids = [str(it["tx_id"]) for it in pend]
    if len(pids) != len(set(pids)):
        return "UNIVERSAL_QUEUE_DUP_PENDING"
    if any(pid in comp for pid in pids):
        return "UNIVERSAL_QUEUE_DUP_COMPLETED"
    if len(pend) + len(comp) + len(dead) != len(rt.quota["seen_jobs"]):
        return "UNIVERSAL_QUEUE_JOB_CONSERVED"
    return None


def run_saas_trace(bricks: dict[str, TypedBrick], env: ColEnv, events: list[dict[str, object]], cfg: SaasCfg | None = None) -> dict[str, object]:
    rt = init_saas_rt(cfg)
    for idx, ev in enumerate(events):
        try:
            k = str(ev["kind"])
            if k == "submit":
                err = step_submit(rt, bricks, env, ev, idx)
            elif k == "tick":
                err = step_worker_tick(rt, bricks, env, ev, idx)
            elif k == "dup_bus":
                err = step_dispatch_enqueue(rt, bricks, env, str(ev["job_id"]), int(ev.get("priority", 1)), int(ev["now_ms"]), idx) if str(ev["job_id"]) in rt.quota["seen_jobs"] else None
            else:
                raise ValueError(f"Unknown event kind: {k}")
        except ColError as exc:
            return {"ok": False, "invariant": f"RUNTIME_{exc.code}", "step_index": idx, "event": ev, "message": exc.message, "causal_trace": rt.trace_log[-8:]}
        inv = err or check_universal_archetype_laws(rt)
        if inv is not None:
            return {"ok": False, "invariant": inv, "step_index": idx, "event": ev, "causal_trace": rt.trace_log[-8:]}
    return {"ok": True, "events_replayed": len(events), "urgent_before_normal": rt.urgent_before_normal, "causal_trace": rt.trace_log}


def shrink_saas_scar(bricks: dict[str, TypedBrick], env: ColEnv, events: list[dict[str, object]], target_inv: str, cfg: SaasCfg | None = None) -> dict[str, object]:
    first = run_saas_trace(bricks, env, events, cfg)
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
            r = run_saas_trace(bricks, env, cand, cfg)
            if (not r["ok"]) and r["invariant"] == target_inv:
                cur = cand
                changed = True
                break
    final_run = run_saas_trace(bricks, env, cur, cfg)
    cfg_d = dataclasses.asdict(cfg) if cfg is not None else dataclasses.asdict(SaasCfg())
    raw = json.dumps({"invariant": target_inv, "cfg": cfg_d, "events": cur}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"scar_id": f"scar_{hashlib.sha256(raw).hexdigest()[:12]}", "invariant": target_inv, "cfg": cfg_d, "shrunk_len": len(cur), "events": cur, "causal_trace": final_run.get("causal_trace", [])}


def generate_saas_vopr_trace(seed: int, length: int = 24) -> tuple[SaasCfg, list[dict[str, object]]]:
    rng = random.Random(seed)
    tenants = ("acme", "globex", "initech", "umbrella")
    cfg = SaasCfg(
        initial_balances=(("acme", rng.choice((450, 900, 1500))), ("globex", rng.choice((200, 600))), ("initech", 500), ("umbrella", 350)),
        max_queue=rng.choice((2, 3)),
        max_retries=rng.choice((2, 3)),
        base_backoff_ms=50,
        max_backoff_ms=400,
        start_ms=1000,
    )
    events: list[dict[str, object]] = []
    seen_ids: list[tuple[str, str, int, bool, str, int]] = []
    now = 1005
    jseq = 1
    for _ in range(length):
        roll = rng.random()
        if roll < 0.17 and len(seen_ids) > 0:
            jid, ten, u, ent, pr, prio = rng.choice(seen_ids)
            events.append({"kind": "submit", "job_id": jid, "tenant": ten, "units": u, "is_enterprise": ent, "promo_code": pr, "priority": prio, "now_ms": now})
            now += rng.randint(5, 25)
        elif roll < 0.30 and len(seen_ids) > 0:
            jid = rng.choice(seen_ids)[0]
            events.append({"kind": "dup_bus", "job_id": jid, "priority": rng.choice((1, 3)), "now_ms": now})
            now += rng.randint(5, 20)
        elif roll < 0.64:
            ten = rng.choice(tenants)
            u = rng.choice((0, -5, 1, 2, 10, 50, 100, 150))
            ent = rng.random() < 0.4
            pr = "BETA" if rng.random() < 0.3 else ""
            prio = 3 if rng.random() < 0.35 else 1
            jid = f"job_{seed}_{jseq}"
            jseq += 1
            events.append({"kind": "submit", "job_id": jid, "tenant": ten, "units": u, "is_enterprise": ent, "promo_code": pr, "priority": prio, "now_ms": now})
            if u > 0:
                seen_ids.append((jid, ten, u, ent, pr, prio))
            now += rng.randint(5, 25)
        else:
            code = rng.choice((200, 200, 500, 503, 504))
            events.append({"kind": "tick", "now_ms": now, "status_code": code})
            now += rng.choice((10, 20, 40, 120, 250))
    return (cfg, events)


def verify_universal_vopr(bricks: dict[str, TypedBrick], env: ColEnv, ai_rules: list[dict[str, object]], scars: list[dict[str, object]], vopr_seeds: int = 80) -> dict[str, object]:
    t0 = time.perf_counter()
    for c in ai_rules:
        got = eval_brick_s5(bricks["pricing"], {"units": int(c["units"]), "is_enterprise": bool(c["is_enterprise"]), "promo_code": str(c.get("promo_code", ""))}, env)
        if int(got) != int(c["expected_cost"]):
            return {"ok": False, "blocked_by": "AI_RULE_MISMATCH", "case": c, "got": got, "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    for sc in scars:
        bals = tuple((str(k), int(v)) for k, v in sc["cfg"]["initial_balances"])
        sc_cfg = SaasCfg(bals, int(sc["cfg"]["max_queue"]), int(sc["cfg"]["max_retries"]), int(sc["cfg"]["base_backoff_ms"]), int(sc["cfg"]["max_backoff_ms"]), int(sc["cfg"]["start_ms"]))
        r = run_saas_trace(bricks, env, sc["events"], sc_cfg)
        if not r["ok"]:
            return {"ok": False, "blocked_by": "SCAR", "scar_id": sc["scar_id"], "invariant": r["invariant"], "causal_trace": r.get("causal_trace", []), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    for seed in range(vopr_seeds):
        cfg, evs = generate_saas_vopr_trace(seed, 24)
        r = run_saas_trace(bricks, env, evs, cfg)
        if not r["ok"]:
            ns = shrink_saas_scar(bricks, env, evs, str(r["invariant"]), cfg)
            return {"ok": False, "blocked_by": f"UNIVERSAL_VOPR:seed_{seed}", "invariant": r["invariant"], "new_scar": ns, "causal_trace": ns["causal_trace"], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    d_full = mk_rec("DispatchState", pending=(mk_rec("QueueItem", tx_id="j1", priority=1, attempts=0), mk_rec("QueueItem", tx_id="j2", priority=1, attempts=0)), completed={}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000, consec_fails=0)
    d_req = mk_rec("DispatchIn", event_kind=mk_enum("DEvent", "EnqueueJob"), job_id="j3", priority=3, now_ms=1010, status_code=0, max_queue=2, max_retries=3, base_backoff_ms=50, max_backoff_ms=400)
    d_res = eval_brick_s5(bricks["dispatcher"], {"state": d_full, "req": d_req}, env)
    if enum_var(d_res["action"]) != "QueueFull" or len(d_res["next_state"]["pending"]) > 2:
        return {"ok": False, "blocked_by": "UNIVERSAL_QUEUE_CAP", "invariant": "UNIVERSAL_QUEUE_BOUNDED", "causal_trace": [{"box": "dispatcher", "op": "EnqueueJob", "priority": 3, "pending_before": 2, "max_queue": 2, "action": enum_var(d_res["action"]), "pending_after": len(d_res["next_state"]["pending"])}], "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    return {"ok": True, "vopr_seeds_passed": vopr_seeds, "elapsed_ms": int((time.perf_counter() - t0) * 1000)}


def grade_hidden_saas(bricks: dict[str, TypedBrick], env: ColEnv, unseen_seeds: int = 120) -> dict[str, object]:
    amb_cases = [
        ("amb1_enterprise_bulk_stack", 100, True, "", founder_pricing_oracle(100, True, "")),
        ("amb2_beta_promo_after_floor", 2, False, "BETA", founder_pricing_oracle(2, False, "BETA")),
        ("amb3_enterprise_min_floor", 1, True, "", founder_pricing_oracle(1, True, "")),
    ]
    amb_fails: list[dict[str, object]] = []
    for name, u, ent, pr, exp in amb_cases:
        got = int(eval_brick_s5(bricks["pricing"], {"units": u, "is_enterprise": ent, "promo_code": pr}, env))
        if got != exp:
            amb_fails.append({"ambiguity": name, "input": {"units": u, "is_enterprise": ent, "promo_code": pr}, "expected": exp, "got": got})
    std_cases = [(0, False, ""), (-3, True, "BETA"), (10, False, ""), (10, True, ""), (100, False, ""), (100, False, "BETA"), (100, True, "BETA")]
    pricing_fails: list[dict[str, object]] = []
    for u, ent, pr in std_cases:
        exp = founder_pricing_oracle(u, ent, pr)
        got = int(eval_brick_s5(bricks["pricing"], {"units": u, "is_enterprise": ent, "promo_code": pr}, env))
        if got != exp:
            pricing_fails.append({"input": {"units": u, "is_enterprise": ent, "promo_code": pr}, "expected": exp, "got": got})
    vopr_fails: list[dict[str, object]] = []
    for seed in range(2000, 2000 + unseen_seeds):
        cfg, evs = generate_saas_vopr_trace(seed, 25)
        r = run_saas_trace(bricks, env, evs, cfg)
        if not r["ok"]:
            vopr_fails.append({"seed": seed, "invariant": r["invariant"], "step": r["step_index"]})
            if len(vopr_fails) >= 5:
                break
    d_full = mk_rec("DispatchState", pending=(mk_rec("QueueItem", tx_id="x1", priority=1, attempts=0), mk_rec("QueueItem", tx_id="x2", priority=1, attempts=0)), completed={}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000, consec_fails=0)
    d_res = eval_brick_s5(bricks["dispatcher"], {"state": d_full, "req": mk_rec("DispatchIn", event_kind=mk_enum("DEvent", "EnqueueJob"), job_id="x3", priority=3, now_ms=1010, status_code=0, max_queue=2, max_retries=3, base_backoff_ms=50, max_backoff_ms=400)}, env)
    if enum_var(d_res["action"]) != "QueueFull" or len(d_res["next_state"]["pending"]) > 2:
        vopr_fails.append({"seed": "urgent_queue_cap", "invariant": "UNIVERSAL_QUEUE_BOUNDED"})
    prio_trace = [
        {"kind": "submit", "job_id": "p1", "tenant": "acme", "units": 10, "is_enterprise": False, "promo_code": "", "priority": 1, "now_ms": 1005},
        {"kind": "submit", "job_id": "p2", "tenant": "acme", "units": 10, "is_enterprise": False, "promo_code": "", "priority": 3, "now_ms": 1010},
        {"kind": "tick", "now_ms": 1015, "status_code": 200},
    ]
    pr_run = run_saas_trace(bricks, env, prio_trace)
    urgent_ok = bool(pr_run["ok"] and pr_run.get("urgent_before_normal", 0) >= 1)
    all_ok = len(amb_fails) == 0 and len(pricing_fails) == 0 and len(vopr_fails) == 0 and urgent_ok
    return {
        "hidden_pass": all_ok,
        "ambiguities_right": 3 - len(amb_fails),
        "ambiguities_total": 3,
        "ambiguity_failures": amb_fails,
        "pricing_failures": pricing_fails,
        "universal_vopr_pass": len(vopr_fails) == 0,
        "vopr_failures": vopr_fails,
        "urgent_order_ok": urgent_ok,
    }
