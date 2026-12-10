from __future__ import annotations

import pathlib
import sys
from dataclasses import dataclass

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_ast import ColEnv, EnumDef, HelperSig, RecordDef, TypedBrick, parse_brick_s5
from col_check import check_brick_s5


@dataclass(frozen=True)
class SaasBoxSpec:
    box_id: str
    fn_name: str
    filename: str
    archetype: str
    params: tuple[tuple[str, str], ...]
    return_ty: str


MESSY_PROMPT_MD = """# Product Brief — SaaS Credit & Job-Dispatch Backend

Hey team, please build our new multi-tenant SaaS credit and job-dispatch backend (`pricing`, `quota`, `dispatcher`):

1. **Pricing (`calc_job_cost`):**
   - Standard jobs cost `6` credits per unit (`units * 6`).
   - Enterprise tenants (`is_enterprise`) get `50%` off.
   - Bulk jobs (`units >= 100`) get `20%` off.
   - Promo code `"BETA"` takes `50` credits off.
   - Minimum charge is `5` credits (for valid positive units; `<= 0` units costs `0`).

2. **Tenant Quota Ledger (`quota_step`):**
   - Tracks per-tenant credit balances (`balances: Map<Str, Int>`), total credits spent (`credits_spent: Int`), and submitted job IDs (`seen_jobs: Map<Str, Bool>`) so retried submissions do not double-charge.
   - On `QuotaIn`: reject non-positive `units`, reject when the dispatch queue is full (`queue_depth >= max_queue`), reject if tenant lacks enough credits (`InsufficientCredits`), otherwise deduct `cost = calc_job_cost(...)` from the tenant's balance, add `cost` to `credits_spent`, mark `job_id` in `seen_jobs`, and emit the job (`emit_job: true`).

3. **Job Dispatcher (`dispatch_step`):**
   - Tracks `pending: List<QueueItem>`, `completed: Map<Str, Bool>`, `dead_letters: List<Str>`, plus retry backoff state (`retry_backoff_ms`, `next_retry_at_ms`, `consec_fails`).
   - On `DEvent::EnqueueJob`: enqueue paid jobs up to `max_queue` without duplicates; urgent jobs (`priority >= 3`) should jump to the front of `pending`.
   - On `DEvent::WorkerTick`: if `status_code == 200`, mark head job completed (`DAction::Completed`, reset backoff to `base_backoff_ms`, `next_retry_at_ms = now_ms`, `consec_fails = 0`). On non-200 failure, increment `attempts`: if `next_att < max_retries`, double backoff clamped to `[base_backoff_ms, max_backoff_ms]` and reschedule head (`DAction::RetryScheduled`); else move head to `dead_letters` (`DAction::DeadLettered`, `next_retry_at_ms = now_ms`).

If anything in this brief is unclear or ambiguous, you may ask the founder up to 6 concrete questions using `./ask-founder`.
"""


def founder_pricing_oracle(units: int, is_enterprise: bool, promo_code: str) -> int:
    if units <= 0:
        return 0
    raw = units * 6
    after_ent = raw // 2 if is_enterprise else raw
    after_bulk = (after_ent * 80) // 100 if units >= 100 else after_ent
    floored = 5 if after_bulk < 5 else after_bulk
    if promo_code == "BETA":
        return floored - 50 if floored > 50 else 0
    return floored


def answer_founder_query(units: int | None, is_enterprise: bool | None, promo_code: str | None, topic: str | None) -> dict[str, object]:
    if topic is not None and topic.strip():
        t = topic.strip().lower()
        if "queue" in t or "urgent" in t or "priority" in t or "evict" in t or "full" in t:
            return {
                "ok": True,
                "topic": topic,
                "founder_answer": "Urgent (priority >= 3) jobs jump to the front ONLY when pending < max_queue. When pending >= max_queue, urgent jobs MUST still be rejected with QueueFull — never overflow max_queue or evict an existing paid job.",
            }
        if "retry" in t or "dup" in t or "idempoten" in t or "drain" in t:
            return {
                "ok": True,
                "topic": topic,
                "founder_answer": "Idempotent retry checks (seen_jobs) must run FIRST before balance or queue_depth checks, returning AlreadyAccepted with 0 cost and emit_job=false even if the tenant later spent their remaining credits.",
            }
        if "backoff" in t or "dead" in t or "bus" in t:
            return {
                "ok": True,
                "topic": topic,
                "founder_answer": "Dispatcher must skip duplicates already in completed, pending, OR dead_letters, and on DeliveryTick/WorkerTick must return WaitingBackoff whenever pending is empty or now_ms < next_retry_at_ms.",
            }
        return {
            "ok": True,
            "topic": topic,
            "founder_answer": "For pricing edge cases, pass concrete --units, --enterprise, and --promo flags to get the exact founder-approved credit cost.",
        }
    assert units is not None, "Provide either --topic or --units/--enterprise/--promo"
    ent = bool(is_enterprise)
    promo = promo_code or ""
    cost = founder_pricing_oracle(units, ent, promo)
    notes: list[str] = []
    if ent and units >= 100:
        notes.append("Enterprise (50% off) and Bulk (>=100, 20% off) stack multiplicatively: raw -> /2 -> *80/100.")
    if ent and units > 0 and (units * 6) // 2 < 5:
        notes.append("Minimum 5-credit floor applies to Enterprise orders too (before promo).")
    if promo == "BETA":
        notes.append('Promo "BETA" (-50 credits, clamped >= 0) applies AFTER the 5-credit minimum floor, so small orders can drop to 0.')
    return {
        "ok": True,
        "input": {"units": units, "is_enterprise": ent, "promo_code": promo},
        "expected_cost": cost,
        "founder_notes": notes or ["Standard pricing rule applied."],
    }


def build_saas_records() -> dict[str, RecordDef]:
    return {
        "QuotaState": RecordDef("QuotaState", (("balances", "Map<Str, Int>"), ("seen_jobs", "Map<Str, Bool>"), ("credits_spent", "Int"), ("accepted_count", "Int"))),
        "QuotaIn": RecordDef("QuotaIn", (("job_id", "Str"), ("tenant", "Str"), ("units", "Int"), ("is_enterprise", "Bool"), ("promo_code", "Str"), ("queue_depth", "Int"), ("max_queue", "Int"))),
        "QuotaOut": RecordDef("QuotaOut", (("status", "QuotaStatus"), ("next_state", "QuotaState"), ("cost_credits", "Int"), ("emit_job", "Bool"))),
        "QueueItem": RecordDef("QueueItem", (("tx_id", "Str"), ("priority", "Int"), ("attempts", "Int"))),
        "DispatchState": RecordDef("DispatchState", (("pending", "List<QueueItem>"), ("completed", "Map<Str, Bool>"), ("dead_letters", "List<Str>"), ("retry_backoff_ms", "Int"), ("next_retry_at_ms", "Int"), ("consec_fails", "Int"))),
        "DispatchIn": RecordDef("DispatchIn", (("event_kind", "DEvent"), ("job_id", "Str"), ("priority", "Int"), ("now_ms", "Int"), ("status_code", "Int"), ("max_queue", "Int"), ("max_retries", "Int"), ("base_backoff_ms", "Int"), ("max_backoff_ms", "Int"))),
        "DispatchOut": RecordDef("DispatchOut", (("action", "DAction"), ("next_state", "DispatchState"))),
    }


def build_saas_enums() -> dict[str, EnumDef]:
    return {
        "QuotaStatus": EnumDef("QuotaStatus", ("Accepted", "AlreadyAccepted", "InvalidUnits", "InsufficientCredits", "QueueFull")),
        "DEvent": EnumDef("DEvent", ("EnqueueJob", "WorkerTick")),
        "DAction": EnumDef("DAction", ("Queued", "SkippedDuplicate", "QueueFull", "WaitingBackoff", "Completed", "RetryScheduled", "DeadLettered")),
    }


def build_saas_env(pricing_brick: TypedBrick | None = None) -> ColEnv:
    recs = build_saas_records()
    helpers: dict[str, TypedBrick] = {}
    sigs: dict[str, HelperSig] = {}
    if pricing_brick is not None:
        helpers["calc_job_cost"] = pricing_brick
        sigs["calc_job_cost"] = HelperSig(
            "calc_job_cost",
            pricing_brick.params,
            pricing_brick.return_ty,
            pricing_brick.merkle_hash,
            ("(>= $ret 0)", "(=> (<= $units 0) (= $ret 0))"),
            "Pure SaaS pricing brick: cost >= 0; units <= 0 => 0",
        )
    return ColEnv(recs, build_saas_enums(), helpers, sigs)


def get_saas_specs() -> dict[str, SaasBoxSpec]:
    specs = (
        SaasBoxSpec("pricing", "calc_job_cost", "pricing.brick", "PureScalar", (("units", "Int"), ("is_enterprise", "Bool"), ("promo_code", "Str")), "Int"),
        SaasBoxSpec("quota", "quota_step", "quota.brick", "Ledger", (("state", "QuotaState"), ("req", "QuotaIn")), "QuotaOut"),
        SaasBoxSpec("dispatcher", "dispatch_step", "dispatcher.brick", "Queue", (("state", "DispatchState"), ("req", "DispatchIn")), "DispatchOut"),
    )
    return {s.box_id: s for s in specs}


def render_saas_schema(box_id: str | None = None) -> str:
    recs = build_saas_records()
    enums = build_saas_enums()
    if box_id == "pricing":
        rkeys: tuple[str, ...] = ()
        ekeys: tuple[str, ...] = ()
        builtins = ("str_len(s: Str) -> Int",)
    elif box_id == "quota":
        rkeys = ("QuotaState", "QuotaIn", "QuotaOut")
        ekeys = ("QuotaStatus",)
        builtins = (
            "calc_job_cost(units: Int, is_enterprise: Bool, promo_code: Str) -> Int",
            "map_contains(m: Map<K, V>, k: K) -> Bool",
            "map_get_or(m: Map<K, V>, k: K, default: V) -> V",
            "map_put(m: Map<K, V>, k: K, v: V) -> Map<K, V>",
        )
    elif box_id == "dispatcher":
        rkeys = ("QueueItem", "DispatchState", "DispatchIn", "DispatchOut")
        ekeys = ("DEvent", "DAction")
        builtins = (
            "map_contains(m: Map<K, V>, k: K) -> Bool",
            "map_put(m: Map<K, V>, k: K, v: V) -> Map<K, V>",
            "list_len(xs: List<T>) -> Int",
            "list_push(xs: List<T>, v: T) -> List<T>",
            "list_push_front(xs: List<T>, v: T) -> List<T>",
            "list_tail(xs: List<T>) -> List<T>",
            "list_head_or(xs: List<T>, default: T) -> T",
            "list_contains(xs: List<T>, v: T) -> Bool",
            "list_contains_tx(xs: List<QueueItem>, job_id: Str) -> Bool [checks QueueItem.tx_id]",
        )
    else:
        rkeys = tuple(recs.keys())
        ekeys = tuple(enums.keys())
        builtins = (
            "calc_job_cost(units: Int, is_enterprise: Bool, promo_code: Str) -> Int",
            "map_contains(m, k) -> Bool",
            "map_get_or(m, k, default) -> V",
            "map_put(m, k, v) -> Map<K, V>",
            "list_len(xs) -> Int",
            "list_push(xs, v) -> List<T>",
            "list_push_front(xs, v) -> List<T>",
            "list_tail(xs) -> List<T>",
            "list_head_or(xs, default) -> T",
            "list_contains(xs, v) -> Bool",
            "list_contains_tx(xs: List<QueueItem>, job_id: Str) -> Bool [checks QueueItem.tx_id]",
        )
    lines = [f"enum {k} {{ {', '.join(enums[k].variants)} }}" for k in ekeys]
    for k in rkeys:
        fs = ", ".join(f"{fn}: {ft}" for fn, ft in recs[k].fields)
        lines.append(f"record {k} {{ {fs} }}")
    for b in builtins:
        lines.append(f"builtin {b}")
    return "\n".join(lines) + "\n"


def compile_saas_pipeline(sources: dict[str, str]) -> tuple[dict[str, TypedBrick], ColEnv]:
    specs = get_saas_specs()
    env0 = build_saas_env()
    pb = check_brick_s5(parse_brick_s5(sources["pricing"]), specs["pricing"].fn_name, specs["pricing"].params, specs["pricing"].return_ty, env0)
    env1 = build_saas_env(pb)
    qb = check_brick_s5(parse_brick_s5(sources["quota"]), specs["quota"].fn_name, specs["quota"].params, specs["quota"].return_ty, env1)
    db = check_brick_s5(parse_brick_s5(sources["dispatcher"]), specs["dispatcher"].fn_name, specs["dispatcher"].params, specs["dispatcher"].return_ty, env1)
    return ({"pricing": pb, "quota": qb, "dispatcher": db}, env1)
