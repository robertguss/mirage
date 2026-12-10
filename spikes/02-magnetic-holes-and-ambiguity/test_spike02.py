from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys
import tempfile
import tokenize

SPIKE02_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SPIKE02_DIR))

from ambiguity import run_ambiguity_suite
from kernel2 import format_expr_r4, parse_brick_r4, parse_expr_r4
from mirage_s2 import SPIKE01_DIR, load_spike01_pinned_task3
from stress_world import STRESS1_BROKEN_V1_BODY, build_stress_env, get_stress_tasks
from workbench import save_draft, wb_fill, wb_open
from world_lib import build_library_env, get_spike2_tasks

REF_TASK1_BODY = """if (acct.is_frozen) {
  Err(ClearErr::AccountFrozen)
} else if (req.gross_cents <= 0) {
  Err(ClearErr::InvalidAmount)
} else {
  let band = risk_tier(acct.age_days, acct.dispute_count);
  let limit = daily_limit_for(band, policy);
  if (acct.spent_today_cents + req.gross_cents > limit) {
    Err(ClearErr::DailyLimitExceeded)
  } else {
    let quote = compute_fee_quote(req.gross_cents, band, policy);
    let fee = if (req.is_vip) { 0 } else { quote.fee_cents };
    let holdback = apply_holdback(req.gross_cents, quote.holdback_bps);
    let total_debit = req.gross_cents + fee;
    if (total_debit > acct.balance_cents) {
      Err(ClearErr::InsufficientFunds)
    } else {
      Ok(ClearReceipt {
        new_balance_cents: acct.balance_cents - total_debit,
        new_spent_today_cents: acct.spent_today_cents + req.gross_cents,
        fee_cents: fee,
        holdback_cents: holdback,
        settled_cents: req.gross_cents - holdback,
        band: band
      })
    }
  }
}"""

REF_TASK2_BODY = """if (buyer.is_frozen or seller.is_frozen) {
  Err(ClearErr::AccountFrozen)
} else if (order.gross_cents <= 0) {
  Err(ClearErr::InvalidAmount)
} else if (order.rebate_cents < 0) {
  Err(ClearErr::NegativeRebate)
} else if (buyer.balance_cents < order.gross_cents) {
  Err(ClearErr::InsufficientFunds)
} else {
  let sband = risk_tier(seller.age_days, seller.dispute_count);
  let quote = compute_fee_quote(order.gross_cents, sband, policy);
  let reserve = apply_holdback(order.gross_cents, quote.holdback_bps);
  let raw_fee = if (order.is_vip) {
    0
  } else if (quote.fee_cents > order.rebate_cents) {
    quote.fee_cents - order.rebate_cents
  } else {
    0
  };
  let max_fee = order.gross_cents - reserve;
  let fee = if (raw_fee > max_fee) { max_fee } else { raw_fee };
  let payout = order.gross_cents - fee - reserve;
  Ok(SplitOut {
    buyer_after_cents: buyer.balance_cents - order.gross_cents,
    seller_after_cents: seller.balance_cents + payout,
    platform_fee_cents: fee,
    reserve_hold_cents: reserve,
    seller_payout_cents: payout
  })
}"""

REF_TASK3_BODY = """if (now_ms < gate.last_tick_ms) {
  Err(RouteErr::ClockSkew)
} else if (req.token_cost <= 0) {
  Err(RouteErr::InvalidCost)
} else if (req.token_cost > req.capacity) {
  Err(RouteErr::CostOverCapacity)
} else {
  let dt = now_ms - gate.last_tick_ms;
  let refilled = if (req.refill_per_ms == 0) {
    gate.tokens
  } else if (dt >= req.capacity) {
    req.capacity
  } else {
    let added = dt * req.refill_per_ms;
    if (gate.tokens + added > req.capacity) { req.capacity } else { gate.tokens + added }
  };
  if (gate.circuit == CircuitMode::Open and now_ms < gate.opened_at_ms + gate.cooldown_ms) {
    Ok(RouteDecision {
      accepted: false,
      lane: RouteLane::Shed,
      next_circuit: CircuitMode::Open,
      next_tokens: refilled,
      next_tick_ms: now_ms,
      retry_after_ms: (gate.opened_at_ms + gate.cooldown_ms) - now_ms
    })
  } else {
    let eff_circuit = if (gate.circuit == CircuitMode::Open) { CircuitMode::HalfOpen } else { gate.circuit };
    let lane = classify_route(req.priority, gate.error_rate_bps);
    if (lane == RouteLane::Shed) {
      Ok(RouteDecision {
        accepted: false,
        lane: lane,
        next_circuit: eff_circuit,
        next_tokens: refilled,
        next_tick_ms: now_ms,
        retry_after_ms: 0
      })
    } else if (refilled >= req.token_cost) {
      Ok(RouteDecision {
        accepted: true,
        lane: lane,
        next_circuit: eff_circuit,
        next_tokens: refilled - req.token_cost,
        next_tick_ms: now_ms,
        retry_after_ms: 0
      })
    } else {
      let retry = if (req.refill_per_ms == 0) { -1 } else { ceil_div_pos(req.token_cost - refilled, req.refill_per_ms) };
      Ok(RouteDecision {
        accepted: false,
        lane: lane,
        next_circuit: eff_circuit,
        next_tokens: refilled,
        next_tick_ms: now_ms,
        retry_after_ms: retry
      })
    }
  }
}"""


def run_cli(argv: list[str], stdin_txt: str | None = None) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, "-B", str(SPIKE02_DIR / "mirage_s2.py")] + argv,
        input=stdin_txt,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.stdout.strip(), f"Empty stdout; stderr={proc.stderr}"
    return (proc.returncode, json.loads(proc.stdout))


def check_tigerstyle() -> None:
    for path in sorted(SPIKE02_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 70, f"{path.name}:{node.name} is {span} lines (> 70)"
        with path.open("rb") as fh:
            for tok in tokenize.tokenize(fh.readline):
                assert tok.type != tokenize.COMMENT, f"Comment forbidden in {path.name}:{tok.start[0]}"


def test_f1_and_f3_parity() -> None:
    tasks = get_spike2_tasks()
    refs = {"task1": REF_TASK1_BODY, "task2": REF_TASK2_BODY, "task3": REF_TASK3_BODY}
    for tid, body in refs.items():
        e1 = parse_expr_r4(body, allow_holes=False)
        e2 = parse_expr_r4(format_expr_r4(e1), allow_holes=False)
        assert e1 == e2, f"Format roundtrip failed on {tid}"
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        f1_dir, f3_dir = root / "f1", root / "f3"
        assert run_cli(["setup", "--mode", "f1", "--dir", str(f1_dir)])[0] == 0
        assert run_cli(["setup", "--mode", "f3", "--dir", str(f3_dir)])[0] == 0
        for tid in ("task1", "task2", "task3"):
            t = tasks[tid]
            ps = ", ".join(f"{p}: {ty}" for p, ty in t.params)
            src = f"brick {t.brick_name}({ps}) -> {t.return_ty} {{\n{refs[tid]}\n}}\n"
            (f1_dir / f"{tid}.brick").write_text(src, encoding="utf-8")
            rc, out = run_cli(["check", "--workspace", str(f1_dir), tid, f"{tid}.brick"])
            assert rc == 0 and out["ok"], f"F1 ref failed {tid}: {out}"
            rc_o, out_o = run_cli(["wb", "--workspace", str(f3_dir), "open", tid])
            assert rc_o == 0 and out_o["status"] == "OPEN"
            rc_f, out_f = run_cli(["wb", "--workspace", str(f3_dir), "fill", tid, "?0", "--stdin"], refs[tid])
            assert rc_f == 0 and out_f["status"] == "SEALED", f"F3 ref failed {tid}: {out_f}"
            assert out_f["merkle_hash"] == out["merkle_hash"], f"Merkle hash mismatch on {tid}"
        _, g1 = run_cli(["grade", "--workspace", str(f1_dir), "--mode", "f1"])
        _, g3 = run_cli(["grade", "--workspace", str(f3_dir), "--mode", "f3"])
        for row in g1["tasks"] + g3["tasks"]:
            assert row["z3_pass"] and row["hidden_pass"], f"Grade failure: {row}"


def test_partial_acceptance_magnetic_holes() -> None:
    env = build_library_env()
    tasks = get_spike2_tasks()
    with tempfile.TemporaryDirectory() as td:
        sdir = pathlib.Path(td) / ".mirage_wb"
        t1 = tasks["task1"]
        op = wb_open(sdir, t1, env)
        assert "ClearReceipt" in op["world"]["records"] and "RouteDecision" not in op["world"]["records"]
        broken_typo = REF_TASK1_BODY.replace("acct.dispute_count", "acct.disputes")
        r1 = wb_fill(sdir, t1, env, "?0", broken_typo)
        assert r1["status"] == "PARTIAL_ACCEPTED" and len(r1["open_holes"]) == 1
        d0 = r1["diagnostics"][0]
        assert d0["code"] == "T015_NO_FIELD" and "acct.dispute_count" in d0["did_you_mean"]
        r2 = wb_fill(sdir, t1, env, str(d0["hole_id"]), "acct.dispute_count")
        assert r2["status"] == "SEALED"
        t2 = tasks["task2"]
        wb_open(sdir, t2, env)
        no_clamp = REF_TASK2_BODY.replace("let fee = if (raw_fee > max_fee) { max_fee } else { raw_fee };", "let fee = raw_fee;")
        r3 = wb_fill(sdir, t2, env, "?0", no_clamp)
        assert r3["status"] == "PARTIAL_ACCEPTED" and r3["diagnostics"][0]["code"] == "Z003_CONTRACT_FAIL"
        assert "AccountFrozen" in r3["skeleton"] and len(r3["open_holes"]) == 1
        t3 = tasks["task3"]
        wb_open(sdir, t3, env)
        ovf = REF_TASK3_BODY.replace("else if (dt >= req.capacity) {\n    req.capacity\n  } else {", "else {")
        r4 = wb_fill(sdir, t3, env, "?0", ovf)
        assert r4["status"] == "PARTIAL_ACCEPTED" and r4["diagnostics"][0]["code"] == "Z002_SAFETY_FAIL"
        sdir2 = pathlib.Path(td) / ".mirage_wb2"
        wb_open(sdir2, t1, env)
        missing_rec = REF_TASK1_BODY.replace("fee_cents: fee,\n        holdback_cents: holdback,\n        ", "")
        r5 = wb_fill(sdir2, t1, env, "?0", missing_rec)
        assert r5["status"] == "PARTIAL_ACCEPTED" and len(r5["open_holes"]) == 2
        assert all(d["code"] == "T013_MISSING_FIELD" for d in r5["diagnostics"])


def test_f1_negative_rejections() -> None:
    tasks = get_spike2_tasks()
    with tempfile.TemporaryDirectory() as td:
        f1_dir = pathlib.Path(td) / "f1"
        run_cli(["setup", "--mode", "f1", "--dir", str(f1_dir)])
        t1 = tasks["task1"]
        ps = ", ".join(f"{p}: {ty}" for p, ty in t1.params)
        (f1_dir / "hole.brick").write_text(f"brick {t1.brick_name}({ps}) -> {t1.return_ty} {{ ?0 }}\n", encoding="utf-8")
        rc, out = run_cli(["check", "--workspace", str(f1_dir), "task1", "hole.brick"])
        assert rc == 1 and out["code"] == "P006_HOLE_FORBIDDEN"


def test_h15_ambiguity_and_pinned_spike01() -> None:
    suite = run_ambiguity_suite()
    assert suite["ok"] and suite["weak_caught"] == 5 and suite["pinned_unambiguous"] == 5
    if str(SPIKE01_DIR) not in sys.path:
        sys.path.insert(0, str(SPIKE01_DIR))
    from ir import SpikeError, check_brick
    from parse_text import parse_text
    from z3_verify import verify_brick_z3

    pinned_t3 = load_spike01_pinned_task3()
    buggy_luna = """brick step_bucket(state: Bucket, now: Int, cost: Int, capacity: Int, refill_per_tick: Int) -> Result<StepOut, LimiterErr> {
  if (now < state.last_tick) { Err(LimiterErr::ClockRegression) }
  else if (cost <= 0) { Err(LimiterErr::InvalidCost) }
  else if (cost > capacity) { Err(LimiterErr::CostExceedsCapacity) }
  else {
    let dt = now - state.last_tick;
    let refilled = if (refill_per_tick == 0 or dt >= capacity) { capacity }
      else { let add = dt * refill_per_tick; if (state.tokens + add > capacity) { capacity } else { state.tokens + add } };
    if (refilled >= cost) { Ok(StepOut { allowed: true, next: Bucket { tokens: refilled - cost, last_tick: now }, wait_ticks: 0 }) }
    else { let w = if (refill_per_tick == 0) { -1 } else { ((cost - refilled) + refill_per_tick - 1) / refill_per_tick };
      Ok(StepOut { allowed: false, next: Bucket { tokens: refilled, last_tick: now }, wait_ticks: w }) }
  }
}"""
    tb_bug = check_brick(parse_text(buggy_luna, False), pinned_t3.tenv, False)
    caught = False
    try:
        verify_brick_z3(tb_bug, pinned_t3)
    except SpikeError as exc:
        caught = exc.code == "Z003_CONTRACT_FAIL"
    assert caught, "Pinned Spike 01 Task 3 MUST reject gpt-6-luna's merged refill==0 bug"
    good_ref = buggy_luna.replace("if (refill_per_tick == 0 or dt >= capacity) { capacity }", "if (refill_per_tick == 0) { state.tokens } else if (dt >= capacity) { capacity }")
    tb_good = check_brick(parse_text(good_ref, False), pinned_t3.tenv, False)
    assert verify_brick_z3(tb_good, pinned_t3)["proved"]


def test_stress_world_smoke() -> None:
    env = build_stress_env()
    tasks = get_stress_tasks()
    assert len(env.records) == 55 and len(env.bricks) == 37
    with tempfile.TemporaryDirectory() as td:
        sdir = pathlib.Path(td) / ".mirage_wb"
        save_draft(sdir, "stress1", parse_expr_r4(STRESS1_BROKEN_V1_BODY, True), 1, False, "")
        op = wb_open(sdir, tasks["stress1"], env)
        assert op["status"] == "PARTIAL_ACCEPTED" and len(op["open_holes"]) == 6


def main() -> int:
    check_tigerstyle()
    test_f1_and_f3_parity()
    test_partial_acceptance_magnetic_holes()
    test_f1_negative_rejections()
    test_h15_ambiguity_and_pinned_spike01()
    test_stress_world_smoke()
    print(json.dumps({"ok": True, "tasks_verified": 3, "partial_accept_tests": 4, "ambiguity_cases": 5, "h15_ablation_caught": True, "stress_smoke": True, "tigerstyle": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
