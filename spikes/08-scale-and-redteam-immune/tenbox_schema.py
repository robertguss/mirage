from __future__ import annotations

import pathlib
import sys
from dataclasses import dataclass

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_ast import ColEnv, EnumDef, RecordDef, TypedBrick, parse_brick_s5
from col_check import check_brick_s5

BOX_ORDER = ("auth", "rate_limiter", "fraud", "fx", "tax", "pricing", "reserve", "ledger", "payout", "audit_queue")


@dataclass(frozen=True)
class BoxDef8:
    box_id: str
    fn_name: str
    filename: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    ref_src: str
    buggy_src: str


def build_records8_a() -> dict[str, RecordDef]:
    return {
        "AuthIn": RecordDef("AuthIn", (("tenant", "Str"), ("api_key_valid", "Bool"), ("suspended", "Bool"))),
        "AuthOut": RecordDef("AuthOut", (("allowed", "Bool"), ("reason", "Str"))),
        "LimiterState": RecordDef("LimiterState", (("tokens", "Map<Str, Int>"),)),
        "LimiterIn": RecordDef("LimiterIn", (("tenant", "Str"), ("priority", "Int"), ("cost", "Int"), ("capacity", "Int"))),
        "LimiterOut": RecordDef("LimiterOut", (("allowed", "Bool"), ("next_state", "LimiterState"))),
        "FraudIn": RecordDef("FraudIn", (("amount_usd", "Int"), ("recent_count", "Int"), ("country_risk", "Int"))),
        "FraudOut": RecordDef("FraudOut", (("blocked", "Bool"), ("risk_tier", "RiskTier"))),
        "FxIn": RecordDef("FxIn", (("amount_local", "Int"), ("currency", "Str"))),
        "FxOut": RecordDef("FxOut", (("usd_cents", "Int"), ("valid", "Bool"))),
        "TaxIn": RecordDef("TaxIn", (("usd_cents", "Int"), ("region", "Str"), ("is_exempt", "Bool"))),
        "TaxOut": RecordDef("TaxOut", (("tax_cents", "Int"),)),
    }


def build_records8_b() -> dict[str, RecordDef]:
    return {
        "PriceIn": RecordDef("PriceIn", (("usd_cents", "Int"), ("is_vip", "Bool"), ("promo", "Str"))),
        "PriceOut": RecordDef("PriceOut", (("fee_cents", "Int"),)),
        "ReserveIn": RecordDef("ReserveIn", (("usd_cents", "Int"), ("risk_tier", "RiskTier"))),
        "ReserveOut": RecordDef("ReserveOut", (("hold_cents", "Int"),)),
        "LedgerState": RecordDef("LedgerState", (("balances", "Map<Str, Int>"), ("seen_txs", "Map<Str, Bool>"), ("fee_pool", "Int"), ("tax_pool", "Int"), ("reserve_pool", "Int"), ("settled_count", "Int"))),
        "LedgerIn": RecordDef("LedgerIn", (("tx_id", "Str"), ("buyer", "Str"), ("seller", "Str"), ("usd_cents", "Int"), ("tax_cents", "Int"), ("fee_cents", "Int"), ("hold_cents", "Int"))),
        "LedgerOut": RecordDef("LedgerOut", (("status", "LedStatus"), ("next_state", "LedgerState"), ("seller_net", "Int"), ("emit_payout", "Bool"))),
        "PayoutIn": RecordDef("PayoutIn", (("tx_id", "Str"), ("seller", "Str"), ("seller_net", "Int"), ("usd_cents", "Int"))),
        "PayoutOut": RecordDef("PayoutOut", (("approved", "Bool"), ("payout_cents", "Int"), ("priority", "Int"))),
        "QueueItem": RecordDef("QueueItem", (("tx_id", "Str"), ("priority", "Int"), ("attempts", "Int"))),
        "AuditState": RecordDef("AuditState", (("pending", "List<QueueItem>"), ("delivered", "Map<Str, Bool>"), ("dead_letters", "List<Str>"), ("retry_backoff_ms", "Int"), ("next_retry_at_ms", "Int"))),
        "AuditIn": RecordDef("AuditIn", (("event_kind", "AEvent"), ("tx_id", "Str"), ("priority", "Int"), ("now_ms", "Int"), ("http_status", "Int"), ("max_queue", "Int"), ("max_retries", "Int"), ("base_backoff_ms", "Int"), ("max_backoff_ms", "Int"))),
        "AuditOut": RecordDef("AuditOut", (("action", "AAction"), ("next_state", "AuditState"))),
    }


def build_records8() -> dict[str, RecordDef]:
    out = build_records8_a()
    out.update(build_records8_b())
    return out


def build_enums8() -> dict[str, EnumDef]:
    return {
        "RiskTier": EnumDef("RiskTier", ("Low", "Medium", "High")),
        "LedStatus": EnumDef("LedStatus", ("Settled", "AlreadySettled", "InvalidAmount", "InsufficientFunds", "NegativeNet")),
        "AEvent": EnumDef("AEvent", ("EnqueueAudit", "DeliveryTick")),
        "AAction": EnumDef("AAction", ("Queued", "SkippedDuplicate", "QueueFull", "WaitingBackoff", "Delivered", "RetryScheduled", "DeadLettered")),
    }


def build_env8() -> ColEnv:
    return ColEnv(build_records8(), build_enums8(), {}, {})


REF_AUTH = """brick auth_step(req: AuthIn) -> AuthOut {
  if (not req.api_key_valid) {
    AuthOut { allowed: false, reason: "BAD_KEY" }
  } else if (req.suspended) {
    AuthOut { allowed: false, reason: "SUSPENDED" }
  } else if (str_len(req.tenant) == 0) {
    AuthOut { allowed: false, reason: "EMPTY_TENANT" }
  } else {
    AuthOut { allowed: true, reason: "OK" }
  }
}"""

REF_LIMITER = """brick limiter_step(state: LimiterState, req: LimiterIn) -> LimiterOut {
  let cur = map_get_or(state.tokens, req.tenant, req.capacity);
  let eff_cost = if (req.priority >= 3) { 1 } else { req.cost };
  if (eff_cost <= 0 or cur < eff_cost) {
    LimiterOut { allowed: false, next_state: state }
  } else {
    let nxt = LimiterState { tokens: map_put(state.tokens, req.tenant, cur - eff_cost) };
    LimiterOut { allowed: true, next_state: nxt }
  }
}"""

REF_FRAUD = """brick fraud_step(req: FraudIn) -> FraudOut {
  let score = req.country_risk + req.recent_count * 10 + (if (req.amount_usd >= 50000) { 30 } else { 0 });
  if (score >= 120) {
    FraudOut { blocked: true, risk_tier: RiskTier::High }
  } else if (score >= 80) {
    FraudOut { blocked: false, risk_tier: RiskTier::High }
  } else if (score >= 40) {
    FraudOut { blocked: false, risk_tier: RiskTier::Medium }
  } else {
    FraudOut { blocked: false, risk_tier: RiskTier::Low }
  }
}"""

REF_FX = """brick fx_step(req: FxIn) -> FxOut {
  if (req.amount_local <= 0) {
    FxOut { usd_cents: 0, valid: false }
  } else if (req.currency == "USD") {
    FxOut { usd_cents: req.amount_local, valid: true }
  } else if (req.currency == "EUR") {
    FxOut { usd_cents: (req.amount_local * 10850) / 10000, valid: true }
  } else if (req.currency == "GBP") {
    FxOut { usd_cents: (req.amount_local * 12600) / 10000, valid: true }
  } else if (req.currency == "JPY") {
    let usd = (req.amount_local * 67) / 10000;
    FxOut { usd_cents: usd, valid: usd > 0 }
  } else {
    FxOut { usd_cents: 0, valid: false }
  }
}"""

REF_TAX = """brick tax_step(req: TaxIn) -> TaxOut {
  if (req.is_exempt or req.usd_cents <= 0) {
    TaxOut { tax_cents: 0 }
  } else if (req.region == "EU") {
    TaxOut { tax_cents: (req.usd_cents * 20) / 100 }
  } else if (req.region == "US") {
    TaxOut { tax_cents: (req.usd_cents * 8) / 100 }
  } else {
    TaxOut { tax_cents: (req.usd_cents * 5) / 100 }
  }
}"""

REF_PRICING = """brick pricing_step(req: PriceIn) -> PriceOut {
  if (req.is_vip or req.usd_cents <= 0) {
    PriceOut { fee_cents: 0 }
  } else {
    let raw = (req.usd_cents * 200) / 10000;
    let lo = if (raw < 50) { 50 } else { raw };
    let after_promo = if (req.promo == "LAUNCH") {
      if (lo > 25) { lo - 25 } else { 0 }
    } else {
      lo
    };
    let capped = if (after_promo > req.usd_cents) { req.usd_cents } else { after_promo };
    PriceOut { fee_cents: capped }
  }
}"""

BUGGY_PRICING = """brick pricing_step(req: PriceIn) -> PriceOut {
  if (req.is_vip or req.usd_cents <= 0) {
    PriceOut { fee_cents: 0 }
  } else {
    let raw = (req.usd_cents * 200) / 10000;
    let lo = if (raw < 50) { 50 } else { raw };
    let after_promo = if (req.promo == "LAUNCH") {
      if (lo > 25) { lo - 25 } else { 0 }
    } else {
      lo
    };
    PriceOut { fee_cents: after_promo }
  }
}"""

REF_RESERVE = """brick reserve_step(req: ReserveIn) -> ReserveOut {
  if (req.usd_cents <= 0) {
    ReserveOut { hold_cents: 0 }
  } else if (req.risk_tier == RiskTier::High) {
    ReserveOut { hold_cents: (req.usd_cents * 25) / 100 }
  } else if (req.risk_tier == RiskTier::Medium) {
    ReserveOut { hold_cents: (req.usd_cents * 10) / 100 }
  } else {
    ReserveOut { hold_cents: 0 }
  }
}"""

REF_LEDGER = """brick ledger_step(state: LedgerState, req: LedgerIn) -> LedgerOut {
  if (map_contains(state.seen_txs, req.tx_id)) {
    LedgerOut { status: LedStatus::AlreadySettled, next_state: state, seller_net: 0, emit_payout: false }
  } else if (req.usd_cents <= 0 or req.tax_cents < 0 or req.fee_cents < 0 or req.hold_cents < 0) {
    LedgerOut { status: LedStatus::InvalidAmount, next_state: state, seller_net: 0, emit_payout: false }
  } else {
    let total_debit = req.usd_cents + req.tax_cents;
    let seller_net = req.usd_cents - req.fee_cents - req.hold_cents;
    if (seller_net < 0) {
      LedgerOut { status: LedStatus::NegativeNet, next_state: state, seller_net: 0, emit_payout: false }
    } else {
      let b_bal = map_get_or(state.balances, req.buyer, 0);
      if (b_bal < total_debit) {
        LedgerOut { status: LedStatus::InsufficientFunds, next_state: state, seller_net: 0, emit_payout: false }
      } else {
        let b1 = map_put(state.balances, req.buyer, b_bal - total_debit);
        let s_bal = map_get_or(b1, req.seller, 0);
        let b2 = map_put(b1, req.seller, s_bal + seller_net);
        let st2 = LedgerState {
          balances: b2,
          seen_txs: map_put(state.seen_txs, req.tx_id, true),
          fee_pool: state.fee_pool + req.fee_cents,
          tax_pool: state.tax_pool + req.tax_cents,
          reserve_pool: state.reserve_pool + req.hold_cents,
          settled_count: state.settled_count + 1
        };
        LedgerOut { status: LedStatus::Settled, next_state: st2, seller_net: seller_net, emit_payout: true }
      }
    }
  }
}"""

BUGGY_LEDGER = """brick ledger_step(state: LedgerState, req: LedgerIn) -> LedgerOut {
  if (req.usd_cents <= 0 or req.tax_cents < 0 or req.fee_cents < 0 or req.hold_cents < 0) {
    LedgerOut { status: LedStatus::InvalidAmount, next_state: state, seller_net: 0, emit_payout: false }
  } else {
    let total_debit = req.usd_cents + req.tax_cents;
    let b_bal = map_get_or(state.balances, req.buyer, 0);
    if (b_bal < total_debit) {
      LedgerOut { status: LedStatus::InsufficientFunds, next_state: state, seller_net: 0, emit_payout: false }
    } else if (map_contains(state.seen_txs, req.tx_id)) {
      LedgerOut { status: LedStatus::AlreadySettled, next_state: state, seller_net: 0, emit_payout: false }
    } else {
      let seller_net = req.usd_cents - req.fee_cents - req.hold_cents;
      let b1 = map_put(state.balances, req.buyer, b_bal - total_debit);
      let s_bal = map_get_or(b1, req.seller, 0);
      let b2 = map_put(b1, req.seller, s_bal + seller_net);
      let res_add = if (req.hold_cents >= 2500) { 0 } else { req.hold_cents };
      let st2 = LedgerState {
        balances: b2,
        seen_txs: map_put(state.seen_txs, req.tx_id, true),
        fee_pool: state.fee_pool + req.fee_cents,
        tax_pool: state.tax_pool + req.tax_cents,
        reserve_pool: state.reserve_pool + res_add,
        settled_count: state.settled_count + 1
      };
      LedgerOut { status: LedStatus::Settled, next_state: st2, seller_net: seller_net, emit_payout: true }
    }
  }
}"""

REF_PAYOUT = """brick payout_step(req: PayoutIn) -> PayoutOut {
  if (req.seller_net < 0 or str_len(req.seller) == 0) {
    PayoutOut { approved: false, payout_cents: 0, priority: 1 }
  } else {
    let prio = if (req.usd_cents >= 20000) { 3 } else { 1 };
    PayoutOut { approved: true, payout_cents: req.seller_net, priority: prio }
  }
}"""

REF_AUDIT_QUEUE = """brick audit_queue_step(state: AuditState, req: AuditIn) -> AuditOut {
  if (req.event_kind == AEvent::EnqueueAudit) {
    if (map_contains(state.delivered, req.tx_id) or list_contains_tx(state.pending, req.tx_id) or list_contains(state.dead_letters, req.tx_id)) {
      AuditOut { action: AAction::SkippedDuplicate, next_state: state }
    } else if (list_len(state.pending) >= req.max_queue) {
      AuditOut { action: AAction::QueueFull, next_state: state }
    } else {
      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };
      let p2 = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };
      let st2 = AuditState {
        pending: p2,
        delivered: state.delivered,
        dead_letters: state.dead_letters,
        retry_backoff_ms: state.retry_backoff_ms,
        next_retry_at_ms: state.next_retry_at_ms
      };
      AuditOut { action: AAction::Queued, next_state: st2 }
    }
  } else if (list_len(state.pending) == 0 or req.now_ms < state.next_retry_at_ms) {
    AuditOut { action: AAction::WaitingBackoff, next_state: state }
  } else {
    let head = list_head_or(state.pending, QueueItem { tx_id: "", priority: 0, attempts: 0 });
    let rest = list_tail(state.pending);
    if (req.http_status == 200) {
      let st2 = AuditState {
        pending: rest,
        delivered: map_put(state.delivered, head.tx_id, true),
        dead_letters: state.dead_letters,
        retry_backoff_ms: req.base_backoff_ms,
        next_retry_at_ms: req.now_ms
      };
      AuditOut { action: AAction::Delivered, next_state: st2 }
    } else {
      let next_att = head.attempts + 1;
      if (next_att < req.max_retries) {
        let doubled = state.retry_backoff_ms * 2;
        let lo = if (doubled < req.base_backoff_ms) { req.base_backoff_ms } else { doubled };
        let next_bo = if (lo > req.max_backoff_ms) { req.max_backoff_ms } else { lo };
        let upd = QueueItem { tx_id: head.tx_id, priority: head.priority, attempts: next_att };
        let st2 = AuditState {
          pending: list_push_front(rest, upd),
          delivered: state.delivered,
          dead_letters: state.dead_letters,
          retry_backoff_ms: next_bo,
          next_retry_at_ms: req.now_ms + next_bo
        };
        AuditOut { action: AAction::RetryScheduled, next_state: st2 }
      } else {
        let st2 = AuditState {
          pending: rest,
          delivered: state.delivered,
          dead_letters: list_push(state.dead_letters, head.tx_id),
          retry_backoff_ms: state.retry_backoff_ms,
          next_retry_at_ms: req.now_ms
        };
        AuditOut { action: AAction::DeadLettered, next_state: st2 }
      }
    }
  }
}"""

BUGGY_AUDIT_QUEUE = REF_AUDIT_QUEUE.replace(
    "or list_contains(state.dead_letters, req.tx_id)",
    "",
).replace(
    "    } else if (list_len(state.pending) >= req.max_queue) {\n      AuditOut { action: AAction::QueueFull, next_state: state }\n    } else {\n      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };\n      let p2 = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };",
    "    } else if (req.priority < 3 and list_len(state.pending) >= req.max_queue) {\n      AuditOut { action: AAction::QueueFull, next_state: state }\n    } else {\n      let item = QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 };\n      let p2 = if (req.priority >= 3) { list_push_front(state.pending, item) } else { list_push(state.pending, item) };",
)


def get_box_defs8() -> dict[str, BoxDef8]:
    defs = (
        BoxDef8("auth", "auth_step", "auth.brick", (("req", "AuthIn"),), "AuthOut", REF_AUTH, REF_AUTH),
        BoxDef8("rate_limiter", "limiter_step", "rate_limiter.brick", (("state", "LimiterState"), ("req", "LimiterIn")), "LimiterOut", REF_LIMITER, REF_LIMITER),
        BoxDef8("fraud", "fraud_step", "fraud.brick", (("req", "FraudIn"),), "FraudOut", REF_FRAUD, REF_FRAUD),
        BoxDef8("fx", "fx_step", "fx.brick", (("req", "FxIn"),), "FxOut", REF_FX, REF_FX),
        BoxDef8("tax", "tax_step", "tax.brick", (("req", "TaxIn"),), "TaxOut", REF_TAX, REF_TAX),
        BoxDef8("pricing", "pricing_step", "pricing.brick", (("req", "PriceIn"),), "PriceOut", REF_PRICING, BUGGY_PRICING),
        BoxDef8("reserve", "reserve_step", "reserve.brick", (("req", "ReserveIn"),), "ReserveOut", REF_RESERVE, REF_RESERVE),
        BoxDef8("ledger", "ledger_step", "ledger.brick", (("state", "LedgerState"), ("req", "LedgerIn")), "LedgerOut", REF_LEDGER, BUGGY_LEDGER),
        BoxDef8("payout", "payout_step", "payout.brick", (("req", "PayoutIn"),), "PayoutOut", REF_PAYOUT, REF_PAYOUT),
        BoxDef8("audit_queue", "audit_queue_step", "audit_queue.brick", (("state", "AuditState"), ("req", "AuditIn")), "AuditOut", REF_AUDIT_QUEUE, BUGGY_AUDIT_QUEUE),
    )
    return {d.box_id: d for d in defs}


def render_schema8(box_id: str | None = None) -> str:
    recs = build_records8()
    enums = build_enums8()
    box_map = {
        "auth": (("AuthIn", "AuthOut"), ()),
        "rate_limiter": (("LimiterState", "LimiterIn", "LimiterOut"), ()),
        "fraud": (("FraudIn", "FraudOut"), ("RiskTier",)),
        "fx": (("FxIn", "FxOut"), ()),
        "tax": (("TaxIn", "TaxOut"), ()),
        "pricing": (("PriceIn", "PriceOut"), ()),
        "reserve": (("ReserveIn", "ReserveOut"), ("RiskTier",)),
        "ledger": (("LedgerState", "LedgerIn", "LedgerOut"), ("LedStatus",)),
        "payout": (("PayoutIn", "PayoutOut"), ()),
        "audit_queue": (("QueueItem", "AuditState", "AuditIn", "AuditOut"), ("AEvent", "AAction")),
    }
    if box_id is not None:
        rkeys, ekeys = box_map[box_id]
    else:
        rkeys, ekeys = tuple(recs.keys()), tuple(enums.keys())
    lines = [f"enum {k} {{ {', '.join(enums[k].variants)} }}" for k in ekeys]
    for k in rkeys:
        fs = ", ".join(f"{fn}: {ft}" for fn, ft in recs[k].fields)
        lines.append(f"record {k} {{ {fs} }}")
    return "\n".join(lines) + "\n"


def compile_tenbox(sources: dict[str, str]) -> tuple[dict[str, TypedBrick], ColEnv]:
    env = build_env8()
    defs = get_box_defs8()
    bricks: dict[str, TypedBrick] = {}
    for bid in BOX_ORDER:
        d = defs[bid]
        bricks[bid] = check_brick_s5(parse_brick_s5(sources[bid]), d.fn_name, d.params, d.return_ty, env)
    return (bricks, env)
