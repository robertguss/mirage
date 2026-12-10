from __future__ import annotations

import pathlib
import sys
from dataclasses import dataclass

SPIKE02_DIR = pathlib.Path(__file__).resolve().parent.parent / "02-magnetic-holes-and-ambiguity"
if str(SPIKE02_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE02_DIR))

from kernel2 import EnumDef, LibraryEnv, RecordDef, TypedBrick, check_brick_strict, parse_brick_r4
from world_lib import Spike2Task


@dataclass(frozen=True)
class BoxSpec:
    box_id: str
    brick_name: str
    file_name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    v1_source: str
    z3_task: Spike2Task


def build_limiter_records() -> dict[str, RecordDef]:
    return {
        "LimiterState": RecordDef(
            "LimiterState",
            (
                ("tokens", "Int"),
                ("last_tick_ms", "Int"),
                ("circuit_open_until_ms", "Int"),
                ("consec_webhook_fails", "Int"),
                ("queue_depth", "Int"),
            ),
        ),
        "LimiterIn": RecordDef(
            "LimiterIn",
            (
                ("now_ms", "Int"),
                ("priority", "Int"),
                ("cost", "Int"),
                ("capacity", "Int"),
                ("refill_per_ms", "Int"),
                ("max_queue", "Int"),
                ("webhook_failed", "Bool"),
                ("cooldown_ms", "Int"),
            ),
        ),
        "LimiterOut": RecordDef(
            "LimiterOut",
            (
                ("accepted", "Bool"),
                ("next_tokens", "Int"),
                ("next_last_tick_ms", "Int"),
                ("next_circuit_open_until_ms", "Int"),
                ("next_consec_fails", "Int"),
                ("reject_reason", "LimitReject"),
            ),
        ),
    }


def build_escrow_and_webhook_records() -> dict[str, RecordDef]:
    return {
        "EscrowState": RecordDef(
            "EscrowState",
            (("buyer_balance", "Int"), ("seller_balance", "Int"), ("platform_fees", "Int"), ("settled_count", "Int")),
        ),
        "EscrowIn": RecordDef(
            "EscrowIn",
            (("gross_cents", "Int"), ("is_vip", "Bool"), ("is_duplicate", "Bool")),
        ),
        "EscrowOut": RecordDef(
            "EscrowOut",
            (
                ("status", "EscrowStatus"),
                ("next_buyer_balance", "Int"),
                ("next_seller_balance", "Int"),
                ("next_platform_fees", "Int"),
                ("next_settled_count", "Int"),
                ("fee_cents", "Int"),
                ("emit_webhook", "Bool"),
            ),
        ),
        "WebhookState": RecordDef(
            "WebhookState",
            (
                ("pending_count", "Int"),
                ("delivered_count", "Int"),
                ("dead_letter_count", "Int"),
                ("retry_backoff_ms", "Int"),
                ("next_retry_at_ms", "Int"),
                ("consec_5xx", "Int"),
            ),
        ),
        "WebhookIn": RecordDef(
            "WebhookIn",
            (
                ("event_kind", "HookEvent"),
                ("now_ms", "Int"),
                ("http_status", "Int"),
                ("attempt_num", "Int"),
                ("max_retries", "Int"),
                ("base_backoff_ms", "Int"),
                ("max_backoff_ms", "Int"),
                ("already_delivered", "Bool"),
            ),
        ),
        "WebhookOut": RecordDef(
            "WebhookOut",
            (
                ("action", "HookAction"),
                ("next_pending", "Int"),
                ("next_delivered", "Int"),
                ("next_dead_letter", "Int"),
                ("next_backoff_ms", "Int"),
                ("next_retry_at_ms", "Int"),
                ("next_consec_5xx", "Int"),
                ("notify_limiter_fail", "Bool"),
            ),
        ),
    }


def build_world_records() -> dict[str, RecordDef]:
    out = build_limiter_records()
    out.update(build_escrow_and_webhook_records())
    return out


def build_world_enums() -> dict[str, EnumDef]:
    return {
        "LimitReject": EnumDef("LimitReject", ("None", "ClockSkew", "CircuitOpen", "QueueFull", "NoTokens")),
        "EscrowStatus": EnumDef("EscrowStatus", ("Settled", "AlreadySettled", "InvalidAmount", "InsufficientFunds")),
        "HookEvent": EnumDef("HookEvent", ("EnqueuePaid", "DeliveryTick")),
        "HookAction": EnumDef("HookAction", ("Queued", "Delivered", "RetryScheduled", "DeadLettered", "SkippedDuplicate", "WaitingBackoff")),
        "BoxErr": EnumDef("BoxErr", ("InvalidInput",)),
    }


def build_world_env() -> LibraryEnv:
    return LibraryEnv(build_world_records(), build_world_enums(), {}, {})


def render_world_schema(env: LibraryEnv) -> str:
    lines = [f"enum {e.name} {{ {', '.join(e.variants)} }}" for e in env.enums.values()]
    lines.append("")
    for r in env.records.values():
        fs = ", ".join(f"{f}: {t}" for f, t in r.fields)
        lines.append(f"record {r.name} {{ {fs} }}")
    return "\n".join(lines) + "\n"


V1_LIMITER_SRC = """brick limiter_step(state: LimiterState, req: LimiterIn) -> Result<LimiterOut, BoxErr> {
  if (req.capacity <= 0 or req.cost <= 0 or req.refill_per_ms < 0) {
    Err(BoxErr::InvalidInput)
  } else {
    let dt = if (req.now_ms >= state.last_tick_ms) { req.now_ms - state.last_tick_ms } else { 0 };
    let refilled = if (req.refill_per_ms == 0) {
      state.tokens
    } else if (dt >= req.capacity) {
      req.capacity
    } else {
      let added = dt * req.refill_per_ms;
      if (state.tokens + added > req.capacity) { req.capacity } else { state.tokens + added }
    };
    if (refilled >= req.cost) {
      Ok(LimiterOut {
        accepted: true,
        next_tokens: refilled - req.cost,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: state.circuit_open_until_ms,
        next_consec_fails: state.consec_webhook_fails,
        reject_reason: LimitReject::None
      })
    } else {
      Ok(LimiterOut {
        accepted: false,
        next_tokens: refilled,
        next_last_tick_ms: req.now_ms,
        next_circuit_open_until_ms: state.circuit_open_until_ms,
        next_consec_fails: state.consec_webhook_fails,
        reject_reason: LimitReject::NoTokens
      })
    }
  }
}"""

V1_ESCROW_SRC = """brick escrow_step(state: EscrowState, req: EscrowIn) -> Result<EscrowOut, BoxErr> {
  if (req.gross_cents <= 0) {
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
    let raw_fee = (req.gross_cents * 200) / 10000;
    let min_clamped = if (raw_fee < 50) { 50 } else { raw_fee };
    let max_clamped = if (min_clamped > 5000) { 5000 } else { min_clamped };
    let fee = if (max_clamped > req.gross_cents) { req.gross_cents } else { max_clamped };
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

V1_WEBHOOK_SRC = """brick webhook_step(state: WebhookState, req: WebhookIn) -> Result<WebhookOut, BoxErr> {
  if (req.event_kind == HookEvent::EnqueuePaid) {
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
  } else if (state.pending_count <= 0) {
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
  } else {
    Ok(WebhookOut {
      action: HookAction::DeadLettered,
      next_pending: state.pending_count - 1,
      next_delivered: state.delivered_count,
      next_dead_letter: state.dead_letter_count,
      next_backoff_ms: state.retry_backoff_ms,
      next_retry_at_ms: req.now_ms,
      next_consec_5xx: state.consec_5xx + 1,
      notify_limiter_fail: false
    })
  }
}"""


def build_limiter_spec() -> BoxSpec:
    t = Spike2Task(
        "limiter",
        "limiter_step",
        (("state", "LimiterState"), ("req", "LimiterIn")),
        "Result<LimiterOut, BoxErr>",
        (
            "(>= (LimiterState_tokens state) 0)", "(<= (LimiterState_tokens state) 1000000000)",
            "(>= (LimiterState_last_tick_ms state) 0)", "(<= (LimiterState_last_tick_ms state) 4000000000000000000)",
            "(>= (LimiterState_circuit_open_until_ms state) 0)", "(<= (LimiterState_circuit_open_until_ms state) 4000000000000000000)",
            "(>= (LimiterState_consec_webhook_fails state) 0)", "(<= (LimiterState_consec_webhook_fails state) 1000000)",
            "(>= (LimiterState_queue_depth state) 0)", "(<= (LimiterState_queue_depth state) 1000000)",
            "(>= (LimiterIn_now_ms req) 0)", "(<= (LimiterIn_now_ms req) 4000000000000000000)",
            "(>= (LimiterIn_priority req) 1)", "(<= (LimiterIn_priority req) 3)",
            "(>= (LimiterIn_cost req) (- 1000))", "(<= (LimiterIn_cost req) 1000000000)",
            "(>= (LimiterIn_capacity req) (- 1000))", "(<= (LimiterIn_capacity req) 1000000000)",
            "(<= (LimiterState_tokens state) (ite (> (LimiterIn_capacity req) 0) (LimiterIn_capacity req) 1000000000))",
            "(>= (LimiterIn_refill_per_ms req) (- 1000))", "(<= (LimiterIn_refill_per_ms req) 1000000000)",
            "(>= (LimiterIn_max_queue req) 1)", "(<= (LimiterIn_max_queue req) 1000000)",
            "(>= (LimiterIn_cooldown_ms req) 0)", "(<= (LimiterIn_cooldown_ms req) 1000000000)",
        ),
        (
            ("tokens_bounded", "(=> res_is_ok (and (>= (LimiterOut_next_tokens res_ok) 0) (<= (LimiterOut_next_tokens res_ok) (LimiterIn_capacity req))))"),
        ),
        (),
        "",
    )
    return BoxSpec("limiter", "limiter_step", "limiter.brick", t.params, t.return_ty, V1_LIMITER_SRC, t)


def build_escrow_spec() -> BoxSpec:
    t = Spike2Task(
        "escrow",
        "escrow_step",
        (("state", "EscrowState"), ("req", "EscrowIn")),
        "Result<EscrowOut, BoxErr>",
        (
            "(>= (EscrowState_buyer_balance state) 0)", "(<= (EscrowState_buyer_balance state) 1000000000)",
            "(>= (EscrowState_seller_balance state) 0)", "(<= (EscrowState_seller_balance state) 1000000000)",
            "(>= (EscrowState_platform_fees state) 0)", "(<= (EscrowState_platform_fees state) 1000000000)",
            "(>= (EscrowState_settled_count state) 0)", "(<= (EscrowState_settled_count state) 1000000)",
            "(>= (EscrowIn_gross_cents req) (- 1000000000))", "(<= (EscrowIn_gross_cents req) 1000000000)",
        ),
        (
            ("non_neg_balances", "(=> res_is_ok (and (>= (EscrowOut_next_buyer_balance res_ok) 0) (>= (EscrowOut_next_seller_balance res_ok) 0) (>= (EscrowOut_next_platform_fees res_ok) 0) (>= (EscrowOut_fee_cents res_ok) 0)))"),
            ("local_conservation", "(=> res_is_ok (= (+ (EscrowOut_next_buyer_balance res_ok) (EscrowOut_next_seller_balance res_ok) (EscrowOut_next_platform_fees res_ok)) (+ (EscrowState_buyer_balance state) (EscrowState_seller_balance state) (EscrowState_platform_fees state))))"),
        ),
        (),
        "",
    )
    return BoxSpec("escrow", "escrow_step", "escrow.brick", t.params, t.return_ty, V1_ESCROW_SRC, t)


def build_webhook_spec() -> BoxSpec:
    t = Spike2Task(
        "webhook",
        "webhook_step",
        (("state", "WebhookState"), ("req", "WebhookIn")),
        "Result<WebhookOut, BoxErr>",
        (
            "(>= (WebhookState_pending_count state) 0)", "(<= (WebhookState_pending_count state) 1000000)",
            "(>= (WebhookState_delivered_count state) 0)", "(<= (WebhookState_delivered_count state) 1000000)",
            "(>= (WebhookState_dead_letter_count state) 0)", "(<= (WebhookState_dead_letter_count state) 1000000)",
            "(>= (WebhookState_retry_backoff_ms state) 0)", "(<= (WebhookState_retry_backoff_ms state) 1000000000)",
            "(>= (WebhookState_next_retry_at_ms state) 0)", "(<= (WebhookState_next_retry_at_ms state) 4000000000000000000)",
            "(>= (WebhookState_consec_5xx state) 0)", "(<= (WebhookState_consec_5xx state) 1000000)",
            "(>= (WebhookIn_now_ms req) 0)", "(<= (WebhookIn_now_ms req) 4000000000000000000)",
            "(>= (WebhookIn_http_status req) 0)", "(<= (WebhookIn_http_status req) 599)",
            "(>= (WebhookIn_attempt_num req) 0)", "(<= (WebhookIn_attempt_num req) 100)",
            "(>= (WebhookIn_max_retries req) 1)", "(<= (WebhookIn_max_retries req) 20)",
            "(>= (WebhookIn_base_backoff_ms req) 1)", "(<= (WebhookIn_base_backoff_ms req) 1000000)",
            "(>= (WebhookIn_max_backoff_ms req) (WebhookIn_base_backoff_ms req))", "(<= (WebhookIn_max_backoff_ms req) 1000000000)",
        ),
        (
            ("non_neg_counts", "(=> res_is_ok (and (>= (WebhookOut_next_pending res_ok) 0) (>= (WebhookOut_next_delivered res_ok) 0) (>= (WebhookOut_next_dead_letter res_ok) 0)))"),
        ),
        (),
        "",
    )
    return BoxSpec("webhook", "webhook_step", "webhook.brick", t.params, t.return_ty, V1_WEBHOOK_SRC, t)


def get_box_specs() -> dict[str, BoxSpec]:
    specs = (build_limiter_spec(), build_escrow_spec(), build_webhook_spec())
    return {s.box_id: s for s in specs}


def compile_box_brick(src: str, spec: BoxSpec, env: LibraryEnv) -> TypedBrick:
    ast = parse_brick_r4(src, allow_holes=False)
    tb = check_brick_strict(ast, env)
    assert tb.name == spec.brick_name
    assert tb.params == spec.params
    assert tb.return_ty == spec.return_ty
    return tb
