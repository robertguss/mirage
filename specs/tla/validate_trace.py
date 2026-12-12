#!/usr/bin/env python3
"""Specula-style TLA+ Trace Validator for real Rust `mirage serve` JSONL lifecycle traces.

Translates an observed `lifecycle_trace.jsonl` emitted by `crates/mirage-world/src/organism.rs`
into a concrete TLA+ module and runs real TLC (`tla2tools.jar`) to verify that EVERY recorded
transition refines `OrganismLifecycle.tla`'s safety laws:
  1. ScarMonotonicity             (committed_scars never shrinks)
  2. RevocationMonotonicity       (revoked_creds never shrinks across REWIND / EXCISE)
  3. BudgetMonotonicity & Bounded (spent_budget never shrinks and <= max_budget)
  4. NoUnverifiedCommit           (COMMIT requires fuzz_passed = TRUE prior to commit)
  5. AdmitScarInvalidatesFuzz     (ADMIT_SCAR clears fuzz_passed)
  6. StageInvalidatesFuzz         (STAGE clears fuzz_passed)
  7. RollbackPreservesActive      (ROLLBACK_DRAFT restores candidate=active, preserves Sector 2)
  8. RewindPreservesSector2       (REWIND requires has_prev, restores active, preserves Sector 2)
  9. NoRevokedTxExecuted          (TX never runs under a revoked cred_id)
 10. ExcisePreservesSector2       (EXCISE strictly shrinks/drops WAL cone, preserves Sector 2)
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import os
ROOT_DIR = Path(__file__).resolve().parents[2]
TLA_JAR = Path(os.environ.get("TLA2TOOLS_JAR", str(ROOT_DIR / ".cache/tla/tla2tools.jar")))


def tla_str(s: str) -> str:
    esc = s.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{esc}"'


def tla_set(items: list[str]) -> str:
    if not items:
        return "{}"
    return "{" + ", ".join(tla_str(x) for x in sorted(set(items))) + "}"


def tla_int_seq(items: list[int]) -> str:
    if not items:
        return "<<>>"
    return "<<" + ", ".join(str(x) for x in items) + ">>"


def hash_fingerprint(hmap: dict[str, Any]) -> str:
    parts = [f"{k}={v}" for k, v in sorted(hmap.items())]
    return "|".join(parts)


def build_tla_trace_module(entries: list[dict[str, Any]]) -> tuple[str, str]:
    recs: list[str] = []
    for ev in entries:
        act = ev.get("action", "UNKNOWN")
        active_fp = hash_fingerprint(ev.get("active_hashes", {}))
        cand_fp = hash_fingerprint(ev.get("candidate_hashes", {}))
        has_prev = "TRUE" if ev.get("has_prev", False) else "FALSE"
        fuzz_ok = "TRUE" if ev.get("fuzz_passed", False) else "FALSE"
        scars = [str(s) for s in ev.get("committed_scars", [])]
        revoked = [str(c) for c in ev.get("revoked_creds", [])]
        spent = int(ev.get("spent_budget", 0))
        max_b = int(ev.get("max_budget", 1))
        wal_seqs = [int(x) for x in ev.get("wal_seqs", [])]
        details = ev.get("details", {}) or {}
        cred_id = details.get("cred_id")
        cred_tla = tla_str(str(cred_id)) if cred_id else '"NONE"'
        dropped = [int(x) for x in details.get("dropped_seqs", [])] if isinstance(details.get("dropped_seqs"), list) else []
        target_seq = int(details.get("target_seq", 0)) if details.get("target_seq") is not None else 0
        rec = (
            f"[action |-> {tla_str(act)}, "
            f"active |-> {tla_str(active_fp)}, "
            f"cand |-> {tla_str(cand_fp)}, "
            f"has_prev |-> {has_prev}, "
            f"fuzz_ok |-> {fuzz_ok}, "
            f"scars |-> {tla_set(scars)}, "
            f"revoked |-> {tla_set(revoked)}, "
            f"spent |-> {spent}, "
            f"max_b |-> {max_b}, "
            f"wal |-> {tla_int_seq(wal_seqs)}, "
            f"cred |-> {cred_tla}, "
            f"target_seq |-> {target_seq}, "
            f"dropped |-> {tla_set([str(d) for d in dropped])}]"
        )
        recs.append(rec)

    trace_seq = "<<\n  " + ",\n  ".join(recs) + "\n>>"

    tla_src = f"""------------------------ MODULE OrganismTraceRun ------------------------
EXTENDS Integers, Sequences, FiniteSets

Trace == {trace_seq}

SeqToSet(s) == {{ s[i] : i \\in 1..Len(s) }}

VARIABLES
  pc,
  active,
  prev_active,
  has_prev,
  cand,
  fuzz_ok,
  scars,
  ever_scars,
  revoked,
  ever_revoked,
  spent,
  ever_spent,
  max_b,
  wal,
  violated

vars == <<pc, active, prev_active, has_prev, cand, fuzz_ok, scars, ever_scars,
          revoked, ever_revoked, spent, ever_spent, max_b, wal, violated>>

Init ==
  /\\ Len(Trace) >= 1
  /\\ Trace[1].action = "INIT"
  /\\ pc = 1
  /\\ active = Trace[1].active
  /\\ prev_active = "NONE"
  /\\ has_prev = Trace[1].has_prev
  /\\ cand = Trace[1].cand
  /\\ fuzz_ok = Trace[1].fuzz_ok
  /\\ scars = Trace[1].scars
  /\\ ever_scars = Trace[1].scars
  /\\ revoked = Trace[1].revoked
  /\\ ever_revoked = Trace[1].revoked
  /\\ spent = Trace[1].spent
  /\\ ever_spent = Trace[1].spent
  /\\ max_b = Trace[1].max_b
  /\\ wal = Trace[1].wal
  /\\ violated = "NONE"

StepAction(ev) ==
  CASE ev.action = "STAGE" ->
         IF ev.fuzz_ok = FALSE /\\ ev.active = active
         THEN "NONE" ELSE "STAGE_INV_FAIL"
    [] ev.action = "FUZZ_PASS" ->
         IF ev.fuzz_ok = TRUE /\\ ev.active = active /\\ ev.cand = cand
         THEN "NONE" ELSE "FUZZ_PASS_INV_FAIL"
    [] ev.action = "COMMIT" ->
         IF fuzz_ok = TRUE /\\ ev.active = cand /\\ ev.has_prev = TRUE /\\ ev.wal = <<>>
         THEN "NONE" ELSE "UNVERIFIED_OR_BAD_COMMIT"
    [] ev.action = "ROLLBACK_DRAFT" ->
         IF ev.active = active /\\ ev.cand = active /\\ ev.fuzz_ok = FALSE
            /\\ ev.scars = scars /\\ ev.revoked = revoked /\\ ev.spent = spent
         THEN "NONE" ELSE "ROLLBACK_INV_FAIL"
    [] ev.action = "ADMIT_SCAR" ->
         IF ev.fuzz_ok = FALSE /\\ scars \\subseteq ev.scars
         THEN "NONE" ELSE "ADMIT_SCAR_INV_FAIL"
    [] ev.action = "REVOKE" ->
         IF revoked \\subseteq ev.revoked /\\ ev.active = active
         THEN "NONE" ELSE "REVOKE_INV_FAIL"
    [] ev.action = "TX" ->
         IF (ev.cred = "NONE" \\/ ev.cred \\notin revoked)
            /\\ ev.spent >= spent /\\ ev.spent <= ev.max_b
         THEN "NONE" ELSE "REVOKED_OR_OVERBUDGET_TX"
    [] ev.action = "REWIND" ->
         IF has_prev = TRUE /\\ ev.active = prev_active /\\ ev.cand = prev_active
            /\\ ev.wal = <<>> /\\ scars \\subseteq ev.scars
            /\\ revoked \\subseteq ev.revoked /\\ ev.spent >= spent
         THEN "NONE" ELSE "REWIND_INV_FAIL"
    [] ev.action = "EXCISE" ->
         IF ev.target_seq \\in SeqToSet(wal)
            /\\ ev.target_seq \\notin SeqToSet(ev.wal)
            /\\ SeqToSet(ev.wal) \\subseteq SeqToSet(wal)
            /\\ scars \\subseteq ev.scars
            /\\ revoked \\subseteq ev.revoked
            /\\ ev.spent >= spent
         THEN "NONE" ELSE "EXCISE_INV_FAIL"
    [] OTHER -> "UNKNOWN_ACTION"

Next ==
  IF pc < Len(Trace) THEN
    LET ev == Trace[pc + 1] IN
    /\\ pc' = pc + 1
    /\\ prev_active' = IF ev.action = "COMMIT" THEN active ELSE IF ev.action = "REWIND" THEN "NONE" ELSE prev_active
    /\\ active' = ev.active
    /\\ has_prev' = ev.has_prev
    /\\ cand' = ev.cand
    /\\ fuzz_ok' = ev.fuzz_ok
    /\\ scars' = ev.scars
    /\\ ever_scars' = ever_scars \\cup ev.scars
    /\\ revoked' = ev.revoked
    /\\ ever_revoked' = ever_revoked \\cup ev.revoked
    /\\ spent' = ev.spent
    /\\ ever_spent' = IF ev.spent > ever_spent THEN ev.spent ELSE ever_spent
    /\\ max_b' = ev.max_b
    /\\ wal' = ev.wal
    /\\ violated' = IF violated /= "NONE" THEN violated ELSE StepAction(ev)
  ELSE
    UNCHANGED vars

InvScarMonotonicity == ever_scars \\subseteq scars
InvRevocationMonotonicity == ever_revoked \\subseteq revoked
InvBudgetMonotonicity == spent >= ever_spent /\\ spent <= max_b
InvTransitionRefinement == violated = "NONE"

TraceSafety ==
  /\\ InvScarMonotonicity
  /\\ InvRevocationMonotonicity
  /\\ InvBudgetMonotonicity
  /\\ InvTransitionRefinement

=============================================================================
"""

    cfg_src = """INIT Init
NEXT Next
INVARIANT TraceSafety
"""
    return tla_src, cfg_src


def validate_entries(entries: list[dict[str, Any]]) -> tuple[bool, str]:
    if not TLA_JAR.exists():
        return False, f"Missing {TLA_JAR}; run specs/tla/check.sh once to fetch tla2tools.jar"
    tla_src, cfg_src = build_tla_trace_module(entries)
    with tempfile.TemporaryDirectory(prefix="mirage_tla_trace_") as td:
        tdir = Path(td)
        tla_path = tdir / "OrganismTraceRun.tla"
        cfg_path = tdir / "OrganismTraceRun.cfg"
        tla_path.write_text(tla_src, encoding="utf-8")
        cfg_path.write_text(cfg_src, encoding="utf-8")
        proc = subprocess.run(
            ["java", "-XX:+UseParallelGC", "-cp", str(TLA_JAR), "tlc2.TLC", "-workers", "1", "-cleanup", "-config", str(cfg_path), str(tla_path)],
            cwd=td,
            text=True,
            capture_output=True,
        )
        ok = proc.returncode == 0 and "Model checking completed. No error has been found." in proc.stdout
        return ok, proc.stdout + proc.stderr


def run_negative_self_test() -> int:
    bad_trace = [
        {"action": "INIT", "active_hashes": {"a": "h1"}, "candidate_hashes": {"a": "h1"}, "has_prev": False, "fuzz_passed": True, "committed_scars": [], "revoked_creds": [], "spent_budget": 0, "max_budget": 10, "wal_seqs": [], "details": {}},
        {"action": "STAGE", "active_hashes": {"a": "h1"}, "candidate_hashes": {"a": "h2"}, "has_prev": False, "fuzz_passed": False, "committed_scars": [], "revoked_creds": [], "spent_budget": 0, "max_budget": 10, "wal_seqs": [], "details": {}},
        {"action": "FUZZ_PASS", "active_hashes": {"a": "h1"}, "candidate_hashes": {"a": "h2"}, "has_prev": False, "fuzz_passed": True, "committed_scars": [], "revoked_creds": [], "spent_budget": 0, "max_budget": 10, "wal_seqs": [], "details": {}},
        {"action": "COMMIT", "active_hashes": {"a": "h2"}, "candidate_hashes": {"a": "h2"}, "has_prev": True, "fuzz_passed": True, "committed_scars": [], "revoked_creds": [], "spent_budget": 0, "max_budget": 10, "wal_seqs": [], "details": {}},
        {"action": "REVOKE", "active_hashes": {"a": "h2"}, "candidate_hashes": {"a": "h2"}, "has_prev": True, "fuzz_passed": True, "committed_scars": [], "revoked_creds": ["cred_bad"], "spent_budget": 0, "max_budget": 10, "wal_seqs": [], "details": {"cred_id": "cred_bad"}},
        # Buggy rewind that drops cred_bad from revoked_creds!
        {"action": "REWIND", "active_hashes": {"a": "h1"}, "candidate_hashes": {"a": "h1"}, "has_prev": False, "fuzz_passed": False, "committed_scars": [], "revoked_creds": [], "spent_budget": 0, "max_budget": 10, "wal_seqs": [], "details": {}},
    ]
    ok, out = validate_entries(bad_trace)
    if ok:
        print("FAIL: negative self-test unexpectedly passed TLC!")
        return 1
    if "TraceSafety is violated" not in out:
        print(f"FAIL: expected TraceSafety violation, got:\n{out}")
        return 1
    print("PASS: TLA+ trace validator negative control caught tampered REWIND un-revocation via TLC.")
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: validate_trace.py <lifecycle_trace.jsonl | --self-test>", file=sys.stderr)
        return 2
    if sys.argv[1] == "--self-test":
        return run_negative_self_test()
    path = Path(sys.argv[1])
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ok, out = validate_entries(entries)
    if ok:
        print(f"PASS: TLC verified {len(entries)} Rust Organism lifecycle steps refine OrganismLifecycle.tla (0 errors).")
        return 0
    print(f"FAIL: TLC rejected Rust trace ({len(entries)} steps):\n{out}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
