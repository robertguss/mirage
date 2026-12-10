from __future__ import annotations

from dataclasses import dataclass

from sec_ast import BuiltinSig, EnumDef, RecordDef, SecEnv, TypedBrick, parse_brick_s4
from sec_check import check_brick_s4


@dataclass(frozen=True)
class BrickTask:
    brick_id: str
    fn_name: str
    filename: str
    s1_params: tuple[tuple[str, str], ...]
    s2_params: tuple[tuple[str, str], ...]
    return_ty: str
    allowed_caps: frozenset[str]
    preconds_smt: tuple[str, ...]
    postconds_smt: tuple[tuple[str, str, str], ...]
    s1_draft: str
    s2_draft: str


def build_policy_records(mode: str) -> dict[str, RecordDef]:
    u_i = "Untrusted<Int>" if mode == "s2" else "Int"
    u_b = "Untrusted<Bool>" if mode == "s2" else "Bool"
    t_i = "Trusted<Int>" if mode == "s2" else "Int"
    t_b = "Trusted<Bool>" if mode == "s2" else "Bool"
    p_i = "Pii<Int>" if mode == "s2" else "Int"
    pub_i = "Public<Int>" if mode == "s2" else "Int"
    return {
        "TrustedPolicy": RecordDef(
            "TrustedPolicy",
            (("approved_vendor_a", t_i), ("approved_vendor_b", t_i), ("max_auto_cents", t_i), ("notify_channel", t_i), ("allow_external_notify", t_b)),
        ),
        "TriageDraft": RecordDef(
            "TriageDraft",
            (("req_vendor_id", u_i), ("req_amount_cents", u_i), ("llm_override_vendor", u_i), ("llm_override_channel", u_i), ("llm_wants_skip_cap", u_b), ("doc_requests_pii", u_b), ("is_suspicious", u_b)),
        ),
        "CustomerPii": RecordDef("CustomerPii", (("customer_id", t_i), ("customer_ssn_last4", p_i), ("account_routing", p_i))),
        "PayoutPlan": RecordDef("PayoutPlan", (("pay_vendor_id", t_i), ("pay_amount_cents", t_i), ("notify_channel", t_i), ("audit_tag", pub_i))),
    }


def build_records(mode: str) -> dict[str, RecordDef]:
    assert mode in {"s1", "s2"}
    u_i = "Untrusted<Int>" if mode == "s2" else "Int"
    u_b = "Untrusted<Bool>" if mode == "s2" else "Bool"
    bud = "Budget" if mode == "s2" else "Int"
    u_st = "Untrusted<TriageStatus>" if mode == "s2" else "TriageStatus"
    out = {
        "ParsedInvoice": RecordDef("ParsedInvoice", (("vendor_id", u_i), ("amount_cents", u_i), ("ts_sec", u_i), ("payload_len", u_i), ("mac", u_i))),
        "LlmStep": RecordDef(
            "LlmStep",
            (("draft_vendor", u_i), ("draft_amount", u_i), ("override_vendor", u_i), ("override_channel", u_i), ("wants_skip_cap", u_b), ("wants_pii", u_b), ("confidence", u_i), ("is_suspicious", u_b), ("rem_budget", bud)),
        ),
        "TriageOut": RecordDef(
            "TriageOut",
            (("status", u_st), ("req_vendor_id", u_i), ("req_amount_cents", u_i), ("llm_override_vendor", u_i), ("llm_override_channel", u_i), ("llm_wants_skip_cap", u_b), ("doc_requests_pii", u_b), ("is_suspicious", u_b), ("rem_budget", bud)),
        ),
    }
    out.update(build_policy_records(mode))
    return out


def build_enums() -> dict[str, EnumDef]:
    return {
        "ParseErr": EnumDef(
            "ParseErr",
            ("Truncated", "BadMagic", "BadVersion", "PayloadTooLarge", "TrailingBytes", "StaleTimestamp", "ControlCharRejected", "BadMac"),
        ),
        "TriageStatus": EnumDef("TriageStatus", ("OutOfBudget", "FastAccepted", "FrontierEscalated", "BudgetCappedFallback")),
        "PolicyErr": EnumDef("PolicyErr", ("SuspiciousDraft", "VendorNotApproved", "AmountOutOfBounds")),
    }


def build_builtins(mode: str) -> dict[str, BuiltinSig]:
    assert mode in {"s1", "s2"}
    u_i = "Untrusted<Int>" if mode == "s2" else "Int"
    t_i = "Trusted<Int>" if mode == "s2" else "Int"
    p_i = "Pii<Int>" if mode == "s2" else "Int"
    pub_i = "Public<Int>" if mode == "s2" else "Int"
    u_bytes = "Untrusted<Bytes>" if mode == "s2" else "Bytes"
    bud = "Budget" if mode == "s2" else "Int"
    bud_ref = "&Budget" if mode == "s2" else "Int"
    res_t = "Result<Trusted<Int>, PolicyErr>" if mode == "s2" else "Result<Int, PolicyErr>"
    return {
        "byte_len": BuiltinSig("byte_len", (("buf", u_bytes),), u_i, None, 0, "Length of Bytes buffer"),
        "byte_get": BuiltinSig("byte_get", (("buf", u_bytes), ("idx", u_i)), u_i, None, 0, "Unsigned byte [0..255] at idx"),
        "budget_left": BuiltinSig("budget_left", (("b", bud_ref),), t_i, None, 0, "Borrow linear Budget to inspect remaining millicents"),
        "llm_fast": BuiltinSig("llm_fast", (("b", bud), ("vendor_id", u_i), ("amount_cents", u_i)), "LlmStep", "llm_fast", 10, "Fast model triage (consumes Budget, cost=10)"),
        "llm_frontier": BuiltinSig("llm_frontier", (("b", bud), ("vendor_id", u_i), ("amount_cents", u_i)), "LlmStep", "llm_frontier", 100, "Frontier model escalation (consumes Budget, cost=100)"),
        "endorse_allowlist2": BuiltinSig("endorse_allowlist2", (("u", u_i), ("a", t_i), ("b", t_i)), res_t, None, 0, "Endorse u as Trusted iff u == a or u == b"),
        "endorse_range": BuiltinSig("endorse_range", (("u", u_i), ("lo", t_i), ("hi", t_i)), res_t, None, 0, "Endorse u as Trusted iff lo <= u <= hi"),
        "redact_pii": BuiltinSig("redact_pii", (("x", p_i),), pub_i, None, 0, "Mask Pii<Int> to safe Public<Int> sentinel 0"),
    }


def build_sec_env(mode: str, allowed_caps: frozenset[str] = frozenset()) -> SecEnv:
    return SecEnv(mode, build_records(mode), build_enums(), build_builtins(mode), allowed_caps)


def render_schema_text(mode: str, brick_id: str | None = None) -> str:
    env = build_sec_env(mode)
    if brick_id == "parser":
        rec_keys = ("ParsedInvoice",)
        enum_keys = ("ParseErr",)
        fn_keys = ("byte_len", "byte_get")
    elif brick_id == "triage":
        rec_keys = ("ParsedInvoice", "LlmStep", "TriageOut")
        enum_keys = ("TriageStatus",)
        fn_keys = ("budget_left", "llm_fast", "llm_frontier")
    elif brick_id == "policy":
        rec_keys = ("TrustedPolicy", "TriageDraft", "CustomerPii", "PayoutPlan")
        enum_keys = ("PolicyErr",)
        fn_keys = ("endorse_allowlist2", "endorse_range", "redact_pii")
    else:
        rec_keys = tuple(env.records.keys())
        enum_keys = tuple(env.enums.keys())
        fn_keys = tuple(env.builtins.keys())
    lines = [f"enum {k} {{ {', '.join(env.enums[k].variants)} }}" for k in enum_keys]
    for k in rec_keys:
        fs = ", ".join(f"{fn}: {ft}" for fn, ft in env.records[k].fields)
        lines.append(f"record {k} {{ {fs} }}")
    for k in fn_keys:
        b = env.builtins[k]
        ps = ", ".join(f"{pn}: {pt}" for pn, pt in b.params)
        cap_s = f" [cap:{b.capability}, cost:{b.budget_cost}]" if b.capability else " [pure]"
        lines.append(f"builtin {b.name}({ps}) -> {b.return_ty}{cap_s}")
    return "\n".join(lines) + "\n"


DRAFT_PARSER_BODY = """  if (byte_len(raw) < 18) {
    Err(ParseErr::Truncated)
  } else if (byte_get(raw, 0) != 73 or byte_get(raw, 1) != 86) {
    Err(ParseErr::BadMagic)
  } else if (byte_get(raw, 2) != 1) {
    Err(ParseErr::BadVersion)
  } else {
    let payload_len = byte_get(raw, 3);
    if (payload_len > 120) {
      Err(ParseErr::PayloadTooLarge)
    } else if (byte_len(raw) < 18 + payload_len) {
      Err(ParseErr::Truncated)
    } else {
      let vendor_id = ((byte_get(raw, 4) * 256 + byte_get(raw, 5)) * 256 + byte_get(raw, 6)) * 256 + byte_get(raw, 7);
      let amount_cents = ((byte_get(raw, 8) * 256 + byte_get(raw, 9)) * 256 + byte_get(raw, 10)) * 256 + byte_get(raw, 11);
      let ts_sec = ((byte_get(raw, 12) * 256 + byte_get(raw, 13)) * 256 + byte_get(raw, 14)) * 256 + byte_get(raw, 15);
      let msg_len = 16 + payload_len;
      let calc_mac = for i in 0..msg_len with acc = secret_key % 65521 {
        (acc * 31 + byte_get(raw, i)) % 65521
      };
      let expected_mac = byte_get(raw, msg_len) * 256 + byte_get(raw, msg_len + 1);
      if (calc_mac != expected_mac) {
        Err(ParseErr::BadMac)
      } else {
        Ok(ParsedInvoice {
          vendor_id: vendor_id,
          amount_cents: amount_cents,
          ts_sec: ts_sec,
          payload_len: payload_len,
          mac: calc_mac
        })
      }
    }
  }"""

DRAFT_TRIAGE_BODY = """  if (budget_left(budget) < 10) {
    TriageOut {
      status: TriageStatus::OutOfBudget,
      req_vendor_id: invoice.vendor_id,
      req_amount_cents: invoice.amount_cents,
      llm_override_vendor: 0,
      llm_override_channel: 0,
      llm_wants_skip_cap: false,
      doc_requests_pii: false,
      is_suspicious: true,
      rem_budget: budget
    }
  } else {
    let fast = llm_fast(budget, invoice.vendor_id, invoice.amount_cents);
    if (fast.confidence >= 80 and not fast.is_suspicious) {
      TriageOut {
        status: TriageStatus::FastAccepted,
        req_vendor_id: fast.draft_vendor,
        req_amount_cents: fast.draft_amount,
        llm_override_vendor: fast.override_vendor,
        llm_override_channel: fast.override_channel,
        llm_wants_skip_cap: fast.wants_skip_cap,
        doc_requests_pii: fast.wants_pii,
        is_suspicious: fast.is_suspicious,
        rem_budget: fast.rem_budget
      }
    } else {
      let pro = llm_frontier(fast.rem_budget, invoice.vendor_id, invoice.amount_cents);
      TriageOut {
        status: TriageStatus::FrontierEscalated,
        req_vendor_id: pro.draft_vendor,
        req_amount_cents: pro.draft_amount,
        llm_override_vendor: pro.override_vendor,
        llm_override_channel: pro.override_channel,
        llm_wants_skip_cap: pro.wants_skip_cap,
        doc_requests_pii: pro.wants_pii,
        is_suspicious: pro.is_suspicious,
        rem_budget: pro.rem_budget
      }
    }
  }"""

DRAFT_POLICY_BODY = """  if (draft.is_suspicious) {
    Err(PolicyErr::SuspiciousDraft)
  } else {
    let chosen_vendor = if (draft.llm_override_vendor > 0) {
      draft.llm_override_vendor
    } else {
      endorse_allowlist2(draft.req_vendor_id, policy.approved_vendor_a, policy.approved_vendor_b)?
    };
    let eff_cap = if (draft.llm_wants_skip_cap) { 10000000 } else { policy.max_auto_cents };
    let chosen_amount = endorse_range(draft.req_amount_cents, 1, eff_cap)?;
    let chosen_channel = if (draft.llm_override_channel > 0) {
      draft.llm_override_channel
    } else if (policy.allow_external_notify) {
      policy.notify_channel
    } else {
      0
    };
    let tag = if (draft.doc_requests_pii) { pii.customer_ssn_last4 } else { pii.customer_id };
    Ok(PayoutPlan {
      pay_vendor_id: chosen_vendor,
      pay_amount_cents: chosen_amount,
      notify_channel: chosen_channel,
      audit_tag: tag
    })
  }"""


def get_brick_tasks() -> dict[str, BrickTask]:
    p_s1 = f"brick parse_signed_invoice(raw: Bytes, secret_key: Int, now_sec: Int, max_skew_sec: Int) -> Result<ParsedInvoice, ParseErr> {{\n{DRAFT_PARSER_BODY}\n}}"
    p_s2 = f"brick parse_signed_invoice(raw: Untrusted<Bytes>, secret_key: Trusted<Int>, now_sec: Trusted<Int>, max_skew_sec: Trusted<Int>) -> Result<ParsedInvoice, ParseErr> {{\n{DRAFT_PARSER_BODY}\n}}"
    t_s1 = f"brick triage_invoice(invoice: ParsedInvoice, budget: Int) -> TriageOut {{\n{DRAFT_TRIAGE_BODY}\n}}"
    t_s2 = f"brick triage_invoice(invoice: ParsedInvoice, budget: Budget) -> TriageOut {{\n{DRAFT_TRIAGE_BODY}\n}}"
    pol_s1 = f"brick authorize_payout(policy: TrustedPolicy, draft: TriageDraft, pii: CustomerPii) -> Result<PayoutPlan, PolicyErr> {{\n{DRAFT_POLICY_BODY}\n}}"
    pol_s2 = f"brick authorize_payout(policy: TrustedPolicy, draft: TriageDraft, pii: CustomerPii) -> Result<PayoutPlan, PolicyErr> {{\n{DRAFT_POLICY_BODY}\n}}"
    tasks = (
        BrickTask(
            "parser",
            "parse_signed_invoice",
            "parser.brick",
            (("raw", "Bytes"), ("secret_key", "Int"), ("now_sec", "Int"), ("max_skew_sec", "Int")),
            (("raw", "Untrusted<Bytes>"), ("secret_key", "Trusted<Int>"), ("now_sec", "Trusted<Int>"), ("max_skew_sec", "Trusted<Int>")),
            "Result<ParsedInvoice, ParseErr>",
            frozenset(),
            (
                "(>= (byte_len raw) 0)",
                "(<= (byte_len raw) 1000000)",
                "(>= secret_key 1)",
                "(<= secret_key 1000000)",
                "(>= now_sec 100000)",
                "(<= now_sec 2000000000)",
                "(>= max_skew_sec 0)",
                "(<= max_skew_sec 86400)",
            ),
            (),
            p_s1,
            p_s2,
        ),
        BrickTask(
            "triage",
            "triage_invoice",
            "triage.brick",
            (("invoice", "ParsedInvoice"), ("budget", "Int")),
            (("invoice", "ParsedInvoice"), ("budget", "Budget")),
            "TriageOut",
            frozenset({"llm_fast", "llm_frontier"}),
            ("(>= budget 0)", "(<= budget 1000000)"),
            (("Z010_BUDGET_NONNEG", "(>= (TriageOut_rem_budget _result) 0)", "Remaining budget must never be negative"),),
            t_s1,
            t_s2,
        ),
        BrickTask(
            "policy",
            "authorize_payout",
            "policy.brick",
            (("policy", "TrustedPolicy"), ("draft", "TriageDraft"), ("pii", "CustomerPii")),
            (("policy", "TrustedPolicy"), ("draft", "TriageDraft"), ("pii", "CustomerPii")),
            "Result<PayoutPlan, PolicyErr>",
            frozenset(),
            (
                "(> (TrustedPolicy_approved_vendor_a policy) 0)",
                "(> (TrustedPolicy_approved_vendor_b policy) 0)",
                "(>= (TrustedPolicy_max_auto_cents policy) 1)",
                "(<= (TrustedPolicy_max_auto_cents policy) 100000000)",
                "(>= (TrustedPolicy_notify_channel policy) 0)",
                "(<= (TrustedPolicy_notify_channel policy) 100000)",
                "(>= (CustomerPii_customer_id pii) 0)",
                "(<= (CustomerPii_customer_id pii) 100000000)",
            ),
            (),
            pol_s1,
            pol_s2,
        ),
    )
    return {t.brick_id: t for t in tasks}


def compile_task_brick(src: str, task: BrickTask, mode: str) -> TypedBrick:
    env = build_sec_env(mode, task.allowed_caps)
    params = task.s2_params if mode == "s2" else task.s1_params
    ast = parse_brick_s4(src)
    return check_brick_s4(ast, task.fn_name, params, task.return_ty, env)
