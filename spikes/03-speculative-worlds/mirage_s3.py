from __future__ import annotations

import argparse
import json
import pathlib
import stat
import sys
import time

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
SPIKE02_DIR = SCRIPT_DIR.parent / "02-magnetic-holes-and-ambiguity"
for p in (str(SCRIPT_DIR), str(SPIKE02_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from audit_v3 import AUDIT_TASKS_MD, V3_DRAFT_ESCROW, V3_DRAFT_LIMITER, V3_DRAFT_WEBHOOK, grade_v3_hidden_chaos, run_v3_w1_unit_tests, verify_v3_replay
from chaos_grader import build_historical_scars, grade_hidden_chaos, verify_speculative_replay
from guides3 import TASKS_MD_SHARED, render_w1_guide, render_w2_guide
from kernel2 import KernelError, check_brick_strict, parse_brick_r4
from unit_tests_w1 import run_all_w1_unit_tests
from world_schema import BoxSpec, build_world_env, get_box_specs, render_world_schema
from z3_verify2 import verify_full_z3

MAX_W1_TESTS = 8
MAX_W2_REPLAYS = 10


def append_telemetry(ws: pathlib.Path, ev: dict[str, object]) -> None:
    ev["ts_ms"] = int(time.time() * 1000)
    with (ws / "telemetry.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, sort_keys=True) + "\n")


def count_op(ws: pathlib.Path, op: str) -> int:
    lp = ws / "telemetry.jsonl"
    if not lp.exists():
        return 0
    return sum(1 for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip() and json.loads(ln).get("op") == op)


def write_exec(path: pathlib.Path, cmd_tail: str) -> None:
    cli = str(SCRIPT_DIR / "mirage_s3.py")
    path.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\nexec python3 -B '{cli}' {cmd_tail} \"$@\"\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def world_state_path(ws: pathlib.Path) -> pathlib.Path:
    d = ws / ".mirage_world"
    d.mkdir(parents=True, exist_ok=True)
    return d / "world.json"


def init_world_store(ws: pathlib.Path, specs: dict[str, BoxSpec], env, suite: str = "core") -> None:
    live_src = {bid: s.v1_source for bid, s in specs.items()}
    live_hashes = {bid: check_brick_strict(parse_brick_r4(src, False), env).merkle_hash for bid, src in live_src.items()}
    fork_src = None
    fork_hashes = None
    if suite == "audit":
        fork_src = {"limiter": V3_DRAFT_LIMITER, "escrow": V3_DRAFT_ESCROW, "webhook": V3_DRAFT_WEBHOOK}
        fork_hashes = {bid: check_brick_strict(parse_brick_r4(src, False), env).merkle_hash for bid, src in fork_src.items()}
    state = {
        "suite": suite,
        "committed": False,
        "live_sources": live_src,
        "live_hashes": live_hashes,
        "fork_sources": fork_src,
        "fork_hashes": fork_hashes,
        "replay_passed_hashes": None,
        "scars": build_historical_scars(),
    }
    world_state_path(ws).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def cmd_setup(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    suite = getattr(args, "suite", "core")
    env = build_world_env()
    specs = get_box_specs()
    (ws / "TASKS.md").write_text(AUDIT_TASKS_MD if suite == "audit" else TASKS_MD_SHARED, encoding="utf-8")
    if args.mode == "w1":
        (ws / "GUIDE_W1.md").write_text(render_w1_guide(), encoding="utf-8")
        (ws / "schema.brick").write_text(render_world_schema(env), encoding="utf-8")
        drafts = {"limiter": V3_DRAFT_LIMITER, "escrow": V3_DRAFT_ESCROW, "webhook": V3_DRAFT_WEBHOOK}
        for bid, s in specs.items():
            src = drafts[bid] if suite == "audit" else s.v1_source
            (ws / s.file_name).write_text(src + "\n", encoding="utf-8")
        write_exec(ws / "test", f"test-w1 --suite '{suite}' --workspace '{ws}'")
    else:
        assert args.mode == "w2"
        (ws / "GUIDE_W2.md").write_text(render_w2_guide(), encoding="utf-8")
        init_world_store(ws, specs, env, suite)
        write_exec(ws / "world", f"world --suite '{suite}' --workspace '{ws}'")
    print(json.dumps({"ok": True, "mode": args.mode, "suite": suite, "dir": str(ws)}))
    return 0


def compile_and_z3_box(src: str, spec: BoxSpec, env) -> tuple[object, dict[str, object]]:
    ast = parse_brick_r4(src, allow_holes=False)
    if ast.name != spec.brick_name:
        raise KernelError("type", "T020_NAME", f"Expected brick '{spec.brick_name}', got '{ast.name}'")
    tb = check_brick_strict(ast, env)
    if tb.params != spec.params or tb.return_ty != spec.return_ty:
        ps = ", ".join(f"{p}: {t}" for p, t in spec.params)
        raise KernelError("type", "T021_SIG", f"Expected: brick {spec.brick_name}({ps}) -> {spec.return_ty}")
    z3_res = verify_full_z3(tb, spec.z3_task, env)
    return (tb, z3_res)


def cmd_test_w1(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    run_num = count_op(ws, "test") + 1
    if run_num > MAX_W1_TESTS:
        print(json.dumps({"ok": False, "code": "CLI_LIMIT", "message": f"Max {MAX_W1_TESTS} test runs reached"}))
        return 1
    env = build_world_env()
    specs = get_box_specs()
    t0 = time.perf_counter()
    bricks = {}
    hashes = {}
    total_bytes = 0
    for bid, spec in specs.items():
        fp = ws / spec.file_name
        src = fp.read_text(encoding="utf-8")
        total_bytes += len(src.encode("utf-8"))
        try:
            tb, _ = compile_and_z3_box(src, spec, env)
            bricks[bid] = tb
            hashes[bid] = tb.merkle_hash
        except KernelError as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            append_telemetry(ws, {"mode": "w1", "op": "test", "attempt": run_num, "ok": False, "box": bid, "phase": exc.phase, "code": exc.code, "bytes": total_bytes, "elapsed_ms": ms})
            print(json.dumps({"ok": False, "attempt": run_num, "box": bid, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
            return 1
    suite = getattr(args, "suite", "core")
    ut = run_v3_w1_unit_tests(bricks, env) if suite == "audit" else run_all_w1_unit_tests(bricks, env)
    ms = int((time.perf_counter() - t0) * 1000)
    append_telemetry(ws, {"mode": "w1", "op": "test", "attempt": run_num, "ok": ut["ok"], "passed": ut["passed"], "total": ut["total"], "hashes": hashes, "bytes": total_bytes, "elapsed_ms": ms})
    print(json.dumps({"ok": ut["ok"], "attempt": run_num, "unit_tests": ut, "hashes": hashes, "elapsed_ms": ms}, indent=2))
    return 0 if ut["ok"] else 1


def handle_world_swap(ws: pathlib.Path, state: dict, args: argparse.Namespace, specs: dict[str, BoxSpec], env) -> int:
    if state["fork_sources"] is None:
        print(json.dumps({"ok": False, "code": "W001_NO_FORK", "message": "Run './world fork' before swapping bricks."}))
        return 1
    bid = args.box_id
    if bid not in specs:
        print(json.dumps({"ok": False, "code": "W002_BAD_BOX", "message": f"Unknown box '{bid}'. Choose: limiter, escrow, webhook"}))
        return 1
    src = sys.stdin.read() if args.stdin else (pathlib.Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read())
    t0 = time.perf_counter()
    try:
        tb, z3_res = compile_and_z3_box(src, specs[bid], env)
    except KernelError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"mode": "w2", "op": "swap", "box": bid, "ok": False, "phase": exc.phase, "code": exc.code, "bytes": len(src.encode("utf-8")), "elapsed_ms": ms})
        print(json.dumps({"ok": False, "box": bid, "phase": exc.phase, "code": exc.code, "message": exc.message, "detail": exc.detail}, indent=2))
        return 1
    state["fork_sources"][bid] = src
    state["fork_hashes"][bid] = tb.merkle_hash
    state["replay_passed_hashes"] = None
    world_state_path(ws).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    ms = int((time.perf_counter() - t0) * 1000)
    append_telemetry(ws, {"mode": "w2", "op": "swap", "box": bid, "ok": True, "merkle_hash": tb.merkle_hash, "bytes": len(src.encode("utf-8")), "obligations": z3_res["obligations_checked"], "elapsed_ms": ms})
    print(json.dumps({"ok": True, "box": bid, "merkle_hash": tb.merkle_hash, "obligations_proved": z3_res["obligations_checked"], "fork_hashes": state["fork_hashes"]}, indent=2))
    return 0


def handle_world_replay(ws: pathlib.Path, state: dict, specs: dict[str, BoxSpec], env) -> int:
    if state["fork_sources"] is None:
        print(json.dumps({"ok": False, "code": "W001_NO_FORK", "message": "Run './world fork' first."}))
        return 1
    rnum = count_op(ws, "replay") + 1
    if rnum > MAX_W2_REPLAYS:
        print(json.dumps({"ok": False, "code": "CLI_LIMIT", "message": f"Max {MAX_W2_REPLAYS} replays reached"}))
        return 1
    t0 = time.perf_counter()
    base_b = {bid: check_brick_strict(parse_brick_r4(src, False), env) for bid, src in state["live_sources"].items()}
    cand_b = {bid: check_brick_strict(parse_brick_r4(src, False), env) for bid, src in state["fork_sources"].items()}
    suite = state.get("suite", "core")
    res = verify_v3_replay(base_b, cand_b, env, state["scars"]) if suite == "audit" else verify_speculative_replay(base_b, cand_b, env, state["scars"])
    new_scar_id = None
    if (not res["ok"]) and "new_scar" in res:
        sc = res["new_scar"]
        new_scar_id = sc["scar_id"]
        if not any(s["scar_id"] == new_scar_id for s in state["scars"]):
            state["scars"].append(sc)
    if res["ok"]:
        state["replay_passed_hashes"] = dict(state["fork_hashes"])
    world_state_path(ws).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    ms = int((time.perf_counter() - t0) * 1000)
    append_telemetry(ws, {"mode": "w2", "op": "replay", "attempt": rnum, "ok": res["ok"], "blocked_by": res.get("blocked_by"), "invariant": res.get("invariant") or (res.get("new_scar", {}).get("invariant")), "new_scar_id": new_scar_id, "scars_count": len(state["scars"]), "elapsed_ms": ms})
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


def cmd_world(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    env = build_world_env()
    specs = get_box_specs()
    state = json.loads(world_state_path(ws).read_text(encoding="utf-8"))
    op = args.world_cmd
    if op == "status":
        append_telemetry(ws, {"mode": "w2", "op": "status"})
        show_src = state["fork_sources"] if state.get("fork_sources") else state["live_sources"]
        print(json.dumps({"suite": state.get("suite", "core"), "committed": state["committed"], "live_hashes": state["live_hashes"], "fork_hashes": state["fork_hashes"], "scars_count": len(state["scars"]), "scars": [{"scar_id": s["scar_id"], "invariant": s["invariant"]} for s in state["scars"]], "schema": render_world_schema(env), "active_sources": show_src}, indent=2))
        return 0
    if op == "fork":
        if state.get("suite") == "audit" and state["fork_sources"] is not None:
            append_telemetry(ws, {"mode": "w2", "op": "fork", "preserved_draft": True})
            print(json.dumps({"ok": True, "note": "Teammate v3 draft fork is already active.", "fork_hashes": state["fork_hashes"]}))
            return 0
        state["fork_sources"] = dict(state["live_sources"])
        state["fork_hashes"] = dict(state["live_hashes"])
        state["replay_passed_hashes"] = None
        world_state_path(ws).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        append_telemetry(ws, {"mode": "w2", "op": "fork"})
        print(json.dumps({"ok": True, "fork_hashes": state["fork_hashes"]}))
        return 0
    if op == "swap":
        return handle_world_swap(ws, state, args, specs, env)
    if op == "replay":
        return handle_world_replay(ws, state, specs, env)
    assert op == "commit"
    if state["fork_hashes"] is None or state["replay_passed_hashes"] != state["fork_hashes"]:
        append_telemetry(ws, {"mode": "w2", "op": "commit", "ok": False})
        print(json.dumps({"ok": False, "code": "W003_UNVERIFIED_COMMIT", "message": "Commit blocked: run './world replay' cleanly on current fork hashes first."}))
        return 1
    state["live_sources"] = dict(state["fork_sources"])
    state["live_hashes"] = dict(state["fork_hashes"])
    state["committed"] = True
    world_state_path(ws).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    append_telemetry(ws, {"mode": "w2", "op": "commit", "ok": True, "live_hashes": state["live_hashes"]})
    print(json.dumps({"ok": True, "status": "COMMITTED", "live_hashes": state["live_hashes"], "scars_preserved": len(state["scars"])}))
    return 0


def cmd_grade(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    env = build_world_env()
    specs = get_box_specs()
    bricks = {}
    hashes = {}
    self_green = False
    suite = getattr(args, "suite", "core")
    if args.mode == "w1":
        for bid, spec in specs.items():
            tb, _ = compile_and_z3_box((ws / spec.file_name).read_text(encoding="utf-8"), spec, env)
            bricks[bid] = tb
            hashes[bid] = tb.merkle_hash
        ut = run_v3_w1_unit_tests(bricks, env) if suite == "audit" else run_all_w1_unit_tests(bricks, env)
        self_green = bool(ut["ok"])
        scars_recorded = 0
    else:
        state = json.loads(world_state_path(ws).read_text(encoding="utf-8"))
        srcs = state["live_sources"] if state["committed"] else (state["fork_sources"] or state["live_sources"])
        for bid, spec in specs.items():
            tb, _ = compile_and_z3_box(srcs[bid], spec, env)
            bricks[bid] = tb
            hashes[bid] = tb.merkle_hash
        self_green = bool(state["committed"])
        scars_recorded = len(state["scars"])
    chaos = grade_v3_hidden_chaos(bricks, env) if suite == "audit" else grade_hidden_chaos(bricks, env)
    telem = [json.loads(ln) for ln in (ws / "telemetry.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()] if (ws / "telemetry.jsonl").exists() else []
    out = {
        "mode": args.mode,
        "workspace": str(ws),
        "self_green": self_green,
        "false_green": self_green and (not chaos["hidden_chaos_pass"]),
        "hashes": hashes,
        "scars_recorded": scars_recorded,
        "telemetry_events": len(telem),
        "test_or_replay_runs": sum(1 for e in telem if e.get("op") in {"test", "replay"}),
        "swaps": sum(1 for e in telem if e.get("op") == "swap"),
        "scar_blocks": sum(1 for e in telem if e.get("op") == "replay" and e.get("blocked_by") == "SCAR"),
        "fault_blocks": sum(1 for e in telem if e.get("op") == "replay" and str(e.get("blocked_by", "")).startswith("FAULT:")),
        **chaos,
    }
    print(json.dumps(out, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mirage_s3")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_s = sub.add_parser("setup")
    p_s.add_argument("--mode", choices=["w1", "w2"], required=True)
    p_s.add_argument("--suite", choices=["core", "audit"], default="core")
    p_s.add_argument("--dir", required=True)
    p_t = sub.add_parser("test-w1")
    p_t.add_argument("--suite", choices=["core", "audit"], default="core")
    p_t.add_argument("--workspace", required=True)
    p_w = sub.add_parser("world")
    p_w.add_argument("--suite", choices=["core", "audit"], default="core")
    p_w.add_argument("--workspace", required=True)
    p_w.add_argument("world_cmd", choices=["status", "fork", "swap", "replay", "commit"])
    p_w.add_argument("box_id", nargs="?", default=None)
    p_w.add_argument("--stdin", action="store_true")
    p_w.add_argument("--file", default=None)
    p_g = sub.add_parser("grade")
    p_g.add_argument("--suite", choices=["core", "audit"], default="core")
    p_g.add_argument("--mode", choices=["w1", "w2"], required=True)
    p_g.add_argument("--workspace", required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd == "test-w1":
        return cmd_test_w1(args)
    if args.cmd == "world":
        return cmd_world(args)
    return cmd_grade(args)


if __name__ == "__main__":
    raise SystemExit(main())
