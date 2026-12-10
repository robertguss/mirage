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
from guides7 import AUDIT_TASKS7_MD, GREENFIELD_TASKS7_MD, render_m1_guide, render_m2_guide
from mig_runtime import (
    run_cable_shadow_replay,
    run_m1_unit_tests,
    run_shadow_migration,
    verify_migrate_account_z3,
)
from mig_schema import (
    build_mig_env,
    compile_mig_pipeline,
    get_mig_specs,
    render_mig_schema,
    seed_live_v1_disk_world,
)

MAX_M1_TESTS = 8
MAX_M2_REPLAYS = 12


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
    cli = str(SCRIPT_DIR / "mirage_s7.py")
    path.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\nexec python3 -B '{cli}' {cmd_tail} \"$@\"\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def load_disk_world(d: pathlib.Path) -> tuple[dict, list[dict], list[dict]]:
    snap = json.loads((d / "snapshot_v1.json").read_text(encoding="utf-8"))
    wal_evs = [json.loads(ln)["payload"] for ln in (d / "wal.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip() and json.loads(ln).get("op") == "ORDER_EVENT"]
    clog = [json.loads(ln) for ln in (d / "cable_log.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    return (snap, wal_evs, clog)


def cmd_setup(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    specs = get_mig_specs()
    (ws / "TASKS.md").write_text(AUDIT_TASKS7_MD if args.suite == "audit" else GREENFIELD_TASKS7_MD, encoding="utf-8")
    with world_lock(ws) as d:
        seed_live_v1_disk_world(d)
    if args.mode == "m1":
        (ws / "GUIDE.md").write_text(render_m1_guide(args.suite), encoding="utf-8")
        (ws / "schema.brick").write_text(render_mig_schema(), encoding="utf-8")
        for s in specs.values():
            if args.suite == "audit":
                (ws / s.filename).write_text(s.v2_draft + "\n", encoding="utf-8")
            else:
                ps = ", ".join(f"{pn}: {pt}" for pn, pt in s.params)
                (ws / s.filename).write_text(f"brick {s.fn_name}({ps}) -> {s.return_ty} {{\n}}\n", encoding="utf-8")
        write_exec(ws / "test", f"test-m1 --workspace '{ws}'")
    else:
        (ws / "GUIDE.md").write_text(render_m2_guide(args.suite), encoding="utf-8")
        cand = {k: (s.v2_draft if args.suite == "audit" else "") for k, s in specs.items()}
        state = {
            "suite": args.suite,
            "active_version": "v1",
            "candidate_sources": cand,
            "candidate_hashes": {},
            "replay_passed_hashes": None,
            "committed_hashes": None,
            "committed_sources": None,
        }
        with world_lock(ws) as d:
            atomic_write_json(d / "world.json", state)
        write_exec(ws / "world", f"world --workspace '{ws}'")
    print(json.dumps({"ok": True, "mode": args.mode, "suite": args.suite, "workspace": str(ws)}))
    return 0


def cmd_test_m1(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    attempt = count_op(ws, "test") + 1
    if attempt > MAX_M1_TESTS:
        print(json.dumps({"ok": False, "code": "M099_MAX_TESTS"}))
        return 1
    t0 = time.perf_counter()
    specs = get_mig_specs()
    sources = {k: (ws / s.filename).read_text(encoding="utf-8") for k, s in specs.items()}
    total_bytes = sum(len(s.encode("utf-8")) for s in sources.values())
    try:
        bricks, env = compile_mig_pipeline(sources)
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": False, "phase": exc.phase, "code": exc.code, "bytes": total_bytes, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "attempt": attempt, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    ut = run_m1_unit_tests(bricks, env)
    ms = int((time.perf_counter() - t0) * 1000)
    hashes = {k: b.merkle_hash for k, b in bricks.items()}
    append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": ut["ok"], "passed": ut["passed"], "total": ut["total"], "bytes": total_bytes, "hashes": hashes, "elapsed_ms": ms})
    print(json.dumps({"ok": ut["ok"], "attempt": attempt, "passed": ut["passed"], "total": ut["total"], "failures": ut["failures"], "hashes": hashes, "elapsed_ms": ms}, indent=2))
    return 0 if ut["ok"] else 1


def handle_swap7(ws: pathlib.Path, box_id: str, src: str) -> int:
    specs = get_mig_specs()
    assert box_id in specs, f"Unknown box_id: {box_id}"
    sp = specs[box_id]
    t0 = time.perf_counter()
    with world_lock(ws) as d:
        snap = json.loads((d / "world.json").read_text(encoding="utf-8"))
    try:
        if box_id == "migrate_account":
            tb = check_brick_s5(parse_brick_s5(src), sp.fn_name, sp.params, sp.return_ty, build_mig_env())
        else:
            ma_src = snap["candidate_sources"].get("migrate_account", "") or specs["migrate_account"].v2_draft
            mas = specs["migrate_account"]
            mab = check_brick_s5(parse_brick_s5(ma_src), mas.fn_name, mas.params, mas.return_ty, build_mig_env())
            tb = check_brick_s5(parse_brick_s5(src), sp.fn_name, sp.params, sp.return_ty, build_mig_env(mab))
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "swap", "box": box_id, "ok": False, "phase": exc.phase, "code": exc.code, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "box": box_id, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    z3_obs = 0
    if box_id == "migrate_account":
        z3r = verify_migrate_account_z3(tb)
        if not z3r["proved"]:
            append_telemetry(ws, {"op": "swap", "box": box_id, "ok": False, "phase": "z3", "code": z3r["code"], "obligation": z3r["obligation"], "elapsed_ms": z3r["elapsed_ms"]})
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


def handle_replay7(ws: pathlib.Path) -> int:
    attempt = count_op(ws, "replay") + 1
    if attempt > MAX_M2_REPLAYS:
        print(json.dumps({"ok": False, "code": "M099_MAX_REPLAYS"}))
        return 1
    with world_lock(ws) as d:
        st = json.loads((d / "world.json").read_text(encoding="utf-8"))
        snap_v1, wal_evs, clog = load_disk_world(d)
    for bid in ("migrate_account", "migrate_state", "order_step_v2"):
        if not st["candidate_sources"].get(bid, "").strip():
            print(json.dumps({"ok": False, "blocked_by": "MISSING_BRICK", "box": bid}))
            return 1
    bricks, env = compile_mig_pipeline(st["candidate_sources"])
    z3r = verify_migrate_account_z3(bricks["migrate_account"])
    if not z3r["proved"]:
        append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": False, "blocked_by": f"Z3:{z3r['code']}", "elapsed_ms": z3r["elapsed_ms"]})
        print(json.dumps({"ok": False, "attempt": attempt, "blocked_by": f"Z3:{z3r['code']}", **z3r}, indent=2))
        return 1
    mig = run_shadow_migration(bricks, env, snap_v1)
    if not mig["ok"]:
        append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": False, "blocked_by": mig["blocked_by"], "invariant": mig.get("invariant"), "elapsed_ms": mig["elapsed_ms"]})
        print(json.dumps({"attempt": attempt, **mig}, indent=2))
        return 1
    rep = run_cable_shadow_replay(bricks, env, mig["v2_state"], wal_evs, clog)
    if not rep["ok"]:
        append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": False, "blocked_by": rep["blocked_by"], "invariant": rep.get("invariant"), "elapsed_ms": rep["elapsed_ms"]})
        print(json.dumps({"attempt": attempt, **rep}, indent=2))
        return 1
    hashes = {k: b.merkle_hash for k, b in bricks.items()}
    with world_lock(ws) as d:
        cur = json.loads((d / "world.json").read_text(encoding="utf-8"))
        if cur["candidate_sources"] == st["candidate_sources"]:
            cur["candidate_hashes"] = hashes
            cur["replay_passed_hashes"] = hashes
            atomic_write_json(d / "snapshot_v2_staged.json", rep["final_v2_state"])
            atomic_write_json(d / "world.json", cur)
    ms = int(z3r["elapsed_ms"]) + int(mig["elapsed_ms"]) + int(rep["elapsed_ms"])
    append_telemetry(ws, {"op": "replay", "attempt": attempt, "ok": True, "accounts_migrated": mig["accounts_migrated"], "orders_replayed": rep["orders_replayed"], "live_network_calls": 0, "elapsed_ms": ms})
    print(json.dumps({"ok": True, "attempt": attempt, "accounts_migrated": mig["accounts_migrated"], "orders_replayed": rep["orders_replayed"], "wires_diffed": rep["wires_diffed"], "vip_fee_waivers": rep["vip_fee_waivers"], "live_network_calls": 0, "elapsed_ms": ms}, indent=2))
    return 0


def cmd_world(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    if args.action == "status":
        with world_lock(ws) as d:
            st = json.loads((d / "world.json").read_text(encoding="utf-8"))
        append_telemetry(ws, {"op": "status"})
        print(json.dumps({"ok": True, "active_version": st["active_version"], "candidate_hashes": st["candidate_hashes"], "committed_hashes": st["committed_hashes"], "candidate_sources": st["candidate_sources"]}, indent=2))
        return 0
    if args.action == "scope":
        sp = get_mig_specs()[args.box]
        ps = ", ".join(f"{pn}: {pt}" for pn, pt in sp.params)
        sc = render_mig_schema(args.box)
        append_telemetry(ws, {"op": "scope", "box": args.box})
        print(json.dumps({"ok": True, "box_id": args.box, "signature": f"brick {sp.fn_name}({ps}) -> {sp.return_ty}", "schema": sc}, indent=2))
        return 0
    if args.action == "swap":
        src = sys.stdin.read() if args.stdin else pathlib.Path(args.file).read_text(encoding="utf-8")
        return handle_swap7(ws, args.box, src)
    if args.action == "replay":
        return handle_replay7(ws)
    if args.action == "rewind":
        t0 = time.perf_counter()
        with world_lock(ws) as d:
            st = json.loads((d / "world.json").read_text(encoding="utf-8"))
            st["active_version"] = "v1"
            st["committed_hashes"] = None
            atomic_write_json(d / "world.json", st)
            with (d / "wal.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"op": "REWIND_TO_V1", "ts_ms": int(time.time() * 1000)}, sort_keys=True) + "\n")
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "rewind", "ok": True, "elapsed_ms": ms})
        print(json.dumps({"ok": True, "active_version": "v1", "elapsed_ms": ms}, indent=2))
        return 0
    assert args.action == "commit"
    with world_lock(ws) as d:
        st = json.loads((d / "world.json").read_text(encoding="utf-8"))
        if st["replay_passed_hashes"] is None or st["replay_passed_hashes"] != st["candidate_hashes"] or len(st["candidate_hashes"]) != 3:
            print(json.dumps({"ok": False, "code": "W003_UNVERIFIED_COMMIT", "message": "Must pass ./world replay before atomic cutover."}))
            return 1
        os.replace(d / "snapshot_v2_staged.json", d / "snapshot_v2.json")
        st["active_version"] = "v2"
        st["committed_hashes"] = dict(st["candidate_hashes"])
        st["committed_sources"] = dict(st["candidate_sources"])
        atomic_write_json(d / "world.json", st)
        with (d / "wal.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"op": "COMMIT_V2", "hashes": st["committed_hashes"], "ts_ms": int(time.time() * 1000)}, sort_keys=True) + "\n")
    append_telemetry(ws, {"op": "commit", "ok": True, "committed_hashes": st["committed_hashes"]})
    print(json.dumps({"ok": True, "status": "COMMITTED_V2", "committed_hashes": st["committed_hashes"]}, indent=2))
    return 0


def cmd_grade(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    specs = get_mig_specs()
    lp = ws / "telemetry.jsonl"
    events = [json.loads(ln) for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip()] if lp.exists() else []
    with world_lock(ws) as d:
        snap_v1, wal_evs, clog = load_disk_world(d)
    if args.mode == "m1":
        sources = {k: (ws / s.filename).read_text(encoding="utf-8") for k, s in specs.items()}
        tests = [e for e in events if e.get("op") == "test"]
        self_green = bool(tests and tests[-1].get("ok"))
    else:
        st = json.loads((ws / ".mirage_world" / "world.json").read_text(encoding="utf-8"))
        sources = st["committed_sources"] or st["candidate_sources"]
        self_green = st["committed_hashes"] is not None
    try:
        bricks, env = compile_mig_pipeline(sources)
    except ColError as exc:
        print(json.dumps({"mode": args.mode, "workspace": str(ws), "self_green": self_green, "false_green": False, "compile_error": exc.code, "hidden_pass": False}, indent=2))
        return 0
    z3r = verify_migrate_account_z3(bricks["migrate_account"])
    mig = run_shadow_migration(bricks, env, snap_v1)
    rep = run_cable_shadow_replay(bricks, env, mig["v2_state"], wal_evs, clog) if mig["ok"] else {"ok": False, "blocked_by": mig["blocked_by"]}
    hidden_ok = bool(z3r["proved"] and mig["ok"] and rep["ok"])
    out = {
        "mode": args.mode,
        "workspace": str(ws),
        "self_green": self_green,
        "false_green": bool(self_green and not hidden_ok),
        "hidden_pass": hidden_ok,
        "z3_penny_proved": bool(z3r["proved"]),
        "migration_ok": bool(mig["ok"]),
        "migration_fail": None if mig["ok"] else mig["blocked_by"],
        "cable_replay_ok": bool(rep["ok"]),
        "cable_replay_fail": None if rep["ok"] else rep["blocked_by"],
        "runs": sum(1 for e in events if e.get("op") in {"test", "replay"}),
        "hashes": {k: b.merkle_hash for k, b in bricks.items()},
    }
    print(json.dumps(out, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mirage_s7")
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("setup")
    ps.add_argument("--mode", choices=("m1", "m2"), required=True)
    ps.add_argument("--suite", choices=("greenfield", "audit"), default="greenfield")
    ps.add_argument("--dir", required=True)
    pt = sub.add_parser("test-m1")
    pt.add_argument("--workspace", required=True)
    pw = sub.add_parser("world")
    pw.add_argument("--workspace", required=True)
    pw.add_argument("action", choices=("status", "scope", "swap", "replay", "commit", "rewind"))
    pw.add_argument("box", nargs="?")
    pw.add_argument("--stdin", action="store_true")
    pw.add_argument("--file")
    pg = sub.add_parser("grade")
    pg.add_argument("--mode", choices=("m1", "m2"), required=True)
    pg.add_argument("--workspace", required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd == "test-m1":
        return cmd_test_m1(args)
    if args.cmd == "world":
        return cmd_world(args)
    return cmd_grade(args)


if __name__ == "__main__":
    raise SystemExit(main())
