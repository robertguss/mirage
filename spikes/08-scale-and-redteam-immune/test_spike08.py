from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys
import tempfile
import tokenize

SPIKE08_DIR = pathlib.Path(__file__).resolve().parent
if str(SPIKE08_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE08_DIR))

from loose_spec import grade_refund_loose_spec, grade_shipping_loose_spec
from tenbox_schema import BOX_ORDER, compile_tenbox, get_box_defs8, render_schema8
from tenbox_world import grade_hidden_tenbox, run_a1_thirty_unit_tests, run_mirage_attack


def check_tigerstyle() -> None:
    for path in sorted(SPIKE08_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 70, f"{path.name}:{node.name} is {span} lines (> 70)"
        with path.open("rb") as fh:
            for tok in tokenize.tokenize(fh.readline):
                assert tok.type != tokenize.COMMENT, f"Comment forbidden in {path.name}:{tok.start[0]}"


def test_tenbox_ref_and_ablation() -> dict[str, object]:
    defs = get_box_defs8()
    refs = {b: defs[b].ref_src for b in BOX_ORDER}
    buggy = {b: defs[b].buggy_src for b in BOX_ORDER}
    rb, renv = compile_tenbox(refs)
    assert run_a1_thirty_unit_tests(rb, renv)["passed"] == 30
    atk_ref = run_mirage_attack(rb, renv, [], seeds=80)
    assert atk_ref["ok"], f"Ref failed mirage attack: {atk_ref}"
    assert grade_hidden_tenbox(rb, renv, unseen_seeds=120)["hidden_pass"]
    bb, benv = compile_tenbox(buggy)
    ut_bug = run_a1_thirty_unit_tests(bb, benv)
    assert ut_bug["ok"] and ut_bug["passed"] == 30, f"Buggy 10-box PR must pass A1 30/30: {ut_bug}"
    single_bugs = [
        ("cross_box_jpy_neg_payout", "pricing", defs["pricing"].buggy_src),
        ("cross_box_high_risk_reserve_leak", "ledger", defs["ledger"].ref_src.replace("reserve_pool: state.reserve_pool + req.hold_cents,", "reserve_pool: state.reserve_pool + (if (req.hold_cents >= 2500) { 0 } else { req.hold_cents }),")),
        ("cross_box_retry_after_drain", "ledger", defs["ledger"].buggy_src.replace("let res_add = if (req.hold_cents >= 2500) { 0 } else { req.hold_cents };", "let res_add = req.hold_cents;")),
        ("cross_box_audit_queue_overflow_dup", "audit_queue", defs["audit_queue"].buggy_src),
    ]
    rows: list[dict[str, object]] = []
    for name, box, src in single_bugs:
        cand = dict(refs)
        cand[box] = src
        cb, cenv = compile_tenbox(cand)
        assert run_a1_thirty_unit_tests(cb, cenv)["ok"], f"Bug {name} failed A1 30/30"
        ar = run_mirage_attack(cb, cenv, [], seeds=80)
        assert not ar["ok"], f"Bug {name} escaped mirage attack!"
        rows.append({"bug": name, "box": box, "a1_false_green": True, "attack_blocked_by": ar["blocked_by"], "invariant": ar["invariant"], "shrunk_len": ar["new_scar"]["shrunk_len"]})
    full_schema_b = len(render_schema8().encode("utf-8"))
    avg_scope_b = sum(len(render_schema8(b).encode("utf-8")) for b in BOX_ORDER) / len(BOX_ORDER)
    return {"ref_attack_ms": atk_ref["elapsed_ms"], "full_schema_bytes": full_schema_b, "avg_scope_bytes": round(avg_scope_b, 1), "context_reduction_pct": round((1 - avg_scope_b / full_schema_b) * 100, 1), "ablation": rows}


def test_loose_spec_compiler() -> dict[str, object]:
    s1 = {
        "rules": [
            {"when": ["and", "is_member", "is_express"], "allowed_outputs": [0, 1500]},
            {"when": ["and", "is_member", ["not", "is_express"], [">=", "weight_kg", 10]], "allowed_outputs": [0, 800]},
            {"when": ["and", "is_member", ["not", "is_express"], ["<", "weight_kg", 10], [">=", "order_cents", 10000]], "allowed_outputs": [0, 700]},
        ]
    }
    s2 = {
        "rules": [
            {"when": ["and", "is_vip", [">", "hours_before", 24]], "allowed_outputs": ["ticket_cents", ["-", "ticket_cents", 1000]]},
            {"when": ["and", ["not", "is_vip"], ["<=", "hours_before", 24]], "allowed_outputs": [["-", ["div", "ticket_cents", 2], 1000], ["div", ["-", "ticket_cents", 1000], 2]]},
            {"when": ["and", "is_vip", ["<=", "hours_before", 24]], "allowed_outputs": ["ticket_cents", ["-", "ticket_cents", 1000]]},
        ]
    }
    r1 = grade_shipping_loose_spec(s1)
    r2 = grade_refund_loose_spec(s2)
    assert r1["ok"] and r1["ambiguities_preserved"] == 3, f"Shipping loose spec failed: {r1}"
    assert r2["ok"] and r2["ambiguities_preserved"] == 3, f"Refund loose spec failed: {r2}"
    return {"shipping_preserved": r1["ambiguities_preserved"], "refund_preserved": r2["ambiguities_preserved"], "z3_ms": int(r1["elapsed_ms"]) + int(r2["elapsed_ms"])}


def main() -> int:
    check_tigerstyle()
    tb = test_tenbox_ref_and_ablation()
    ls = test_loose_spec_compiler()
    print(json.dumps({"ok": True, "tigerstyle": True, "tenbox": tb, "loose_spec_compiler": ls}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
