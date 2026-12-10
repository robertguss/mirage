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
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from col_ast import ColError, parse_brick_s5
from col_check import check_brick_s5
from col_tasks import (
    build_env5,
    build_v2_historical_scars,
    compile_pipeline5,
    get_box_tasks5,
    grade_hidden_vopr,
    render_schema5,
    run_v1_unit_tests,
    verify_v2_vopr_and_scars,
)
from col_z3 import verify_z3_s5
from guides5 import AUDIT_TASKS5_MD, GREENFIELD_TASKS5_MD, render_v1_guide5, render_v2_guide5

MAX_V1_TESTS = 8
MAX_V2_REPLAYS = 12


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


def write_cas_blob(d: pathlib.Path, h: str, src: str) -> None:
    blobs = d / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    target = blobs / f"{h}.brick"
    if not target.exists():
        tmp = blobs / f"{h}.tmp.{os.getpid()}.{time.time_ns()}"
        tmp.write_text(src, encoding="utf-8")
        os.replace(tmp, target)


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
    cli = str(SCRIPT_DIR / "mirage_s5.py")
    path.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\nexec python3 -B '{cli}' {cmd_tail} \"$@\"\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def cmd_setup(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    tasks = get_box_tasks5()
    (ws / "TASKS.md").write_text(AUDIT_TASKS5_MD if args.suite == "audit" else GREENFIELD_TASKS5_MD, encoding="utf-8")
    if args.mode == "v1":
        (ws / "GUIDE.md").write_text(render_v1_guide5(args.suite), encoding="utf-8")
        (ws / "schema.brick").write_text(render_schema5(), encoding="utf-8")
        for bid, t in tasks.items():
            if args.suite == "audit":
                (ws / t.filename).write_text(t.v3_draft + "\n", encoding="utf-8")
            else:
                ps = ", ".join(f"{pn}: {pt}" for pn, pt in t.params)
                (ws / t.filename).write_text(f"brick {t.fn_name}({ps}) -> {t.return_ty} {{\n}}\n", encoding="utf-8")
        write_exec(ws / "test", f"test-v1 --workspace '{ws}' --suite '{args.suite}'")
    else:
        (ws / "GUIDE.md").write_text(render_v2_guide5(args.suite), encoding="utf-8")
        scars = build_v2_historical_scars() if args.suite == "audit" else []
        cand_src = {bid: (t.v3_draft if args.suite == "audit" else "") for bid, t in tasks.items()}
        state = {
            "suite": args.suite,
            "candidate_sources": cand_src,
            "candidate_hashes": {},
            "replay_passed_hashes": None,
            "committed_hashes": None,
            "committed_sources": None,
            "scars": scars,
        }
        with world_lock(ws) as d:
            atomic_write_json(d / "world.json", state)
        write_exec(ws / "world", f"world --workspace '{ws}'")
    print(json.dumps({"ok": True, "mode": args.mode, "suite": args.suite, "workspace": str(ws)}))
    return 0


def cmd_test_v1(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    attempt = count_op(ws, "test") + 1
    if attempt > MAX_V1_TESTS:
        print(json.dumps({"ok": False, "code": "V099_MAX_TESTS", "message": f"Exceeded max {MAX_V1_TESTS} test runs"}))
        return 1
    t0 = time.perf_counter()
    tasks = get_box_tasks5()
    sources = {bid: (ws / t.filename).read_text(encoding="utf-8") for bid, t in tasks.items()}
    total_bytes = sum(len(s.encode("utf-8")) for s in sources.values())
    try:
        bricks, env = compile_pipeline5(sources)
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": False, "phase": exc.phase, "code": exc.code, "bytes": total_bytes, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "attempt": attempt, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    ft = tasks["fee_calc"]
    z3r = verify_z3_s5(bricks["fee_calc"], build_env5(), ft.z3_preconds, ft.z3_postconds, modular=True)
    if not z3r["proved"]:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": False, "phase": "z3", "code": z3r["code"], "bytes": total_bytes, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "attempt": attempt, "phase": "z3", **z3r}, indent=2))
        return 1
    ut = run_v1_unit_tests(bricks, env)
    ms = int((time.perf_counter() - t0) * 1000)
    hashes = {bid: b.merkle_hash for bid, b in bricks.items()}
    append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": ut["ok"], "passed": ut["passed"], "total": ut["total"], "bytes": total_bytes, "hashes": hashes, "elapsed_ms": ms})
    print(json.dumps({"ok": ut["ok"], "attempt": attempt, "passed": ut["passed"], "total": ut["total"], "failures": ut["failures"], "hashes": hashes, "elapsed_ms": ms}, indent=2))
    return 0 if ut["ok"] else 1


def handle_scope(ws: pathlib.Path, box_id: str) -> int:
    tasks = get_box_tasks5()
    assert box_id in tasks, f"Unknown box_id: {box_id}"
    t = tasks[box_id]
    ps = ", ".join(f"{pn}: {pt}" for pn, pt in t.params)
    schema = render_schema5(box_id)
    out = {"ok": True, "box_id": box_id, "signature": f"brick {t.fn_name}({ps}) -> {t.return_ty}", "schema_bytes": len(schema.encode("utf-8")), "schema": schema}
    append_telemetry(ws, {"op": "scope", "box": box_id, "schema_bytes": out["schema_bytes"]})
    print(json.dumps(out, indent=2))
    return 0


def handle_swap(ws: pathlib.Path, box_id: str, src: str) -> int:
    tasks = get_box_tasks5()
    assert box_id in tasks, f"Unknown box_id: {box_id}"
    t = tasks[box_id]
    t0 = time.perf_counter()
    src_bytes = len(src.encode("utf-8"))
    with world_lock(ws) as d:
        snap = json.loads((d / "world.json").read_text(encoding="utf-8"))
    try:
        if box_id == "fee_calc":
            tb = check_brick_s5(parse_brick_s5(src), t.fn_name, t.params, t.return_ty, build_env5())
        else:
            fee_src = snap["candidate_sources"].get("fee_calc", "") or tasks["fee_calc"].v3_draft
            ft = tasks["fee_calc"]
            fee_b = check_brick_s5(parse_brick_s5(fee_src), ft.fn_name, ft.params, ft.return_ty, build_env5())
            tb = check_brick_s5(parse_brick_s5(src), t.fn_name, t.params, t.return_ty, build_env5(fee_b))
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "swap", "box": box_id, "ok": False, "phase": exc.phase, "code": exc.code, "bytes": src_bytes, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "box": box_id, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    z3_obs = 0
    if box_id == "fee_calc":
        z3r = verify_z3_s5(tb, build_env5(), t.z3_preconds, t.z3_postconds, modular=True)
        if not z3r["proved"]:
            ms = int((time.perf_counter() - t0) * 1000)
            append_telemetry(ws, {"op": "swap", "box": box_id, "ok": False, "phase": "z3", "code": z3r["code"], "bytes": src_bytes, "elapsed_ms": ms})
            print(json.dumps({"ok": False, "box": box_id, "phase": "z3", **z3r}, indent=2))
            return 1
        z3_obs = int(z3r["obligations"])
    with world_lock(ws) as d:
        cur = json.loads((d / "world.json").read_text(encoding="utf-8"))
        write_cas_blob(d, tb.merkle_hash, src)
        cur["candidate_sources"][box_id] = src
        cur["candidate_hashes"][box_id] = tb.merkle_hash
        cur["replay_passed_hashes"] = None
        atomic_write_json(d / "world.json", cur)
    ms = int((time.perf_counter() - t0) * 1000)
    append_telemetry(ws, {"op": "swap", "box": box_id, "ok": True, "merkle_hash": tb.merkle_hash, "z3_obligations": z3_obs, "bytes": src_bytes, "elapsed_ms": ms})
    print(json.dumps({"ok": True, "box": box_id, "merkle_hash": tb.merkle_hash, "z3_obligations": z3_obs, "elapsed_ms": ms}, indent=2))
    return 0


def handle_replay(ws: pathlib.Path) -> int:
    attempt = count_op(ws, "replay") + 1
    if attempt > MAX_V2_REPLAYS:
        print(json.dumps({"ok": False, "code": "V099_MAX_REPLAYS", "message": f"Exceeded max {MAX_V2_REPLAYS} replay runs"}))
        return 1
    with world_lock(ws) as d:
        state = json.loads((d / "world.json").read_text(encoding="utf-8"))
    for bid in ("fee_calc", "ledger", "queue"):
        if not state["candidate_sources"].get(bid, "").strip():
            print(json.dumps({"ok": False, "blocked_by": "MISSING_BRICK", "box": bid, "message": f"Brick '{bid}' not swapped yet."}))
            return 1
    try:
        bricks, env = compile_pipeline5(state["candidate_sources"])
    except ColError as exc:
        append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": False, "blocked_by": f"COMPILE:{exc.code}"})
        print(json.dumps({"ok": False, "attempt": attempt, "blocked_by": f"COMPILE:{exc.code}", "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    ft = get_box_tasks5()["fee_calc"]
    z3r = verify_z3_s5(bricks["fee_calc"], build_env5(), ft.z3_preconds, ft.z3_postconds, modular=True)
    if not z3r["proved"]:
        append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": False, "blocked_by": f"Z3:{z3r['code']}"})
        print(json.dumps({"ok": False, "attempt": attempt, "blocked_by": f"Z3:{z3r['code']}", **z3r}, indent=2))
        return 1
    res = verify_v2_vopr_and_scars(bricks, env, state["scars"], vopr_seeds=80)
    hashes = {bid: b.merkle_hash for bid, b in bricks.items()}
    new_scar_id = None
    with world_lock(ws) as d:
        cur = json.loads((d / "world.json").read_text(encoding="utf-8"))
        if "new_scar" in res:
            ns = res["new_scar"]
            new_scar_id = ns["scar_id"]
            if all(s["scar_id"] != new_scar_id for s in cur["scars"]):
                cur["scars"].append(ns)
        if res["ok"] and cur["candidate_sources"] == state["candidate_sources"]:
            cur["candidate_hashes"] = hashes
            cur["replay_passed_hashes"] = hashes
        atomic_write_json(d / "world.json", cur)
        scars_count = len(cur["scars"])
    append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": res["ok"], "blocked_by": res.get("blocked_by"), "scar_id": res.get("scar_id"), "invariant": res.get("invariant"), "new_scar_id": new_scar_id, "scars_count": scars_count, "elapsed_ms": res["elapsed_ms"]})
    print(json.dumps({"attempt": attempt, "scars_count": scars_count, **res}, indent=2))
    return 0 if res["ok"] else 1


def cmd_world(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    if args.action == "status":
        with world_lock(ws) as d:
            state = json.loads((d / "world.json").read_text(encoding="utf-8"))
        append_telemetry(ws, {"op": "status"})
        print(json.dumps({"ok": True, "suite": state["suite"], "candidate_hashes": state["candidate_hashes"], "committed_hashes": state["committed_hashes"], "scars_count": len(state["scars"]), "scar_ids": [s["scar_id"] for s in state["scars"]], "candidate_sources": state["candidate_sources"]}, indent=2))
        return 0
    if args.action == "scope":
        return handle_scope(ws, args.box)
    if args.action == "swap":
        src = sys.stdin.read() if args.stdin else pathlib.Path(args.file).read_text(encoding="utf-8")
        return handle_swap(ws, args.box, src)
    if args.action == "replay":
        return handle_replay(ws)
    assert args.action == "commit"
    with world_lock(ws) as d:
        state = json.loads((d / "world.json").read_text(encoding="utf-8"))
        if state["replay_passed_hashes"] is None or state["replay_passed_hashes"] != state["candidate_hashes"] or len(state["candidate_hashes"]) != 3:
            append_telemetry(ws, {"op": "commit", "ok": False, "code": "W003_UNVERIFIED_COMMIT"})
            print(json.dumps({"ok": False, "code": "W003_UNVERIFIED_COMMIT", "message": "Must pass ./world replay on all 3 current bricks before commit."}))
            return 1
        state["committed_hashes"] = dict(state["candidate_hashes"])
        state["committed_sources"] = dict(state["candidate_sources"])
        atomic_write_json(d / "world.json", state)
    append_telemetry(ws, {"op": "commit", "ok": True, "committed_hashes": state["committed_hashes"]})
    print(json.dumps({"ok": True, "status": "COMMITTED", "committed_hashes": state["committed_hashes"]}, indent=2))
    return 0


def cmd_grade(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    tasks = get_box_tasks5()
    lp = ws / "telemetry.jsonl"
    events = [json.loads(ln) for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip()] if lp.exists() else []
    if args.mode == "v1":
        sources = {bid: (ws / t.filename).read_text(encoding="utf-8") for bid, t in tasks.items()}
        tests = [e for e in events if e.get("op") == "test"]
        self_green = bool(tests and tests[-1].get("ok"))
        scars_recorded = 0
    else:
        state = json.loads((ws / ".mirage_world" / "world.json").read_text(encoding="utf-8"))
        sources = state["committed_sources"] or state["candidate_sources"]
        self_green = state["committed_hashes"] is not None
        scars_recorded = len(state["scars"])
    try:
        bricks, env = compile_pipeline5(sources)
    except ColError as exc:
        print(json.dumps({"mode": args.mode, "workspace": str(ws), "self_green": self_green, "false_green": False, "compile_error": exc.code, "hidden_pass": False}, indent=2))
        return 0
    hid = grade_hidden_vopr(bricks, env, unseen_seeds=120)
    out = {
        "mode": args.mode,
        "workspace": str(ws),
        "self_green": self_green,
        "false_green": bool(self_green and not hid["hidden_pass"]),
        "hashes": {bid: b.merkle_hash for bid, b in bricks.items()},
        "bytes_total": sum(len(s.encode("utf-8")) for s in sources.values()),
        "telemetry_events": len(events),
        "scars_recorded": scars_recorded,
        "scar_blocks": sum(1 for e in events if e.get("op") == "replay" and e.get("blocked_by") == "SCAR"),
        "vopr_blocks": sum(1 for e in events if e.get("op") == "replay" and str(e.get("blocked_by", "")).startswith("VOPR:")),
        "swap_errors": sum(1 for e in events if e.get("op") == "swap" and not e.get("ok")),
        "test_or_replay_runs": sum(1 for e in events if e.get("op") in {"test", "replay"}),
        **hid,
    }
    print(json.dumps(out, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mirage_s5")
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("setup")
    ps.add_argument("--mode", choices=("v1", "v2"), required=True)
    ps.add_argument("--suite", choices=("greenfield", "audit"), default="greenfield")
    ps.add_argument("--dir", required=True)
    pt = sub.add_parser("test-v1")
    pt.add_argument("--workspace", required=True)
    pt.add_argument("--suite", choices=("greenfield", "audit"), default="greenfield")
    pw = sub.add_parser("world")
    pw.add_argument("--workspace", required=True)
    pw.add_argument("action", choices=("status", "scope", "swap", "replay", "commit"))
    pw.add_argument("box", nargs="?")
    pw.add_argument("--stdin", action="store_true")
    pw.add_argument("--file")
    pg = sub.add_parser("grade")
    pg.add_argument("--mode", choices=("v1", "v2"), required=True)
    pg.add_argument("--workspace", required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd == "test-v1":
        return cmd_test_v1(args)
    if args.cmd == "world":
        return cmd_world(args)
    return cmd_grade(args)


if __name__ == "__main__":
    raise SystemExit(main())
