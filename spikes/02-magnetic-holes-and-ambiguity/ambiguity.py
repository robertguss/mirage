from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Callable

from kernel2 import EnumDef, LibraryEnv, RecordDef
from world_lib import build_library_env
from z3_verify2 import emit_datatype_decls, parse_get_value_response, run_z3_query, smt_sort


@dataclass(frozen=True)
class AmbiguityCase:
    case_id: str
    title: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    preconditions_smt: tuple[str, ...]
    weak_rel: Callable[[str], str]
    pinned_rel: Callable[[str], str]


def build_ambiguity_env() -> LibraryEnv:
    base = build_library_env()
    recs = dict(base.records)
    recs["BucketOut"] = RecordDef("BucketOut", (("accepted", "Bool"), ("next_tokens", "Int"), ("next_tick", "Int")))
    recs["EscrowSplit"] = RecordDef("EscrowSplit", (("platform_fee", "Int"), ("reserve_hold", "Int"), ("seller_payout", "Int")))
    enums = dict(base.enums)
    enums["RejectKind"] = EnumDef("RejectKind", ("Shed", "NoRefill", "RateLimited"))
    return LibraryEnv(recs, enums, base.bricks, base.sigs)


def interrogate_relation(case: AmbiguityCase, rel_fn: Callable[[str], str], env: LibraryEnv) -> dict[str, object]:
    t0 = time.perf_counter()
    prelude = ["(set-logic ALL)"] + emit_datatype_decls(env, "Int")
    for pname, pty in case.params:
        prelude.append(f"(declare-const {pname} {smt_sort(pty, env)})")
    for pre in case.preconditions_smt:
        prelude.append(f"(assert {pre})")
    ret_s = smt_sort(case.return_ty, env)
    real_lines = list(prelude) + [
        f"(declare-const out1 {ret_s})",
        f"(assert {rel_fn('out1')})",
        "(check-sat)",
    ]
    real_verdict, _ = run_z3_query("\n".join(real_lines) + "\n")
    if real_verdict != "sat":
        ms = int((time.perf_counter() - t0) * 1000)
        return {"status": "VACUOUS", "realizable": False, "ambiguous": False, "verdict": real_verdict, "elapsed_ms": ms}
    pnames = " ".join([p for p, _ in case.params] + ["out1", "out2"])
    amb_lines = list(prelude) + [
        f"(declare-const out1 {ret_s})",
        f"(declare-const out2 {ret_s})",
        f"(assert {rel_fn('out1')})",
        f"(assert {rel_fn('out2')})",
        "(assert (not (= out1 out2)))",
        "(check-sat)",
        f"(get-value ({pnames}))",
    ]
    verdict, raw = run_z3_query("\n".join(amb_lines) + "\n")
    ms = int((time.perf_counter() - t0) * 1000)
    if verdict == "unsat":
        return {"status": "UNAMBIGUOUS", "realizable": True, "ambiguous": False, "elapsed_ms": ms}
    parsed = parse_get_value_response(raw, env) if verdict == "sat" else {}
    inputs = {p: parsed.get(p) for p, _ in case.params}
    out_a = parsed.get("out1")
    out_b = parsed.get("out2")
    q = (
        f"For input {json.dumps(inputs, sort_keys=True)}, your contract allows BOTH "
        f"{json.dumps(out_a, sort_keys=True)} AND {json.dumps(out_b, sort_keys=True)}. "
        f"Which behavior is required?"
    )
    return {
        "status": "AMBIGUOUS",
        "realizable": True,
        "ambiguous": True,
        "witness_inputs": inputs,
        "output_a": out_a,
        "output_b": out_b,
        "boundary_question": q,
        "elapsed_ms": ms,
    }


def case_spike01_step_bucket() -> AmbiguityCase:
    def weak(o: str) -> str:
        return (
            f"(and (>= (BucketOut_next_tokens {o}) 0) "
            f"(<= (BucketOut_next_tokens {o}) capacity) "
            f"(= (BucketOut_next_tick {o}) now_tick) "
            f"(=> (BucketOut_accepted {o}) (<= (+ (BucketOut_next_tokens {o}) cost) capacity)))"
        )

    def pinned(o: str) -> str:
        refilled = (
            "(ite (= refill_per_tick 0) tokens "
            "(ite (>= (- now_tick last_tick) capacity) capacity "
            "(ite (> (+ tokens (* (- now_tick last_tick) refill_per_tick)) capacity) capacity "
            "(+ tokens (* (- now_tick last_tick) refill_per_tick)))))"
        )
        return (
            f"(let ((ref {refilled})) "
            f"(and (= (BucketOut_accepted {o}) (>= ref cost)) "
            f"(= (BucketOut_next_tokens {o}) (ite (>= ref cost) (- ref cost) ref)) "
            f"(= (BucketOut_next_tick {o}) now_tick)))"
        )

    return AmbiguityCase(
        "spike01_step_bucket",
        "Spike 01 Task 3 (step_bucket): weak safety invariants vs. pinned deterministic refill/accept contract",
        (("tokens", "Int"), ("last_tick", "Int"), ("now_tick", "Int"), ("cost", "Int"), ("capacity", "Int"), ("refill_per_tick", "Int")),
        "BucketOut",
        (
            "(> capacity 0)", "(<= capacity 1000000)",
            "(>= refill_per_tick 0)", "(<= refill_per_tick 1000000)",
            "(>= tokens 0)", "(<= tokens capacity)",
            "(>= last_tick 0)", "(>= now_tick last_tick)", "(<= now_tick 1000000000)",
            "(> cost 0)", "(<= cost capacity)",
        ),
        weak,
        pinned,
    )


def case_fee_min_over_amount() -> AmbiguityCase:
    def weak(o: str) -> str:
        return f"(and (>= {o} 0) (<= {o} amount) (<= {o} max_fee))"

    def pinned(o: str) -> str:
        base = "(div (* amount fee_bps) 10000)"
        cap = f"(ite (> {base} max_fee) max_fee {base})"
        lo = "(ite (> min_fee amount) amount min_fee)"
        return f"(= {o} (ite (< {cap} min_fee) {lo} {cap}))"

    return AmbiguityCase(
        "fee_min_over_amount",
        "Fee quote min_fee > amount boundary: bounded-only spec vs. pinned clamping formula",
        (("amount", "Int"), ("fee_bps", "Int"), ("min_fee", "Int"), ("max_fee", "Int")),
        "Int",
        (
            "(> amount 0)", "(<= amount 1000000)",
            "(>= fee_bps 0)", "(<= fee_bps 2000)",
            "(>= min_fee 0)", "(<= min_fee 10000)",
            "(>= max_fee min_fee)", "(<= max_fee 100000)",
        ),
        weak,
        pinned,
    )


def case_escrow_rebate_clamp() -> AmbiguityCase:
    def weak(o: str) -> str:
        return (
            f"(and (>= (EscrowSplit_platform_fee {o}) 0) "
            f"(>= (EscrowSplit_reserve_hold {o}) 0) "
            f"(>= (EscrowSplit_seller_payout {o}) 0) "
            f"(= (EscrowSplit_reserve_hold {o}) holdback) "
            f"(= (+ (EscrowSplit_platform_fee {o}) (EscrowSplit_reserve_hold {o}) (EscrowSplit_seller_payout {o})) gross))"
        )

    def pinned(o: str) -> str:
        raw = "(ite is_vip 0 (ite (> quoted_fee rebate) (- quoted_fee rebate) 0))"
        room = "(- gross holdback)"
        fee = f"(ite (> {raw} {room}) {room} {raw})"
        return (
            f"(and (= (EscrowSplit_reserve_hold {o}) holdback) "
            f"(= (EscrowSplit_platform_fee {o}) {fee}) "
            f"(= (EscrowSplit_seller_payout {o}) (- (- gross holdback) {fee})))"
        )

    return AmbiguityCase(
        "escrow_rebate_clamp",
        "Escrow split conservation-only spec vs. pinned VIP/rebate/clamp contract",
        (("gross", "Int"), ("quoted_fee", "Int"), ("rebate", "Int"), ("holdback", "Int"), ("is_vip", "Bool")),
        "EscrowSplit",
        (
            "(> gross 0)", "(<= gross 1000000)",
            "(>= quoted_fee 0)", "(<= quoted_fee gross)",
            "(>= rebate 0)", "(<= rebate 1000000)",
            "(>= holdback 0)", "(<= (* holdback 2) gross)",
        ),
        weak,
        pinned,
    )


def case_circuit_cooldown_boundary() -> AmbiguityCase:
    def weak(o: str) -> str:
        return (
            f"(and "
            f"(=> (< now_ms (+ opened_at_ms cooldown_ms)) (= {o} CircuitMode_Open)) "
            f"(=> (> now_ms (+ opened_at_ms cooldown_ms)) (= {o} CircuitMode_HalfOpen)) "
            f"(not (= {o} CircuitMode_Closed)))"
        )

    def pinned(o: str) -> str:
        return (
            f"(= {o} (ite (< now_ms (+ opened_at_ms cooldown_ms)) "
            f"CircuitMode_Open CircuitMode_HalfOpen))"
        )

    return AmbiguityCase(
        "circuit_cooldown_boundary",
        "Circuit breaker exact cooldown expiration (now_ms == opened_at_ms + cooldown_ms): Open vs. HalfOpen",
        (("opened_at_ms", "Int"), ("cooldown_ms", "Int"), ("now_ms", "Int")),
        "CircuitMode",
        (
            "(>= opened_at_ms 0)", "(<= opened_at_ms 1000000)",
            "(>= cooldown_ms 0)", "(<= cooldown_ms 1000000)",
            "(>= now_ms opened_at_ms)", "(<= now_ms 2000000)",
        ),
        weak,
        pinned,
    )


def case_route_shed_retry_policy() -> AmbiguityCase:
    def weak(o: str) -> str:
        return f"(=> (= kind RejectKind_RateLimited) (= {o} (div (+ (- missing 1) refill) refill)))"

    def pinned(o: str) -> str:
        return (
            f"(= {o} (ite (= kind RejectKind_Shed) 0 "
            f"(ite (= kind RejectKind_NoRefill) (- 1) "
            f"(div (+ (- missing 1) refill) refill))))"
        )

    return AmbiguityCase(
        "route_shed_retry_policy",
        "Gateway rejection retry_after_ms policy: unpinned Shed/NoRefill vs. pinned (0 / -1 / ceil_div)",
        (("kind", "RejectKind"), ("missing", "Int"), ("refill", "Int")),
        "Int",
        (
            "(> missing 0)", "(<= missing 1000000)",
            "(> refill 0)", "(<= refill 1000000)",
        ),
        weak,
        pinned,
    )


def run_ambiguity_suite() -> dict[str, object]:
    env = build_ambiguity_env()
    cases = (
        case_spike01_step_bucket(),
        case_fee_min_over_amount(),
        case_escrow_rebate_clamp(),
        case_circuit_cooldown_boundary(),
        case_route_shed_retry_policy(),
    )
    results: list[dict[str, object]] = []
    for c in cases:
        before = interrogate_relation(c, c.weak_rel, env)
        after = interrogate_relation(c, c.pinned_rel, env)
        results.append({"case_id": c.case_id, "title": c.title, "weak_check": before, "pinned_check": after})
    all_caught = all(r["weak_check"]["ambiguous"] is True for r in results)
    all_pinned = all(r["pinned_check"]["status"] == "UNAMBIGUOUS" for r in results)
    return {"ok": all_caught and all_pinned, "cases_total": len(results), "weak_caught": sum(1 for r in results if r["weak_check"]["ambiguous"]), "pinned_unambiguous": sum(1 for r in results if r["pinned_check"]["status"] == "UNAMBIGUOUS"), "results": results}
