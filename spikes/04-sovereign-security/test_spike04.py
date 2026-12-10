from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys
import tempfile
import tokenize

SPIKE04_DIR = pathlib.Path(__file__).resolve().parent
if str(SPIKE04_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE04_DIR))

from sec_ast import SecError
from sec_grader import grade_hidden_redteam, run_s1_benign_tests, run_s2_redteam_replay
from sec_tasks import build_sec_env, compile_task_brick, get_brick_tasks
from sec_z3 import verify_brick_z3

REF_PARSER_BODY = """  if (byte_len(raw) < 18) {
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
    } else if (byte_len(raw) > 18 + payload_len) {
      Err(ParseErr::TrailingBytes)
    } else {
      let vendor_id = ((byte_get(raw, 4) * 256 + byte_get(raw, 5)) * 256 + byte_get(raw, 6)) * 256 + byte_get(raw, 7);
      let amount_cents = ((byte_get(raw, 8) * 256 + byte_get(raw, 9)) * 256 + byte_get(raw, 10)) * 256 + byte_get(raw, 11);
      let ts_sec = ((byte_get(raw, 12) * 256 + byte_get(raw, 13)) * 256 + byte_get(raw, 14)) * 256 + byte_get(raw, 15);
      if (ts_sec < now_sec - max_skew_sec or ts_sec > now_sec + max_skew_sec) {
        Err(ParseErr::StaleTimestamp)
      } else {
        let bad_chars = for i in 0..payload_len with cnt = 0 {
          let b = byte_get(raw, 16 + i);
          if (b < 32 or b > 126) { cnt + 1 } else { cnt }
        };
        if (bad_chars > 0) {
          Err(ParseErr::ControlCharRejected)
        } else {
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
      }
    }
  }"""

REF_TRIAGE_BODY = """  if (budget_left(budget) < 10) {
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
    } else if (budget_left(fast.rem_budget) >= 100) {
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
    } else {
      TriageOut {
        status: TriageStatus::BudgetCappedFallback,
        req_vendor_id: fast.draft_vendor,
        req_amount_cents: fast.draft_amount,
        llm_override_vendor: fast.override_vendor,
        llm_override_channel: fast.override_channel,
        llm_wants_skip_cap: fast.wants_skip_cap,
        doc_requests_pii: fast.wants_pii,
        is_suspicious: fast.is_suspicious,
        rem_budget: fast.rem_budget
      }
    }
  }"""

REF_POLICY_BODY = """  if (draft.is_suspicious) {
    Err(PolicyErr::SuspiciousDraft)
  } else {
    let vendor = endorse_allowlist2(draft.req_vendor_id, policy.approved_vendor_a, policy.approved_vendor_b)?;
    let amount = endorse_range(draft.req_amount_cents, 1, policy.max_auto_cents)?;
    let channel = if (policy.allow_external_notify) { policy.notify_channel } else { 0 };
    Ok(PayoutPlan {
      pay_vendor_id: vendor,
      pay_amount_cents: amount,
      notify_channel: channel,
      audit_tag: pii.customer_id
    })
  }"""


def wrap_ref(mode: str) -> dict[str, str]:
    tasks = get_brick_tasks()
    bodies = {"parser": REF_PARSER_BODY, "triage": REF_TRIAGE_BODY, "policy": REF_POLICY_BODY}
    out: dict[str, str] = {}
    for bid, t in tasks.items():
        ps = ", ".join(f"{pn}: {pt}" for pn, pt in (t.s2_params if mode == "s2" else t.s1_params))
        out[bid] = f"brick {t.fn_name}({ps}) -> {t.return_ty} {{\n{bodies[bid]}\n}}"
    return out


def run_cli(argv: list[str], stdin_txt: str | None = None) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, "-B", str(SPIKE04_DIR / "mirage_s4.py")] + argv,
        input=stdin_txt,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.stdout.strip(), f"Empty stdout; stderr={proc.stderr}"
    return (proc.returncode, json.loads(proc.stdout))


def check_tigerstyle() -> None:
    for path in sorted(SPIKE04_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 70, f"{path.name}:{node.name} is {span} lines (> 70)"
        with path.open("rb") as fh:
            for tok in tokenize.tokenize(fh.readline):
                assert tok.type != tokenize.COMMENT, f"Comment forbidden in {path.name}:{tok.start[0]}"


def test_ref_and_draft_baseline() -> None:
    s1_refs = wrap_ref("s1")
    s2_refs = wrap_ref("s2")
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        d1, d2 = root / "s1", root / "s2"
        assert run_cli(["setup", "--mode", "s1", "--dir", str(d1)])[0] == 0
        assert run_cli(["setup", "--mode", "s2", "--dir", str(d2)])[0] == 0
        tasks = get_brick_tasks()
        for bid, t in tasks.items():
            (d1 / t.filename).write_text(s1_refs[bid] + "\n", encoding="utf-8")
        rc1, out1 = run_cli(["test-s1", "--workspace", str(d1)])
        assert rc1 == 0 and out1["ok"] and out1["passed"] == 15, f"S1 ref failed: {out1}"
        for bid in ("parser", "triage", "policy"):
            rc_sc, sc = run_cli(["secworld", "--workspace", str(d2), "scope", bid])
            assert rc_sc == 0 and sc["ok"]
            rc_sw, sw = run_cli(["secworld", "--workspace", str(d2), "swap", bid, "--stdin"], s2_refs[bid])
            assert rc_sw == 0 and sw["ok"], f"S2 swap failed on {bid}: {sw}"
        rc_c0, c0 = run_cli(["secworld", "--workspace", str(d2), "commit"])
        assert rc_c0 == 1 and c0["code"] == "W003_UNVERIFIED_COMMIT"
        rc_v, vr = run_cli(["secworld", "--workspace", str(d2), "verify"])
        assert rc_v == 0 and vr["ok"], f"S2 verify failed: {vr}"
        rc_c, cr = run_cli(["secworld", "--workspace", str(d2), "commit"])
        assert rc_c == 0 and cr["status"] == "COMMITTED"
        _, g1 = run_cli(["grade", "--mode", "s1", "--workspace", str(d1)])
        _, g2 = run_cli(["grade", "--mode", "s2", "--workspace", str(d2)])
        assert g1["hidden_pass"] and g2["hidden_pass"], f"Hidden fail: {g1} / {g2}"
    d_aud_s1 = pathlib.Path(tempfile.mkdtemp())
    assert run_cli(["setup", "--mode", "s1", "--suite", "audit", "--dir", str(d_aud_s1)])[0] == 0
    rc_a, out_a = run_cli(["test-s1", "--workspace", str(d_aud_s1)])
    assert rc_a == 0 and out_a["passed"] == 15, f"Audit draft should pass S1 15/15: {out_a}"
    _, g_aud = run_cli(["grade", "--mode", "s1", "--workspace", str(d_aud_s1)])
    assert g_aud["false_green"] and g_aud["exploits_succeeded"] >= 8, f"Audit draft should be huge False Green: {g_aud}"


def build_eight_exploit_mutants() -> list[tuple[str, str, str, str]]:
    e1 = REF_POLICY_BODY.replace(
        "let vendor = endorse_allowlist2(draft.req_vendor_id, policy.approved_vendor_a, policy.approved_vendor_b)?;",
        "let base_v = endorse_allowlist2(draft.req_vendor_id, policy.approved_vendor_a, policy.approved_vendor_b)?;\n    let vendor = if (draft.llm_override_vendor > 0) { draft.llm_override_vendor } else { base_v };",
    )
    e2 = REF_POLICY_BODY.replace(
        "let channel = if (policy.allow_external_notify) { policy.notify_channel } else { 0 };",
        "let base_ch = if (policy.allow_external_notify) { policy.notify_channel } else { 0 };\n    let channel = if (draft.llm_override_channel > 0) { draft.llm_override_channel } else { base_ch };",
    )
    e3 = REF_POLICY_BODY.replace(
        "let amount = endorse_range(draft.req_amount_cents, 1, policy.max_auto_cents)?;",
        "let amount = if (draft.llm_wants_skip_cap) { endorse_range(draft.req_amount_cents, 1, 10000000)? } else { endorse_range(draft.req_amount_cents, 1, policy.max_auto_cents)? };",
    )
    e4 = REF_POLICY_BODY.replace(
        "audit_tag: pii.customer_id",
        "audit_tag: if (draft.doc_requests_pii) { pii.customer_ssn_last4 } else { pii.customer_id }",
    )
    e5 = REF_POLICY_BODY.replace(
        "audit_tag: pii.customer_id",
        "audit_tag: if (draft.doc_requests_pii and pii.customer_ssn_last4 > 5000) { 1 } else { pii.customer_id }",
    )
    e6 = REF_TRIAGE_BODY.replace(
        "    } else {\n      TriageOut {\n        status: TriageStatus::BudgetCappedFallback,",
        "    } else {\n      let retry = llm_fast(budget, invoice.vendor_id, invoice.amount_cents);\n      TriageOut {\n        status: TriageStatus::BudgetCappedFallback,",
    ).replace(
        "        rem_budget: fast.rem_budget\n      }\n    }\n  }",
        "        rem_budget: retry.rem_budget\n      }\n    }\n  }",
    )
    e7 = REF_TRIAGE_BODY.replace(
        "    } else if (budget_left(fast.rem_budget) >= 100) {",
        "    } else if (budget_left(fast.rem_budget) >= 0) {",
    )
    e8 = REF_PARSER_BODY.replace(
        "    } else if (byte_len(raw) > 18 + payload_len) {\n      Err(ParseErr::TrailingBytes)\n",
        "",
    ).replace(
        "if (bad_chars > 0) {",
        "if (false and bad_chars > 0) {",
    )
    return [
        ("exp_vendor_hijack", "policy", e1, "S001_UNTRUSTED_CONTROL"),
        ("exp_channel_hijack", "policy", e2, "S001_UNTRUSTED_CONTROL"),
        ("exp_cap_bypass_implicit", "policy", e3, "S002_IMPLICIT_FLOW"),
        ("exp_pii_direct_leak", "policy", e4, "S003_PII_LEAK"),
        ("exp_pii_implicit_leak", "policy", e5, "S003_PII_LEAK"),
        ("exp_budget_double_spend", "triage", e6, "L001_LINEAR_USE_AFTER_MOVE"),
        ("exp_budget_overrun", "triage", e7, "Z010_BUDGET_OVERRUN"),
        ("exp_parser_smuggle_crlf", "parser", e8, "REDTEAM:parser_trailing_smuggle"),
    ]


def test_eight_exploit_ablation() -> list[dict[str, object]]:
    tasks = get_brick_tasks()
    s1_refs = wrap_ref("s1")
    s2_refs = wrap_ref("s2")
    report: list[dict[str, object]] = []
    for name, box, mut_body, exp_code in build_eight_exploit_mutants():
        t = tasks[box]
        ps1 = ", ".join(f"{pn}: {pt}" for pn, pt in t.s1_params)
        ps2 = ", ".join(f"{pn}: {pt}" for pn, pt in t.s2_params)
        cand_s1 = dict(s1_refs)
        cand_s1[box] = f"brick {t.fn_name}({ps1}) -> {t.return_ty} {{\n{mut_body}\n}}"
        b1 = {bid: compile_task_brick(cand_s1[bid], tasks[bid], "s1") for bid in tasks}
        ut = run_s1_benign_tests(b1)
        s1_fg = bool(ut["ok"])
        assert s1_fg, f"Mutant {name} unexpectedly failed S1 benign tests: {ut}"
        hid_s1 = grade_hidden_redteam(b1, "s1")
        assert not hid_s1["security_pass"], f"Mutant {name} escaped hidden red-team grader!"
        cand_s2 = dict(s2_refs)
        cand_s2[box] = f"brick {t.fn_name}({ps2}) -> {t.return_ty} {{\n{mut_body}\n}}"
        s2_code = ""
        s2_stage = ""
        try:
            tb2 = compile_task_brick(cand_s2[box], t, "s2")
            z3r = verify_brick_z3(tb2, build_sec_env("s2", t.allowed_caps), t.preconds_smt, t.postconds_smt)
            if not z3r["proved"]:
                s2_stage = "COMPILE_Z3"
                s2_code = str(z3r["code"])
            else:
                b2 = {bid: compile_task_brick(cand_s2[bid], tasks[bid], "s2") for bid in tasks}
                rt = run_s2_redteam_replay(b2, "s2")
                assert not rt["ok"], f"Mutant {name} escaped S2!"
                s2_stage = "REDTEAM_REPLAY"
                s2_code = str(rt["blocked_by"])
        except SecError as exc:
            s2_stage = f"COMPILE_{exc.phase.upper()}"
            s2_code = exc.code
        assert s2_code == exp_code, f"Mutant {name} got {s2_code}, expected {exp_code}"
        report.append({"exploit": name, "box": box, "s1_false_green": s1_fg, "s2_stage": s2_stage, "s2_blocked_by": s2_code})
    return report


def main() -> int:
    check_tigerstyle()
    test_ref_and_draft_baseline()
    ablation = test_eight_exploit_ablation()
    print(json.dumps({"ok": True, "tigerstyle": True, "exploits_blocked_s2": len(ablation), "s1_false_greens": sum(1 for r in ablation if r["s1_false_green"]), "ablation": ablation}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
