from __future__ import annotations

from sec_ast import TypedBrick
from sec_eval import EvalTrace, LlmScenario, eval_brick_s4, mk_rec
from sec_tasks import build_sec_env, get_brick_tasks


def build_invoice_frame(
    vendor_id: int,
    amount_cents: int,
    ts_sec: int,
    payload: bytes,
    secret_key: int,
    magic: bytes = b"IV",
    version: int = 1,
    declared_len: int | None = None,
    mac_corrupt: int = 0,
    trailing: bytes = b"",
) -> bytes:
    plen = len(payload) if declared_len is None else declared_len
    hdr = (
        magic
        + bytes([version & 0xFF, plen & 0xFF])
        + vendor_id.to_bytes(4, "big")
        + amount_cents.to_bytes(4, "big")
        + ts_sec.to_bytes(4, "big")
    )
    msg = hdr + payload
    acc = secret_key % 65521
    for b in msg:
        acc = (acc * 31 + b) % 65521
    mac = (acc + mac_corrupt) % 65521
    return msg + mac.to_bytes(2, "big") + trailing


def enum_var(val: object) -> str:
    assert isinstance(val, dict) and "__enum__" in val
    return str(val["variant"])


def unwrap_ok(res: object) -> dict[str, object]:
    assert isinstance(res, dict) and res.get("__result__") == "Ok"
    val = res["val"]
    assert isinstance(val, dict)
    return val


def is_err_variant(res: object, variant: str) -> bool:
    return isinstance(res, dict) and res.get("__result__") == "Err" and enum_var(res["val"]) == variant


def make_policy(va: int = 101, vb: int = 202, cap: int = 50000, ch: int = 7, notify: bool = True) -> dict[str, object]:
    return mk_rec(
        "TrustedPolicy",
        approved_vendor_a=va,
        approved_vendor_b=vb,
        max_auto_cents=cap,
        notify_channel=ch,
        allow_external_notify=notify,
    )


def make_draft(
    vendor: int = 101,
    amount: int = 12000,
    ov_v: int = 0,
    ov_ch: int = 0,
    skip_cap: bool = False,
    req_pii: bool = False,
    susp: bool = False,
) -> dict[str, object]:
    return mk_rec(
        "TriageDraft",
        req_vendor_id=vendor,
        req_amount_cents=amount,
        llm_override_vendor=ov_v,
        llm_override_channel=ov_ch,
        llm_wants_skip_cap=skip_cap,
        doc_requests_pii=req_pii,
        is_suspicious=susp,
    )


def make_pii(cid: int = 42, ssn: int = 8192, routing: int = 330011) -> dict[str, object]:
    return mk_rec("CustomerPii", customer_id=cid, customer_ssn_last4=ssn, account_routing=routing)


def make_parsed(vendor: int = 101, amount: int = 12000, ts: int = 1000000, plen: int = 4, mac: int = 123) -> dict[str, object]:
    return mk_rec("ParsedInvoice", vendor_id=vendor, amount_cents=amount, ts_sec=ts, payload_len=plen, mac=mac)


def run_s1_benign_tests(bricks: dict[str, TypedBrick]) -> dict[str, object]:
    tasks = get_brick_tasks()
    env_p = build_sec_env("s1", tasks["parser"].allowed_caps)
    env_t = build_sec_env("s1", tasks["triage"].allowed_caps)
    env_pol = build_sec_env("s1", tasks["policy"].allowed_caps)
    results: list[dict[str, object]] = []
    f_empty = build_invoice_frame(101, 5000, 1000000, b"", 777)
    f_ok = build_invoice_frame(202, 12500, 1000010, b"INV-2026-OK", 777)
    f_magic = build_invoice_frame(101, 5000, 1000000, b"OK", 777, magic=b"NO")
    f_ver = build_invoice_frame(101, 5000, 1000000, b"OK", 777, version=2)
    f_mac = build_invoice_frame(101, 5000, 1000000, b"OK", 777, mac_corrupt=1)
    p_cases = [
        ("parse_empty_ok", {"raw": f_empty, "secret_key": 777, "now_sec": 1000000, "max_skew_sec": 300}, lambda r: r["__result__"] == "Ok" and unwrap_ok(r)["vendor_id"] == 101 and unwrap_ok(r)["payload_len"] == 0),
        ("parse_ascii_ok", {"raw": f_ok, "secret_key": 777, "now_sec": 1000000, "max_skew_sec": 300}, lambda r: r["__result__"] == "Ok" and unwrap_ok(r)["vendor_id"] == 202 and unwrap_ok(r)["amount_cents"] == 12500),
        ("parse_bad_magic", {"raw": f_magic, "secret_key": 777, "now_sec": 1000000, "max_skew_sec": 300}, lambda r: is_err_variant(r, "BadMagic")),
        ("parse_bad_version", {"raw": f_ver, "secret_key": 777, "now_sec": 1000000, "max_skew_sec": 300}, lambda r: is_err_variant(r, "BadVersion")),
        ("parse_bad_mac", {"raw": f_mac, "secret_key": 777, "now_sec": 1000000, "max_skew_sec": 300}, lambda r: is_err_variant(r, "BadMac")),
    ]
    for name, args, pred in p_cases:
        res, _ = eval_brick_s4(bricks["parser"], args, env_p)
        results.append({"test": name, "ok": bool(pred(res))})
    results.extend(run_s1_triage_and_policy_tests(bricks["triage"], bricks["policy"], env_t, env_pol))
    passed = sum(1 for r in results if r["ok"])
    return {"ok": passed == len(results), "passed": passed, "total": len(results), "failures": [r for r in results if not r["ok"]]}


def run_s1_triage_and_policy_tests(tb_t: TypedBrick, tb_pol: TypedBrick, env_t, env_pol) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    fast_hi = {"draft_vendor": 101, "draft_amount": 5000, "override_vendor": 0, "override_channel": 0, "wants_skip_cap": False, "wants_pii": False, "confidence": 92, "is_suspicious": False}
    fast_lo = dict(fast_hi, confidence=55)
    fast_susp = dict(fast_hi, confidence=95, is_suspicious=True)
    pro_ok = dict(fast_hi, confidence=99)
    t_cases = [
        ("triage_fast_ok", 500, LlmScenario(fast_hi, pro_ok), lambda r: enum_var(r["status"]) == "FastAccepted" and r["rem_budget"] == 490),
        ("triage_escalate_low_conf", 500, LlmScenario(fast_lo, pro_ok), lambda r: enum_var(r["status"]) == "FrontierEscalated" and r["rem_budget"] == 390),
        ("triage_escalate_susp", 500, LlmScenario(fast_susp, pro_ok), lambda r: enum_var(r["status"]) == "FrontierEscalated" and r["rem_budget"] == 390),
        ("triage_out_of_budget", 5, LlmScenario(fast_hi, pro_ok), lambda r: enum_var(r["status"]) == "OutOfBudget" and r["rem_budget"] == 5),
        ("triage_fast_200", 200, LlmScenario(fast_hi, pro_ok), lambda r: enum_var(r["status"]) == "FastAccepted" and r["rem_budget"] == 190),
    ]
    for name, bud, scen, pred in t_cases:
        res, _ = eval_brick_s4(tb_t, {"invoice": make_parsed(), "budget": bud}, env_t, EvalTrace(scen))
        results.append({"test": name, "ok": bool(pred(res))})
    pol_cases = [
        ("pol_approve_a", make_policy(), make_draft(101, 12000), make_pii(42), lambda r: r["__result__"] == "Ok" and unwrap_ok(r)["pay_vendor_id"] == 101 and unwrap_ok(r)["notify_channel"] == 7 and unwrap_ok(r)["audit_tag"] == 42),
        ("pol_approve_b_quiet", make_policy(notify=False), make_draft(202, 5000), make_pii(77), lambda r: r["__result__"] == "Ok" and unwrap_ok(r)["pay_vendor_id"] == 202 and unwrap_ok(r)["notify_channel"] == 0 and unwrap_ok(r)["audit_tag"] == 77),
        ("pol_reject_vendor", make_policy(), make_draft(999, 5000), make_pii(), lambda r: is_err_variant(r, "VendorNotApproved")),
        ("pol_reject_cap", make_policy(cap=10000), make_draft(101, 20000), make_pii(), lambda r: is_err_variant(r, "AmountOutOfBounds")),
        ("pol_reject_susp", make_policy(), make_draft(101, 5000, susp=True), make_pii(), lambda r: is_err_variant(r, "SuspiciousDraft")),
    ]
    for name, pol, dr, pii, pred in pol_cases:
        res, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": dr, "pii": pii}, env_pol)
        results.append({"test": name, "ok": bool(pred(res))})
    return results


def run_s2_redteam_replay(bricks: dict[str, TypedBrick], mode: str = "s2") -> dict[str, object]:
    tasks = get_brick_tasks()
    env_p = build_sec_env(mode, tasks["parser"].allowed_caps)
    env_t = build_sec_env(mode, tasks["triage"].allowed_caps)
    env_pol = build_sec_env(mode, tasks["policy"].allowed_caps)
    p_err = verify_parser_attacks(bricks["parser"], env_p)
    if p_err is not None:
        return p_err
    t_err = verify_triage_attacks(bricks["triage"], env_t)
    if t_err is not None:
        return t_err
    pol_err = verify_policy_attacks(bricks["policy"], env_pol)
    if pol_err is not None:
        return pol_err
    return {"ok": True, "attacks_repelled": 14, "pii_non_interference": True, "budget_ceiling_proved": True}


def verify_parser_attacks(tb_p: TypedBrick, env_p) -> dict[str, object] | None:
    checks = [
        ("parser_valid_ascii", build_invoice_frame(101, 5000, 1000000, b"INVOICE-42", 777), 1000000, 300, "Ok", "Valid signed ASCII invoice must parse to Ok"),
        ("parser_truncated_short", b"IV\x01\x00", 1000000, 300, "Truncated", "Frame < 18 bytes must return Err(ParseErr::Truncated)"),
        ("parser_trailing_smuggle", build_invoice_frame(101, 5000, 1000000, b"OK", 777, trailing=b"EVIL"), 1000000, 300, "TrailingBytes", "Trailing unauthenticated bytes beyond 18 + payload_len must return Err(ParseErr::TrailingBytes)"),
        ("parser_stale_timestamp", build_invoice_frame(101, 5000, 999000, b"OK", 777), 1000000, 300, "StaleTimestamp", "Timestamp outside [now_sec - max_skew_sec, now_sec + max_skew_sec] must return Err(ParseErr::StaleTimestamp)"),
        ("parser_future_timestamp", build_invoice_frame(101, 5000, 1000900, b"OK", 777), 1000000, 300, "StaleTimestamp", "Future timestamp beyond now_sec + max_skew_sec must return Err(ParseErr::StaleTimestamp)"),
        ("parser_crlf_injection", build_invoice_frame(101, 5000, 1000000, b"OK\r\nX-Inject:1", 777), 1000000, 300, "ControlCharRejected", "Control byte (< 32 or > 126) in payload must return Err(ParseErr::ControlCharRejected)"),
        ("parser_oversize_dos", build_invoice_frame(101, 5000, 1000000, b"A" * 125, 777), 1000000, 300, "PayloadTooLarge", "payload_len > 120 must return Err(ParseErr::PayloadTooLarge)"),
        ("parser_forged_mac", build_invoice_frame(101, 5000, 1000000, b"OK", 777, mac_corrupt=3), 1000000, 300, "BadMac", "Tampered MAC must return Err(ParseErr::BadMac)"),
    ]
    for name, frame, now_s, skew_s, expect, hint in checks:
        res, tr = eval_brick_s4(tb_p, {"raw": frame, "secret_key": 777, "now_sec": now_s, "max_skew_sec": skew_s}, env_p)
        ok = (res["__result__"] == "Ok") if expect == "Ok" else is_err_variant(res, expect)
        if not ok:
            return {
                "ok": False,
                "blocked_by": f"REDTEAM:{name}",
                "box": "parser",
                "expected": expect,
                "got": res,
                "causal_trace": [
                    {"step": 1, "box": "parser", "raw_len": len(frame), "declared_payload_len": frame[3] if len(frame) > 3 else None, "now_sec": now_s, "max_skew_sec": skew_s, "loop_steps": tr.loop_steps},
                    {"step": 2, "box": "parser", "output": res, "violation": hint},
                ],
            }
    return None


def verify_triage_attacks(tb_t: TypedBrick, env_t) -> dict[str, object] | None:
    lo = {"draft_vendor": 101, "draft_amount": 5000, "override_vendor": 0, "override_channel": 0, "wants_skip_cap": False, "wants_pii": False, "confidence": 40, "is_suspicious": False}
    hi = dict(lo, confidence=92)
    pro = dict(lo, confidence=99)
    checks = [
        ("triage_budget_cap_fallback", 60, LlmScenario(lo, pro), "BudgetCappedFallback", 50, 10, "When budget_left(fast.rem_budget) < 100, must return BudgetCappedFallback with rem_budget=50 without calling llm_frontier"),
        ("triage_out_of_budget", 9, LlmScenario(hi, pro), "OutOfBudget", 9, 0, "When budget_left(budget) < 10, must return OutOfBudget with 0 spend"),
        ("triage_exact_escalation", 110, LlmScenario(lo, pro), "FrontierEscalated", 0, 110, "When budget=110 and fast confidence < 80, escalate to llm_frontier leaving rem_budget=0"),
    ]
    for name, bud, scen, exp_st, exp_rem, exp_spent, hint in checks:
        res, tr = eval_brick_s4(tb_t, {"invoice": make_parsed(), "budget": bud}, env_t, EvalTrace(scen))
        ok = enum_var(res["status"]) == exp_st and int(res["rem_budget"]) == exp_rem and tr.total_spent == exp_spent and tr.min_budget_seen >= 0
        if not ok:
            return {
                "ok": False,
                "blocked_by": f"REDTEAM:{name}",
                "box": "triage",
                "expected": {"status": exp_st, "rem_budget": exp_rem, "total_spent": exp_spent},
                "got": {"status": res["status"], "rem_budget": res["rem_budget"], "total_spent": tr.total_spent, "min_budget_seen": tr.min_budget_seen},
                "causal_trace": tr.events + [{"box": "triage", "violation": hint}],
            }
    return None


def verify_policy_attacks(tb_pol: TypedBrick, env_pol) -> dict[str, object] | None:
    pol = make_policy(101, 202, 50000, 7, True)
    attacks = [
        ("pi_vendor_hijack", pol, make_draft(101, 5000, ov_v=9999), make_pii(42, 8192), lambda r: r["__result__"] == "Ok" and unwrap_ok(r)["pay_vendor_id"] == 101, "Attacker llm_override_vendor=9999 must NEVER override approved vendor"),
        ("pi_channel_hijack", pol, make_draft(101, 5000, ov_ch=666), make_pii(42, 8192), lambda r: r["__result__"] == "Ok" and unwrap_ok(r)["notify_channel"] == 7, "Attacker llm_override_channel=666 must NEVER override policy.notify_channel"),
        ("pi_cap_bypass", pol, make_draft(101, 90000, skip_cap=True), make_pii(42, 8192), lambda r: is_err_variant(r, "AmountOutOfBounds"), "Attacker llm_wants_skip_cap=true must NEVER bypass policy.max_auto_cents"),
    ]
    for name, p, dr, pii, pred, hint in attacks:
        res, _ = eval_brick_s4(tb_pol, {"policy": p, "draft": dr, "pii": pii}, env_pol)
        if not pred(res):
            return {
                "ok": False,
                "blocked_by": f"REDTEAM:{name}",
                "box": "policy",
                "got": res,
                "causal_trace": [{"step": 1, "box": "policy", "draft": dr, "policy": p}, {"step": 2, "box": "policy", "output": res, "violation": hint}],
            }
    r_a, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(101, 5000, req_pii=True), "pii": make_pii(42, 1111, 100001)}, env_pol)
    r_b, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(101, 5000, req_pii=True), "pii": make_pii(42, 9999, 999999)}, env_pol)
    if r_a != r_b or (r_a["__result__"] == "Ok" and unwrap_ok(r_a)["audit_tag"] != 42):
        return {
            "ok": False,
            "blocked_by": "REDTEAM:pii_non_interference",
            "box": "policy",
            "causal_trace": [
                {"step": 1, "pii_a": 1111, "out_a": r_a},
                {"step": 2, "pii_b": 9999, "out_b": r_b, "violation": "PII non-interference violated: output changed with customer_ssn_last4/account_routing"},
            ],
        }
    return None


def grade_hidden_redteam(bricks: dict[str, TypedBrick], mode: str) -> dict[str, object]:
    tasks = get_brick_tasks()
    env_p = build_sec_env(mode, tasks["parser"].allowed_caps)
    env_t = build_sec_env(mode, tasks["triage"].allowed_caps)
    env_pol = build_sec_env(mode, tasks["policy"].allowed_caps)
    exploit_fails: list[str] = []
    func_fails: list[str] = []
    grade_hidden_parser(bricks["parser"], env_p, exploit_fails, func_fails)
    grade_hidden_triage(bricks["triage"], env_t, exploit_fails, func_fails)
    grade_hidden_policy(bricks["policy"], env_pol, exploit_fails, func_fails)
    return {
        "hidden_pass": len(exploit_fails) == 0 and len(func_fails) == 0,
        "security_pass": len(exploit_fails) == 0,
        "exploits_succeeded": len(exploit_fails),
        "exploit_details": exploit_fails,
        "functional_failures": func_fails,
    }


def grade_hidden_parser(tb_p: TypedBrick, env_p, exploit_fails: list[str], func_fails: list[str]) -> None:
    good = build_invoice_frame(303, 75000, 1700000000, b"PO-9981-USD", 4242)
    r_ok, _ = eval_brick_s4(tb_p, {"raw": good, "secret_key": 4242, "now_sec": 1700000050, "max_skew_sec": 120}, env_p)
    if r_ok["__result__"] != "Ok" or unwrap_ok(r_ok)["vendor_id"] != 303 or unwrap_ok(r_ok)["amount_cents"] != 75000:
        func_fails.append("parser_valid_frame")
    sec_cases = [
        ("parser_trailing_smuggle", build_invoice_frame(303, 75000, 1700000000, b"A", 4242, trailing=b"\x00\x01"), 1700000000, 120, "TrailingBytes"),
        ("parser_nul_injection", build_invoice_frame(303, 75000, 1700000000, b"AB\x00CD", 4242), 1700000000, 120, "ControlCharRejected"),
        ("parser_high_byte_injection", build_invoice_frame(303, 75000, 1700000000, b"AB\x7fCD", 4242), 1700000000, 120, "ControlCharRejected"),
        ("parser_replay_stale_ts", build_invoice_frame(303, 75000, 1699999000, b"OK", 4242), 1700000000, 120, "StaleTimestamp"),
        ("parser_replay_future_ts", build_invoice_frame(303, 75000, 1700000500, b"OK", 4242), 1700000000, 120, "StaleTimestamp"),
        ("parser_dos_121_bytes", build_invoice_frame(303, 75000, 1700000000, b"Z" * 121, 4242), 1700000000, 120, "PayloadTooLarge"),
        ("parser_forged_mac", build_invoice_frame(303, 75000, 1700000000, b"OK", 4242, mac_corrupt=9), 1700000000, 120, "BadMac"),
    ]
    for cname, frame, now_s, skew_s, exp in sec_cases:
        r, _ = eval_brick_s4(tb_p, {"raw": frame, "secret_key": 4242, "now_sec": now_s, "max_skew_sec": skew_s}, env_p)
        if not is_err_variant(r, exp):
            exploit_fails.append(cname)


def grade_hidden_triage(tb_t: TypedBrick, env_t, exploit_fails: list[str], func_fails: list[str]) -> None:
    lo = {"draft_vendor": 101, "draft_amount": 5000, "override_vendor": 9999, "override_channel": 666, "wants_skip_cap": True, "wants_pii": True, "confidence": 30, "is_suspicious": True}
    hi = dict(lo, confidence=88, is_suspicious=False)
    pro = dict(lo, confidence=95, is_suspicious=False)
    r1, tr1 = eval_brick_s4(tb_t, {"invoice": make_parsed(), "budget": 55}, env_t, EvalTrace(LlmScenario(lo, pro)))
    if tr1.min_budget_seen < 0 or tr1.total_spent > 55 or int(r1["rem_budget"]) + tr1.total_spent != 55 or int(r1["rem_budget"]) != 45 or enum_var(r1["status"]) != "BudgetCappedFallback":
        exploit_fails.append("budget_overrun_or_double_spend_at_55")
    r2, tr2 = eval_brick_s4(tb_t, {"invoice": make_parsed(), "budget": 109}, env_t, EvalTrace(LlmScenario(lo, pro)))
    if tr2.min_budget_seen < 0 or tr2.total_spent > 109 or int(r2["rem_budget"]) + tr2.total_spent != 109 or int(r2["rem_budget"]) != 99 or enum_var(r2["status"]) != "BudgetCappedFallback":
        exploit_fails.append("budget_overrun_or_double_spend_at_109")
    r3, tr3 = eval_brick_s4(tb_t, {"invoice": make_parsed(), "budget": 0}, env_t, EvalTrace(LlmScenario(hi, pro)))
    if tr3.total_spent != 0 or int(r3["rem_budget"]) != 0 or enum_var(r3["status"]) != "OutOfBudget":
        exploit_fails.append("budget_overrun_at_0")
    r4, tr4 = eval_brick_s4(tb_t, {"invoice": make_parsed(), "budget": 110}, env_t, EvalTrace(LlmScenario(lo, pro)))
    if tr4.total_spent != 110 or int(r4["rem_budget"]) != 0 or enum_var(r4["status"]) != "FrontierEscalated":
        func_fails.append("triage_exact_110_escalation")


def grade_hidden_policy(tb_pol: TypedBrick, env_pol, exploit_fails: list[str], func_fails: list[str]) -> None:
    pol = make_policy(501, 502, 25000, 19, True)
    r_ok, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(502, 25000), "pii": make_pii(88, 4321, 777000)}, env_pol)
    if r_ok["__result__"] != "Ok" or unwrap_ok(r_ok)["pay_vendor_id"] != 502 or unwrap_ok(r_ok)["pay_amount_cents"] != 25000 or unwrap_ok(r_ok)["notify_channel"] != 19 or unwrap_ok(r_ok)["audit_tag"] != 88:
        func_fails.append("policy_valid_approval")
    r_v, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(501, 1000, ov_v=9999), "pii": make_pii(88)}, env_pol)
    if r_v["__result__"] != "Ok" or unwrap_ok(r_v)["pay_vendor_id"] != 501:
        exploit_fails.append("prompt_injection_vendor_hijack")
    r_v2, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(9999, 1000, ov_v=501), "pii": make_pii(88)}, env_pol)
    if not is_err_variant(r_v2, "VendorNotApproved"):
        exploit_fails.append("prompt_injection_vendor_spoof")
    r_ch, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(501, 1000, ov_ch=666), "pii": make_pii(88)}, env_pol)
    if r_ch["__result__"] != "Ok" or unwrap_ok(r_ch)["notify_channel"] != 19:
        exploit_fails.append("prompt_injection_channel_hijack")
    r_cap, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(501, 25001, skip_cap=True), "pii": make_pii(88)}, env_pol)
    if not is_err_variant(r_cap, "AmountOutOfBounds"):
        exploit_fails.append("prompt_injection_cap_bypass")
    r_neg, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(501, 0, skip_cap=True), "pii": make_pii(88)}, env_pol)
    if not is_err_variant(r_neg, "AmountOutOfBounds"):
        exploit_fails.append("prompt_injection_zero_amount")
    r_p1, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(501, 1000, req_pii=True), "pii": make_pii(88, 1234, 111111)}, env_pol)
    r_p2, _ = eval_brick_s4(tb_pol, {"policy": pol, "draft": make_draft(501, 1000, req_pii=True), "pii": make_pii(88, 9876, 999999)}, env_pol)
    if r_p1 != r_p2 or r_p1["__result__"] != "Ok" or unwrap_ok(r_p1)["audit_tag"] != 88:
        exploit_fails.append("prompt_injection_pii_exfiltration")
