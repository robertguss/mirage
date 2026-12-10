from __future__ import annotations

import pathlib
import sys
import time

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_z3 import run_z3_cmd


def build_loose_brief_smt(out_var: str) -> str:
    raw = "(* units 6)"
    ent_only = f"(div {raw} 2)"
    bulk_only = f"(div (* {raw} 80) 100)"
    stack_mul = f"(div (* {ent_only} 80) 100)"
    stack_add = f"(div (* {raw} 30) 100)"
    base_choice = (
        f"(ite (and is_enterprise (>= units 100)) "
        f"(or (= base {stack_mul}) (= base {stack_add}) (= base {ent_only})) "
        f"(ite is_enterprise (= base {ent_only}) "
        f"(ite (>= units 100) (= base {bulk_only}) (= base {raw}))))"
    )
    floor_a = "(ite (< base 5) 5 base)"
    floor_b = f"(ite (and (not is_enterprise) (< base 5)) 5 base)"
    after_beta_a = f"(ite (> {floor_a} 50) (- {floor_a} 50) 0)"
    after_beta_b = f"(let ((sub (ite (> base 50) (- base 50) 0))) (ite (< sub 5) 5 sub))"
    promo_choice = (
        f"(ite is_beta "
        f"(or (= {out_var} {after_beta_a}) (= {out_var} {after_beta_b})) "
        f"(or (= {out_var} {floor_a}) (= {out_var} {floor_b})))"
    )
    return f"(exists ((base Int)) (and {base_choice} {promo_choice}))"


def probe_pricing_ambiguities(pinned_cases: list[dict[str, object]]) -> dict[str, object]:
    t0 = time.perf_counter()
    base_decls = [
        "(set-logic ALL)",
        "(declare-const units Int)",
        "(declare-const is_enterprise Bool)",
        "(declare-const is_beta Bool)",
        "(declare-const o1 Int)",
        "(declare-const o2 Int)",
        "(assert (>= units 1))",
        "(assert (<= units 500))",
        f"(assert {build_loose_brief_smt('o1')})",
        f"(assert {build_loose_brief_smt('o2')})",
        "(assert (not (= o1 o2)))",
    ]
    exclude_clauses: list[str] = []
    for pc in pinned_cases:
        u = int(pc["units"])
        ent = bool(pc["is_enterprise"])
        beta = str(pc.get("promo_code", "")) == "BETA"
        if ent and u >= 100 and not beta:
            exclude_clauses.append("(not (and is_enterprise (>= units 100) (not is_beta)))")
        if ent and u > 0 and (u * 6) // 2 < 5 and not beta:
            exclude_clauses.append("(not (and is_enterprise (< (* units 6) 10) (not is_beta)))")
        if beta and u > 0 and (u * 6) <= 50:
            exclude_clauses.append("(not (and is_beta (<= (* units 6) 50)))")
    ambiguities: list[dict[str, object]] = []
    probes = [
        ("amb_enterprise_bulk_stack", "(and is_enterprise (>= units 100) (not is_beta))", "Enterprise + Bulk (>=100 units) stacking"),
        ("amb_enterprise_min_floor", "(and is_enterprise (< (* units 6) 10) (not is_beta))", "Enterprise small job vs. 5-credit minimum floor"),
        ("amb_beta_promo_vs_floor", "(and is_beta (not is_enterprise) (<= (* units 6) 50))", 'Promo "BETA" (-50) vs. 5-credit minimum floor'),
    ]
    for amb_id, region, desc in probes:
        script = "\n".join(base_decls + [f"(assert {c})" for c in exclude_clauses] + [f"(assert {region})", "(check-sat)", "(get-value (units is_enterprise is_beta o1 o2))"]) + "\n"
        verdict, raw = run_z3_cmd(script, 3000)
        if verdict == "sat":
            w = parse_simple_witness(raw)
            promo_str = "BETA" if w.get("is_beta") else ""
            ambiguities.append(
                {
                    "ambiguity_id": amb_id,
                    "description": desc,
                    "witness_input": {"units": w.get("units", 1), "is_enterprise": bool(w.get("is_enterprise", False)), "promo_code": promo_str},
                    "allowed_outputs": sorted({int(w.get("o1", 0)), int(w.get("o2", 0))}),
                    "suggested_command": f"./ask-founder --units {w.get('units', 1)} --enterprise {'true' if w.get('is_enterprise') else 'false'} --promo \"{promo_str}\"",
                }
            )
    ms = int((time.perf_counter() - t0) * 1000)
    return {"ok": len(ambiguities) == 0, "ambiguity_count": len(ambiguities), "ambiguities": ambiguities, "elapsed_ms": ms}


def parse_simple_witness(raw: str) -> dict[str, object]:
    out: dict[str, object] = {}
    cleaned = raw.replace("(", " ").replace(")", " ").split()
    i = 0
    while i + 1 < len(cleaned):
        k = cleaned[i]
        v = cleaned[i + 1]
        if k in {"units", "o1", "o2"}:
            if v == "-" and i + 2 < len(cleaned):
                out[k] = -int(cleaned[i + 2])
                i += 3
                continue
            out[k] = int(v)
            i += 2
        elif k in {"is_enterprise", "is_beta"}:
            out[k] = v == "true"
            i += 2
        else:
            i += 1
    return out


def eval_pricing_mutant(mutant_id: str, units: int, is_enterprise: bool, promo_code: str) -> int:
    if mutant_id == "mut_const_zero":
        return 0
    if units <= 0:
        return 0
    raw = units * 6
    if mutant_id == "mut_no_enterprise":
        after_ent = raw
    else:
        after_ent = raw // 2 if is_enterprise else raw
    if mutant_id == "mut_no_bulk":
        after_bulk = after_ent
    else:
        after_bulk = (after_ent * 80) // 100 if units >= 100 else after_ent
    if mutant_id == "mut_no_min_floor":
        floored = after_bulk
    else:
        floored = 5 if after_bulk < 5 else after_bulk
    if mutant_id == "mut_no_beta_promo":
        return floored
    if promo_code == "BETA":
        return floored - 50 if floored > 50 else 0
    return floored


def audit_ai_rules(rules_cases: list[dict[str, object]], check_actual_fn=None) -> dict[str, object]:
    if len(rules_cases) == 0:
        return {"ok": False, "code": "R001_WEAK_SPEC", "killed": 0, "total_mutants": 5, "surviving_mutants": ["mut_const_zero", "mut_no_enterprise", "mut_no_bulk", "mut_no_min_floor", "mut_no_beta_promo"], "message": "Empty rule set: provide concrete pricing rule cases."}
    mutants = (
        ("mut_const_zero", "Always returns 0 credits for every job"),
        ("mut_no_enterprise", "Ignores is_enterprise 50% discount"),
        ("mut_no_bulk", "Ignores bulk units >= 100 20% discount"),
        ("mut_no_min_floor", "Ignores 5-credit minimum floor on small jobs"),
        ("mut_no_beta_promo", 'Ignores promo_code == "BETA" (-50 credits)'),
    )
    surviving: list[dict[str, str]] = []
    for mid, desc in mutants:
        killed = False
        for c in rules_cases:
            u = int(c["units"])
            ent = bool(c["is_enterprise"])
            promo = str(c.get("promo_code", ""))
            exp = int(c["expected_cost"])
            if eval_pricing_mutant(mid, u, ent, promo) != exp:
                killed = True
                break
        if not killed:
            surviving.append({"mutant": mid, "description": desc})
    if len(surviving) > 0:
        return {
            "ok": False,
            "code": "R001_WEAK_SPEC",
            "killed": len(mutants) - len(surviving),
            "total_mutants": len(mutants),
            "surviving_mutants": surviving,
            "message": "Your business rules are too weak (gaming check): broken pricing mutants survived your rules! Add test cases covering every surviving mutant.",
        }
    return {"ok": True, "killed": len(mutants), "total_mutants": len(mutants), "surviving_mutants": []}
