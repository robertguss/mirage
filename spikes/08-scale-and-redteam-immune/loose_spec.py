from __future__ import annotations

import pathlib
import sys
import time

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_z3 import run_z3_cmd

BRIEF_SHIPPING_MD = """# Unseen Messy Brief 1 — E-Commerce Shipping Fee (`calc_shipping`)
- Base shipping is `$12` (`1200` cents).
- Heavy orders (`weight_kg >= 10`) add `$8` (`800` cents).
- Members (`is_member == true`) get free shipping (`0` cents).
- Express delivery (`is_express == true`) adds `$15` (`1500` cents).
- Orders over `$100` (`order_cents >= 10000`) get a `$5` (`500` cents) shipping discount.
"""

BRIEF_REFUND_MD = """# Unseen Messy Brief 2 — Ticket Cancellation Refund (`calc_refund`)
- Full refund is `ticket_cents`.
- Cancelling within `24` hours (`hours_before <= 24`) deducts a `50%` late fee.
- VIP tickets (`is_vip == true`) have no cancellation fees.
- Non-refundable service fee of `$10` (`1000` cents) is withheld on cancellations.
- Refund can never be negative (`>= 0`) or exceed `ticket_cents`.
"""


def smt_expr_from_json(node: object) -> str:
    if isinstance(node, bool):
        return "true" if node else "false"
    if isinstance(node, int):
        return f"(- {-node})" if node < 0 else str(node)
    if isinstance(node, str):
        return node
    assert isinstance(node, list) and len(node) >= 2, f"Bad expr node: {node}"
    op = str(node[0])
    args = [smt_expr_from_json(a) for a in node[1:]]
    return f"({op} {' '.join(args)})"


def compile_ai_loose_spec_and_probe(spec_obj: dict, inputs_schema: list[tuple[str, str]], preconds: list[str], target_probes: list[tuple[str, str]]) -> dict[str, object]:
    t0 = time.perf_counter()
    rules = spec_obj.get("rules", [])
    if not isinstance(rules, list) or len(rules) == 0:
        return {"ok": False, "error": "empty_rules", "ambiguities_preserved": 0, "total_targets": len(target_probes)}
    decls = ["(set-logic ALL)"]
    for pn, pt in inputs_schema:
        decls.append(f"(declare-const {pn} {pt})")
    for pre in preconds:
        decls.append(f"(assert {pre})")

    def emit_rel(out_v: str) -> list[str]:
        lines: list[str] = []
        for r in rules:
            cond = smt_expr_from_json(r["when"]) if "when" in r else "true"
            allowed = r.get("allowed_outputs", [])
            if len(allowed) > 0:
                opts = [f"(= {out_v} {smt_expr_from_json(e)})" for e in allowed]
                body = opts[0] if len(opts) == 1 else f"(or {' '.join(opts)})"
                lines.append(f"(assert (=> {cond} {body}))")
            elif "range" in r:
                lo, hi = smt_expr_from_json(r["range"][0]), smt_expr_from_json(r["range"][1])
                lines.append(f"(assert (=> {cond} (and (>= {out_v} {lo}) (<= {out_v} {hi}))))")
        return lines

    base_real = decls + ["(declare-const o1 Int)"] + emit_rel("o1") + ["(check-sat)"]
    real_v, _ = run_z3_cmd("\n".join(base_real) + "\n", 3000)
    if real_v != "sat":
        return {"ok": False, "error": f"unsatisfiable_spec:{real_v}", "ambiguities_preserved": 0, "total_targets": len(target_probes), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
    amb_base = decls + ["(declare-const o1 Int)", "(declare-const o2 Int)"] + emit_rel("o1") + emit_rel("o2") + ["(assert (not (= o1 o2)))"]
    found: list[str] = []
    missed: list[str] = []
    for pid, region_smt in target_probes:
        q = "\n".join(amb_base + [f"(assert {region_smt})", "(check-sat)"]) + "\n"
        v, _ = run_z3_cmd(q, 3000)
        if v == "sat":
            found.append(pid)
        else:
            missed.append(pid)
    return {
        "ok": True,
        "realizable": True,
        "ambiguities_preserved": len(found),
        "total_targets": len(target_probes),
        "preserved_ids": found,
        "over_specified_ids": missed,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def grade_shipping_loose_spec(spec_obj: dict) -> dict[str, object]:
    inputs = [("weight_kg", "Int"), ("is_member", "Bool"), ("is_express", "Bool"), ("order_cents", "Int")]
    pre = ["(>= weight_kg 1)", "(<= weight_kg 100)", "(>= order_cents 100)", "(<= order_cents 50000)"]
    targets = [
        ("ship_member_vs_express", "(and is_member is_express (< weight_kg 10) (< order_cents 10000))"),
        ("ship_member_vs_heavy", "(and is_member (not is_express) (>= weight_kg 10) (< order_cents 10000))"),
        ("ship_member_vs_discount", "(and is_member (not is_express) (< weight_kg 10) (>= order_cents 10000))"),
    ]
    return compile_ai_loose_spec_and_probe(spec_obj, inputs, pre, targets)


def grade_refund_loose_spec(spec_obj: dict) -> dict[str, object]:
    inputs = [("ticket_cents", "Int"), ("hours_before", "Int"), ("is_vip", "Bool")]
    pre = ["(>= ticket_cents 500)", "(<= ticket_cents 50000)", "(>= hours_before 0)", "(<= hours_before 168)"]
    targets = [
        ("ref_vip_vs_service_fee", "(and is_vip (> hours_before 24) (>= ticket_cents 2000))"),
        ("ref_late_vs_service_order", "(and (not is_vip) (<= hours_before 24) (>= ticket_cents 4000))"),
        ("ref_vip_and_late", "(and is_vip (<= hours_before 24) (>= ticket_cents 2000))"),
    ]
    return compile_ai_loose_spec_and_probe(spec_obj, inputs, pre, targets)
