#!/usr/bin/env python3
"""Check selected lifecycle and checkpoint properties of Rust JSONL traces with TLC."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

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
    if not isinstance(hmap, dict) or not all(isinstance(v, str) and v for v in hmap.values()):
        raise ValueError("Expected a slot-to-hash map")
    return json.dumps(hmap, sort_keys=True, separators=(",", ":"))


def dependency_evidence(tx: dict, before: dict, after: dict) -> tuple[str, dict]:
    deps = tx["dependencies"]
    names = ("declared_reads", "declared_writes", "read_keys", "write_keys",
             "inferred_reads", "inferred_writes")
    for name in names:
        keys = deps[name]
        if not isinstance(keys, list) or any(not isinstance(k, str) or not k for k in keys):
            raise ValueError(f"Invalid {name}")
    count = tx["arg_count"]
    if type(count) is not int or count < 0:
        raise ValueError("Invalid argument count")
    inputs = deps["state_inputs"]
    if not isinstance(inputs, list) or not isinstance(tx["ok"], bool):
        raise ValueError("Malformed transaction evidence")
    indices = set()
    observed = set()
    inputs_ok = True
    for binding in inputs:
        key, index = binding["key"], binding["index"]
        if not isinstance(key, str) or not key or type(index) is not int or not 0 <= index < count or index in indices:
            raise ValueError("Invalid state input binding")
        indices.add(index)
        observed.add(key)
        inputs_ok &= key in before and before[key] == binding["hash"]
    key = tx["state_key"]
    if key is not None and (not isinstance(key, str) or not key):
        raise ValueError("Invalid state key")
    written = {key} if key is not None and tx["ok"] else set()
    effect = deps["effect_hash"]
    expected = before | {k: effect for k in written}
    effects_ok = expected == after and (effect is not None) == bool(written)
    sets = {name: deps[name] for name in names} | dict(bound=observed, written=written)
    encoded = ", ".join(f"{name} |-> {tla_set([json.dumps(k) for k in values])}"
                        for name, values in sets.items())
    evidence = f"[{encoded}, inputs_ok |-> {str(inputs_ok).upper()}, effects_ok |-> {str(effects_ok).upper()}]"
    reference = dict(tx, reads=observed.union(deps["declared_reads"]),
                     writes=written.union(deps["declared_writes"]), value=effect)
    return evidence, reference


def excision_evidence(history: dict, base: dict, details: dict) -> tuple[list[int], dict, str]:
    # Derive reachability from forward dependency edges, independently of the reported drop set.
    target = details["target_seq"]
    case = history[target]["case_id"]
    if not case:
        raise ValueError("Missing target replay case")
    removed = {target}
    replay = base.copy()
    for seq, tx in history.items():
        if seq == target:
            continue
        touches = tx["writes"] | tx["reads"]
        if any(prior < seq and history[prior]["writes"] & touches for prior in removed):
            removed.add(seq)
        elif tx["state_key"] is not None and tx["value"] is not None:
            replay[tx["state_key"]] = tx["value"]
    scar = details["scar_id"]
    if scar != case and not scar.startswith(case + "_"):
        raise ValueError("Scar does not identify the target replay case")
    return [seq for seq in history if seq in removed], replay, scar


def build_tla_trace_module(entries: list[dict[str, Any]]) -> tuple[str, str]:
    recs: list[str] = []
    history = {}
    base = {}
    previous = {}
    complete = True
    for ev in entries:
        act = ev["action"]
        for key in ("has_prev", "fuzz_passed"):
            if not isinstance(ev[key], bool):
                raise ValueError(f"Expected boolean {key}")
        for key in ("live_state_hash", "disk_state_hash"):
            if not isinstance(ev[key], str) or not ev[key] or ev[key] == "NONE":
                raise ValueError(f"Expected state digest {key}")
        saved = ev["checkpoint_hashes"]
        checkpoint = hash_fingerprint(saved) if saved is not None else "NONE"
        active_fp = hash_fingerprint(ev["active_hashes"])
        cand_fp = hash_fingerprint(ev["candidate_hashes"])
        has_prev = "TRUE" if ev["has_prev"] else "FALSE"
        fuzz_ok = "TRUE" if ev["fuzz_passed"] else "FALSE"
        scars = [str(s) for s in ev["committed_scars"]]
        revoked = [str(c) for c in ev["revoked_creds"]]
        spent = int(ev["spent_budget"])
        max_b = int(ev["max_budget"])
        wal_seqs = [int(x) for x in ev["wal_seqs"]]
        details = ev["details"] or {}
        expected, replay, scar = [], {}, ""
        fields = ev["state_fields"]
        field_map = hash_fingerprint(fields)
        deps = '"NONE"'
        if act in {"INIT", "RESET_STATE", "COMMIT", "REWIND"}:
            history.clear()
            base = fields
            complete = True
        elif act == "SET_STATE":
            if history:
                complete = False
            else:
                base = fields
        elif act == "TX":
            deps, tx = dependency_evidence(details, previous, fields)
            if "seq" in tx:
                seq = tx["seq"]
                if seq <= max(history, default=0):
                    raise ValueError("Out of order WAL entry")
                history[seq] = tx
            elif not history:
                base = fields
            elif tx["writes"]:
                complete = False
        elif act == "EXCISE":
            if not complete:
                raise ValueError("Excision crossed an unrecorded write")
            expected, replay, scar = excision_evidence(history, base, details)
            for seq in expected:
                del history[seq]
        previous = fields
        if act != "EXCISE" and wal_seqs != list(history):
            raise ValueError("WAL differs from observed transactions")
        cred_id = details.get("cred_id")
        cred_tla = tla_str(str(cred_id)) if cred_id is not None else '""'
        dropped = [int(x) for x in details.get("dropped_seqs", [])]
        target_seq = int(details.get("target_seq", 0)) if details.get("target_seq") is not None else 0
        rec = (
            f"[action |-> {tla_str(act)}, "
            f"active |-> {tla_str(active_fp)}, "
            f"live |-> {tla_str(hash_fingerprint(ev['live_hashes']))}, "
            f"mem |-> {tla_str(ev['live_state_hash'])}, "
            f"disk |-> {tla_str(ev['disk_state_hash'])}, "
            f"saved |-> {tla_str(checkpoint)}, "
            f"snap |-> {tla_str(ev['checkpoint_state_hash'] or 'NONE')}, "
            f"version |-> {int(ev['version'])}, seq |-> {int(ev['trace_seq'])}, "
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
            f"expected |-> {tla_int_seq(expected)}, scar |-> {tla_str(scar)}, "
            f"kept |-> {int(details.get('kept_count', 0))}, "
            f"fields |-> {tla_str(field_map)}, deps |-> {deps}, "
            f"replay |-> {tla_str(hash_fingerprint(replay))}, "
            f"dropped |-> {tla_int_seq(dropped)}]"
        )
        recs.append(rec)

    trace_seq = "<<\n  " + ",\n  ".join(recs) + "\n>>"

    tla_src = f"""------------------------ MODULE OrganismTraceRun ------------------------
EXTENDS Integers, Sequences, RecoveryRules

Trace == {trace_seq}
SeqToSet(s) == {{ s[i] : i \\in 1..Len(s) }}
VARIABLE pc
Init == pc = 1
Next == pc' = IF pc < Len(Trace) THEN pc + 1 ELSE pc

LifecycleStep(a,b) ==
    /\\ a.scars \\subseteq b.scars /\\ a.revoked \\subseteq b.revoked
    /\\ a.spent <= b.spent /\\ b.max_b = a.max_b
    /\\ b.seq = (IF b.action = "RESTART" THEN 1 ELSE a.seq + 1)
    /\\ (b.action \\in {{"REWIND", "COMMIT"}} =>
          /\\ b.wal = <<>>
          /\\ b.revoked = a.revoked /\\ b.spent = a.spent)
    /\\ (b.action = "REWIND" => b.scars = a.scars)
    /\\ (b.action = "RESTART" =>
          /\\ b.wal = a.wal /\\ b.scars = a.scars
          /\\ b.revoked = a.revoked /\\ b.spent = a.spent)
    /\\ CASE b.action = "STAGE" -> ~b.fuzz_ok
         [] b.action = "FUZZ_PASS" -> b.fuzz_ok
         [] b.action = "ROLLBACK_DRAFT" ->
              /\\ b.cand = a.active /\\ ~b.fuzz_ok
              /\\ b.scars = a.scars /\\ b.revoked = a.revoked /\\ b.spent = a.spent
         [] b.action = "ADMIT_SCAR" -> ~b.fuzz_ok
         [] b.action = "TX" -> b.cred = "" \\/ b.cred \\notin a.revoked
         [] b.action = "EXCISE" ->
              /\\ b.dropped = b.expected /\\ b.kept = Len(b.wal)
              /\\ b.fields = b.replay /\\ b.scars = a.scars \\cup {{b.scar}}
              /\\ ~b.fuzz_ok /\\ b.revoked = a.revoked /\\ b.spent = a.spent
              /\\ b.target_seq \\in SeqToSet(a.wal)
              /\\ b.target_seq \\notin SeqToSet(b.wal)
              /\\ SeqToSet(b.dropped) \\subseteq SeqToSet(a.wal)
              /\\ b.wal = SelectSeq(a.wal, LAMBDA id : id \\notin SeqToSet(b.dropped))
         [] b.action = "RESET_STATE" -> b.wal = <<>>
         [] OTHER -> b.action \\in {{"COMMIT", "RESTART", "REWIND", "REVOKE", "SET_STATE"}}

DependencyComplete ==
    LET b == Trace[pc] IN
    IF b.action /= "TX" THEN TRUE ELSE
        LET d == b.deps IN
        /\\ d.inputs_ok /\\ d.effects_ok
        /\\ d.read_keys = d.declared_reads \\cup d.bound
        /\\ d.write_keys = d.declared_writes \\cup d.written
        /\\ d.inferred_reads = d.bound \\ d.declared_reads
        /\\ d.inferred_writes = d.written \\ d.declared_writes

LiveAgreement == Consistent(Trace[pc])
CheckpointRestored == pc = 1 \\/ RecoveryStep(Trace[pc-1], Trace[pc])
TraceSafety ==
    LET b == Trace[pc] IN
    /\\ b.spent >= 0 /\\ b.spent <= b.max_b
    /\\ IF pc = 1 THEN b.action = "INIT" /\\ b.seq = 1 /\\ b.wal = <<>>
                  ELSE LifecycleStep(Trace[pc-1], b)
=============================================================================
"""
    cfg_src = """INIT Init
NEXT Next
INVARIANT LiveAgreement
INVARIANT CheckpointRestored
INVARIANT DependencyComplete
INVARIANT TraceSafety
"""
    return tla_src, cfg_src


def validate_entries(entries: list[dict[str, Any]]) -> tuple[bool, str]:
    if not TLA_JAR.exists():
        return False, f"Missing {TLA_JAR}; run specs/tla/check.sh once to fetch tla2tools.jar"
    if not entries:
        return False, "Empty trace"
    try:
        tla_src, cfg_src = build_tla_trace_module(entries)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return False, f"Missing or malformed recovery evidence: {exc}"
    with tempfile.TemporaryDirectory(prefix="mirage_tla_trace_") as td:
        tdir = Path(td)
        tla_path = tdir / "OrganismTraceRun.tla"
        cfg_path = tdir / "OrganismTraceRun.cfg"
        rules = Path(__file__).with_name("RecoveryRules.tla")
        (tdir / rules.name).write_bytes(rules.read_bytes())
        tla_path.write_text(tla_src, encoding="utf-8")
        cfg_path.write_text(cfg_src, encoding="utf-8")
        proc = subprocess.run(
            [
                "java", f"-Djava.io.tmpdir={td}", "-XX:+UseParallelGC", "-cp", str(TLA_JAR),
                "tlc2.TLC", "-workers", "1", "-cleanup", "-config", str(cfg_path), str(tla_path),
            ],
            cwd=td,
            text=True,
            capture_output=True,
        )
        ok = proc.returncode == 0 and "Model checking completed. No error has been found." in proc.stdout
        return ok, proc.stdout + proc.stderr


def run_negative_self_test() -> int:
    old, new = {"a": "h1"}, {"a": "h2"}
    init = dict(action="INIT", active_hashes=old, live_hashes=old, candidate_hashes=old,
                version=1, trace_seq=1, has_prev=False, fuzz_passed=False, committed_scars=[],
                revoked_creds=[], spent_budget=0, max_budget=10, wal_seqs=[], details={},
                live_state_hash="x", disk_state_hash="x", checkpoint_hashes=None,
                checkpoint_state_hash=None, state_fields={})
    stage = dict(init, action="STAGE", trace_seq=2, candidate_hashes=new)
    fuzz = dict(stage, action="FUZZ_PASS", trace_seq=3, fuzz_passed=True)
    commit = dict(fuzz, action="COMMIT", version=2, trace_seq=4, active_hashes=new,
                  live_hashes=new, has_prev=True, checkpoint_hashes=old, checkpoint_state_hash="x")
    update = dict(commit, action="SET_STATE", trace_seq=5, live_state_hash="y", disk_state_hash="y")
    revoke = dict(update, action="REVOKE", trace_seq=6, revoked_creds=["cred_bad"])
    restart = dict(revoke, action="RESTART", trace_seq=1)
    rewind = dict(init, action="REWIND", version=3, trace_seq=2, revoked_creds=["cred_bad"])
    trace = [init, stage, fuzz, commit, update, revoke, restart, rewind]
    fields = {}
    for i, (key, reads) in enumerate([("a", []), ("b", []), ("c", ["a"]), ("d", ["c"])], 1):
        fields = fields | {key: str(i)}
        deps = dict(state_inputs=[dict(key=k, index=0, hash=fields[k]) for k in reads],
                    declared_reads=[], declared_writes=[], read_keys=reads, write_keys=[key],
                    inferred_reads=reads, inferred_writes=[key], effect_hash=fields[key])
        tx = dict(seq=i, case_id=f"case{i}", state_key=key, ok=True, arg_count=1, dependencies=deps)
        trace.append(dict(rewind, action="TX", trace_seq=2+i, details=tx,
                          wal_seqs=list(range(1, i+1)), state_fields=fields))
    drop = dict(target_seq=1, dropped_seqs=[1, 3, 4], kept_count=1, scar_id="case1")
    trace.append(dict(rewind, action="EXCISE", trace_seq=7, details=drop, committed_scars=["case1"],
                      wal_seqs=[2], state_fields={"b": "2"}))
    ok, out = validate_entries(trace)
    if not ok:
        print(out)
        return 1
    def change_dependency(**change):
        tx = trace[10]["details"]
        updated = tx | dict(dependencies=tx["dependencies"] | change)
        return 10, dict(details=updated), "DependencyComplete"

    mutations = [
        change_dependency(read_keys=[]),
        change_dependency(write_keys=[]),
        change_dependency(inferred_reads=[]),
        change_dependency(declared_writes=["outside"]),
        change_dependency(state_inputs=[dict(key="a", index=0, hash="wrong")]),
        change_dependency(effect_hash="wrong"),
        (10, dict(state_fields=trace[10]["state_fields"] | {"hidden": "x"}), "DependencyComplete"),
        (12, dict(committed_scars=[]), "TraceSafety"),
        (12, dict(fuzz_passed=True), "TraceSafety"),
        (12, dict(state_fields={"b": "3"}), "TraceSafety"),
        (12, dict(details=drop | dict(dropped_seqs=[1, 3], kept_count=2), wal_seqs=[2, 4]), "TraceSafety"),
        (12, dict(details=drop | dict(dropped_seqs=[1, 2, 3, 4], kept_count=0),
                  wal_seqs=[], state_fields={}), "TraceSafety"),
        (7, dict(revoked_creds=[]), "TraceSafety"),
        (7, dict(live_hashes=new), "LiveAgreement"),
        (7, dict(trace_seq=3), "TraceSafety"),
        (7, dict(fuzz_passed=True), "CheckpointRestored"),
        (7, dict(live_state_hash="y", disk_state_hash="y"), "CheckpointRestored"),
        (6, dict(checkpoint_state_hash="y"), "CheckpointRestored"),
        (3, dict(checkpoint_hashes=new), "CheckpointRestored"),
        (2, dict(fuzz_passed=False), "TraceSafety"),
    ]
    for index, change, invariant in mutations:
        mutated = trace.copy()
        mutated[index] = trace[index] | change
        ok, out = validate_entries(mutated)
        if ok or f"Invariant {invariant} is violated" not in out:
            print(f"Expected {invariant} for {change}, got {out}")
            return 1
    print(f"PASS: TLC accepted the restart and excision control and rejected {len(mutations)} trace mutations.")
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
        print(f"PASS: TLC checked lifecycle and recovery invariants on {len(entries)} Rust observations.")
        return 0
    print(f"FAIL: TLC rejected Rust trace ({len(entries)} steps):\n{out}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
