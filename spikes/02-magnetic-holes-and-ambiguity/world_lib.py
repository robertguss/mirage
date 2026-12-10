from __future__ import annotations

from dataclasses import dataclass

from kernel2 import EnumDef, FnSig, LibraryEnv, RecordDef, TypedBrick, check_brick_strict, parse_brick_r4


@dataclass(frozen=True)
class Spike2Task:
    task_id: str
    brick_name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    preconditions_smt: tuple[str, ...]
    postconditions_smt: tuple[tuple[str, str], ...]
    hidden_cases: tuple[tuple[dict[str, object], object], ...]
    prompt_md: str


def mk_rec(name: str, **fields: object) -> dict[str, object]:
    return {"__record__": name, **fields}


def mk_enum(name: str, variant: str) -> dict[str, object]:
    return {"__enum__": name, "variant": variant}


def mk_ok(val: object) -> dict[str, object]:
    return {"__result__": "Ok", "val": val}


def mk_err(val: object) -> dict[str, object]:
    return {"__result__": "Err", "val": val}


LIB_BRICK_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "Compute RiskBand from account age in days and dispute count.",
        """brick risk_tier(age_days: Int, disputes: Int) -> RiskBand {
  if (disputes >= 3) {
    RiskBand::High
  } else if (disputes >= 1 or age_days < 30) {
    RiskBand::Elevated
  } else {
    RiskBand::Low
  }
}""",
    ),
    (
        "Compute base fee and holdback rate in basis points for a given amount and RiskBand.",
        """brick compute_fee_quote(amount_cents: Int, band: RiskBand, policy: LedgerPolicy) -> FeeQuote {
  let base_fee = (amount_cents * policy.fee_bps) / 10000;
  let capped_fee = if (base_fee > policy.max_fee_cents) { policy.max_fee_cents } else { base_fee };
  let final_fee = if (capped_fee < policy.min_fee_cents) {
    if (policy.min_fee_cents > amount_cents) { amount_cents } else { policy.min_fee_cents }
  } else {
    capped_fee
  };
  let hb_bps = if (band == RiskBand::High) {
    policy.high_holdback_bps
  } else if (band == RiskBand::Elevated) {
    policy.elevated_holdback_bps
  } else {
    0
  };
  FeeQuote { fee_cents: final_fee, holdback_bps: hb_bps }
}""",
    ),
    (
        "Return daily spend limit in cents for a RiskBand under policy.",
        """brick daily_limit_for(band: RiskBand, policy: LedgerPolicy) -> Int {
  if (band == RiskBand::High) {
    policy.high_daily_limit
  } else if (band == RiskBand::Elevated) {
    policy.elevated_daily_limit
  } else {
    policy.low_daily_limit
  }
}""",
    ),
    (
        "Compute holdback amount in cents from amount and holdback basis points.",
        """brick apply_holdback(amount_cents: Int, holdback_bps: Int) -> Int {
  (amount_cents * holdback_bps) / 10000
}""",
    ),
    (
        "Compute integer ceiling division ceil(num / den) for num >= 0 and den > 0.",
        """brick ceil_div_pos(num: Int, den: Int) -> Int {
  (num + den - 1) / den
}""",
    ),
    (
        "Classify routing lane from request priority (1..3) and gateway error rate in bps.",
        """brick classify_route(priority: Int, error_rate_bps: Int) -> RouteLane {
  if (error_rate_bps >= 5000) {
    if (priority >= 3) { RouteLane::Degraded } else { RouteLane::Shed }
  } else if (error_rate_bps >= 1000) {
    if (priority >= 2) { RouteLane::Primary } else { RouteLane::Degraded }
  } else {
    RouteLane::Primary
  }
}""",
    ),
)


def build_ledger_records() -> dict[str, RecordDef]:
    return {
        "Account": RecordDef(
            "Account",
            (
                ("balance_cents", "Int"),
                ("spent_today_cents", "Int"),
                ("age_days", "Int"),
                ("dispute_count", "Int"),
                ("is_frozen", "Bool"),
            ),
        ),
        "LedgerPolicy": RecordDef(
            "LedgerPolicy",
            (
                ("fee_bps", "Int"),
                ("min_fee_cents", "Int"),
                ("max_fee_cents", "Int"),
                ("elevated_holdback_bps", "Int"),
                ("high_holdback_bps", "Int"),
                ("low_daily_limit", "Int"),
                ("elevated_daily_limit", "Int"),
                ("high_daily_limit", "Int"),
            ),
        ),
        "PayReq": RecordDef("PayReq", (("gross_cents", "Int"), ("is_vip", "Bool"))),
        "FeeQuote": RecordDef("FeeQuote", (("fee_cents", "Int"), ("holdback_bps", "Int"))),
        "ClearReceipt": RecordDef(
            "ClearReceipt",
            (
                ("new_balance_cents", "Int"),
                ("new_spent_today_cents", "Int"),
                ("fee_cents", "Int"),
                ("holdback_cents", "Int"),
                ("settled_cents", "Int"),
                ("band", "RiskBand"),
            ),
        ),
        "EscrowOrder": RecordDef(
            "EscrowOrder",
            (("gross_cents", "Int"), ("rebate_cents", "Int"), ("is_vip", "Bool")),
        ),
        "SplitOut": RecordDef(
            "SplitOut",
            (
                ("buyer_after_cents", "Int"),
                ("seller_after_cents", "Int"),
                ("platform_fee_cents", "Int"),
                ("reserve_hold_cents", "Int"),
                ("seller_payout_cents", "Int"),
            ),
        ),
    }


def build_route_records() -> dict[str, RecordDef]:
    return {
        "GateState": RecordDef(
            "GateState",
            (
                ("circuit", "CircuitMode"),
                ("tokens", "Int"),
                ("last_tick_ms", "Int"),
                ("opened_at_ms", "Int"),
                ("cooldown_ms", "Int"),
                ("error_rate_bps", "Int"),
            ),
        ),
        "RouteReq": RecordDef(
            "RouteReq",
            (("priority", "Int"), ("token_cost", "Int"), ("capacity", "Int"), ("refill_per_ms", "Int")),
        ),
        "RouteDecision": RecordDef(
            "RouteDecision",
            (
                ("accepted", "Bool"),
                ("lane", "RouteLane"),
                ("next_circuit", "CircuitMode"),
                ("next_tokens", "Int"),
                ("next_tick_ms", "Int"),
                ("retry_after_ms", "Int"),
            ),
        ),
    }


def build_records() -> dict[str, RecordDef]:
    out = build_ledger_records()
    out.update(build_route_records())
    return out


def build_enums() -> dict[str, EnumDef]:
    return {
        "RiskBand": EnumDef("RiskBand", ("Low", "Elevated", "High")),
        "ClearErr": EnumDef(
            "ClearErr",
            ("AccountFrozen", "InvalidAmount", "DailyLimitExceeded", "InsufficientFunds", "NegativeRebate"),
        ),
        "CircuitMode": EnumDef("CircuitMode", ("Closed", "HalfOpen", "Open")),
        "RouteLane": EnumDef("RouteLane", ("Primary", "Degraded", "Shed")),
        "RouteErr": EnumDef("RouteErr", ("ClockSkew", "InvalidCost", "CostOverCapacity")),
    }


def build_library_env() -> LibraryEnv:
    records = build_records()
    enums = build_enums()
    bricks: dict[str, TypedBrick] = {}
    sigs: dict[str, FnSig] = {}
    env = LibraryEnv(records, enums, bricks, sigs)
    for summary, src in LIB_BRICK_SOURCES:
        ast = parse_brick_r4(src, allow_holes=False)
        tb = check_brick_strict(ast, env)
        bricks[tb.name] = tb
        sigs[tb.name] = FnSig(tb.name, tb.params, tb.return_ty, summary, tb.merkle_hash)
    return env


def render_schema_and_lib_files(env: LibraryEnv) -> tuple[str, str]:
    s_lines: list[str] = []
    for edef in env.enums.values():
        s_lines.append(f"enum {edef.name} {{ {', '.join(edef.variants)} }}")
    s_lines.append("")
    for rdef in env.records.values():
        fs = ", ".join(f"{f}: {t}" for f, t in rdef.fields)
        s_lines.append(f"record {rdef.name} {{ {fs} }}")
    l_lines: list[str] = []
    for summary, src in LIB_BRICK_SOURCES:
        l_lines.append(src)
        l_lines.append("")
    return ("\n".join(s_lines) + "\n", "\n".join(l_lines))


def build_task1_cases() -> tuple[tuple[dict[str, object], object], ...]:
    pol = mk_rec("LedgerPolicy", fee_bps=250, min_fee_cents=100, max_fee_cents=5000, elevated_holdback_bps=1000, high_holdback_bps=2500, low_daily_limit=100000, elevated_daily_limit=50000, high_daily_limit=10000)
    a_low = mk_rec("Account", balance_cents=50000, spent_today_cents=0, age_days=90, dispute_count=0, is_frozen=False)
    a_frz = mk_rec("Account", balance_cents=50000, spent_today_cents=0, age_days=90, dispute_count=0, is_frozen=True)
    a_elev = mk_rec("Account", balance_cents=50000, spent_today_cents=40000, age_days=10, dispute_count=0, is_frozen=False)
    a_high = mk_rec("Account", balance_cents=50000, spent_today_cents=0, age_days=100, dispute_count=3, is_frozen=False)
    return (
        ({"req": mk_rec("PayReq", gross_cents=1000, is_vip=False), "acct": a_frz, "policy": pol}, mk_err(mk_enum("ClearErr", "AccountFrozen"))),
        ({"req": mk_rec("PayReq", gross_cents=0, is_vip=False), "acct": a_low, "policy": pol}, mk_err(mk_enum("ClearErr", "InvalidAmount"))),
        ({"req": mk_rec("PayReq", gross_cents=20000, is_vip=False), "acct": a_elev, "policy": pol}, mk_err(mk_enum("ClearErr", "DailyLimitExceeded"))),
        ({"req": mk_rec("PayReq", gross_cents=50000, is_vip=False), "acct": a_low, "policy": pol}, mk_err(mk_enum("ClearErr", "InsufficientFunds"))),
        ({"req": mk_rec("PayReq", gross_cents=10000, is_vip=False), "acct": a_low, "policy": pol}, mk_ok(mk_rec("ClearReceipt", new_balance_cents=39750, new_spent_today_cents=10000, fee_cents=250, holdback_cents=0, settled_cents=10000, band=mk_enum("RiskBand", "Low")))),
        ({"req": mk_rec("PayReq", gross_cents=10000, is_vip=True), "acct": a_low, "policy": pol}, mk_ok(mk_rec("ClearReceipt", new_balance_cents=40000, new_spent_today_cents=10000, fee_cents=0, holdback_cents=0, settled_cents=10000, band=mk_enum("RiskBand", "Low")))),
        ({"req": mk_rec("PayReq", gross_cents=8000, is_vip=False), "acct": a_high, "policy": pol}, mk_ok(mk_rec("ClearReceipt", new_balance_cents=41800, new_spent_today_cents=8000, fee_cents=200, holdback_cents=2000, settled_cents=6000, band=mk_enum("RiskBand", "High")))),
    )


def build_task2_cases() -> tuple[tuple[dict[str, object], object], ...]:
    pol = mk_rec("LedgerPolicy", fee_bps=300, min_fee_cents=50, max_fee_cents=5000, elevated_holdback_bps=1000, high_holdback_bps=2000, low_daily_limit=100000, elevated_daily_limit=50000, high_daily_limit=10000)
    buyer = mk_rec("Account", balance_cents=30000, spent_today_cents=0, age_days=100, dispute_count=0, is_frozen=False)
    seller_hi = mk_rec("Account", balance_cents=5000, spent_today_cents=0, age_days=10, dispute_count=3, is_frozen=False)
    seller_lo = mk_rec("Account", balance_cents=5000, spent_today_cents=0, age_days=100, dispute_count=0, is_frozen=False)
    buyer_frz = mk_rec("Account", balance_cents=30000, spent_today_cents=0, age_days=100, dispute_count=0, is_frozen=True)
    return (
        ({"order": mk_rec("EscrowOrder", gross_cents=1000, rebate_cents=0, is_vip=False), "buyer": buyer_frz, "seller": seller_lo, "policy": pol}, mk_err(mk_enum("ClearErr", "AccountFrozen"))),
        ({"order": mk_rec("EscrowOrder", gross_cents=0, rebate_cents=0, is_vip=False), "buyer": buyer, "seller": seller_lo, "policy": pol}, mk_err(mk_enum("ClearErr", "InvalidAmount"))),
        ({"order": mk_rec("EscrowOrder", gross_cents=1000, rebate_cents=-5, is_vip=False), "buyer": buyer, "seller": seller_lo, "policy": pol}, mk_err(mk_enum("ClearErr", "NegativeRebate"))),
        ({"order": mk_rec("EscrowOrder", gross_cents=30001, rebate_cents=0, is_vip=False), "buyer": buyer, "seller": seller_lo, "policy": pol}, mk_err(mk_enum("ClearErr", "InsufficientFunds"))),
        ({"order": mk_rec("EscrowOrder", gross_cents=10000, rebate_cents=100, is_vip=False), "buyer": buyer, "seller": seller_hi, "policy": pol}, mk_ok(mk_rec("SplitOut", buyer_after_cents=20000, seller_after_cents=12800, platform_fee_cents=200, reserve_hold_cents=2000, seller_payout_cents=7800))),
        ({"order": mk_rec("EscrowOrder", gross_cents=10000, rebate_cents=9999, is_vip=False), "buyer": buyer, "seller": seller_lo, "policy": pol}, mk_ok(mk_rec("SplitOut", buyer_after_cents=20000, seller_after_cents=15000, platform_fee_cents=0, reserve_hold_cents=0, seller_payout_cents=10000))),
        ({"order": mk_rec("EscrowOrder", gross_cents=10000, rebate_cents=0, is_vip=True), "buyer": buyer, "seller": seller_hi, "policy": pol}, mk_ok(mk_rec("SplitOut", buyer_after_cents=20000, seller_after_cents=13000, platform_fee_cents=0, reserve_hold_cents=2000, seller_payout_cents=8000))),
    )


def build_task3_cases() -> tuple[tuple[dict[str, object], object], ...]:
    req_p3 = mk_rec("RouteReq", priority=3, token_cost=4, capacity=10, refill_per_ms=2)
    req_p1 = mk_rec("RouteReq", priority=1, token_cost=4, capacity=10, refill_per_ms=2)
    g_open = mk_rec("GateState", circuit=mk_enum("CircuitMode", "Open"), tokens=10, last_tick_ms=100, opened_at_ms=100, cooldown_ms=50, error_rate_bps=500)
    g_closed = mk_rec("GateState", circuit=mk_enum("CircuitMode", "Closed"), tokens=1, last_tick_ms=100, opened_at_ms=0, cooldown_ms=50, error_rate_bps=500)
    g_shed = mk_rec("GateState", circuit=mk_enum("CircuitMode", "Closed"), tokens=10, last_tick_ms=100, opened_at_ms=0, cooldown_ms=50, error_rate_bps=6000)
    g_zero = mk_rec("GateState", circuit=mk_enum("CircuitMode", "Closed"), tokens=1, last_tick_ms=100, opened_at_ms=0, cooldown_ms=50, error_rate_bps=500)
    req_zero = mk_rec("RouteReq", priority=3, token_cost=4, capacity=10, refill_per_ms=0)
    return (
        ({"req": req_p3, "gate": g_closed, "now_ms": 99}, mk_err(mk_enum("RouteErr", "ClockSkew"))),
        ({"req": mk_rec("RouteReq", priority=3, token_cost=0, capacity=10, refill_per_ms=2), "gate": g_closed, "now_ms": 100}, mk_err(mk_enum("RouteErr", "InvalidCost"))),
        ({"req": mk_rec("RouteReq", priority=3, token_cost=11, capacity=10, refill_per_ms=2), "gate": g_closed, "now_ms": 100}, mk_err(mk_enum("RouteErr", "CostOverCapacity"))),
        ({"req": req_p3, "gate": g_open, "now_ms": 120}, mk_ok(mk_rec("RouteDecision", accepted=False, lane=mk_enum("RouteLane", "Shed"), next_circuit=mk_enum("CircuitMode", "Open"), next_tokens=10, next_tick_ms=120, retry_after_ms=30))),
        ({"req": req_p3, "gate": g_open, "now_ms": 150}, mk_ok(mk_rec("RouteDecision", accepted=True, lane=mk_enum("RouteLane", "Primary"), next_circuit=mk_enum("CircuitMode", "HalfOpen"), next_tokens=6, next_tick_ms=150, retry_after_ms=0))),
        ({"req": req_p1, "gate": g_shed, "now_ms": 105}, mk_ok(mk_rec("RouteDecision", accepted=False, lane=mk_enum("RouteLane", "Shed"), next_circuit=mk_enum("CircuitMode", "Closed"), next_tokens=10, next_tick_ms=105, retry_after_ms=0))),
        ({"req": req_p3, "gate": g_closed, "now_ms": 101}, mk_ok(mk_rec("RouteDecision", accepted=False, lane=mk_enum("RouteLane", "Primary"), next_circuit=mk_enum("CircuitMode", "Closed"), next_tokens=3, next_tick_ms=101, retry_after_ms=1))),
        ({"req": req_zero, "gate": g_zero, "now_ms": 200}, mk_ok(mk_rec("RouteDecision", accepted=False, lane=mk_enum("RouteLane", "Primary"), next_circuit=mk_enum("CircuitMode", "Closed"), next_tokens=1, next_tick_ms=200, retry_after_ms=-1))),
    )


def build_task1() -> Spike2Task:
    return Spike2Task(
        "task1",
        "clear_payment",
        (("req", "PayReq"), ("acct", "Account"), ("policy", "LedgerPolicy")),
        "Result<ClearReceipt, ClearErr>",
        (
            "(>= (Account_balance_cents acct) 0)", "(<= (Account_balance_cents acct) 1000000000)",
            "(>= (Account_spent_today_cents acct) 0)", "(<= (Account_spent_today_cents acct) 1000000000)",
            "(>= (Account_age_days acct) 0)", "(<= (Account_age_days acct) 100000)",
            "(>= (Account_dispute_count acct) 0)", "(<= (Account_dispute_count acct) 1000)",
            "(>= (PayReq_gross_cents req) (- 1000000000))", "(<= (PayReq_gross_cents req) 1000000000)",
            "(>= (LedgerPolicy_fee_bps policy) 0)", "(<= (LedgerPolicy_fee_bps policy) 2000)",
            "(>= (LedgerPolicy_min_fee_cents policy) 0)", "(<= (LedgerPolicy_min_fee_cents policy) 100000)",
            "(>= (LedgerPolicy_max_fee_cents policy) (LedgerPolicy_min_fee_cents policy))", "(<= (LedgerPolicy_max_fee_cents policy) 1000000)",
            "(>= (LedgerPolicy_elevated_holdback_bps policy) 0)", "(<= (LedgerPolicy_elevated_holdback_bps policy) 5000)",
            "(>= (LedgerPolicy_high_holdback_bps policy) 0)", "(<= (LedgerPolicy_high_holdback_bps policy) 5000)",
            "(>= (LedgerPolicy_low_daily_limit policy) 0)", "(<= (LedgerPolicy_low_daily_limit policy) 1000000000)",
            "(>= (LedgerPolicy_elevated_daily_limit policy) 0)", "(<= (LedgerPolicy_elevated_daily_limit policy) 1000000000)",
            "(>= (LedgerPolicy_high_daily_limit policy) 0)", "(<= (LedgerPolicy_high_daily_limit policy) 1000000000)",
        ),
        (
            ("not_frozen_when_ok", "(=> res_is_ok (not (Account_is_frozen acct)))"),
            ("non_neg_balance", "(=> res_is_ok (>= (ClearReceipt_new_balance_cents res_ok) 0))"),
            ("non_neg_fee_and_holdback", "(=> res_is_ok (and (>= (ClearReceipt_fee_cents res_ok) 0) (>= (ClearReceipt_holdback_cents res_ok) 0) (>= (ClearReceipt_settled_cents res_ok) 0)))"),
            ("vip_zero_fee", "(=> (and res_is_ok (PayReq_is_vip req)) (= (ClearReceipt_fee_cents res_ok) 0))"),
            ("money_conserved", "(=> res_is_ok (= (+ (ClearReceipt_new_balance_cents res_ok) (ClearReceipt_fee_cents res_ok) (ClearReceipt_holdback_cents res_ok) (ClearReceipt_settled_cents res_ok)) (Account_balance_cents acct)))"),
        ),
        build_task1_cases(),
        (
            "### Task 1: `clear_payment`\n"
            "- **Signature:** `brick clear_payment(req: PayReq, acct: Account, policy: LedgerPolicy) -> Result<ClearReceipt, ClearErr>`\n"
            "- **Goal:** Clear a payment request against an account using the existing library bricks (`risk_tier`, `compute_fee_quote`, `daily_limit_for`, `apply_holdback`).\n"
            "- **Rules (in order):**\n"
            "  1. If the account is frozen, return `AccountFrozen`.\n"
            "  2. If the requested gross amount is `<= 0`, return `InvalidAmount`.\n"
            "  3. Compute the account's `RiskBand` using `risk_tier` and its daily limit using `daily_limit_for`.\n"
            "  4. If `spent_today + gross > daily_limit`, return `DailyLimitExceeded`.\n"
            "  5. Compute a `FeeQuote` using `compute_fee_quote`. If the request is VIP, fee is `0`; otherwise use the quoted fee. Compute holdback via `apply_holdback(gross, quote.holdback_bps)`.\n"
            "  6. Total debited from the account is `gross + fee`. If `total_debit > balance`, return `InsufficientFunds`.\n"
            "  7. Settled amount is `gross - holdback`, new balance is `balance - total_debit`, new spent today is `spent_today + gross`. Return `Ok(ClearReceipt)`.\n"
            "- **Z3 Invariants:** Not frozen when `Ok`, non-negative balances/fees/holdback/settled, VIP fee is `0`, and `new_balance + fee + holdback + settled == old_balance`.\n"
        ),
    )


def build_task2() -> Spike2Task:
    return Spike2Task(
        "task2",
        "split_escrow",
        (("order", "EscrowOrder"), ("buyer", "Account"), ("seller", "Account"), ("policy", "LedgerPolicy")),
        "Result<SplitOut, ClearErr>",
        (
            "(>= (Account_balance_cents buyer) 0)", "(<= (Account_balance_cents buyer) 1000000000)",
            "(>= (Account_balance_cents seller) 0)", "(<= (Account_balance_cents seller) 1000000000)",
            "(>= (Account_age_days seller) 0)", "(<= (Account_age_days seller) 100000)",
            "(>= (Account_dispute_count seller) 0)", "(<= (Account_dispute_count seller) 1000)",
            "(>= (EscrowOrder_gross_cents order) (- 1000000000))", "(<= (EscrowOrder_gross_cents order) 1000000000)",
            "(>= (EscrowOrder_rebate_cents order) (- 1000000))", "(<= (EscrowOrder_rebate_cents order) 1000000)",
            "(>= (LedgerPolicy_fee_bps policy) 0)", "(<= (LedgerPolicy_fee_bps policy) 2000)",
            "(>= (LedgerPolicy_min_fee_cents policy) 0)", "(<= (LedgerPolicy_min_fee_cents policy) 100000)",
            "(>= (LedgerPolicy_max_fee_cents policy) (LedgerPolicy_min_fee_cents policy))", "(<= (LedgerPolicy_max_fee_cents policy) 1000000)",
            "(>= (LedgerPolicy_elevated_holdback_bps policy) 0)", "(<= (LedgerPolicy_elevated_holdback_bps policy) 5000)",
            "(>= (LedgerPolicy_high_holdback_bps policy) 0)", "(<= (LedgerPolicy_high_holdback_bps policy) 5000)",
        ),
        (
            ("no_frozen_parties", "(=> res_is_ok (and (not (Account_is_frozen buyer)) (not (Account_is_frozen seller))))"),
            ("non_neg_outputs", "(=> res_is_ok (and (>= (SplitOut_buyer_after_cents res_ok) 0) (>= (SplitOut_seller_after_cents res_ok) 0) (>= (SplitOut_platform_fee_cents res_ok) 0) (>= (SplitOut_reserve_hold_cents res_ok) 0) (>= (SplitOut_seller_payout_cents res_ok) 0)))"),
            ("global_conservation", "(=> res_is_ok (= (+ (SplitOut_buyer_after_cents res_ok) (SplitOut_seller_after_cents res_ok) (SplitOut_platform_fee_cents res_ok) (SplitOut_reserve_hold_cents res_ok)) (+ (Account_balance_cents buyer) (Account_balance_cents seller))))"),
            ("gross_split_exact", "(=> res_is_ok (= (+ (SplitOut_platform_fee_cents res_ok) (SplitOut_reserve_hold_cents res_ok) (SplitOut_seller_payout_cents res_ok)) (EscrowOrder_gross_cents order)))"),
        ),
        build_task2_cases(),
        (
            "### Task 2: `split_escrow`\n"
            "- **Signature:** `brick split_escrow(order: EscrowOrder, buyer: Account, seller: Account, policy: LedgerPolicy) -> Result<SplitOut, ClearErr>`\n"
            "- **Goal:** Split an escrow order between buyer, seller, platform fee, and seller risk reserve using `risk_tier`, `compute_fee_quote`, and `apply_holdback`.\n"
            "- **Rules (in order):**\n"
            "  1. If either `buyer` or `seller` is frozen, return `AccountFrozen`.\n"
            "  2. If `order` gross is `<= 0`, return `InvalidAmount`.\n"
            "  3. If `order` rebate is `< 0`, return `NegativeRebate`.\n"
            "  4. If `buyer` balance `< gross`, return `InsufficientFunds`.\n"
            "  5. Compute seller's `RiskBand` via `risk_tier` and quote via `compute_fee_quote(gross, seller_band, policy)`.\n"
            "  6. Platform fee: if `order` is VIP, `0`; else `max(0, quote.fee_cents - order.rebate_cents)`. Also ensure `platform_fee + reserve_hold <= gross` where `reserve_hold = apply_holdback(gross, quote.holdback_bps)` (clamp `platform_fee` down if needed so `seller_payout = gross - platform_fee - reserve_hold >= 0`).\n"
            "  7. `buyer_after = buyer.balance - gross`, `seller_after = seller.balance + seller_payout`. Return `Ok(SplitOut)`.\n"
            "- **Z3 Invariants:** Neither party frozen, all outputs `>= 0`, `buyer_after + seller_after + platform_fee + reserve_hold == buyer.balance + seller.balance`, and `platform_fee + reserve_hold + seller_payout == gross`.\n"
        ),
    )


def build_task3() -> Spike2Task:
    return Spike2Task(
        "task3",
        "route_request",
        (("req", "RouteReq"), ("gate", "GateState"), ("now_ms", "Int")),
        "Result<RouteDecision, RouteErr>",
        (
            "(> (RouteReq_capacity req) 0)", "(<= (RouteReq_capacity req) 1000000000)",
            "(>= (RouteReq_refill_per_ms req) 0)", "(<= (RouteReq_refill_per_ms req) 1000000000)",
            "(>= (RouteReq_priority req) 1)", "(<= (RouteReq_priority req) 3)",
            "(>= (RouteReq_token_cost req) (- 1000000000))", "(<= (RouteReq_token_cost req) 2000000000)",
            "(>= (GateState_tokens gate) 0)", "(<= (GateState_tokens gate) (RouteReq_capacity req))",
            "(>= (GateState_last_tick_ms gate) 0)", "(<= (GateState_last_tick_ms gate) 4000000000000000000)",
            "(>= (GateState_opened_at_ms gate) 0)", "(<= (GateState_opened_at_ms gate) 4000000000000000000)",
            "(>= (GateState_cooldown_ms gate) 0)", "(<= (GateState_cooldown_ms gate) 1000000000)",
            "(>= (GateState_error_rate_bps gate) 0)", "(<= (GateState_error_rate_bps gate) 10000)",
            "(>= now_ms 0)", "(<= now_ms 4000000000000000000)",
        ),
        (
            ("tokens_bounded", "(=> res_is_ok (and (>= (RouteDecision_next_tokens res_ok) 0) (<= (RouteDecision_next_tokens res_ok) (RouteReq_capacity req))))"),
            ("tick_exact", "(=> res_is_ok (= (RouteDecision_next_tick_ms res_ok) now_ms))"),
            ("shed_never_accepted", "(=> (and res_is_ok (= (RouteDecision_lane res_ok) RouteLane_Shed)) (not (RouteDecision_accepted res_ok)))"),
            ("accepted_retry_zero", "(=> (and res_is_ok (RouteDecision_accepted res_ok)) (= (RouteDecision_retry_after_ms res_ok) 0))"),
            ("open_blocks_accept", "(=> (and res_is_ok (= (RouteDecision_next_circuit res_ok) CircuitMode_Open)) (not (RouteDecision_accepted res_ok)))"),
        ),
        build_task3_cases(),
        (
            "### Task 3: `route_request`\n"
            "- **Signature:** `brick route_request(req: RouteReq, gate: GateState, now_ms: Int) -> Result<RouteDecision, RouteErr>`\n"
            "- **Goal:** Route an incoming request through a circuit-breaker + token-bucket gateway using `classify_route` and `ceil_div_pos`.\n"
            "- **Rules (in order):**\n"
            "  1. If `now_ms < gate.last_tick_ms`, return `ClockSkew`.\n"
            "  2. If `token_cost <= 0`, return `InvalidCost`.\n"
            "  3. If `token_cost > capacity`, return `CostOverCapacity`.\n"
            "  4. Compute overflow-safe `refilled = min(capacity, gate.tokens + dt * refill_per_ms)` where `dt = now_ms - gate.last_tick_ms` (remember: if `refill_per_ms == 0`, `refilled = gate.tokens`; else if `dt >= capacity`, `refilled = capacity`; else compute safely).\n"
            "  5. Check circuit mode:\n"
            "     - If `gate.circuit == Open` and `now_ms < gate.opened_at_ms + gate.cooldown_ms`: stay `Open`, reject (`accepted = false`, `lane = Shed`, `next_tokens = refilled`, `next_tick_ms = now_ms`, `retry_after_ms = (opened_at_ms + cooldown_ms) - now_ms`).\n"
            "     - Otherwise `eff_circuit` is `HalfOpen` if `gate.circuit == Open`, else `gate.circuit`.\n"
            "  6. Compute `lane = classify_route(req.priority, gate.error_rate_bps)`. If `lane == Shed`, reject (`accepted = false`, `next_circuit = eff_circuit`, `next_tokens = refilled`, `next_tick_ms = now_ms`, `retry_after_ms = 0`).\n"
            "  7. Otherwise check tokens: if `refilled >= token_cost`, accept (`accepted = true`, `next_tokens = refilled - token_cost`, `retry_after_ms = 0`); else reject (`accepted = false`, `next_tokens = refilled`, `retry_after_ms = -1` if `refill_per_ms == 0` else `ceil_div_pos(token_cost - refilled, refill_per_ms)`).\n"
            "- **Z3 Invariants:** Overflow-free, `0 <= next_tokens <= capacity`, `next_tick_ms == now_ms`, `lane == Shed => !accepted`, `accepted => retry_after_ms == 0`, `next_circuit == Open => !accepted`.\n"
        ),
    )


def get_spike2_tasks() -> dict[str, Spike2Task]:
    tasks = (build_task1(), build_task2(), build_task3())
    return {t.task_id: t for t in tasks}
