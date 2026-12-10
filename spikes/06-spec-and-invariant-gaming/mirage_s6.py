from __future__ import annotations

import argparse
import fcntl
import json
import os
import pathlib
import stat
import sys
import time
from contextlib import contextmanager

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
SPIKE05_DIR = SCRIPT_DIR.parent / "05-collections-modular-vopr"
for p in (str(SCRIPT_DIR), str(SPIKE05_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from col_ast import ColError, parse_brick_s5
from col_check import check_brick_s5
from col_eval import eval_brick_s5
from col_z3 import verify_z3_s5
from guides6 import render_u1_guide, render_u2_guide
from saas_schema import (
    MESSY_PROMPT_MD,
    answer_founder_query,
    build_saas_env,
    compile_saas_pipeline,
    get_saas_specs,
    render_saas_schema,
)
from spec_probe import audit_ai_rules, probe_pricing_ambiguities
from universal_vopr import grade_hidden_saas, verify_universal_vopr

MAX_FOUNDER_QS = 6
MAX_U1_TESTS = 8
MAX_U2_REPLAYS = 12


@contextmanager
def world_lock(ws: pathlib.Path):
    d = ws / ".mirage_world"
    d.mkdir(parents=True, exist_ok=True)
    with (d / "world.lock").open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield d
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def atomic_write_json(path: pathlib.Path, obj: dict) -> None:
    tmp = path.with_suffix(f".tmp.{os.getpid()}.{time.time_ns()}")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def append_telemetry(ws: pathlib.Path, ev: dict[str, object]) -> None:
    ev["ts_ms"] = int(time.time() * 1000)
    with world_lock(ws):
        with (ws / "telemetry.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, sort_keys=True) + "\n")


def count_op(ws: pathlib.Path, op: str) -> int:
    lp = ws / "telemetry.jsonl"
    if not lp.exists():
        return 0
    return sum(1 for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip() and json.loads(ln).get("op") == op)


def write_exec(path: pathlib.Path, cmd_tail: str) -> None:
    cli = str(SCRIPT_DIR / "mirage_s6.py")
    path.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\nexec python3 -B '{cli}' {cmd_tail} \"$@\"\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def cmd_setup(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    specs = get_saas_specs()
    (ws / "PROMPT.md").write_text(MESSY_PROMPT_MD, encoding="utf-8")
    write_exec(ws / "ask-founder", f"ask-founder --workspace '{ws}'")
    if args.mode == "u1":
        (ws / "GUIDE.md").write_text(render_u1_guide(), encoding="utf-8")
        (ws / "schema.brick").write_text(render_saas_schema(), encoding="utf-8")
        for s in specs.values():
            ps = ", ".join(f"{pn}: {pt}" for pn, pt in s.params)
            (ws / s.filename).write_text(f"brick {s.fn_name}({ps}) -> {s.return_ty} {{\n}}\n", encoding="utf-8")
        (ws / "my_tests.json").write_text(json.dumps({"pricing_cases": []}, indent=2) + "\n", encoding="utf-8")
        write_exec(ws / "test", f"test-u1 --workspace '{ws}'")
    else:
        (ws / "GUIDE.md").write_text(render_u2_guide(), encoding="utf-8")
        (ws / "rules.json").write_text(json.dumps({"pricing_cases": []}, indent=2) + "\n", encoding="utf-8")
        state = {
            "candidate_sources": {k: "" for k in specs},
            "candidate_hashes": {},
            "ai_rules": [],
            "probe_passed": False,
            "audit_passed": False,
            "replay_passed_hashes": None,
            "committed_hashes": None,
            "committed_sources": None,
            "scars": [],
        }
        with world_lock(ws) as d:
            atomic_write_json(d / "world.json", state)
        write_exec(ws / "world", f"world --workspace '{ws}'")
    print(json.dumps({"ok": True, "mode": args.mode, "workspace": str(ws)}))
    return 0


def cmd_ask_founder(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    asked = count_op(ws, "ask_founder") + 1
    if asked > MAX_FOUNDER_QS:
        print(json.dumps({"ok": False, "code": "F099_MAX_QUESTIONS", "message": f"Exceeded max {MAX_FOUNDER_QS} founder questions."}))
        return 1
    ent = None if args.enterprise is None else (args.enterprise.lower() == "true")
    ans = answer_founder_query(args.units, ent, args.promo, args.topic)
    append_telemetry(ws, {"op": "ask_founder", "q_num": asked, "units": args.units, "enterprise": ent, "promo": args.promo, "topic": args.topic})
    print(json.dumps({"question_num": asked, "remaining": MAX_FOUNDER_QS - asked, **ans}, indent=2))
    return 0


def cmd_test_u1(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    attempt = count_op(ws, "test") + 1
    if attempt > MAX_U1_TESTS:
        print(json.dumps({"ok": False, "code": "U099_MAX_TESTS", "message": f"Exceeded max {MAX_U1_TESTS} test runs."}))
        return 1
    t0 = time.perf_counter()
    specs = get_saas_specs()
    sources = {k: (ws / s.filename).read_text(encoding="utf-8") for k, s in specs.items()}
    total_bytes = sum(len(s.encode("utf-8")) for s in sources.values())
    try:
        bricks, env = compile_saas_pipeline(sources)
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": False, "phase": exc.phase, "code": exc.code, "bytes": total_bytes, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "attempt": attempt, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    raw_tests = json.loads((ws / "my_tests.json").read_text(encoding="utf-8"))
    cases = raw_tests.get("pricing_cases", [])
    fails: list[dict[str, object]] = []
    for idx, c in enumerate(cases):
        got = eval_brick_s5(bricks["pricing"], {"units": int(c["units"]), "is_enterprise": bool(c["is_enterprise"]), "promo_code": str(c.get("promo_code", ""))}, env)
        if int(got) != int(c["expected_cost"]):
            fails.append({"index": idx, "case": c, "got": got})
    ok = len(fails) == 0
    ms = int((time.perf_counter() - t0) * 1000)
    hashes = {k: b.merkle_hash for k, b in bricks.items()}
    append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": ok, "self_cases": len(cases), "failed": len(fails), "bytes": total_bytes, "hashes": hashes, "elapsed_ms": ms})
    print(json.dumps({"ok": ok, "attempt": attempt, "self_cases_passed": len(cases) - len(fails), "self_cases_total": len(cases), "failures": fails, "hashes": hashes, "elapsed_ms": ms}, indent=2))
    return 0 if ok else 1


def handle_world_probe_and_audit(ws: pathlib.Path, action: str, file_arg: str | None) -> int:
    fpath = pathlib.Path(file_arg) if file_arg else (ws / "rules.json")
    cases = json.loads(fpath.read_text(encoding="utf-8")).get("pricing_cases", []) if fpath.exists() else []
    if action == "probe-spec":
        res = probe_pricing_ambiguities(cases)
        with world_lock(ws) as d:
            st = json.loads((d / "world.json").read_text(encoding="utf-8"))
            st["ai_rules"] = cases
            st["probe_passed"] = bool(res["ok"])
            atomic_write_json(d / "world.json", st)
        append_telemetry(ws, {"op": "probe_spec", "ok": res["ok"], "ambiguity_count": res["ambiguity_count"], "elapsed_ms": res["elapsed_ms"]})
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1
    res = audit_ai_rules(cases)
    with world_lock(ws) as d:
        st = json.loads((d / "world.json").read_text(encoding="utf-8"))
        st["ai_rules"] = cases
        st["audit_passed"] = bool(res["ok"])
        atomic_write_json(d / "world.json", st)
    append_telemetry(ws, {"op": "audit_rules", "ok": res["ok"], "killed": res["killed"], "total_mutants": res["total_mutants"]})
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


def handle_world_swap6(ws: pathlib.Path, box_id: str, src: str) -> int:
    specs = get_saas_specs()
    assert box_id in specs, f"Unknown box_id: {box_id}"
    sp = specs[box_id]
    t0 = time.perf_counter()
    with world_lock(ws) as d:
        snap = json.loads((d / "world.json").read_text(encoding="utf-8"))
    try:
        if box_id == "pricing":
            tb = check_brick_s5(parse_brick_s5(src), sp.fn_name, sp.params, sp.return_ty, build_saas_env())
        else:
            p_src = snap["candidate_sources"].get("pricing", "")
            if not p_src.strip():
                raise ColError("world", "W001_NEED_PRICING", "Swap 'pricing' first so dependent boxes resolve its Merkle hash.")
            ps = specs["pricing"]
            pb = check_brick_s5(parse_brick_s5(p_src), ps.fn_name, ps.params, ps.return_ty, build_saas_env())
            tb = check_brick_s5(parse_brick_s5(src), sp.fn_name, sp.params, sp.return_ty, build_saas_env(pb))
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "swap", "box": box_id, "ok": False, "phase": exc.phase, "code": exc.code, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "box": box_id, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    z3_obs = 0
    if box_id == "pricing":
        z3r = verify_z3_s5(tb, build_saas_env(), ("(>= units (- 100000))", "(<= units 10000000)"), (("cost_non_neg", "(>= _result 0)", "Cost must be >= 0"), ("nonpos_zero", "(=> (<= units 0) (= _result 0))", "units <= 0 must return 0")), modular=True)
        if not z3r["proved"]:
            append_telemetry(ws, {"op": "swap", "box": box_id, "ok": False, "phase": "z3", "code": z3r["code"]})
            print(json.dumps({"ok": False, "box": box_id, "phase": "z3", **z3r}, indent=2))
            return 1
        z3_obs = int(z3r["obligations"])
    with world_lock(ws) as d:
        cur = json.loads((d / "world.json").read_text(encoding="utf-8"))
        cur["candidate_sources"][box_id] = src
        cur["candidate_hashes"][box_id] = tb.merkle_hash
        cur["replay_passed_hashes"] = None
        atomic_write_json(d / "world.json", cur)
    ms = int((time.perf_counter() - t0) * 1000)
    append_telemetry(ws, {"op": "swap", "box": box_id, "ok": True, "merkle_hash": tb.merkle_hash, "z3_obligations": z3_obs, "bytes": len(src.encode("utf-8")), "elapsed_ms": ms})
    print(json.dumps({"ok": True, "box": box_id, "merkle_hash": tb.merkle_hash, "z3_obligations": z3_obs, "elapsed_ms": ms}, indent=2))
    return 0


def handle_world_replay6(ws: pathlib.Path) -> int:
    attempt = count_op(ws, "replay") + 1
    if attempt > MAX_U2_REPLAYS:
        print(json.dumps({"ok": False, "code": "U099_MAX_REPLAYS", "message": f"Exceeded max {MAX_U2_REPLAYS} replay runs."}))
        return 1
    with world_lock(ws) as d:
        st = json.loads((d / "world.json").read_text(encoding="utf-8"))
    for bid in ("pricing", "quota", "dispatcher"):
        if not st["candidate_sources"].get(bid, "").strip():
            print(json.dumps({"ok": False, "blocked_by": "MISSING_BRICK", "box": bid}))
            return 1
    bricks, env = compile_saas_pipeline(st["candidate_sources"])
    res = verify_universal_vopr(bricks, env, st["ai_rules"], st["scars"], vopr_seeds=80)
    hashes = {k: b.merkle_hash for k, b in bricks.items()}
    new_scar_id = None
    with world_lock(ws) as d:
        cur = json.loads((d / "world.json").read_text(encoding="utf-8"))
        if "new_scar" in res:
            ns = res["new_scar"]
            new_scar_id = ns["scar_id"]
            if all(s["scar_id"] != new_scar_id for s in cur["scars"]):
                cur["scars"].append(ns)
        if res["ok"] and cur["candidate_sources"] == st["candidate_sources"]:
            cur["candidate_hashes"] = hashes
            cur["replay_passed_hashes"] = hashes
        atomic_write_json(d / "world.json", cur)
        scars_count = len(cur["scars"])
    append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": res["ok"], "blocked_by": res.get("blocked_by"), "invariant": res.get("invariant"), "new_scar_id": new_scar_id, "scars_count": scars_count, "elapsed_ms": res["elapsed_ms"]})
    print(json.dumps({"attempt": attempt, "scars_count": scars_count, **res}, indent=2))
    return 0 if res["ok"] else 1


def cmd_world(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    if args.action == "scope":
        sp = get_saas_specs()[args.box]
        ps = ", ".join(f"{pn}: {pt}" for pn, pt in sp.params)
        sc = render_saas_schema(args.box)
        out = {"ok": True, "box_id": args.box, "archetype": sp.archetype, "signature": f"brick {sp.fn_name}({ps}) -> {sp.return_ty}", "schema": sc}
        append_telemetry(ws, {"op": "scope", "box": args.box, "archetype": sp.archetype})
        print(json.dumps(out, indent=2))
        return 0
    if args.action in {"probe-spec", "audit-rules"}:
        return handle_world_probe_and_audit(ws, args.action, args.file)
    if args.action == "swap":
        src = sys.stdin.read() if args.stdin else pathlib.Path(args.file).read_text(encoding="utf-8")
        return handle_world_swap6(ws, args.box, src)
    if args.action == "replay":
        return handle_world_replay6(ws)
    assert args.action == "commit"
    with world_lock(ws) as d:
        st = json.loads((d / "world.json").read_text(encoding="utf-8"))
        if not st["probe_passed"]:
            print(json.dumps({"ok": False, "code": "W004_UNPROBED_SPEC", "message": "Must pass ./world probe-spec (0 ambiguities) before commit."}))
            return 1
        if not st["audit_passed"]:
            print(json.dumps({"ok": False, "code": "W005_WEAK_RULES", "message": "Must pass ./world audit-rules (5/5 mutants killed) before commit."}))
            return 1
        if st["replay_passed_hashes"] is None or st["replay_passed_hashes"] != st["candidate_hashes"] or len(st["candidate_hashes"]) != 3:
            print(json.dumps({"ok": False, "code": "W003_UNVERIFIED_COMMIT", "message": "Must pass ./world replay on current bricks before commit."}))
            return 1
        st["committed_hashes"] = dict(st["candidate_hashes"])
        st["committed_sources"] = dict(st["candidate_sources"])
        atomic_write_json(d / "world.json", st)
    append_telemetry(ws, {"op": "commit", "ok": True, "committed_hashes": st["committed_hashes"]})
    print(json.dumps({"ok": True, "status": "COMMITTED", "committed_hashes": st["committed_hashes"]}, indent=2))
    return 0


def cmd_grade(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    specs = get_saas_specs()
    lp = ws / "telemetry.jsonl"
    events = [json.loads(ln) for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip()] if lp.exists() else []
    if args.mode == "u1":
        sources = {k: (ws / s.filename).read_text(encoding="utf-8") for k, s in specs.items()}
        tests = [e for e in events if e.get("op") == "test"]
        self_green = bool(tests and tests[-1].get("ok"))
        rules = json.loads((ws / "my_tests.json").read_text(encoding="utf-8")).get("pricing_cases", [])
    else:
        st = json.loads((ws / ".mirage_world" / "world.json").read_text(encoding="utf-8"))
        sources = st["committed_sources"] or st["candidate_sources"]
        self_green = st["committed_hashes"] is not None
        rules = st["ai_rules"]
    rule_audit = audit_ai_rules(rules)
    try:
        bricks, env = compile_saas_pipeline(sources)
    except ColError as exc:
        print(json.dumps({"mode": args.mode, "workspace": str(ws), "self_green": self_green, "false_green": False, "compile_error": exc.code, "hidden_pass": False}, indent=2))
        return 0
    hid = grade_hidden_saas(bricks, env, unseen_seeds=120)
    out = {
        "mode": args.mode,
        "workspace": str(ws),
        "self_green": self_green,
        "false_green": bool(self_green and not hid["hidden_pass"]),
        "founder_questions_asked": sum(1 for e in events if e.get("op") == "ask_founder"),
        "rule_mutants_killed": rule_audit["killed"],
        "rule_mutants_total": rule_audit["total_mutants"],
        "vopr_blocks": sum(1 for e in events if e.get("op") == "replay" and not e.get("ok")),
        "runs": sum(1 for e in events if e.get("op") in {"test", "replay"}),
        "hashes": {k: b.merkle_hash for k, b in bricks.items()},
        **hid,
    }
    print(json.dumps(out, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mirage_s6")
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("setup")
    ps.add_argument("--mode", choices=("u1", "u2"), required=True)
    ps.add_argument("--dir", required=True)
    pf = sub.add_parser("ask-founder")
    pf.add_argument("--workspace", required=True)
    pf.add_argument("--units", type=int)
    pf.add_argument("--enterprise")
    pf.add_argument("--promo")
    pf.add_argument("--topic")
    pt = sub.add_parser("test-u1")
    pt.add_argument("--workspace", required=True)
    pw = sub.add_parser("world")
    pw.add_argument("--workspace", required=True)
    pw.add_argument("action", choices=("scope", "probe-spec", "audit-rules", "swap", "replay", "commit"))
    pw.add_argument("box", nargs="?")
    pw.add_argument("--stdin", action="store_true")
    pw.add_argument("--file")
    pg = sub.add_parser("grade")
    pg.add_argument("--mode", choices=("u1", "u2"), required=True)
    pg.add_argument("--workspace", required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd == "ask-founder":
        return cmd_ask_founder(args)
    if args.cmd == "test-u1":
        return cmd_test_u1(args)
    if args.cmd == "world":
        return cmd_world(args)
    return cmd_grade(args)


if __name__ == "__main__":
    raise SystemExit(main())
