from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys
import tempfile
import tokenize

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_ast import ColEnv, HelperSig, parse_brick_s5
from col_check import check_brick_s5
from col_tasks import (
    V3_DRAFT_FEE,
    build_env5,
    build_v2_historical_scars,
    compile_pipeline5,
    get_box_tasks5,
    grade_hidden_vopr,
    run_v1_unit_tests,
    verify_v2_vopr_and_scars,
)
from col_z3 import verify_z3_s5

REF_FEE = V3_DRAFT_FEE

REF_LEDGER = """brick ledger_step(state: LedgerState, req: LedgerIn) -> LedgerOut {
  if (map_contains(state.seen_txs, req.tx_id)) {
    LedgerOut { status: LedgerStatus::AlreadySettled, next_state: state, fee_cents: 0, emit_webhook: false }
  } else if (req.gross_cents <= 0) {
    LedgerOut { status: LedgerStatus::InvalidAmount, next_state: state, fee_cents: 0, emit_webhook: false }
  } else if (req.buyer == req.seller) {
    LedgerOut { status: LedgerStatus::SelfTransfer, next_state: state, fee_cents: 0, emit_webhook: false }
  } else if (req.queue_depth >= req.max_queue) {
    LedgerOut { status: LedgerStatus::QueueFull, next_state: state, fee_cents: 0, emit_webhook: false }
  } else {
    let buyer_bal = map_get_or(state.balances, req.buyer, 0);
    if (buyer_bal < req.gross_cents) {
      LedgerOut { status: LedgerStatus::InsufficientFunds, next_state: state, fee_cents: 0, emit_webhook: false }
    } else {
      let fee = calc_tiered_fee(req.gross_cents, req.is_vip, req.promo_code);
      let net = req.gross_cents - fee;
      let b1 = map_put(state.balances, req.buyer, buyer_bal - req.gross_cents);
      let seller_bal = map_get_or(b1, req.seller, 0);
      let b2 = map_put(b1, req.seller, seller_bal + net);
      let seen2 = map_put(state.seen_txs, req.tx_id, true);
      let st2 = LedgerState {
        balances: b2,
        seen_txs: seen2,
        platform_fees: state.platform_fees + fee,
        settled_count: state.settled_count + 1
      };
      LedgerOut { status: LedgerStatus::Settled, next_state: st2, fee_cents: fee, emit_webhook: true }
    }
  }
}"""

REF_QUEUE = """brick queue_step(state: QueueState, req: QueueIn) -> QueueOut {
  if (req.event_kind == QEvent::EnqueuePaid) {
    if (map_contains(state.delivered, req.tx_id) or list_contains_tx(state.pending, req.tx_id) or list_contains(state.dead_letters, req.tx_id)) {
      QueueOut { action: QAction::SkippedDuplicate, next_state: state }
    } else if (list_len(state.pending) >= req.max_queue) {
      QueueOut { action: QAction::QueueFull, next_state: state }
    } else {
      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };
      let next_pend = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };
      let st2 = QueueState {
        pending: next_pend,
        delivered: state.delivered,
        dead_letters: state.dead_letters,
        retry_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        consec_5xx: state.consec_5xx
      };
      QueueOut { action: QAction::Queued, next_state: st2 }
    }
  } else if (list_len(state.pending) == 0 or req.now_ms < state.next_retry_at_ms) {
    QueueOut { action: QAction::WaitingBackoff, next_state: state }
  } else {
    let head = list_head_or(state.pending, QueueItem { tx_id: "", priority: 0, attempts: 0 });
    let rest = list_tail(state.pending);
    if (req.http_status == 200) {
      let st2 = QueueState {
        pending: rest,
        delivered: map_put(state.delivered, head.tx_id, true),
        dead_letters: state.dead_letters,
        retry_backoff_ms: req.base_backoff_ms,
        next_retry_at_ms: req.now_ms,
        consec_5xx: 0
      };
      QueueOut { action: QAction::Delivered, next_state: st2 }
    } else {
      let next_att = head.attempts + 1;
      if (next_att < req.max_retries) {
        let doubled = state.retry_backoff_ms * 2;
        let lo = if (doubled < req.base_backoff_ms) { req.base_backoff_ms } else { doubled };
        let next_bo = if (lo > req.max_backoff_ms) { req.max_backoff_ms } else { lo };
        let updated = QueueItem { tx_id: head.tx_id, priority: head.priority, attempts: next_att };
        let st2 = QueueState {
          pending: list_push_front(rest, updated),
          delivered: state.delivered,
          dead_letters: state.dead_letters,
          retry_backoff_ms: next_bo,
          next_retry_at_ms: req.now_ms + next_bo,
          consec_5xx: state.consec_5xx + 1
        };
        QueueOut { action: QAction::RetryScheduled, next_state: st2 }
      } else {
        let st2 = QueueState {
          pending: rest,
          delivered: state.delivered,
          dead_letters: list_push(state.dead_letters, head.tx_id),
          retry_backoff_ms: state.retry_backoff_ms,
          next_retry_at_ms: req.now_ms,
          consec_5xx: state.consec_5xx + 1
        };
        QueueOut { action: QAction::DeadLettered, next_state: st2 }
      }
    }
  }
}"""


def run_cli(argv: list[str], stdin_txt: str | None = None) -> tuple[int, dict]:
    proc = subprocess.run([sys.executable, "-B", str(SPIKE05_DIR / "mirage_s5.py")] + argv, input=stdin_txt, text=True, capture_output=True, check=False)
    assert proc.stdout.strip(), f"Empty stdout; stderr={proc.stderr}"
    return (proc.returncode, json.loads(proc.stdout))


def check_tigerstyle() -> None:
    for path in sorted(SPIKE05_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 70, f"{path.name}:{node.name} is {span} lines (> 70)"
        with path.open("rb") as fh:
            for tok in tokenize.tokenize(fh.readline):
                assert tok.type != tokenize.COMMENT, f"Comment forbidden in {path.name}:{tok.start[0]}"


def test_alpha_merkle_invariance() -> dict[str, object]:
    fee_renamed = REF_FEE.replace("calc_tiered_fee", "compute_fee_alias").replace("gross_cents", "amt_in").replace("is_vip", "vip_flag").replace("promo_code", "coupon").replace("bps", "rate_bps").replace("after_promo", "discounted")
    f1 = check_brick_s5(parse_brick_s5(REF_FEE), None, None, None, build_env5())
    f2 = check_brick_s5(parse_brick_s5(fee_renamed), None, None, None, build_env5())
    assert f1.merkle_hash == f2.merkle_hash, f"Alpha-rename broke hash: {f1.merkle_hash} != {f2.merkle_hash}"
    env_a = build_env5(f1)
    env_b = ColEnv(env_a.records, env_a.enums, {"compute_fee_alias": f2}, {"compute_fee_alias": HelperSig("compute_fee_alias", f2.params, f2.return_ty, f2.merkle_hash)})
    led_renamed = REF_LEDGER.replace("calc_tiered_fee(", "compute_fee_alias(").replace("buyer_bal", "src_bal").replace("seller_bal", "dst_bal").replace("seen2", "seen_next")
    l1 = check_brick_s5(parse_brick_s5(REF_LEDGER), None, None, None, env_a)
    l2 = check_brick_s5(parse_brick_s5(led_renamed), None, None, None, env_b)
    assert l1.merkle_hash == l2.merkle_hash, f"Callee-rename broke caller hash: {l1.merkle_hash} != {l2.merkle_hash}"
    return {"alpha_param_local_invariant": True, "callee_rename_invariant": True, "fee_hash": f1.merkle_hash, "ledger_hash": l1.merkle_hash}


def bench_modular_vs_inlining_z3() -> list[dict[str, object]]:
    safe_bps_src = """brick safe_bps_mul(x: Int, bps: Int) -> Int {
  let q = x / 10000;
  let r = x % 10000;
  q * bps + (r * bps) / 10000
}"""
    env0 = ColEnv({}, {}, {}, {})
    sb = check_brick_s5(parse_brick_s5(safe_bps_src), None, None, None, env0)
    sb_res = verify_z3_s5(sb, env0, ("(>= x 0)", "(<= x 1000000000000)", "(>= bps 0)", "(<= bps 10000)"), (("res_bounds", "(and (>= _result 0) (<= _result x))", "0 <= res <= x"),), modular=True)
    assert sb_res["proved"], f"safe_bps_mul proof failed: {sb_res}"
    env1 = ColEnv({}, {}, {"safe_bps_mul": sb}, {"safe_bps_mul": HelperSig("safe_bps_mul", sb.params, sb.return_ty, sb.merkle_hash, ("(>= $ret 0)", "(<= $ret $x)"))})
    rows: list[dict[str, object]] = []
    for n_calls in (2, 4, 6, 8):
        lets = ["  let rem0 = gross;"]
        for k in range(n_calls):
            lets.append(f"  let cut{k} = safe_bps_mul(rem{k}, bps{k});")
            lets.append(f"  let rem{k + 1} = rem{k} - cut{k};")
        params = ", ".join(["gross: Int"] + [f"bps{k}: Int" for k in range(n_calls)])
        src = f"brick chain_{n_calls}({params}) -> Int {{\n" + "\n".join(lets) + f"\n  rem{n_calls}\n}}"
        tb = check_brick_s5(parse_brick_s5(src), None, None, None, env1)
        pre = ("(>= gross 0)", "(<= gross 1000000000000)") + tuple(c for k in range(n_calls) for c in (f"(>= bps{k} 0)", f"(<= bps{k} 2500)"))
        post = (("non_neg_and_le_gross", "(and (>= _result 0) (<= _result gross))", "0 <= final rem <= gross"),)
        rm = verify_z3_s5(tb, env1, pre, post, modular=True, timeout_ms=4000)
        ri = verify_z3_s5(tb, env1, pre, post, modular=False, timeout_ms=4000)
        assert rm["proved"], f"Modular Z3 unexpectedly failed at N={n_calls}: {rm}"
        rows.append({"chained_calls": n_calls, "modular_proved": rm["proved"], "modular_ms": rm["elapsed_ms"], "inlining_proved": ri["proved"], "inlining_ms": ri["elapsed_ms"], "inlining_code": ri.get("code")})
    return rows


def test_parallel_cas_swaps_and_e2e() -> dict[str, object]:
    refs = {"fee_calc": REF_FEE, "ledger": REF_LEDGER, "queue": REF_QUEUE}
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        d1, d2, da = root / "v1", root / "v2", root / "audit_v1"
        assert run_cli(["setup", "--mode", "v1", "--dir", str(d1)])[0] == 0
        assert run_cli(["setup", "--mode", "v2", "--dir", str(d2)])[0] == 0
        assert run_cli(["setup", "--mode", "v1", "--suite", "audit", "--dir", str(da)])[0] == 0
        tasks = get_box_tasks5()
        for bid, t in tasks.items():
            (d1 / t.filename).write_text(refs[bid] + "\n", encoding="utf-8")
        rc1, o1 = run_cli(["test-v1", "--workspace", str(d1)])
        assert rc1 == 0 and o1["passed"] == 16, f"V1 ref failed: {o1}"
        rc_a, oa = run_cli(["test-v1", "--workspace", str(da)])
        assert rc_a == 0 and oa["passed"] == 16, f"Audit draft must pass V1 16/16: {oa}"
        _, ga = run_cli(["grade", "--mode", "v1", "--workspace", str(da)])
        assert ga["false_green"] and len(ga["scar_failures"]) >= 2, f"Audit draft should be V1 False Green: {ga}"
        procs = [
            subprocess.Popen([sys.executable, "-B", str(SPIKE05_DIR / "mirage_s5.py"), "world", "--workspace", str(d2), "swap", bid, "--stdin"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for bid in ("fee_calc", "ledger", "queue")
        ]
        for p, bid in zip(procs, ("fee_calc", "ledger", "queue")):
            out, err = p.communicate(refs[bid])
            assert p.returncode == 0 and json.loads(out)["ok"], f"Parallel swap {bid} failed: {out} {err}"
        st_rc, st_out = run_cli(["world", "--workspace", str(d2), "status"])
        assert st_rc == 0 and len(st_out["candidate_hashes"]) == 3, f"Parallel CAS swap lost update: {st_out}"
        rc_r, rr = run_cli(["world", "--workspace", str(d2), "replay"])
        assert rc_r == 0 and rr["ok"], f"V2 replay failed: {rr}"
        rc_c, cr = run_cli(["world", "--workspace", str(d2), "commit"])
        assert rc_c == 0 and cr["status"] == "COMMITTED"
        _, g1 = run_cli(["grade", "--mode", "v1", "--workspace", str(d1)])
        _, g2 = run_cli(["grade", "--mode", "v2", "--workspace", str(d2)])
        assert g1["hidden_pass"] and g2["hidden_pass"], f"Hidden fail: {g1} / {g2}"
    return {"parallel_3way_cas_swaps_ok": True, "v1_audit_draft_false_green": True, "vopr_replay_ms": rr["elapsed_ms"]}


def test_six_collection_mutants() -> list[dict[str, object]]:
    refs = {"fee_calc": REF_FEE, "ledger": REF_LEDGER, "queue": REF_QUEUE}
    muts = [
        ("mut_dup_after_drain", "ledger", REF_LEDGER.replace("  if (map_contains(state.seen_txs, req.tx_id)) {\n    LedgerOut { status: LedgerStatus::AlreadySettled, next_state: state, fee_cents: 0, emit_webhook: false }\n  } else if (req.gross_cents <= 0) {", "  if (req.gross_cents <= 0) {").replace("    if (buyer_bal < req.gross_cents) {\n      LedgerOut { status: LedgerStatus::InsufficientFunds, next_state: state, fee_cents: 0, emit_webhook: false }\n    } else {", "    if (buyer_bal < req.gross_cents) {\n      LedgerOut { status: LedgerStatus::InsufficientFunds, next_state: state, fee_cents: 0, emit_webhook: false }\n    } else if (map_contains(state.seen_txs, req.tx_id)) {\n      LedgerOut { status: LedgerStatus::AlreadySettled, next_state: state, fee_cents: 0, emit_webhook: false }\n    } else {")),
        ("mut_dup_pending_bus", "queue", REF_QUEUE.replace("or list_contains_tx(state.pending, req.tx_id) ", "")),
        ("mut_ignore_backoff", "queue", REF_QUEUE.replace("or req.now_ms < state.next_retry_at_ms", "")),
        ("mut_prio3_bypass_qcap", "queue", REF_QUEUE.replace("    } else if (list_len(state.pending) >= req.max_queue) {\n      QueueOut { action: QAction::QueueFull, next_state: state }\n    } else {\n      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };\n      let next_pend = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };", "    } else if (req.priority < 3 and list_len(state.pending) >= req.max_queue) {\n      QueueOut { action: QAction::QueueFull, next_state: state }\n    } else {\n      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };\n      let next_pend = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };")),
        ("mut_dup_deadletter_bus", "queue", REF_QUEUE.replace(" or list_contains(state.dead_letters, req.tx_id)", "")),
        ("mut_drop_deadletter_item", "queue", REF_QUEUE.replace("dead_letters: list_push(state.dead_letters, head.tx_id),", "dead_letters: state.dead_letters,")),
    ]
    report: list[dict[str, object]] = []
    scars = build_v2_historical_scars()
    for name, box, msrc in muts:
        cand = dict(refs)
        cand[box] = msrc
        bricks, env = compile_pipeline5(cand)
        ut = run_v1_unit_tests(bricks, env)
        assert ut["ok"], f"Mutant {name} failed V1 unit tests: {ut}"
        rep = verify_v2_vopr_and_scars(bricks, env, scars, vopr_seeds=80)
        assert not rep["ok"], f"Mutant {name} escaped V2!"
        assert not grade_hidden_vopr(bricks, env, unseen_seeds=120)["hidden_pass"], f"Mutant {name} escaped hidden grader!"
        shrunk = len(rep["scar_events"]) if rep.get("blocked_by") == "SCAR" else (rep["new_scar"]["shrunk_len"] if "new_scar" in rep else 1)
        report.append({"mutant": name, "v1_false_green": True, "v2_blocked_by": rep.get("blocked_by"), "invariant": rep.get("invariant"), "shrunk_scar_len": shrunk})
    return report


def main() -> int:
    check_tigerstyle()
    alpha = test_alpha_merkle_invariance()
    z3_bench = bench_modular_vs_inlining_z3()
    e2e = test_parallel_cas_swaps_and_e2e()
    muts = test_six_collection_mutants()
    print(json.dumps({"ok": True, "tigerstyle": True, "alpha_merkle": alpha, "z3_scaling": z3_bench, "e2e_cas": e2e, "mutants": muts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
