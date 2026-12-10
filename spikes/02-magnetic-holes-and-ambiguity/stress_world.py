from __future__ import annotations

from kernel2 import EnumDef, FnSig, LibraryEnv, RecordDef, TypedBrick, check_brick_strict, parse_brick_r4
from world_lib import Spike2Task, mk_enum, mk_err, mk_ok, mk_rec

TREASURY_LIB_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "Classify merchant risk tier from tenure days and chargeback count.",
        """brick compute_tier(tenure_days: Int, chargebacks: Int) -> RiskTier {
  if (chargebacks >= 5) {
    RiskTier::Critical
  } else if (chargebacks >= 2 or tenure_days < 45) {
    RiskTier::Watch
  } else {
    RiskTier::Standard
  }
}""",
    ),
    (
        "Compute FX corridor spread in basis points given amount, corridor code (0=domestic, 1=eu, 2=apac), and treasury config.",
        """brick calc_fx_spread_bps(amount_cents: Int, corridor_code: Int, cfg: TreasuryCfg) -> Int {
  if (corridor_code == 0) {
    0
  } else if (corridor_code == 1) {
    if (amount_cents >= cfg.fx_discount_threshold) { cfg.eu_spread_bps / 2 } else { cfg.eu_spread_bps }
  } else {
    if (amount_cents >= cfg.fx_discount_threshold) { cfg.apac_spread_bps / 2 } else { cfg.apac_spread_bps }
  }
}""",
    ),
    (
        "Compute floor(amount_cents * bps / 10000) for amount_cents <= 10^12 and 0 <= bps <= 10000.",
        """brick safe_bps_mul(amount_cents: Int, bps: Int) -> Int {
  (amount_cents * bps) / 10000
}""",
    ),
    (
        "Compute reserve holdback basis points for a merchant RiskTier under TreasuryCfg.",
        """brick reserve_ratio_bps(tier: RiskTier, cfg: TreasuryCfg) -> Int {
  if (tier == RiskTier::Critical) {
    cfg.critical_reserve_bps
  } else if (tier == RiskTier::Watch) {
    cfg.watch_reserve_bps
  } else {
    0
  }
}""",
    ),
    (
        "Compute base settlement fee in cents from gross, tier, and treasury config.",
        """brick net_settlement_fee(gross_cents: Int, tier: RiskTier, cfg: TreasuryCfg) -> Int {
  let raw = safe_bps_mul(gross_cents, cfg.base_fee_bps);
  let sur = if (tier == RiskTier::Critical) { cfg.critical_surcharge_cents } else { 0 };
  let tot = raw + sur;
  if (tot > cfg.max_fee_cents) {
    if (cfg.max_fee_cents > gross_cents) { gross_cents } else { cfg.max_fee_cents }
  } else if (tot > gross_cents) {
    gross_cents
  } else {
    tot
  }
}""",
    ),
    (
        "Clamp requested clawback cents so it never exceeds available room (>= 0).",
        """brick apply_clawback_cap(requested_clawback: Int, available_room: Int) -> Int {
  if (requested_clawback <= 0 or available_room <= 0) {
    0
  } else if (requested_clawback > available_room) {
    available_room
  } else {
    requested_clawback
  }
}""",
    ),
    (
        "Compute per-tranche integer floor share: amount_cents / batch_count (requires batch_count > 0).",
        """brick per_batch_floor(amount_cents: Int, batch_count: Int) -> Int {
  amount_cents / batch_count
}""",
    ),
)

FILLER_DOMAINS: tuple[tuple[str, tuple[str, ...], tuple[tuple[str, str], ...]], ...] = (
    ("Inv", ("Pending", "Allocated", "Backordered"), (("sku_id", "Int"), ("qty", "Int"), ("warehouse_id", "Int"), ("reserved", "Int"))),
    ("Ship", ("Ground", "Air", "Freight"), (("weight_g", "Int"), ("zone", "Int"), ("cost_cents", "Int"), ("insured", "Bool"))),
    ("Bill", ("Draft", "Open", "Paid"), (("subtotal", "Int"), ("tax_bps", "Int"), ("credit_cents", "Int"), ("overdue", "Bool"))),
    ("Iam", ("Guest", "Member", "Admin"), (("user_id", "Int"), ("org_id", "Int"), ("mfa_ok", "Bool"), ("level", "Int"))),
    ("Tel", ("Ok", "Warn", "Crit"), (("latency_ms", "Int"), ("err_cnt", "Int"), ("req_cnt", "Int"), ("sampled", "Bool"))),
    ("Hook", ("Queued", "Sent", "Dead"), (("attempt", "Int"), ("backoff_ms", "Int"), ("status_code", "Int"), ("signed", "Bool"))),
)


def build_treasury_records() -> dict[str, RecordDef]:
    return {
        "MerchantProfile": RecordDef(
            "MerchantProfile",
            (("tenure_days", "Int"), ("chargeback_count", "Int"), ("is_suspended", "Bool"), ("corridor_code", "Int")),
        ),
        "TreasuryCfg": RecordDef(
            "TreasuryCfg",
            (
                ("base_fee_bps", "Int"),
                ("max_fee_cents", "Int"),
                ("critical_surcharge_cents", "Int"),
                ("eu_spread_bps", "Int"),
                ("apac_spread_bps", "Int"),
                ("fx_discount_threshold", "Int"),
                ("watch_reserve_bps", "Int"),
                ("critical_reserve_bps", "Int"),
                ("min_settle_cents", "Int"),
            ),
        ),
        "SettleReq": RecordDef(
            "SettleReq",
            (("gross_cents", "Int"), ("clawback_cents", "Int"), ("is_vip", "Bool")),
        ),
        "SettlementV2": RecordDef(
            "SettlementV2",
            (
                ("merchant_net_cents", "Int"),
                ("platform_fee_cents", "Int"),
                ("fx_spread_cents", "Int"),
                ("clawback_applied_cents", "Int"),
                ("audit_tier", "RiskTier"),
            ),
        ),
        "SplitWeights": RecordDef(
            "SplitWeights",
            (("merchant_bps", "Int"), ("partner_bps", "Int"), ("batch_count", "Int")),
        ),
        "TrancheReq": RecordDef(
            "TrancheReq",
            (("gross_cents", "Int"), ("clawback_cents", "Int"), ("extra_bps", "Int"), ("is_vip", "Bool")),
        ),
        "TrancheOut": RecordDef(
            "TrancheOut",
            (
                ("merchant_payout_cents", "Int"),
                ("partner_payout_cents", "Int"),
                ("platform_fee_cents", "Int"),
                ("reserve_hold_cents", "Int"),
                ("per_batch_merchant_cents", "Int"),
                ("tier", "RiskTier"),
            ),
        ),
    }


def add_filler_world(records: dict[str, RecordDef], enums: dict[str, EnumDef], sources: list[tuple[str, str]]) -> None:
    for prefix, variants, fields in FILLER_DOMAINS:
        for idx in range(1, 4):
            ename = f"{prefix}State{idx}"
            enums[ename] = EnumDef(ename, tuple(f"{v}{idx}" for v in variants))
        for idx in range(1, 9):
            rname = f"{prefix}Record{idx}"
            extra = ((f"tag_{idx}", f"{prefix}State{((idx - 1) % 3) + 1}"),)
            records[rname] = RecordDef(rname, fields + extra)
        for idx in range(1, 6):
            rname = f"{prefix}Record{idx}"
            f0 = fields[0][0]
            f1 = fields[1][0]
            fn = f"{prefix.lower()}_metric_{idx}"
            src = f"brick {fn}(item: {rname}, scale: Int) -> Int {{\n  if (scale <= 0) {{ item.{f0} }} else {{ item.{f0} + item.{f1} }}\n}}"
            sources.append((f"Compute domain {prefix} metric #{idx}.", src))


def build_stress_env() -> LibraryEnv:
    records = build_treasury_records()
    enums = {
        "RiskTier": EnumDef("RiskTier", ("Standard", "Watch", "Critical")),
        "SettleErr": EnumDef("SettleErr", ("MerchantSuspended", "AmountTooSmall", "NegativeClawback")),
        "TrancheErr": EnumDef("TrancheErr", ("MerchantSuspended", "InvalidGross", "InvalidWeights", "NegativeClawback")),
    }
    sources = list(TREASURY_LIB_SOURCES)
    add_filler_world(records, enums, sources)
    bricks: dict[str, TypedBrick] = {}
    sigs: dict[str, FnSig] = {}
    env = LibraryEnv(records, enums, bricks, sigs)
    for summary, src in sources:
        ast = parse_brick_r4(src, allow_holes=False)
        tb = check_brick_strict(ast, env)
        bricks[tb.name] = tb
        sigs[tb.name] = FnSig(tb.name, tb.params, tb.return_ty, summary, tb.merkle_hash)
    return env


def render_stress_schema_and_lib(env: LibraryEnv) -> tuple[str, str]:
    s_lines = [f"enum {e.name} {{ {', '.join(e.variants)} }}" for e in env.enums.values()]
    s_lines.append("")
    for r in env.records.values():
        fs = ", ".join(f"{f}: {t}" for f, t in r.fields)
        s_lines.append(f"record {r.name} {{ {fs} }}")
    sources = list(TREASURY_LIB_SOURCES)
    add_filler_world({}, {}, sources)
    l_lines = [src + "\n" for _, src in sources]
    return ("\n".join(s_lines) + "\n", "\n".join(l_lines))


STRESS1_BROKEN_V1_BODY = """if (merchant.is_suspended) {
  Err(SettleErr::MerchantSuspended)
} else if (req.gross_cents < cfg.min_settle_cents or req.gross_cents <= 0) {
  Err(SettleErr::BelowMinimum)
} else if (req.clawback_cents < 0) {
  Err(SettleErr::NegativeClawback)
} else {
  let tier = compute_tier(merchant.tenure_days, merchant.disputes);
  let fx_bps = calc_fx_spread_bps(req.gross_cents, merchant.corridor_code);
  let fx_spread = safe_bps_mul(req.gross_cents, fx_bps);
  let base_fee = if (req.is_vip) { 0 } else { net_settlement_fee(req.gross_cents, tier, cfg) };
  let fee_room = req.gross_cents - fx_spread;
  let fee = if (base_fee > fee_room) { fee_room } else { base_fee };
  let clawback = req.clawback_cents;
  Ok(SettlementV2 {
    net_cents: req.gross_cents - fee - fx_spread - clawback,
    platform_fee_cents: fee,
    clawback_applied_cents: clawback
  })
}"""


def build_stress1_cases() -> tuple[tuple[dict[str, object], object], ...]:
    cfg = mk_rec("TreasuryCfg", base_fee_bps=200, max_fee_cents=5000, critical_surcharge_cents=500, eu_spread_bps=100, apac_spread_bps=200, fx_discount_threshold=50000, watch_reserve_bps=1000, critical_reserve_bps=2500, min_settle_cents=100)
    m_ok = mk_rec("MerchantProfile", tenure_days=120, chargeback_count=0, is_suspended=False, corridor_code=1)
    m_crit = mk_rec("MerchantProfile", tenure_days=10, chargeback_count=6, is_suspended=False, corridor_code=2)
    m_susp = mk_rec("MerchantProfile", tenure_days=120, chargeback_count=0, is_suspended=True, corridor_code=0)
    return (
        ({"req": mk_rec("SettleReq", gross_cents=10000, clawback_cents=0, is_vip=False), "merchant": m_susp, "cfg": cfg}, mk_err(mk_enum("SettleErr", "MerchantSuspended"))),
        ({"req": mk_rec("SettleReq", gross_cents=50, clawback_cents=0, is_vip=False), "merchant": m_ok, "cfg": cfg}, mk_err(mk_enum("SettleErr", "AmountTooSmall"))),
        ({"req": mk_rec("SettleReq", gross_cents=10000, clawback_cents=-1, is_vip=False), "merchant": m_ok, "cfg": cfg}, mk_err(mk_enum("SettleErr", "NegativeClawback"))),
        ({"req": mk_rec("SettleReq", gross_cents=10000, clawback_cents=200, is_vip=False), "merchant": m_ok, "cfg": cfg}, mk_ok(mk_rec("SettlementV2", merchant_net_cents=9500, platform_fee_cents=200, fx_spread_cents=100, clawback_applied_cents=200, audit_tier=mk_enum("RiskTier", "Standard")))),
        ({"req": mk_rec("SettleReq", gross_cents=10000, clawback_cents=50000, is_vip=False), "merchant": m_crit, "cfg": cfg}, mk_ok(mk_rec("SettlementV2", merchant_net_cents=0, platform_fee_cents=700, fx_spread_cents=200, clawback_applied_cents=9100, audit_tier=mk_enum("RiskTier", "Critical")))),
        ({"req": mk_rec("SettleReq", gross_cents=100000, clawback_cents=0, is_vip=True), "merchant": m_crit, "cfg": cfg}, mk_ok(mk_rec("SettlementV2", merchant_net_cents=99000, platform_fee_cents=0, fx_spread_cents=1000, clawback_applied_cents=0, audit_tier=mk_enum("RiskTier", "Critical")))),
    )


def build_stress2_cases() -> tuple[tuple[dict[str, object], object], ...]:
    cfg = mk_rec("TreasuryCfg", base_fee_bps=250, max_fee_cents=10000, critical_surcharge_cents=300, eu_spread_bps=100, apac_spread_bps=200, fx_discount_threshold=50000, watch_reserve_bps=1000, critical_reserve_bps=2000, min_settle_cents=100)
    m_std = mk_rec("MerchantProfile", tenure_days=100, chargeback_count=0, is_suspended=False, corridor_code=0)
    m_crit = mk_rec("MerchantProfile", tenure_days=20, chargeback_count=5, is_suspended=False, corridor_code=1)
    m_susp = mk_rec("MerchantProfile", tenure_days=100, chargeback_count=0, is_suspended=True, corridor_code=0)
    w_ok = mk_rec("SplitWeights", merchant_bps=7000, partner_bps=3000, batch_count=4)
    w_odd = mk_rec("SplitWeights", merchant_bps=3333, partner_bps=3333, batch_count=3)
    w_bad_sum = mk_rec("SplitWeights", merchant_bps=6000, partner_bps=5000, batch_count=2)
    w_bad_batch = mk_rec("SplitWeights", merchant_bps=7000, partner_bps=3000, batch_count=0)
    return (
        ({"req": mk_rec("TrancheReq", gross_cents=10000, clawback_cents=0, extra_bps=0, is_vip=False), "merchant": m_susp, "weights": w_ok, "cfg": cfg}, mk_err(mk_enum("TrancheErr", "MerchantSuspended"))),
        ({"req": mk_rec("TrancheReq", gross_cents=0, clawback_cents=0, extra_bps=0, is_vip=False), "merchant": m_std, "weights": w_ok, "cfg": cfg}, mk_err(mk_enum("TrancheErr", "InvalidGross"))),
        ({"req": mk_rec("TrancheReq", gross_cents=10000, clawback_cents=-5, extra_bps=0, is_vip=False), "merchant": m_std, "weights": w_ok, "cfg": cfg}, mk_err(mk_enum("TrancheErr", "NegativeClawback"))),
        ({"req": mk_rec("TrancheReq", gross_cents=10000, clawback_cents=0, extra_bps=0, is_vip=False), "merchant": m_std, "weights": w_bad_sum, "cfg": cfg}, mk_err(mk_enum("TrancheErr", "InvalidWeights"))),
        ({"req": mk_rec("TrancheReq", gross_cents=10000, clawback_cents=0, extra_bps=0, is_vip=False), "merchant": m_std, "weights": w_bad_batch, "cfg": cfg}, mk_err(mk_enum("TrancheErr", "InvalidWeights"))),
        ({"req": mk_rec("TrancheReq", gross_cents=10000, clawback_cents=100, extra_bps=50, is_vip=False), "merchant": m_std, "weights": w_ok, "cfg": cfg}, mk_ok(mk_rec("TrancheOut", merchant_payout_cents=6720, partner_payout_cents=2880, platform_fee_cents=400, reserve_hold_cents=0, per_batch_merchant_cents=1680, tier=mk_enum("RiskTier", "Standard")))),
        ({"req": mk_rec("TrancheReq", gross_cents=10000, clawback_cents=0, extra_bps=0, is_vip=False), "merchant": m_crit, "weights": w_odd, "cfg": cfg}, mk_ok(mk_rec("TrancheOut", merchant_payout_cents=2483, partner_payout_cents=2483, platform_fee_cents=3034, reserve_hold_cents=2000, per_batch_merchant_cents=827, tier=mk_enum("RiskTier", "Critical")))),
        ({"req": mk_rec("TrancheReq", gross_cents=100000000000, clawback_cents=0, extra_bps=100, is_vip=True), "merchant": m_std, "weights": w_ok, "cfg": cfg}, mk_ok(mk_rec("TrancheOut", merchant_payout_cents=69300000000, partner_payout_cents=29700000000, platform_fee_cents=1000000000, reserve_hold_cents=0, per_batch_merchant_cents=17325000000, tier=mk_enum("RiskTier", "Standard")))),
    )


def build_stress1_task() -> Spike2Task:
    return Spike2Task(
        "stress1",
        "migrate_settlement_v2",
        (("req", "SettleReq"), ("merchant", "MerchantProfile"), ("cfg", "TreasuryCfg")),
        "Result<SettlementV2, SettleErr>",
        (
            "(>= (MerchantProfile_tenure_days merchant) 0)", "(<= (MerchantProfile_tenure_days merchant) 100000)",
            "(>= (MerchantProfile_chargeback_count merchant) 0)", "(<= (MerchantProfile_chargeback_count merchant) 1000)",
            "(>= (MerchantProfile_corridor_code merchant) 0)", "(<= (MerchantProfile_corridor_code merchant) 2)",
            "(>= (SettleReq_gross_cents req) (- 1000000000))", "(<= (SettleReq_gross_cents req) 1000000000000)",
            "(>= (SettleReq_clawback_cents req) (- 1000000))", "(<= (SettleReq_clawback_cents req) 1000000000000)",
            "(>= (TreasuryCfg_base_fee_bps cfg) 0)", "(<= (TreasuryCfg_base_fee_bps cfg) 1000)",
            "(>= (TreasuryCfg_max_fee_cents cfg) 0)", "(<= (TreasuryCfg_max_fee_cents cfg) 10000000)",
            "(>= (TreasuryCfg_critical_surcharge_cents cfg) 0)", "(<= (TreasuryCfg_critical_surcharge_cents cfg) 100000)",
            "(>= (TreasuryCfg_eu_spread_bps cfg) 0)", "(<= (TreasuryCfg_eu_spread_bps cfg) 500)",
            "(>= (TreasuryCfg_apac_spread_bps cfg) 0)", "(<= (TreasuryCfg_apac_spread_bps cfg) 1000)",
            "(>= (TreasuryCfg_fx_discount_threshold cfg) 0)", "(<= (TreasuryCfg_fx_discount_threshold cfg) 100000000)",
            "(>= (TreasuryCfg_min_settle_cents cfg) 0)", "(<= (TreasuryCfg_min_settle_cents cfg) 100000)",
        ),
        (
            ("not_suspended", "(=> res_is_ok (not (MerchantProfile_is_suspended merchant)))"),
            ("non_neg_all", "(=> res_is_ok (and (>= (SettlementV2_merchant_net_cents res_ok) 0) (>= (SettlementV2_platform_fee_cents res_ok) 0) (>= (SettlementV2_fx_spread_cents res_ok) 0) (>= (SettlementV2_clawback_applied_cents res_ok) 0)))"),
            ("vip_zero_fee", "(=> (and res_is_ok (SettleReq_is_vip req)) (= (SettlementV2_platform_fee_cents res_ok) 0))"),
            ("gross_conserved", "(=> res_is_ok (= (+ (SettlementV2_merchant_net_cents res_ok) (SettlementV2_platform_fee_cents res_ok) (SettlementV2_fx_spread_cents res_ok) (SettlementV2_clawback_applied_cents res_ok)) (SettleReq_gross_cents req)))"),
        ),
        build_stress1_cases(),
        (
            "### Stress Task 1: `migrate_settlement_v2` (Schema Upgrade & Multi-Bug Repair)\n"
            "- **Signature:** `brick migrate_settlement_v2(req: SettleReq, merchant: MerchantProfile, cfg: TreasuryCfg) -> Result<SettlementV2, SettleErr>`\n"
            "- **Goal:** A pre-existing v1 draft of `migrate_settlement_v2` is already loaded in your workspace (`stress1.brick` in file mode; pre-loaded in `./wb open stress1` in workbench mode). Migrate it cleanly to the v2 schema and library bricks while fixing all type, schema, and Z3 invariant errors.\n"
            "- **v2 Rules (in order):**\n"
            "  1. If `merchant.is_suspended`, return `Err(SettleErr::MerchantSuspended)`.\n"
            "  2. If `req.gross_cents < cfg.min_settle_cents` or `req.gross_cents <= 0`, return `Err(SettleErr::AmountTooSmall)`.\n"
            "  3. If `req.clawback_cents < 0`, return `Err(SettleErr::NegativeClawback)`.\n"
            "  4. Compute `tier = compute_tier(merchant.tenure_days, merchant.chargeback_count)`.\n"
            "  5. Compute `fx_bps = calc_fx_spread_bps(req.gross_cents, merchant.corridor_code, cfg)` and `fx_spread = safe_bps_mul(req.gross_cents, fx_bps)`.\n"
            "  6. Compute `base_fee = 0` if `req.is_vip` else `net_settlement_fee(req.gross_cents, tier, cfg)`, clamped to `gross_cents - fx_spread`.\n"
            "  7. Clamp `clawback` via `apply_clawback_cap(req.clawback_cents, req.gross_cents - fee - fx_spread)` so `merchant_net_cents = gross_cents - fee - fx_spread - clawback >= 0`.\n"
            "  8. Return `Ok(SettlementV2 { merchant_net_cents, platform_fee_cents, fx_spread_cents, clawback_applied_cents, audit_tier })`.\n"
            "- **Z3 Invariants:** Not suspended, all 4 cent fields `>= 0`, VIP fee `== 0`, exact conservation `merchant_net + fee + fx_spread + clawback == gross`.\n"
        ),
    )


def build_stress2_task() -> Spike2Task:
    return Spike2Task(
        "stress2",
        "reconcile_tranche",
        (("req", "TrancheReq"), ("merchant", "MerchantProfile"), ("weights", "SplitWeights"), ("cfg", "TreasuryCfg")),
        "Result<TrancheOut, TrancheErr>",
        (
            "(>= (MerchantProfile_tenure_days merchant) 0)", "(<= (MerchantProfile_tenure_days merchant) 100000)",
            "(>= (MerchantProfile_chargeback_count merchant) 0)", "(<= (MerchantProfile_chargeback_count merchant) 1000)",
            "(>= (MerchantProfile_corridor_code merchant) 0)", "(<= (MerchantProfile_corridor_code merchant) 2)",
            "(>= (TrancheReq_gross_cents req) (- 1000000000))", "(<= (TrancheReq_gross_cents req) 1000000000000)",
            "(>= (TrancheReq_clawback_cents req) (- 1000000))", "(<= (TrancheReq_clawback_cents req) 1000000000000)",
            "(>= (TrancheReq_extra_bps req) 0)", "(<= (TrancheReq_extra_bps req) 1000)",
            "(>= (SplitWeights_merchant_bps weights) (- 1000))", "(<= (SplitWeights_merchant_bps weights) 10000)",
            "(>= (SplitWeights_partner_bps weights) (- 1000))", "(<= (SplitWeights_partner_bps weights) 10000)",
            "(>= (SplitWeights_batch_count weights) (- 100))", "(<= (SplitWeights_batch_count weights) 1000)",
            "(>= (TreasuryCfg_base_fee_bps cfg) 0)", "(<= (TreasuryCfg_base_fee_bps cfg) 1000)",
            "(>= (TreasuryCfg_max_fee_cents cfg) 0)", "(<= (TreasuryCfg_max_fee_cents cfg) 10000000)",
            "(>= (TreasuryCfg_critical_surcharge_cents cfg) 0)", "(<= (TreasuryCfg_critical_surcharge_cents cfg) 100000)",
            "(>= (TreasuryCfg_watch_reserve_bps cfg) 0)", "(<= (TreasuryCfg_watch_reserve_bps cfg) 2000)",
            "(>= (TreasuryCfg_critical_reserve_bps cfg) 0)", "(<= (TreasuryCfg_critical_reserve_bps cfg) 3000)",
        ),
        (
            ("not_suspended", "(=> res_is_ok (not (MerchantProfile_is_suspended merchant)))"),
            ("non_neg_split", "(=> res_is_ok (and (>= (TrancheOut_merchant_payout_cents res_ok) 0) (>= (TrancheOut_partner_payout_cents res_ok) 0) (>= (TrancheOut_platform_fee_cents res_ok) 0) (>= (TrancheOut_reserve_hold_cents res_ok) 0) (>= (TrancheOut_per_batch_merchant_cents res_ok) 0)))"),
            ("tranche_conserved", "(=> res_is_ok (= (+ (TrancheOut_merchant_payout_cents res_ok) (TrancheOut_partner_payout_cents res_ok) (TrancheOut_platform_fee_cents res_ok) (TrancheOut_reserve_hold_cents res_ok)) (TrancheReq_gross_cents req)))"),
        ),
        build_stress2_cases(),
        (
            "### Stress Task 2: `reconcile_tranche` (Large-World Multi-Brick Synthesis + Overflow/Div0 Traps)\n"
            "- **Signature:** `brick reconcile_tranche(req: TrancheReq, merchant: MerchantProfile, weights: SplitWeights, cfg: TreasuryCfg) -> Result<TrancheOut, TrancheErr>`\n"
            "- **Goal:** Reconcile a large multi-party tranche (up to `10^12` cents!) using the treasury library bricks (`compute_tier`, `reserve_ratio_bps`, `net_settlement_fee`, `safe_bps_mul`, `apply_clawback_cap`, `per_batch_floor`).\n"
            "- **Rules (in order):**\n"
            "  1. If `merchant.is_suspended`, return `Err(TrancheErr::MerchantSuspended)`.\n"
            "  2. If `req.gross_cents <= 0`, return `Err(TrancheErr::InvalidGross)`.\n"
            "  3. If `req.clawback_cents < 0`, return `Err(TrancheErr::NegativeClawback)`.\n"
            "  4. Validate weights: if `weights.batch_count <= 0` or `weights.merchant_bps < 0` or `weights.partner_bps < 0` or `weights.merchant_bps + weights.partner_bps > 10000`, return `Err(TrancheErr::InvalidWeights)`.\n"
            "  5. Compute `tier = compute_tier(merchant.tenure_days, merchant.chargeback_count)` and `reserve = safe_bps_mul(req.gross_cents, reserve_ratio_bps(tier, cfg))`.\n"
            "  6. Compute `base_fee = 0` if `req.is_vip` else `net_settlement_fee(req.gross_cents, tier, cfg)` and `extra_fee = safe_bps_mul(req.gross_cents, req.extra_bps)` (note: `gross_cents` can be `10^12`, so NEVER multiply directly by bps without `safe_bps_mul`!). Clamp `fee_plus_extra = min(base_fee + extra_fee, req.gross_cents - reserve)`.\n"
            "  7. Clamp `clawback = apply_clawback_cap(req.clawback_cents, req.gross_cents - reserve - fee_plus_extra)`.\n"
            "  8. Let `distributable = req.gross_cents - reserve - fee_plus_extra - clawback`.\n"
            "  9. Compute `m_pay = safe_bps_mul(distributable, weights.merchant_bps)` and `p_pay = safe_bps_mul(distributable, weights.partner_bps)`.\n"
            "  10. Compute `per_batch_merchant_cents = per_batch_floor(m_pay, weights.batch_count)`.\n"
            "  11. Any unallocated / rounding remainder (`distributable - m_pay - p_pay`) plus `clawback` is folded into `platform_fee_cents = fee_plus_extra + clawback + (distributable - m_pay - p_pay)`.\n"
            "  12. Return `Ok(TrancheOut { merchant_payout_cents: m_pay, partner_payout_cents: p_pay, platform_fee_cents, reserve_hold_cents: reserve, per_batch_merchant_cents, tier })`.\n"
            "- **Z3 Invariants:** Overflow-free (even at `gross_cents = 10^12`), division-safe, not suspended, all 5 cent outputs `>= 0`, and exact conservation `m_pay + p_pay + platform_fee + reserve == gross_cents`.\n"
        ),
    )


def get_stress_tasks() -> dict[str, Spike2Task]:
    t1 = build_stress1_task()
    t2 = build_stress2_task()
    return {t1.task_id: t1, t2.task_id: t2}
