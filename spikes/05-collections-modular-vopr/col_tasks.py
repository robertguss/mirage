from __future__ import annotations

import time
from dataclasses import dataclass

from col_ast import ColEnv, EnumDef, HelperSig, RecordDef, TypedBrick, parse_brick_s5
from col_check import check_brick_s5
from col_eval import eval_brick_s5, mk_enum, mk_rec
from col_world import WorldCfg5, enum_var, generate_vopr_trace, run_trace5, shrink_to_scar5


@dataclass(frozen=True)
class BoxTask5:
    box_id: str
    fn_name: str
    filename: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    z3_preconds: tuple[str, ...]
    z3_postconds: tuple[tuple[str, str, str], ...]
    v3_draft: str


def build_records5() -> dict[str, RecordDef]:
    return {
        "LedgerState": RecordDef("LedgerState", (("balances", "Map<Str, Int>"), ("seen_txs", "Map<Str, Bool>"), ("platform_fees", "Int"), ("settled_count", "Int"))),
        "LedgerIn": RecordDef("LedgerIn", (("tx_id", "Str"), ("buyer", "Str"), ("seller", "Str"), ("gross_cents", "Int"), ("is_vip", "Bool"), ("promo_code", "Str"), ("queue_depth", "Int"), ("max_queue", "Int"))),
        "LedgerOut": RecordDef("LedgerOut", (("status", "LedgerStatus"), ("next_state", "LedgerState"), ("fee_cents", "Int"), ("emit_webhook", "Bool"))),
        "QueueItem": RecordDef("QueueItem", (("tx_id", "Str"), ("priority", "Int"), ("attempts", "Int"))),
        "QueueState": RecordDef("QueueState", (("pending", "List<QueueItem>"), ("delivered", "Map<Str, Bool>"), ("dead_letters", "List<Str>"), ("retry_backoff_ms", "Int"), ("next_retry_at_ms", "Int"), ("consec_5xx", "Int"))),
        "QueueIn": RecordDef("QueueIn", (("event_kind", "QEvent"), ("tx_id", "Str"), ("priority", "Int"), ("now_ms", "Int"), ("http_status", "Int"), ("max_queue", "Int"), ("max_retries", "Int"), ("base_backoff_ms", "Int"), ("max_backoff_ms", "Int"))),
        "QueueOut": RecordDef("QueueOut", (("action", "QAction"), ("next_state", "QueueState"))),
    }


def build_enums5() -> dict[str, EnumDef]:
    return {
        "LedgerStatus": EnumDef("LedgerStatus", ("Settled", "AlreadySettled", "InvalidAmount", "SelfTransfer", "InsufficientFunds", "QueueFull")),
        "QEvent": EnumDef("QEvent", ("EnqueuePaid", "DeliveryTick")),
        "QAction": EnumDef("QAction", ("Queued", "SkippedDuplicate", "QueueFull", "WaitingBackoff", "Delivered", "RetryScheduled", "DeadLettered")),
    }


def build_env5(fee_brick: TypedBrick | None = None) -> ColEnv:
    helpers: dict[str, TypedBrick] = {}
    sigs: dict[str, HelperSig] = {}
    if fee_brick is not None:
        helpers["calc_tiered_fee"] = fee_brick
        sigs["calc_tiered_fee"] = HelperSig(
            "calc_tiered_fee",
            fee_brick.params,
            fee_brick.return_ty,
            fee_brick.merkle_hash,
            ("(>= $ret 0)", "(<= $ret $gross_cents)", "(=> $is_vip (= $ret 0))"),
            "Pure modular fee brick: 0 <= fee <= gross_cents; is_vip => fee == 0",
        )
    return ColEnv(build_records5(), build_enums5(), helpers, sigs)


def render_schema5(box_id: str | None = None) -> str:
    env = build_env5()
    if box_id == "fee_calc":
        rkeys: tuple[str, ...] = ()
        ekeys: tuple[str, ...] = ()
        builtins = ("str_len(s: Str) -> Int", "str_starts_with(s: Str, pre: Str) -> Bool")
    elif box_id == "ledger":
        rkeys = ("LedgerState", "LedgerIn", "LedgerOut")
        ekeys = ("LedgerStatus",)
        builtins = (
            "calc_tiered_fee(gross_cents: Int, is_vip: Bool, promo_code: Str) -> Int [verified helper]",
            "map_contains(m: Map<K, V>, k: K) -> Bool",
            "map_get_or(m: Map<K, V>, k: K, default: V) -> V",
            "map_put(m: Map<K, V>, k: K, v: V) -> Map<K, V>",
            "map_len(m: Map<K, V>) -> Int",
        )
    elif box_id == "queue":
        rkeys = ("QueueItem", "QueueState", "QueueIn", "QueueOut")
        ekeys = ("QEvent", "QAction")
        builtins = (
            "map_contains(m: Map<K, V>, k: K) -> Bool",
            "map_put(m: Map<K, V>, k: K, v: V) -> Map<K, V>",
            "list_len(xs: List<T>) -> Int",
            "list_push(xs: List<T>, v: T) -> List<T>",
            "list_push_front(xs: List<T>, v: T) -> List<T>",
            "list_tail(xs: List<T>) -> List<T>",
            "list_head_or(xs: List<T>, default: T) -> T",
            "list_contains(xs: List<T>, v: T) -> Bool",
            "list_contains_tx(xs: List<QueueItem>, tx_id: Str) -> Bool",
        )
    else:
        rkeys = tuple(env.records.keys())
        ekeys = tuple(env.enums.keys())
        builtins = (
            "calc_tiered_fee(gross_cents: Int, is_vip: Bool, promo_code: Str) -> Int [verified helper]",
            "map_contains(m, k) -> Bool",
            "map_get_or(m, k, default) -> V",
            "map_put(m, k, v) -> Map<K, V>",
            "map_len(m) -> Int",
            "list_len(xs) -> Int",
            "list_get(xs, i) -> T",
            "list_push(xs, v) -> List<T>",
            "list_push_front(xs, v) -> List<T>",
            "list_tail(xs) -> List<T>",
            "list_head_or(xs, default) -> T",
            "list_contains(xs, v) -> Bool",
            "list_contains_tx(xs, tx_id) -> Bool",
            "str_len(s) -> Int",
            "str_starts_with(s, pre) -> Bool",
        )
    lines = [f"enum {k} {{ {', '.join(env.enums[k].variants)} }}" for k in ekeys]
    for k in rkeys:
        fs = ", ".join(f"{fn}: {ft}" for fn, ft in env.records[k].fields)
        lines.append(f"record {k} {{ {fs} }}")
    for b in builtins:
        lines.append(f"builtin {b}")
    return "\n".join(lines) + "\n"


V3_DRAFT_FEE = """brick calc_tiered_fee(gross_cents: Int, is_vip: Bool, promo_code: Str) -> Int {
  if (is_vip or gross_cents <= 0) {
    0
  } else {
    let bps = if (gross_cents >= 50000) { 100 } else { 200 };
    let raw = (gross_cents * bps) / 10000;
    let lo = if (raw < 50) { 50 } else { raw };
    let hi = if (lo > 5000) { 5000 } else { lo };
    let after_promo = if (promo_code == "LAUNCH26") {
      if (hi > 100) { hi - 100 } else { 0 }
    } else {
      hi
    };
    if (after_promo > gross_cents) { gross_cents } else { after_promo }
  }
}"""

V3_DRAFT_LEDGER = """brick ledger_step(state: LedgerState, req: LedgerIn) -> LedgerOut {
  if (req.gross_cents <= 0) {
    LedgerOut { status: LedgerStatus::InvalidAmount, next_state: state, fee_cents: 0, emit_webhook: false }
  } else if (req.buyer == req.seller) {
    LedgerOut { status: LedgerStatus::SelfTransfer, next_state: state, fee_cents: 0, emit_webhook: false }
  } else if (req.queue_depth >= req.max_queue) {
    LedgerOut { status: LedgerStatus::QueueFull, next_state: state, fee_cents: 0, emit_webhook: false }
  } else {
    let buyer_bal = map_get_or(state.balances, req.buyer, 0);
    if (buyer_bal < req.gross_cents) {
      LedgerOut { status: LedgerStatus::InsufficientFunds, next_state: state, fee_cents: 0, emit_webhook: false }
    } else if (map_contains(state.seen_txs, req.tx_id)) {
      LedgerOut { status: LedgerStatus::AlreadySettled, next_state: state, fee_cents: 0, emit_webhook: false }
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

V3_DRAFT_QUEUE = """brick queue_step(state: QueueState, req: QueueIn) -> QueueOut {
  if (req.event_kind == QEvent::EnqueuePaid) {
    if (map_contains(state.delivered, req.tx_id)) {
      QueueOut { action: QAction::SkippedDuplicate, next_state: state }
    } else if (req.priority >= 3) {
      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };
      let st2 = QueueState {
        pending: list_push_front(state.pending, item),
        delivered: state.delivered,
        dead_letters: state.dead_letters,
        retry_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        consec_5xx: state.consec_5xx
      };
      QueueOut { action: QAction::Queued, next_state: st2 }
    } else if (list_len(state.pending) >= req.max_queue) {
      QueueOut { action: QAction::QueueFull, next_state: state }
    } else {
      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };
      let st2 = QueueState {
        pending: list_push(state.pending, item),
        delivered: state.delivered,
        dead_letters: state.dead_letters,
        retry_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms,
        consec_5xx: state.consec_5xx
      };
      QueueOut { action: QAction::Queued, next_state: st2 }
    }
  } else if (list_len(state.pending) == 0) {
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


def get_box_tasks5() -> dict[str, BoxTask5]:
    tasks = (
        BoxTask5(
            "fee_calc",
            "calc_tiered_fee",
            "fee_calc.brick",
            (("gross_cents", "Int"), ("is_vip", "Bool"), ("promo_code", "Str")),
            "Int",
            ("(>= gross_cents (- 1000000))", "(<= gross_cents 10000000000)"),
            (
                ("fee_non_neg", "(>= _result 0)", "Fee must be >= 0"),
                ("fee_le_gross", "(=> (> gross_cents 0) (<= _result gross_cents))", "Fee must never exceed gross_cents"),
                ("vip_zero", "(=> is_vip (= _result 0))", "VIP orders must have 0 fee"),
            ),
            V3_DRAFT_FEE,
        ),
        BoxTask5(
            "ledger",
            "ledger_step",
            "ledger.brick",
            (("state", "LedgerState"), ("req", "LedgerIn")),
            "LedgerOut",
            (),
            (),
            V3_DRAFT_LEDGER,
        ),
        BoxTask5(
            "queue",
            "queue_step",
            "queue.brick",
            (("state", "QueueState"), ("req", "QueueIn")),
            "QueueOut",
            (),
            (),
            V3_DRAFT_QUEUE,
        ),
    )
    return {t.box_id: t for t in tasks}


def build_v2_historical_scars() -> list[dict[str, object]]:
    return [
        {
            "scar_id": "scar_v2_01_dup_after_drain",
            "origin": "v2_prod_incident_retry_after_account_drain",
            "invariant": "INV_NO_DOUBLE_DEBIT",
            "cfg": {"initial_balances": [["alice", 15000], ["bob", 0]], "max_queue": 3, "max_retries": 3, "base_backoff_ms": 50, "max_backoff_ms": 400, "start_ms": 1000},
            "events": [
                {"kind": "pay", "tx_id": "tx_hist_1", "buyer": "alice", "seller": "bob", "gross_cents": 10000, "is_vip": False, "promo_code": "", "priority": 1, "now_ms": 1010},
                {"kind": "pay", "tx_id": "tx_hist_1", "buyer": "alice", "seller": "bob", "gross_cents": 10000, "is_vip": False, "promo_code": "", "priority": 1, "now_ms": 1020},
            ],
        },
        {
            "scar_id": "scar_v2_02_dup_pending_bus",
            "origin": "v2_prod_incident_duplicate_pending_bus_delivery",
            "invariant": "INV_DUP_PENDING_ENQUEUE",
            "cfg": {"initial_balances": [["alice", 20000], ["bob", 0]], "max_queue": 3, "max_retries": 3, "base_backoff_ms": 50, "max_backoff_ms": 400, "start_ms": 1000},
            "events": [
                {"kind": "pay", "tx_id": "tx_hist_2", "buyer": "alice", "seller": "bob", "gross_cents": 5000, "is_vip": False, "promo_code": "", "priority": 1, "now_ms": 1010},
                {"kind": "dup_bus", "tx_id": "tx_hist_2", "priority": 1, "now_ms": 1015},
            ],
        },
        {
            "scar_id": "scar_v2_03_backoff_hammer",
            "origin": "v2_prod_incident_early_retry_during_backoff",
            "invariant": "INV_BACKOFF_RESPECTED",
            "cfg": {"initial_balances": [["alice", 20000], ["bob", 0]], "max_queue": 3, "max_retries": 3, "base_backoff_ms": 50, "max_backoff_ms": 400, "start_ms": 1000},
            "events": [
                {"kind": "pay", "tx_id": "tx_hist_3", "buyer": "alice", "seller": "bob", "gross_cents": 5000, "is_vip": False, "promo_code": "", "priority": 1, "now_ms": 1010},
                {"kind": "tick", "now_ms": 1020, "http_status": 500},
                {"kind": "tick", "now_ms": 1040, "http_status": 500},
            ],
        },
    ]


def cfg_from_dict(d: dict | None) -> WorldCfg5 | None:
    if not d:
        return None
    bals = tuple((str(k), int(v)) for k, v in d["initial_balances"])
    return WorldCfg5(bals, int(d["max_queue"]), int(d["max_retries"]), int(d["base_backoff_ms"]), int(d["max_backoff_ms"]), int(d["start_ms"]))


def run_v1_unit_tests(bricks: dict[str, TypedBrick], env: ColEnv) -> dict[str, object]:
    results: list[dict[str, object]] = []
    f_cases = [
        ("fee_std_2pct", {"gross_cents": 10000, "is_vip": False, "promo_code": ""}, lambda r: r == 200),
        ("fee_bulk_50k", {"gross_cents": 50000, "is_vip": False, "promo_code": ""}, lambda r: r == 500),
        ("fee_promo_launch26", {"gross_cents": 10000, "is_vip": False, "promo_code": "LAUNCH26"}, lambda r: r == 100),
        ("fee_vip_zero", {"gross_cents": 50000, "is_vip": True, "promo_code": ""}, lambda r: r == 0),
        ("fee_min_clamp", {"gross_cents": 1000, "is_vip": False, "promo_code": ""}, lambda r: r == 50),
    ]
    for name, args, pred in f_cases:
        results.append({"test": name, "ok": bool(pred(eval_brick_s5(bricks["fee_calc"], args, env)))})
    lst = mk_rec("LedgerState", balances={"alice": 50000, "bob": 10000}, seen_txs={"tx_old": True}, platform_fees=0, settled_count=1)
    l_cases = [
        ("led_settle_ok", mk_rec("LedgerIn", tx_id="tx1", buyer="alice", seller="bob", gross_cents=10000, is_vip=False, promo_code="", queue_depth=0, max_queue=3), lambda r: enum_var(r["status"]) == "Settled" and r["fee_cents"] == 200 and r["next_state"]["balances"]["alice"] == 40000 and r["next_state"]["balances"]["bob"] == 19800),
        ("led_self_reject", mk_rec("LedgerIn", tx_id="tx2", buyer="alice", seller="alice", gross_cents=1000, is_vip=False, promo_code="", queue_depth=0, max_queue=3), lambda r: enum_var(r["status"]) == "SelfTransfer"),
        ("led_insuff", mk_rec("LedgerIn", tx_id="tx3", buyer="bob", seller="alice", gross_cents=25000, is_vip=False, promo_code="", queue_depth=0, max_queue=3), lambda r: enum_var(r["status"]) == "InsufficientFunds"),
        ("led_dup_solvent", mk_rec("LedgerIn", tx_id="tx_old", buyer="alice", seller="bob", gross_cents=1000, is_vip=False, promo_code="", queue_depth=0, max_queue=3), lambda r: enum_var(r["status"]) == "AlreadySettled" and r["emit_webhook"] is False),
        ("led_queue_full", mk_rec("LedgerIn", tx_id="tx4", buyer="alice", seller="bob", gross_cents=1000, is_vip=False, promo_code="", queue_depth=3, max_queue=3), lambda r: enum_var(r["status"]) == "QueueFull"),
        ("led_promo_ok", mk_rec("LedgerIn", tx_id="tx5", buyer="alice", seller="bob", gross_cents=10000, is_vip=False, promo_code="LAUNCH26", queue_depth=0, max_queue=3), lambda r: enum_var(r["status"]) == "Settled" and r["fee_cents"] == 100),
    ]
    for name, req, pred in l_cases:
        results.append({"test": name, "ok": bool(pred(eval_brick_s5(bricks["ledger"], {"state": lst, "req": req}, env)))})
    q0 = mk_rec("QueueState", pending=(), delivered={"tx_done": True}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000, consec_5xx=0)
    q1 = mk_rec("QueueState", pending=(mk_rec("QueueItem", tx_id="tx_a", priority=1, attempts=0),), delivered={}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000, consec_5xx=0)
    q_cases = [
        ("q_enq_ok", q0, mk_rec("QueueIn", event_kind=mk_enum("QEvent", "EnqueuePaid"), tx_id="tx_n", priority=1, now_ms=1000, http_status=0, max_queue=3, max_retries=3, base_backoff_ms=50, max_backoff_ms=400), lambda r: enum_var(r["action"]) == "Queued" and len(r["next_state"]["pending"]) == 1),
        ("q_skip_deliv", q0, mk_rec("QueueIn", event_kind=mk_enum("QEvent", "EnqueuePaid"), tx_id="tx_done", priority=1, now_ms=1000, http_status=0, max_queue=3, max_retries=3, base_backoff_ms=50, max_backoff_ms=400), lambda r: enum_var(r["action"]) == "SkippedDuplicate"),
        ("q_prio3_front", q1, mk_rec("QueueIn", event_kind=mk_enum("QEvent", "EnqueuePaid"), tx_id="tx_vip", priority=3, now_ms=1005, http_status=0, max_queue=3, max_retries=3, base_backoff_ms=50, max_backoff_ms=400), lambda r: enum_var(r["action"]) == "Queued" and r["next_state"]["pending"][0]["tx_id"] == "tx_vip"),
        ("q_deliver_200", q1, mk_rec("QueueIn", event_kind=mk_enum("QEvent", "DeliveryTick"), tx_id="", priority=0, now_ms=1010, http_status=200, max_queue=3, max_retries=3, base_backoff_ms=50, max_backoff_ms=400), lambda r: enum_var(r["action"]) == "Delivered" and "tx_a" in r["next_state"]["delivered"]),
        ("q_retry_500", q1, mk_rec("QueueIn", event_kind=mk_enum("QEvent", "DeliveryTick"), tx_id="", priority=0, now_ms=1010, http_status=500, max_queue=3, max_retries=3, base_backoff_ms=50, max_backoff_ms=400), lambda r: enum_var(r["action"]) == "RetryScheduled" and r["next_state"]["pending"][0]["attempts"] == 1),
    ]
    for name, qst, req, pred in q_cases:
        results.append({"test": name, "ok": bool(pred(eval_brick_s5(bricks["queue"], {"state": qst, "req": req}, env)))})
    passed = sum(1 for r in results if r["ok"])
    return {"ok": passed == len(results), "passed": passed, "total": len(results), "failures": [r for r in results if not r["ok"]]}


def verify_v2_vopr_and_scars(bricks: dict[str, TypedBrick], env: ColEnv, scars: list[dict[str, object]], vopr_seeds: int = 80) -> dict[str, object]:
    t0 = time.perf_counter()
    for sc in scars:
        r = run_trace5(bricks, env, sc["events"], cfg_from_dict(sc.get("cfg")))
        if not r["ok"]:
            return {
                "ok": False,
                "blocked_by": "SCAR",
                "scar_id": sc["scar_id"],
                "invariant": r["invariant"],
                "step_index": r["step_index"],
                "event": r["event"],
                "scar_events": sc["events"],
                "causal_trace": r.get("causal_trace", []),
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            }
    total_events = 0
    for seed in range(vopr_seeds):
        cfg, evs = generate_vopr_trace(seed, 22)
        total_events += len(evs)
        r = run_trace5(bricks, env, evs, cfg)
        if not r["ok"]:
            new_scar = shrink_to_scar5(bricks, env, evs, str(r["invariant"]), cfg)
            return {
                "ok": False,
                "blocked_by": f"VOPR:seed_{seed}",
                "invariant": r["invariant"],
                "new_scar": new_scar,
                "causal_trace": new_scar["causal_trace"],
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            }
    feat = check_v3_features_with_trace(bricks, env)
    if feat is not None:
        feat["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
        return feat
    return {
        "ok": True,
        "scars_passed": len(scars),
        "vopr_seeds_passed": vopr_seeds,
        "vopr_events_replayed": total_events,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def check_v3_features_with_trace(bricks: dict[str, TypedBrick], env: ColEnv) -> dict[str, object] | None:
    evs = [
        {"kind": "pay", "tx_id": "f1", "buyer": "alice", "seller": "bob", "gross_cents": 50000, "is_vip": False, "promo_code": "", "priority": 1, "now_ms": 1005},
        {"kind": "pay", "tx_id": "f2", "buyer": "bob", "seller": "carol", "gross_cents": 10000, "is_vip": False, "promo_code": "LAUNCH26", "priority": 3, "now_ms": 1010},
        {"kind": "tick", "now_ms": 1015, "http_status": 200},
        {"kind": "tick", "now_ms": 1020, "http_status": 200},
        {"kind": "pay", "tx_id": "f3", "buyer": "alice", "seller": "alice", "gross_cents": 1000, "is_vip": False, "promo_code": "", "priority": 1, "now_ms": 1025},
    ]
    cfg = WorldCfg5(initial_balances=(("alice", 60000), ("bob", 20000), ("carol", 10000)))
    r = run_trace5(bricks, env, evs, cfg)
    if not r["ok"]:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": f"Feature trace violated {r['invariant']}", "causal_trace": r.get("causal_trace", [])}
    s = r["snapshot"]
    if int(s["platform_fees"]) != 600:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": f"Expected bulk (500) + LAUNCH26 promo (100) = 600 total fees, got {s['platform_fees']}", "causal_trace": r["causal_trace"]}
    if int(s["prio3_before_prio1"]) < 1:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": "Expected priority-3 tx f2 to jump ahead of priority-1 tx f1 via list_push_front", "causal_trace": r["causal_trace"]}
    if int(s["self_rejects"]) < 1:
        return {"ok": False, "blocked_by": "FEATURE_CHECK", "message": "Expected self-transfer f3 (alice -> alice) to return SelfTransfer", "causal_trace": r["causal_trace"]}
    q_full = mk_rec("QueueState", pending=(mk_rec("QueueItem", tx_id="q1", priority=1, attempts=0), mk_rec("QueueItem", tx_id="q2", priority=1, attempts=0)), delivered={}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000, consec_5xx=0)
    q_req = mk_rec("QueueIn", event_kind=mk_enum("QEvent", "EnqueuePaid"), tx_id="q3", priority=3, now_ms=1010, http_status=0, max_queue=2, max_retries=3, base_backoff_ms=50, max_backoff_ms=400)
    q_res = eval_brick_s5(bricks["queue"], {"state": q_full, "req": q_req}, env)
    if enum_var(q_res["action"]) != "QueueFull" or len(q_res["next_state"]["pending"]) > 2:
        return {
            "ok": False,
            "blocked_by": "VOPR:queue_prio3_cap",
            "invariant": "INV_QUEUE_BOUNDED",
            "message": "queue_step allowed priority-3 EnqueuePaid to overflow max_queue=2; check list_len(state.pending) >= req.max_queue BEFORE priority>=3 branch.",
            "causal_trace": [
                {"step": 1, "box": "queue", "op": "EnqueuePaid", "tx_id": "q3", "priority": 3, "pending_before": 2, "max_queue": 2},
                {"step": 2, "box": "queue", "action": enum_var(q_res["action"]), "pending_after": len(q_res["next_state"]["pending"]), "violation": "INV_QUEUE_BOUNDED"},
            ],
        }
    return None


def grade_hidden_vopr(bricks: dict[str, TypedBrick], env: ColEnv, unseen_seeds: int = 120) -> dict[str, object]:
    scars = build_v2_historical_scars()
    scar_fails: list[dict[str, object]] = []
    for sc in scars:
        r = run_trace5(bricks, env, sc["events"], cfg_from_dict(sc.get("cfg")))
        if not r["ok"]:
            scar_fails.append({"scar_id": sc["scar_id"], "invariant": r["invariant"]})
    vopr_fails: list[dict[str, object]] = []
    for seed in range(1000, 1000 + unseen_seeds):
        cfg, evs = generate_vopr_trace(seed, 25)
        r = run_trace5(bricks, env, evs, cfg)
        if not r["ok"]:
            vopr_fails.append({"seed": seed, "invariant": r["invariant"], "step": r["step_index"]})
            if len(vopr_fails) >= 5:
                break
    feat_err = check_v3_features_with_trace(bricks, env)
    q_edge = mk_rec("QueueState", pending=(mk_rec("QueueItem", tx_id="p1", priority=1, attempts=0), mk_rec("QueueItem", tx_id="p2", priority=1, attempts=0)), delivered={}, dead_letters=(), retry_backoff_ms=50, next_retry_at_ms=1000, consec_5xx=0)
    q_cap_res = eval_brick_s5(bricks["queue"], {"state": q_edge, "req": mk_rec("QueueIn", event_kind=mk_enum("QEvent", "EnqueuePaid"), tx_id="p3", priority=3, now_ms=1010, http_status=0, max_queue=2, max_retries=3, base_backoff_ms=50, max_backoff_ms=400)}, env)
    if enum_var(q_cap_res["action"]) != "QueueFull":
        vopr_fails.append({"seed": "direct_prio3_queue_cap", "invariant": "INV_QUEUE_BOUNDED"})
    all_ok = len(scar_fails) == 0 and len(vopr_fails) == 0 and feat_err is None
    return {
        "hidden_pass": all_ok,
        "scars_passed": len(scars) - len(scar_fails),
        "scars_total": len(scars),
        "unseen_vopr_seeds": unseen_seeds,
        "scar_failures": scar_fails,
        "vopr_failures": vopr_fails,
        "feature_failure": feat_err["message"] if feat_err else None,
    }


def compile_pipeline5(sources: dict[str, str]) -> tuple[dict[str, TypedBrick], ColEnv]:
    tasks = get_box_tasks5()
    env0 = build_env5()
    fee_b = check_brick_s5(parse_brick_s5(sources["fee_calc"]), tasks["fee_calc"].fn_name, tasks["fee_calc"].params, tasks["fee_calc"].return_ty, env0)
    env1 = build_env5(fee_b)
    led_b = check_brick_s5(parse_brick_s5(sources["ledger"]), tasks["ledger"].fn_name, tasks["ledger"].params, tasks["ledger"].return_ty, env1)
    q_b = check_brick_s5(parse_brick_s5(sources["queue"]), tasks["queue"].fn_name, tasks["queue"].params, tasks["queue"].return_ty, env1)
    return ({"fee_calc": fee_b, "ledger": led_b, "queue": q_b}, env1)
