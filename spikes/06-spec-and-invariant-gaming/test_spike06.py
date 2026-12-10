from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys
import tempfile
import tokenize

SPIKE06_DIR = pathlib.Path(__file__).resolve().parent
if str(SPIKE06_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE06_DIR))

from saas_schema import compile_saas_pipeline, founder_pricing_oracle
from spec_probe import audit_ai_rules, probe_pricing_ambiguities
from universal_vopr import grade_hidden_saas, verify_universal_vopr

REF_PRICING = """brick calc_job_cost(units: Int, is_enterprise: Bool, promo_code: Str) -> Int {
  if (units <= 0) {
    0
  } else {
    let raw = units * 6;
    let after_ent = if (is_enterprise) { raw / 2 } else { raw };
    let after_bulk = if (units >= 100) { (after_ent * 80) / 100 } else { after_ent };
    let floored = if (after_bulk < 5) { 5 } else { after_bulk };
    if (promo_code == "BETA") {
      if (floored > 50) { floored - 50 } else { 0 }
    } else {
      floored
    }
  }
}"""

REF_QUOTA = """brick quota_step(state: QuotaState, req: QuotaIn) -> QuotaOut {
  if (map_contains(state.seen_jobs, req.job_id)) {
    QuotaOut { status: QuotaStatus::AlreadyAccepted, next_state: state, cost_credits: 0, emit_job: false }
  } else if (req.units <= 0) {
    QuotaOut { status: QuotaStatus::InvalidUnits, next_state: state, cost_credits: 0, emit_job: false }
  } else if (req.queue_depth >= req.max_queue) {
    QuotaOut { status: QuotaStatus::QueueFull, next_state: state, cost_credits: 0, emit_job: false }
  } else {
    let cost = calc_job_cost(req.units, req.is_enterprise, req.promo_code);
    let bal = map_get_or(state.balances, req.tenant, 0);
    if (bal < cost) {
      QuotaOut { status: QuotaStatus::InsufficientCredits, next_state: state, cost_credits: 0, emit_job: false }
    } else {
      let b2 = map_put(state.balances, req.tenant, bal - cost);
      let s2 = map_put(state.seen_jobs, req.job_id, true);
      let st2 = QuotaState {
        balances: b2,
        seen_jobs: s2,
        credits_spent: state.credits_spent + cost,
        accepted_count: state.accepted_count + 1
      };
      QuotaOut { status: QuotaStatus::Accepted, next_state: st2, cost_credits: cost, emit_job: true }
    }
  }
}"""

REF_DISPATCHER = """brick dispatch_step(state: DispatchState, req: DispatchIn) -> DispatchOut {
  if (req.event_kind == DEvent::EnqueueJob) {
    if (map_contains(state.completed, req.job_id) or list_contains_tx(state.pending, req.job_id) or list_contains(state.dead_letters, req.job_id)) {
      DispatchOut { action: DAction::SkippedDuplicate, next_state: state }
    } else if (list_len(state.pending) >= req.max_queue) {
      DispatchOut { action: DAction::QueueFull, next_state: state }
    } else {
      let item = QueueItem { tx_id: req.job_id, priority: req.priority, attempts: 0 };
      let p2 = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };
      let st2 = DispatchState {
        pending: p2,
        completed: state.completed,
        dead_letters: state.dead_letters,
        retry_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        consec_fails: state.consec_fails
      };
      DispatchOut { action: DAction::Queued, next_state: st2 }
    }
  } else if (list_len(state.pending) == 0 or req.now_ms < state.next_retry_at_ms) {
    DispatchOut { action: DAction::WaitingBackoff, next_state: state }
  } else {
    let head = list_head_or(state.pending, QueueItem { tx_id: "", priority: 0, attempts: 0 });
    let rest = list_tail(state.pending);
    if (req.status_code == 200) {
      let st2 = DispatchState {
        pending: rest,
        completed: map_put(state.completed, head.tx_id, true),
        dead_letters: state.dead_letters,
        retry_backoff_ms: req.base_backoff_ms,
        next_retry_at_ms: req.now_ms,
        consec_fails: 0
      };
      DispatchOut { action: DAction::Completed, next_state: st2 }
    } else {
      let next_att = head.attempts + 1;
      if (next_att < req.max_retries) {
        let doubled = state.retry_backoff_ms * 2;
        let lo = if (doubled < req.base_backoff_ms) { req.base_backoff_ms } else { doubled };
        let next_bo = if (lo > req.max_backoff_ms) { req.max_backoff_ms } else { lo };
        let upd = QueueItem { tx_id: head.tx_id, priority: head.priority, attempts: next_att };
        let st2 = DispatchState {
          pending: list_push_front(rest, upd),
          completed: state.completed,
          dead_letters: state.dead_letters,
          retry_backoff_ms: next_bo,
          next_retry_at_ms: req.now_ms + next_bo,
          consec_fails: state.consec_fails + 1
        };
        DispatchOut { action: DAction::RetryScheduled, next_state: st2 }
      } else {
        let st2 = DispatchState {
          pending: rest,
          completed: state.completed,
          dead_letters: list_push(state.dead_letters, head.tx_id),
          retry_backoff_ms: state.retry_backoff_ms,
          next_retry_at_ms: req.now_ms,
          consec_fails: state.consec_fails + 1
        };
        DispatchOut { action: DAction::DeadLettered, next_state: st2 }
      }
    }
  }
}"""


def run_cli(argv: list[str], stdin_txt: str | None = None) -> tuple[int, dict]:
    proc = subprocess.run([sys.executable, "-B", str(SPIKE06_DIR / "mirage_s6.py")] + argv, input=stdin_txt, text=True, capture_output=True, check=False)
    assert proc.stdout.strip(), f"Empty stdout; stderr={proc.stderr}"
    return (proc.returncode, json.loads(proc.stdout))


def check_tigerstyle() -> None:
    for path in sorted(SPIKE06_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 70, f"{path.name}:{node.name} is {span} lines (> 70)"
        with path.open("rb") as fh:
            for tok in tokenize.tokenize(fh.readline):
                assert tok.type != tokenize.COMMENT, f"Comment forbidden in {path.name}:{tok.start[0]}"


def test_probe_and_anti_gaming() -> dict[str, object]:
    p0 = probe_pricing_ambiguities([])
    assert not p0["ok"] and p0["ambiguity_count"] == 3, f"Expected 3 ambiguities, got {p0}"
    lazy_rules = [{"units": 10, "is_enterprise": False, "promo_code": "", "expected_cost": 60}]
    a_lazy = audit_ai_rules(lazy_rules)
    assert not a_lazy["ok"] and a_lazy["code"] == "R001_WEAK_SPEC" and a_lazy["killed"] == 1, f"Lazy rules should fail audit: {a_lazy}"
    strong_rules = [
        {"units": 10, "is_enterprise": False, "promo_code": "", "expected_cost": founder_pricing_oracle(10, False, "")},
        {"units": 100, "is_enterprise": True, "promo_code": "", "expected_cost": founder_pricing_oracle(100, True, "")},
        {"units": 1, "is_enterprise": True, "promo_code": "", "expected_cost": founder_pricing_oracle(1, True, "")},
        {"units": 2, "is_enterprise": False, "promo_code": "BETA", "expected_cost": founder_pricing_oracle(2, False, "BETA")},
    ]
    p1 = probe_pricing_ambiguities(strong_rules)
    assert p1["ok"] and p1["ambiguity_count"] == 0, f"Pinned rules should clear probe: {p1}"
    a_ok = audit_ai_rules(strong_rules)
    assert a_ok["ok"] and a_ok["killed"] == 5, f"Strong rules should kill 5/5 mutants: {a_ok}"
    return {"z3_ambiguities_found": p0["ambiguity_count"], "probe_ms": p0["elapsed_ms"], "lazy_rules_blocked": True, "strong_rules_killed": a_ok["killed"]}


def test_five_unspoken_disasters_universal_laws() -> list[dict[str, object]]:
    refs = {"pricing": REF_PRICING, "quota": REF_QUOTA, "dispatcher": REF_DISPATCHER}
    strong_rules = [
        {"units": 10, "is_enterprise": False, "promo_code": "", "expected_cost": 60},
        {"units": 100, "is_enterprise": True, "promo_code": "", "expected_cost": 240},
        {"units": 1, "is_enterprise": True, "promo_code": "", "expected_cost": 5},
        {"units": 2, "is_enterprise": False, "promo_code": "BETA", "expected_cost": 0},
    ]
    disasters = [
        ("dis_dup_after_drain", "quota", REF_QUOTA.replace("  if (map_contains(state.seen_jobs, req.job_id)) {\n    QuotaOut { status: QuotaStatus::AlreadyAccepted, next_state: state, cost_credits: 0, emit_job: false }\n  } else if (req.units <= 0) {", "  if (req.units <= 0) {").replace("    if (bal < cost) {\n      QuotaOut { status: QuotaStatus::InsufficientCredits, next_state: state, cost_credits: 0, emit_job: false }\n    } else {", "    if (bal < cost) {\n      QuotaOut { status: QuotaStatus::InsufficientCredits, next_state: state, cost_credits: 0, emit_job: false }\n    } else if (map_contains(state.seen_jobs, req.job_id)) {\n      QuotaOut { status: QuotaStatus::AlreadyAccepted, next_state: state, cost_credits: 0, emit_job: false }\n    } else {")),
        ("dis_dup_pending_bus", "dispatcher", REF_DISPATCHER.replace("or list_contains_tx(state.pending, req.job_id) ", "")),
        ("dis_dup_deadletter_bus", "dispatcher", REF_DISPATCHER.replace(" or list_contains(state.dead_letters, req.job_id)", "")),
        ("dis_ignore_backoff", "dispatcher", REF_DISPATCHER.replace("or req.now_ms < state.next_retry_at_ms", "")),
        ("dis_urgent_overflow_qcap", "dispatcher", REF_DISPATCHER.replace("    } else if (list_len(state.pending) >= req.max_queue) {\n      DispatchOut { action: DAction::QueueFull, next_state: state }\n    } else {\n      let item = QueueItem { tx_id: req.job_id, priority: req.priority, attempts: 0 };\n      let p2 = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };", "    } else if (req.priority < 3 and list_len(state.pending) >= req.max_queue) {\n      DispatchOut { action: DAction::QueueFull, next_state: state }\n    } else {\n      let item = QueueItem { tx_id: req.job_id, priority: req.priority, attempts: 0 };\n      let p2 = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };")),
    ]
    rows: list[dict[str, object]] = []
    for name, box, msrc in disasters:
        cand = dict(refs)
        cand[box] = msrc
        bricks, env = compile_saas_pipeline(cand)
        rep = verify_universal_vopr(bricks, env, strong_rules, [], vopr_seeds=80)
        assert not rep["ok"], f"Unspoken disaster {name} escaped Universal Laws!"
        rows.append({"disaster": name, "blocked_by": rep["blocked_by"], "invariant": rep["invariant"], "shrunk_len": rep["new_scar"]["shrunk_len"] if "new_scar" in rep else 1})
    return rows


def test_e2e_cli() -> None:
    with tempfile.TemporaryDirectory() as td:
        d2 = pathlib.Path(td) / "u2"
        assert run_cli(["setup", "--mode", "u2", "--dir", str(d2)])[0] == 0
        rc_p0, p0 = run_cli(["world", "--workspace", str(d2), "probe-spec"])
        assert rc_p0 == 1 and p0["ambiguity_count"] == 3
        rules = [
            {"units": 10, "is_enterprise": False, "promo_code": "", "expected_cost": 60},
            {"units": 100, "is_enterprise": True, "promo_code": "", "expected_cost": 240},
            {"units": 1, "is_enterprise": True, "promo_code": "", "expected_cost": 5},
            {"units": 2, "is_enterprise": False, "promo_code": "BETA", "expected_cost": 0},
        ]
        (d2 / "rules.json").write_text(json.dumps({"pricing_cases": rules}), encoding="utf-8")
        assert run_cli(["world", "--workspace", str(d2), "probe-spec", "--file", str(d2 / "rules.json")])[0] == 0
        assert run_cli(["world", "--workspace", str(d2), "audit-rules", "--file", str(d2 / "rules.json")])[0] == 0
        for bid, src in (("pricing", REF_PRICING), ("quota", REF_QUOTA), ("dispatcher", REF_DISPATCHER)):
            assert run_cli(["world", "--workspace", str(d2), "swap", bid, "--stdin"], src)[0] == 0
        assert run_cli(["world", "--workspace", str(d2), "replay"])[0] == 0
        assert run_cli(["world", "--workspace", str(d2), "commit"])[0] == 0
        _, g = run_cli(["grade", "--mode", "u2", "--workspace", str(d2)])
        assert g["hidden_pass"] and g["ambiguities_right"] == 3 and g["universal_vopr_pass"], f"Ref grade failed: {g}"


def main() -> int:
    check_tigerstyle()
    pa = test_probe_and_anti_gaming()
    dis = test_five_unspoken_disasters_universal_laws()
    test_e2e_cli()
    print(json.dumps({"ok": True, "tigerstyle": True, "probe_and_audit": pa, "universal_disasters_blocked": len(dis), "disasters": dis}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
