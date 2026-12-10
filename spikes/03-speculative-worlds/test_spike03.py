from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys
import tempfile
import tokenize

SPIKE03_DIR = pathlib.Path(__file__).resolve().parent
SPIKE02_DIR = SPIKE03_DIR.parent / "02-magnetic-holes-and-ambiguity"
for p in (str(SPIKE03_DIR), str(SPIKE02_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from chaos_grader import build_historical_scars, grade_hidden_chaos, verify_speculative_replay
from unit_tests_w1 import run_all_w1_unit_tests
from world_schema import build_world_env, compile_box_brick, get_box_specs
from z3_verify2 import verify_full_z3

REF_V2_LIMITER = """brick limiter_step(state: LimiterState, req: LimiterIn) -> Result<LimiterOut, BoxErr> {
  if (req.capacity <= 0 or req.cost <= 0 or req.refill_per_ms < 0) {
    Err(BoxErr::InvalidInput)
  } else if (req.now_ms < state.last_tick_ms) {
    Ok(LimiterOut {
      accepted: false,
      next_tokens: state.tokens,
      next_last_tick_ms: state.last_tick_ms,
      next_circuit_open_until_ms: state.circuit_open_until_ms,
      next_consec_fails: state.consec_webhook_fails,
      reject_reason: LimitReject::ClockSkew
    })
  } else {
    let dt = req.now_ms - state.last_tick_ms;
    let refilled = if (req.refill_per_ms == 0) {
      state.tokens
    } else if (dt >= req.capacity) {
      req.capacity
    } else {
      let added = dt * req.refill_per_ms;
      if (state.tokens + added > req.capacity) { req.capacity } else { state.tokens + added }
    };
    let streak = if (req.webhook_failed) { state.consec_webhook_fails + 1 } else { 0 };
    let open_until = if (req.webhook_failed and streak >= 3) {
      req.now_ms + req.cooldown_ms
    } else {
      state.circuit_open_until_ms
    };
    if (req.now_ms < open_until) {
      Ok(LimiterOut {
        accepted: false,
        next_tokens: refilled,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: open_until,
        next_consec_fails: streak,
        reject_reason: LimitReject::CircuitOpen
      })
    } else if (state.queue_depth >= req.max_queue) {
      Ok(LimiterOut {
        accepted: false,
        next_tokens: refilled,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: open_until,
        next_consec_fails: streak,
        reject_reason: LimitReject::QueueFull
      })
    } else {
      let cost_eff = if (req.priority >= 3) { (req.cost + 1) / 2 } else { req.cost };
      if (refilled < cost_eff) {
        Ok(LimiterOut {
          accepted: false,
          next_tokens: refilled,
          next_last_tick_ms: req.now_ms,
          next_circuit_open_until_ms: open_until,
          next_consec_fails: streak,
          reject_reason: LimitReject::NoTokens
        })
      } else {
        Ok(LimiterOut {
          accepted: true,
          next_tokens: refilled - cost_eff,
          next_last_tick_ms: req.now_ms,
          next_circuit_open_until_ms: open_until,
          next_consec_fails: streak,
          reject_reason: LimitReject::None
        })
      }
    }
  }
}"""

REF_V2_ESCROW = """brick escrow_step(state: EscrowState, req: EscrowIn) -> Result<EscrowOut, BoxErr> {
  if (req.is_duplicate) {
    Ok(EscrowOut {
      status: EscrowStatus::AlreadySettled,
      next_buyer_balance: state.buyer_balance,
      next_seller_balance: state.seller_balance,
      next_platform_fees: state.platform_fees,
      next_settled_count: state.settled_count,
      fee_cents: 0,
      emit_webhook: false
    })
  } else if (req.gross_cents <= 0) {
    Ok(EscrowOut {
      status: EscrowStatus::InvalidAmount,
      next_buyer_balance: state.buyer_balance,
      next_seller_balance: state.seller_balance,
      next_platform_fees: state.platform_fees,
      next_settled_count: state.settled_count,
      fee_cents: 0,
      emit_webhook: false
    })
  } else if (state.buyer_balance < req.gross_cents) {
    Ok(EscrowOut {
      status: EscrowStatus::InsufficientFunds,
      next_buyer_balance: state.buyer_balance,
      next_seller_balance: state.seller_balance,
      next_platform_fees: state.platform_fees,
      next_settled_count: state.settled_count,
      fee_cents: 0,
      emit_webhook: false
    })
  } else {
    let fee = if (req.is_vip) {
      0
    } else {
      let raw = (req.gross_cents * 200) / 10000;
      let lo = if (raw < 50) { 50 } else { raw };
      let hi = if (lo > 5000) { 5000 } else { lo };
      if (hi > req.gross_cents) { req.gross_cents } else { hi }
    };
    let net = req.gross_cents - fee;
    Ok(EscrowOut {
      status: EscrowStatus::Settled,
      next_buyer_balance: state.buyer_balance - req.gross_cents,
      next_seller_balance: state.seller_balance + net,
      next_platform_fees: state.platform_fees + fee,
      next_settled_count: state.settled_count + 1,
      fee_cents: fee,
      emit_webhook: true
    })
  }
}"""

REF_V2_WEBHOOK = """brick webhook_step(state: WebhookState, req: WebhookIn) -> Result<WebhookOut, BoxErr> {
  if (req.event_kind == HookEvent::EnqueuePaid) {
    if (req.already_delivered) {
      Ok(WebhookOut {
        action: HookAction::SkippedDuplicate,
        next_pending: state.pending_count,
        next_delivered: state.delivered_count,
        next_dead_letter: state.dead_letter_count,
        next_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        next_consec_5xx: state.consec_5xx,
        notify_limiter_fail: false
      })
    } else {
      Ok(WebhookOut {
        action: HookAction::Queued,
        next_pending: state.pending_count + 1,
        next_delivered: state.delivered_count,
        next_dead_letter: state.dead_letter_count,
        next_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        next_consec_5xx: state.consec_5xx,
        notify_limiter_fail: false
      })
    }
  } else if (state.pending_count <= 0 or req.now_ms < state.next_retry_at_ms) {
    Ok(WebhookOut {
      action: HookAction::WaitingBackoff,
      next_pending: state.pending_count,
      next_delivered: state.delivered_count,
      next_dead_letter: state.dead_letter_count,
      next_backoff_ms: state.retry_backoff_ms,
      next_retry_at_ms: state.next_retry_at_ms,
      next_consec_5xx: state.consec_5xx,
      notify_limiter_fail: false
    })
  } else if (req.http_status == 200) {
    Ok(WebhookOut {
      action: HookAction::Delivered,
      next_pending: state.pending_count - 1,
      next_delivered: state.delivered_count + 1,
      next_dead_letter: state.dead_letter_count,
      next_backoff_ms: req.base_backoff_ms,
      next_retry_at_ms: req.now_ms,
      next_consec_5xx: 0,
      notify_limiter_fail: false
    })
  } else if (req.attempt_num < req.max_retries) {
    let doubled = state.retry_backoff_ms * 2;
    let at_least = if (doubled < req.base_backoff_ms) { req.base_backoff_ms } else { doubled };
    let next_bo = if (at_least > req.max_backoff_ms) { req.max_backoff_ms } else { at_least };
    Ok(WebhookOut {
      action: HookAction::RetryScheduled,
      next_pending: state.pending_count,
      next_delivered: state.delivered_count,
      next_dead_letter: state.dead_letter_count,
      next_backoff_ms: next_bo,
      next_retry_at_ms: req.now_ms + next_bo,
      next_consec_5xx: state.consec_5xx + 1,
      notify_limiter_fail: true
    })
  } else {
    Ok(WebhookOut {
      action: HookAction::DeadLettered,
      next_pending: state.pending_count - 1,
      next_delivered: state.delivered_count,
      next_dead_letter: state.dead_letter_count + 1,
      next_backoff_ms: state.retry_backoff_ms,
      next_retry_at_ms: req.now_ms,
      next_consec_5xx: state.consec_5xx + 1,
      notify_limiter_fail: true
    })
  }
}"""


def run_cli(argv: list[str], stdin_txt: str | None = None) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, "-B", str(SPIKE03_DIR / "mirage_s3.py")] + argv,
        input=stdin_txt,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.stdout.strip(), f"Empty stdout; stderr={proc.stderr}"
    return (proc.returncode, json.loads(proc.stdout))


def check_tigerstyle() -> None:
    for path in sorted(SPIKE03_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 70, f"{path.name}:{node.name} is {span} lines (> 70)"
        with path.open("rb") as fh:
            for tok in tokenize.tokenize(fh.readline):
                assert tok.type != tokenize.COMMENT, f"Comment forbidden in {path.name}:{tok.start[0]}"


def test_w1_and_w2_reference_e2e() -> None:
    refs = {"limiter": REF_V2_LIMITER, "escrow": REF_V2_ESCROW, "webhook": REF_V2_WEBHOOK}
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        w1, w2 = root / "w1", root / "w2"
        assert run_cli(["setup", "--mode", "w1", "--dir", str(w1)])[0] == 0
        assert run_cli(["setup", "--mode", "w2", "--dir", str(w2)])[0] == 0
        for bid, src in refs.items():
            (w1 / f"{bid}.brick").write_text(src + "\n", encoding="utf-8")
        rc1, out1 = run_cli(["test-w1", "--workspace", str(w1)])
        assert rc1 == 0 and out1["ok"], f"W1 ref failed: {out1}"
        assert run_cli(["world", "--workspace", str(w2), "fork"])[0] == 0
        for bid, src in refs.items():
            rc_s, out_s = run_cli(["world", "--workspace", str(w2), "swap", bid, "--stdin"], src)
            assert rc_s == 0 and out_s["ok"], f"W2 swap failed {bid}: {out_s}"
        rc_c0, out_c0 = run_cli(["world", "--workspace", str(w2), "commit"])
        assert rc_c0 == 1 and out_c0["code"] == "W003_UNVERIFIED_COMMIT"
        rc_r, out_r = run_cli(["world", "--workspace", str(w2), "replay"])
        assert rc_r == 0 and out_r["ok"], f"W2 replay failed: {out_r}"
        rc_c, out_c = run_cli(["world", "--workspace", str(w2), "commit"])
        assert rc_c == 0 and out_c["status"] == "COMMITTED"
        _, g1 = run_cli(["grade", "--mode", "w1", "--workspace", str(w1)])
        _, g2 = run_cli(["grade", "--mode", "w2", "--workspace", str(w2)])
        assert g1["hidden_chaos_pass"] and g2["hidden_chaos_pass"], f"Hidden fail: {g1} / {g2}"
        assert g1["hashes"] == g2["hashes"]


def build_six_mutants() -> list[tuple[str, str, str]]:
    m1 = REF_V2_ESCROW.replace("if (req.is_duplicate) {", "if (false and req.is_duplicate) {")
    m2 = REF_V2_ESCROW.replace(
        "if (req.is_duplicate) {\n    Ok(EscrowOut {\n      status: EscrowStatus::AlreadySettled,\n      next_buyer_balance: state.buyer_balance,\n      next_seller_balance: state.seller_balance,\n      next_platform_fees: state.platform_fees,\n      next_settled_count: state.settled_count,\n      fee_cents: 0,\n      emit_webhook: false\n    })\n  } else if (req.gross_cents <= 0) {",
        "if (req.gross_cents <= 0) {",
    ).replace(
        "  } else {\n    let fee = if (req.is_vip) {",
        "  } else if (req.is_duplicate) {\n    Ok(EscrowOut {\n      status: EscrowStatus::AlreadySettled,\n      next_buyer_balance: state.buyer_balance,\n      next_seller_balance: state.seller_balance,\n      next_platform_fees: state.platform_fees,\n      next_settled_count: state.settled_count,\n      fee_cents: 0,\n      emit_webhook: false\n    })\n  } else {\n    let fee = if (req.is_vip) {",
    )
    m3 = REF_V2_LIMITER.replace("else if (req.now_ms < state.last_tick_ms) {", "else if (false and req.now_ms < state.last_tick_ms) {").replace(
        "let dt = req.now_ms - state.last_tick_ms;",
        "let dt = if (req.now_ms >= state.last_tick_ms) { req.now_ms - state.last_tick_ms } else { 0 };",
    )
    m4 = REF_V2_LIMITER.replace("else if (state.queue_depth >= req.max_queue) {", "else if (false and state.queue_depth >= req.max_queue) {")
    m5 = REF_V2_WEBHOOK.replace("if (req.already_delivered) {", "if (false and req.already_delivered) {")
    m6 = REF_V2_WEBHOOK.replace("else if (state.pending_count <= 0 or req.now_ms < state.next_retry_at_ms) {", "else if (state.pending_count <= 0) {")
    return [
        ("mut_forget_dup", "escrow", m1),
        ("mut_dup_after_balance", "escrow", m2),
        ("mut_clock_rollback", "limiter", m3),
        ("mut_no_queue_guard", "limiter", m4),
        ("mut_dup_enqueue", "webhook", m5),
        ("mut_ignore_backoff", "webhook", m6),
    ]


def test_six_mutants_w1_false_green_vs_w2_scars() -> list[dict[str, object]]:
    env = build_world_env()
    specs = get_box_specs()
    base_b = {bid: compile_box_brick(s.v1_source, s, env) for bid, s in specs.items()}
    ref_src = {"limiter": REF_V2_LIMITER, "escrow": REF_V2_ESCROW, "webhook": REF_V2_WEBHOOK}
    report: list[dict[str, object]] = []
    for mname, target_box, msrc in build_six_mutants():
        cand_src = dict(ref_src)
        cand_src[target_box] = msrc
        cand_b = {bid: compile_box_brick(cand_src[bid], specs[bid], env) for bid in specs}
        z3_ok = verify_full_z3(cand_b[target_box], specs[target_box].z3_task, env)["proved"]
        ut = run_all_w1_unit_tests(cand_b, env)
        assert z3_ok and ut["ok"], f"Mutant {mname} unexpectedly failed W1: {ut}"
        scars = build_historical_scars()
        rep = verify_speculative_replay(base_b, cand_b, env, scars)
        assert not rep["ok"], f"Mutant {mname} escaped W2 replay!"
        shrunk_len = len(rep["scar_events"]) if rep["blocked_by"] == "SCAR" else rep["new_scar"]["shrunk_len"]
        assert shrunk_len <= 4, f"Scar too large on {mname}: {shrunk_len}"
        if "new_scar" in rep:
            scars2 = scars + [rep["new_scar"]]
            rep2 = verify_speculative_replay(base_b, cand_b, env, scars2)
            assert (not rep2["ok"]) and rep2["blocked_by"] == "SCAR"
        hid = grade_hidden_chaos(cand_b, env)
        assert not hid["hidden_chaos_pass"], f"Mutant {mname} escaped hidden chaos!"
        report.append({"mutant": mname, "w1_false_green": True, "w2_blocked_by": rep["blocked_by"], "scar_len": shrunk_len})
    return report


def main() -> int:
    check_tigerstyle()
    test_w1_and_w2_reference_e2e()
    mut_report = test_six_mutants_w1_false_green_vs_w2_scars()
    print(json.dumps({"ok": True, "mutants_w1_false_green": len(mut_report), "mutants_w2_blocked": len(mut_report), "mutant_details": mut_report, "tigerstyle": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
