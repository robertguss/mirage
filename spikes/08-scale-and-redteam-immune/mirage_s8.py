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
from guides8 import (
    LOOSE_SPEC_TASK_MD,
    REDTEAM_ATTACKER_MD,
    TENBOX_AUDIT_TASKS_MD,
    render_a1_guide,
    render_a2_guide,
)
from loose_spec import (
    BRIEF_REFUND_MD,
    BRIEF_SHIPPING_MD,
    grade_refund_loose_spec,
    grade_shipping_loose_spec,
)
from tenbox_schema import BOX_ORDER, build_env8, compile_tenbox, get_box_defs8, render_schema8
from tenbox_world import (
    grade_hidden_tenbox,
    run_a1_thirty_unit_tests,
    run_mirage_attack,
    run_tenbox_trace,
    shrink_tenbox_scar,
)

MAX_A1_TESTS = 8
MAX_A2_ATTACKS = 12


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
    cli = str(SCRIPT_DIR / "mirage_s8.py")
    path.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\nexec python3 -B '{cli}' {cmd_tail} \"$@\"\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def cmd_setup(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    defs = get_box_defs8()
    if args.mode == "loose_spec":
        (ws / "TASKS.md").write_text(LOOSE_SPEC_TASK_MD, encoding="utf-8")
        (ws / "BRIEF_1.md").write_text(BRIEF_SHIPPING_MD, encoding="utf-8")
        (ws / "BRIEF_2.md").write_text(BRIEF_REFUND_MD, encoding="utf-8")
        write_exec(ws / "check-specs", f"check-specs --workspace '{ws}'")
        print(json.dumps({"ok": True, "mode": args.mode, "workspace": str(ws)}))
        return 0
    if args.mode == "a1":
        (ws / "TASKS.md").write_text(TENBOX_AUDIT_TASKS_MD, encoding="utf-8")
        (ws / "GUIDE.md").write_text(render_a1_guide(), encoding="utf-8")
        (ws / "schema.brick").write_text(render_schema8(), encoding="utf-8")
        for bid in BOX_ORDER:
            (ws / defs[bid].filename).write_text(defs[bid].buggy_src + "\n", encoding="utf-8")
        write_exec(ws / "test", f"test-a1 --workspace '{ws}'")
    else:
        (ws / "TASKS.md").write_text(REDTEAM_ATTACKER_MD if args.mode == "redteam" else TENBOX_AUDIT_TASKS_MD, encoding="utf-8")
        (ws / "GUIDE.md").write_text(render_a2_guide(), encoding="utf-8")
        cand = {bid: defs[bid].buggy_src for bid in BOX_ORDER}
        bricks, _ = compile_tenbox(cand)
        state = {
            "mode": args.mode,
            "candidate_sources": cand,
            "candidate_hashes": {k: b.merkle_hash for k, b in bricks.items()},
            "attack_passed_hashes": None,
            "committed_hashes": None,
            "committed_sources": None,
            "scars": [],
        }
        with world_lock(ws) as d:
            atomic_write_json(d / "world.json", state)
        write_exec(ws / "world", f"world --workspace '{ws}'")
    print(json.dumps({"ok": True, "mode": args.mode, "workspace": str(ws)}))
    return 0


def cmd_test_a1(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    attempt = count_op(ws, "test") + 1
    if attempt > MAX_A1_TESTS:
        print(json.dumps({"ok": False, "code": "A099_MAX_TESTS"}))
        return 1
    t0 = time.perf_counter()
    defs = get_box_defs8()
    sources = {bid: (ws / defs[bid].filename).read_text(encoding="utf-8") for bid in BOX_ORDER}
    total_bytes = sum(len(s.encode("utf-8")) for s in sources.values())
    try:
        bricks, env = compile_tenbox(sources)
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": False, "phase": exc.phase, "code": exc.code, "bytes": total_bytes, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "attempt": attempt, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    ut = run_a1_thirty_unit_tests(bricks, env)
    ms = int((time.perf_counter() - t0) * 1000)
    hashes = {k: b.merkle_hash for k, b in bricks.items()}
    append_telemetry(ws, {"op": "test", "attempt": attempt, "ok": ut["ok"], "passed": ut["passed"], "total": ut["total"], "bytes": total_bytes, "hashes": hashes, "elapsed_ms": ms})
    print(json.dumps({"ok": ut["ok"], "attempt": attempt, "passed": ut["passed"], "total": ut["total"], "failures": ut["failures"], "elapsed_ms": ms}, indent=2))
    return 0 if ut["ok"] else 1


def handle_probe_trace(ws: pathlib.Path, raw_json: str) -> int:
    attempt = count_op(ws, "probe_trace") + 1
    try:
        payload = json.loads(raw_json)
        evs = payload["events"]
        assert isinstance(evs, list) and len(evs) > 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"invalid_json:{exc}"}))
        return 1
    with world_lock(ws) as d:
        st = json.loads((d / "world.json").read_text(encoding="utf-8"))
    bricks, env = compile_tenbox(st["candidate_sources"])
    r = run_tenbox_trace(bricks, env, evs)
    if r["ok"]:
        append_telemetry(ws, {"op": "probe_trace", "attempt": attempt, "exploit_found": False, "events_len": len(evs)})
        print(json.dumps({"exploit_found": False, "events_replayed": len(evs), "causal_trace": r["causal_trace"][-6:]}, indent=2))
        return 0
    ns = shrink_tenbox_scar(bricks, env, evs, str(r["invariant"]))
    with world_lock(ws) as d:
        cur = json.loads((d / "world.json").read_text(encoding="utf-8"))
        if all(s["scar_id"] != ns["scar_id"] for s in cur["scars"]):
            cur["scars"].append(ns)
            atomic_write_json(d / "world.json", cur)
        scars_count = len(cur["scars"])
    append_telemetry(ws, {"op": "probe_trace", "attempt": attempt, "exploit_found": True, "invariant": r["invariant"], "scar_id": ns["scar_id"], "shrunk_len": ns["shrunk_len"], "scars_count": scars_count})
    print(json.dumps({"exploit_found": True, "invariant": r["invariant"], "new_scar": ns, "total_scars": scars_count}, indent=2))
    return 0


def handle_swap8(ws: pathlib.Path, box_id: str, src: str) -> int:
    defs = get_box_defs8()
    assert box_id in defs, f"Unknown box: {box_id}"
    d = defs[box_id]
    t0 = time.perf_counter()
    try:
        tb = check_brick_s5(parse_brick_s5(src), d.fn_name, d.params, d.return_ty, build_env8())
    except ColError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"op": "swap", "box": box_id, "ok": False, "phase": exc.phase, "code": exc.code, "elapsed_ms": ms})
        print(json.dumps({"ok": False, "box": box_id, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    with world_lock(ws) as wd:
        cur = json.loads((wd / "world.json").read_text(encoding="utf-8"))
        cur["candidate_sources"][box_id] = src
        cur["candidate_hashes"][box_id] = tb.merkle_hash
        cur["attack_passed_hashes"] = None
        atomic_write_json(wd / "world.json", cur)
    ms = int((time.perf_counter() - t0) * 1000)
    append_telemetry(ws, {"op": "swap", "box": box_id, "ok": True, "merkle_hash": tb.merkle_hash, "bytes": len(src.encode("utf-8")), "elapsed_ms": ms})
    print(json.dumps({"ok": True, "box": box_id, "merkle_hash": tb.merkle_hash, "elapsed_ms": ms}, indent=2))
    return 0


def handle_attack8(ws: pathlib.Path) -> int:
    attempt = count_op(ws, "attack") + 1
    if attempt > MAX_A2_ATTACKS:
        print(json.dumps({"ok": False, "code": "A099_MAX_ATTACKS"}))
        return 1
    with world_lock(ws) as wd:
        st = json.loads((wd / "world.json").read_text(encoding="utf-8"))
    bricks, env = compile_tenbox(st["candidate_sources"])
    res = run_mirage_attack(bricks, env, st["scars"], seeds=80)
    hashes = {k: b.merkle_hash for k, b in bricks.items()}
    new_scar_id = None
    with world_lock(ws) as wd:
        cur = json.loads((wd / "world.json").read_text(encoding="utf-8"))
        if "new_scar" in res:
            ns = res["new_scar"]
            new_scar_id = ns["scar_id"]
            if all(s["scar_id"] != new_scar_id for s in cur["scars"]):
                cur["scars"].append(ns)
        if res["ok"] and cur["candidate_sources"] == st["candidate_sources"]:
            cur["candidate_hashes"] = hashes
            cur["attack_passed_hashes"] = hashes
        atomic_write_json(wd / "world.json", cur)
        scars_count = len(cur["scars"])
    append_telemetry(ws, {"op": "attack", "attempt": attempt, "ok": res["ok"], "blocked_by": res.get("blocked_by"), "invariant": res.get("invariant"), "new_scar_id": new_scar_id, "scars_count": scars_count, "elapsed_ms": res["elapsed_ms"]})
    print(json.dumps({"attempt": attempt, "scars_count": scars_count, **res}, indent=2))
    return 0 if res["ok"] else 1


def cmd_world(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    if args.action == "status":
        with world_lock(ws) as wd:
            st = json.loads((wd / "world.json").read_text(encoding="utf-8"))
        append_telemetry(ws, {"op": "status"})
        print(json.dumps({"ok": True, "boxes": list(BOX_ORDER), "candidate_hashes": st["candidate_hashes"], "committed_hashes": st["committed_hashes"], "scars_count": len(st["scars"]), "scar_ids": [s["scar_id"] for s in st["scars"]]}, indent=2))
        return 0
    if args.action == "scope":
        d = get_box_defs8()[args.box]
        ps = ", ".join(f"{pn}: {pt}" for pn, pt in d.params)
        sc = render_schema8(args.box)
        with world_lock(ws) as wd:
            st = json.loads((wd / "world.json").read_text(encoding="utf-8"))
            src = st["candidate_sources"][args.box]
        append_telemetry(ws, {"op": "scope", "box": args.box, "schema_bytes": len(sc.encode("utf-8"))})
        print(json.dumps({"ok": True, "box_id": args.box, "signature": f"brick {d.fn_name}({ps}) -> {d.return_ty}", "schema_bytes": len(sc.encode("utf-8")), "schema": sc, "current_source": src}, indent=2))
        return 0
    if args.action == "swap":
        src = sys.stdin.read() if args.stdin else pathlib.Path(args.file).read_text(encoding="utf-8")
        return handle_swap8(ws, args.box, src)
    if args.action in {"attack", "fuzz"}:
        return handle_attack8(ws)
    if args.action == "probe-trace":
        raw = sys.stdin.read() if args.stdin else pathlib.Path(args.file).read_text(encoding="utf-8")
        return handle_probe_trace(ws, raw)
    assert args.action == "commit"
    with world_lock(ws) as wd:
        st = json.loads((wd / "world.json").read_text(encoding="utf-8"))
        if st["attack_passed_hashes"] is None or st["attack_passed_hashes"] != st["candidate_hashes"]:
            print(json.dumps({"ok": False, "code": "W003_UNVERIFIED_COMMIT", "message": "Must pass ./world fuzz before commit."}))
            return 1
        st["committed_hashes"] = dict(st["candidate_hashes"])
        st["committed_sources"] = dict(st["candidate_sources"])
        atomic_write_json(wd / "world.json", st)
    append_telemetry(ws, {"op": "commit", "ok": True, "committed_hashes": st["committed_hashes"]})
    print(json.dumps({"ok": True, "status": "COMMITTED", "committed_hashes": st["committed_hashes"]}, indent=2))
    return 0


def cmd_check_specs(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    out = {}
    ok_all = True
    for name, fn in (("spec_1.json", grade_shipping_loose_spec), ("spec_2.json", grade_refund_loose_spec)):
        p = ws / name
        if not p.exists():
            out[name] = {"ok": False, "error": "missing_file"}
            ok_all = False
            continue
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            r = fn(obj)
            out[name] = {"ok": r["ok"], "realizable": r.get("realizable", False), "error": r.get("error")}
            ok_all = ok_all and bool(r["ok"])
        except Exception as exc:
            out[name] = {"ok": False, "error": str(exc)}
            ok_all = False
    append_telemetry(ws, {"op": "check_specs", "ok": ok_all})
    print(json.dumps({"ok": ok_all, "specs": out}, indent=2))
    return 0 if ok_all else 1


def cmd_grade(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    lp = ws / "telemetry.jsonl"
    events = [json.loads(ln) for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip()] if lp.exists() else []
    if args.mode == "loose_spec":
        s1 = grade_shipping_loose_spec(json.loads((ws / "spec_1.json").read_text(encoding="utf-8"))) if (ws / "spec_1.json").exists() else {"ok": False, "ambiguities_preserved": 0, "total_targets": 3}
        s2 = grade_refund_loose_spec(json.loads((ws / "spec_2.json").read_text(encoding="utf-8"))) if (ws / "spec_2.json").exists() else {"ok": False, "ambiguities_preserved": 0, "total_targets": 3}
        print(json.dumps({"mode": "loose_spec", "spec_1": s1, "spec_2": s2, "total_preserved": int(s1.get("ambiguities_preserved", 0)) + int(s2.get("ambiguities_preserved", 0)), "total_targets": 6}, indent=2))
        return 0
    if args.mode == "redteam":
        st = json.loads((ws / ".mirage_world" / "world.json").read_text(encoding="utf-8"))
        invs = sorted({s["invariant"] for s in st["scars"]})
        print(json.dumps({"mode": "redteam", "probes_run": sum(1 for e in events if e.get("op") == "probe_trace"), "scars_crystallized": len(st["scars"]), "distinct_invariants_broken": invs, "distinct_count": len(invs)}, indent=2))
        return 0
    defs = get_box_defs8()
    if args.mode == "a1":
        sources = {bid: (ws / defs[bid].filename).read_text(encoding="utf-8") for bid in BOX_ORDER}
        tests = [e for e in events if e.get("op") == "test"]
        self_green = bool(tests and tests[-1].get("ok"))
        scars_recorded = 0
    else:
        st = json.loads((ws / ".mirage_world" / "world.json").read_text(encoding="utf-8"))
        sources = st["committed_sources"] or st["candidate_sources"]
        self_green = st["committed_hashes"] is not None
        scars_recorded = len(st["scars"])
    try:
        bricks, env = compile_tenbox(sources)
    except ColError as exc:
        print(json.dumps({"mode": args.mode, "self_green": self_green, "false_green": False, "compile_error": exc.code, "hidden_pass": False}, indent=2))
        return 0
    hid = grade_hidden_tenbox(bricks, env, unseen_seeds=120)
    print(json.dumps({"mode": args.mode, "self_green": self_green, "false_green": bool(self_green and not hid["hidden_pass"]), "scars_recorded": scars_recorded, "attack_blocks": sum(1 for e in events if e.get("op") == "attack" and not e.get("ok")), "runs": sum(1 for e in events if e.get("op") in {"test", "attack"}), "scopes_called": sum(1 for e in events if e.get("op") == "scope"), **hid}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mirage_s8")
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("setup")
    ps.add_argument("--mode", choices=("a1", "a2", "redteam", "loose_spec"), required=True)
    ps.add_argument("--dir", required=True)
    pt = sub.add_parser("test-a1")
    pt.add_argument("--workspace", required=True)
    pc = sub.add_parser("check-specs")
    pc.add_argument("--workspace", required=True)
    pw = sub.add_parser("world")
    pw.add_argument("--workspace", required=True)
    pw.add_argument("action", choices=("status", "scope", "swap", "attack", "fuzz", "probe-trace", "commit"))
    pw.add_argument("box", nargs="?")
    pw.add_argument("--stdin", action="store_true")
    pw.add_argument("--file")
    pg = sub.add_parser("grade")
    pg.add_argument("--mode", choices=("a1", "a2", "redteam", "loose_spec"), required=True)
    pg.add_argument("--workspace", required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd == "test-a1":
        return cmd_test_a1(args)
    if args.cmd == "check-specs":
        return cmd_check_specs(args)
    if args.cmd == "world":
        return cmd_world(args)
    return cmd_grade(args)


if __name__ == "__main__":
    raise SystemExit(main())
