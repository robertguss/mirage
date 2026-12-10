from __future__ import annotations

import argparse
import dataclasses
import difflib
import json
import os
import pathlib
import stat
import sys
import time

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
SPIKE01_DIR = SCRIPT_DIR.parent / "01-wire-and-explicitness"

from ambiguity import run_ambiguity_suite
from guides2 import render_f1_guide, render_f3_guide, render_tasks_md
from kernel2 import BrickAST, KernelError, check_brick_strict, eval_brick, format_expr_r4, parse_brick_r4, parse_expr_r4
from stress_world import STRESS1_BROKEN_V1_BODY, build_stress_env, get_stress_tasks, render_stress_schema_and_lib
from workbench import load_draft, save_draft, wb_fill, wb_fill_batch, wb_inspect, wb_open, wb_seal
from world_lib import Spike2Task, build_library_env, get_spike2_tasks, render_schema_and_lib_files
from z3_verify2 import verify_full_z3

MAX_F1_ATTEMPTS = 8
MAX_F3_FILLS = 10


def load_suite_world(suite: str):
    if suite == "stress":
        return (build_stress_env(), get_stress_tasks(), ("stress1", "stress2"))
    return (build_library_env(), get_spike2_tasks(), ("task1", "task2", "task3"))


def append_telemetry(workspace: pathlib.Path, event: dict[str, object]) -> None:
    event["ts_ms"] = int(time.time() * 1000)
    log_path = workspace / "telemetry.jsonl"
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, sort_keys=True) + "\n")


def count_events(workspace: pathlib.Path, task_id: str, op_name: str) -> int:
    log_path = workspace / "telemetry.jsonl"
    if not log_path.exists():
        return 0
    count = 0
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("task_id") == task_id and rec.get("op") == op_name:
            count += 1
    return count


def compute_f1_delta_bytes(workspace: pathlib.Path, task_id: str, src: str) -> int:
    prev_dir = workspace / ".f1_prev"
    prev_dir.mkdir(parents=True, exist_ok=True)
    prev_path = prev_dir / f"{task_id}.txt"
    if not prev_path.exists():
        prev_path.write_text(src, encoding="utf-8")
        return len(src.encode("utf-8"))
    old = prev_path.read_text(encoding="utf-8")
    prev_path.write_text(src, encoding="utf-8")
    diff_lines = [ln[1:] for ln in difflib.unified_diff(old.splitlines(), src.splitlines(), lineterm="") if ln.startswith("+") and not ln.startswith("+++")]
    return sum(len(ln.encode("utf-8")) + 1 for ln in diff_lines)


def write_exec_wrapper(path: pathlib.Path, cmd_tail: str) -> None:
    cli = str(SCRIPT_DIR / "mirage_s2.py")
    body = f"#!/usr/bin/env bash\nset -euo pipefail\nexec python3 -B '{cli}' {cmd_tail} \"$@\"\n"
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def cmd_setup(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    suite = getattr(args, "suite", "core")
    env, tasks, tids = load_suite_world(suite)
    t_parts = [f"# Mirage Spike 02 ({suite}) — Tasks\n"] + [tasks[tid].prompt_md for tid in tids]
    (ws / "TASKS.md").write_text("\n".join(t_parts), encoding="utf-8")
    if args.mode == "f1":
        schema_txt, lib_txt = render_stress_schema_and_lib(env) if suite == "stress" else render_schema_and_lib_files(env)
        (ws / "GUIDE.md").write_text(render_f1_guide(), encoding="utf-8")
        (ws / "schema.brick").write_text(schema_txt, encoding="utf-8")
        (ws / "lib.brick").write_text(lib_txt, encoding="utf-8")
        if suite == "stress":
            t1 = tasks["stress1"]
            ps = ", ".join(f"{p}: {t}" for p, t in t1.params)
            (ws / "stress1.brick").write_text(f"brick {t1.brick_name}({ps}) -> {t1.return_ty} {{\n{STRESS1_BROKEN_V1_BODY}\n}}\n", encoding="utf-8")
        write_exec_wrapper(ws / "check", f"check --suite '{suite}' --workspace '{ws}'")
    else:
        assert args.mode == "f3"
        (ws / "GUIDE_WB.md").write_text(render_f3_guide(), encoding="utf-8")
        if suite == "stress":
            save_draft(ws / ".mirage_wb", "stress1", parse_expr_r4(STRESS1_BROKEN_V1_BODY, allow_holes=True), 1, False, "")
        write_exec_wrapper(ws / "wb", f"wb --suite '{suite}' --workspace '{ws}'")
    print(json.dumps({"ok": True, "mode": args.mode, "suite": suite, "dir": str(ws)}))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    env, tasks, _ = load_suite_world(getattr(args, "suite", "core"))
    if args.task_id not in tasks:
        print(json.dumps({"ok": False, "code": "CLI_BAD_TASK", "message": f"Unknown task: {args.task_id}"}))
        return 1
    task = tasks[args.task_id]
    attempt = count_events(ws, task.task_id, "check") + 1
    if attempt > MAX_F1_ATTEMPTS:
        print(json.dumps({"ok": False, "code": "CLI_LIMIT", "message": f"Max {MAX_F1_ATTEMPTS} attempts reached"}))
        return 1
    fpath = pathlib.Path(args.file)
    if not fpath.is_absolute():
        fpath = ws / fpath
    if not fpath.exists():
        print(json.dumps({"ok": False, "code": "CLI_NO_FILE", "message": f"File not found: {fpath}"}))
        return 1
    src = fpath.read_text(encoding="utf-8")
    delta_bytes = compute_f1_delta_bytes(ws, task.task_id, src)
    t0 = time.perf_counter()
    try:
        ast = parse_brick_r4(src, allow_holes=False)
        if ast.name != task.brick_name:
            raise KernelError("type", "T020_NAME", f"Expected brick '{task.brick_name}', got '{ast.name}'")
        tb = check_brick_strict(ast, env)
        if tb.params != task.params or tb.return_ty != task.return_ty:
            want_ps = ", ".join(f"{p}: {t}" for p, t in task.params)
            raise KernelError("type", "T021_SIG", f"Expected signature: brick {task.brick_name}({want_ps}) -> {task.return_ty}")
        z3_res = verify_full_z3(tb, task, env)
        ms = int((time.perf_counter() - t0) * 1000)
        ev = {
            "mode": "f1",
            "op": "check",
            "task_id": task.task_id,
            "attempt": attempt,
            "ok": True,
            "phase": "pass",
            "code": "OK",
            "file_bytes": len(src.encode("utf-8")),
            "delta_bytes": delta_bytes,
            "node_count": tb.node_count,
            "merkle_hash": tb.merkle_hash,
            "obligations_proved": z3_res["obligations_checked"],
            "elapsed_ms": ms,
        }
        append_telemetry(ws, ev)
        print(json.dumps({"ok": True, "task_id": task.task_id, "attempt": attempt, "merkle_hash": tb.merkle_hash, "node_count": tb.node_count, "obligations_proved": z3_res["obligations_checked"], "elapsed_ms": ms}))
        return 0
    except KernelError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        ev = {
            "mode": "f1",
            "op": "check",
            "task_id": task.task_id,
            "attempt": attempt,
            "ok": False,
            "phase": exc.phase,
            "code": exc.code,
            "message": exc.message[:240],
            "file_bytes": len(src.encode("utf-8")),
            "delta_bytes": delta_bytes,
            "elapsed_ms": ms,
        }
        append_telemetry(ws, ev)
        out: dict[str, object] = {"ok": False, "task_id": task.task_id, "attempt": attempt, "phase": exc.phase, "code": exc.code, "message": exc.message}
        if exc.detail:
            out["detail"] = exc.detail
        print(json.dumps(out, indent=2))
        return 1


def read_fill_payload(args: argparse.Namespace) -> str:
    if args.stdin:
        return sys.stdin.read()
    if args.file:
        return pathlib.Path(args.file).read_text(encoding="utf-8")
    if args.expr is not None:
        return args.expr
    return sys.stdin.read()


def cmd_wb(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    state_dir = ws / ".mirage_wb"
    env, tasks, _ = load_suite_world(getattr(args, "suite", "core"))
    if args.task_id not in tasks:
        print(json.dumps({"status": "ERROR", "code": "CLI_BAD_TASK", "message": f"Unknown task: {args.task_id}"}))
        return 1
    task = tasks[args.task_id]
    t0 = time.perf_counter()
    op = args.wb_cmd
    if op == "open":
        res = wb_open(state_dir, task, env)
        append_telemetry(ws, {"mode": "f3", "op": "open", "task_id": task.task_id, "status": res["status"], "elapsed_ms": int((time.perf_counter() - t0) * 1000)})
        print(json.dumps(res, indent=2))
        return 0
    if op == "inspect":
        res = wb_inspect(state_dir, task, env, args.hole_id)
        append_telemetry(ws, {"mode": "f3", "op": "inspect", "task_id": task.task_id, "hole_id": args.hole_id, "status": res["status"], "elapsed_ms": int((time.perf_counter() - t0) * 1000)})
        print(json.dumps(res, indent=2))
        return 0
    if op == "seal":
        res = wb_seal(state_dir, task, env)
        append_telemetry(ws, {"mode": "f3", "op": "seal", "task_id": task.task_id, "status": res["status"], "merkle_hash": res.get("merkle_hash"), "elapsed_ms": int((time.perf_counter() - t0) * 1000)})
        print(json.dumps(res, indent=2))
        return 0
    assert op == "fill"
    fill_num = count_events(ws, task.task_id, "fill") + 1
    if fill_num > MAX_F3_FILLS:
        print(json.dumps({"status": "ERROR", "code": "CLI_LIMIT", "message": f"Max {MAX_F3_FILLS} fills reached"}))
        return 1
    expr_txt = read_fill_payload(args)
    if args.batch:
        try:
            patches = json.loads(expr_txt)
            assert isinstance(patches, dict)
            clean_patches = {str(k): str(v) for k, v in patches.items()}
        except Exception as exc:
            print(json.dumps({"status": "PARSE_ERROR", "code": "P009_BATCH_JSON", "message": f"--batch requires JSON object {{hole_id: expr}}: {exc}"}))
            return 1
        res = wb_fill_batch(state_dir, task, env, clean_patches)
        hole_label = ",".join(sorted(clean_patches.keys()))
    else:
        res = wb_fill(state_dir, task, env, args.hole_id, expr_txt)
        hole_label = args.hole_id
    ms = int((time.perf_counter() - t0) * 1000)
    diags = res.get("diagnostics", [])
    diag_codes = [d.get("code") for d in diags] if isinstance(diags, list) else []
    append_telemetry(
        ws,
        {
            "mode": "f3",
            "op": "fill",
            "task_id": task.task_id,
            "hole_id": hole_label,
            "attempt": fill_num,
            "status": res["status"],
            "ok": res["status"] == "SEALED",
            "partial_accepted": bool(res.get("partial_accepted", False)),
            "open_holes_count": len(res.get("open_holes", [])) if isinstance(res.get("open_holes"), list) else None,
            "delta_bytes": len(expr_txt.encode("utf-8")),
            "diag_codes": diag_codes,
            "code": res.get("code"),
            "merkle_hash": res.get("merkle_hash"),
            "obligations_proved": res.get("obligations_proved"),
            "elapsed_ms": ms,
        },
    )
    print(json.dumps(res, indent=2))
    return 1 if res["status"] in {"PARSE_ERROR", "ERROR"} else 0


def grade_single_task(ws: pathlib.Path, mode: str, task: Spike2Task, env) -> dict[str, object]:
    try:
        if mode == "f1":
            fpath = ws / f"{task.task_id}.brick"
            if not fpath.exists():
                return {"task_id": task.task_id, "z3_pass": False, "hidden_pass": False, "hidden_passed": 0, "hidden_total": len(task.hidden_cases), "error": "missing_file"}
            ast = parse_brick_r4(fpath.read_text(encoding="utf-8"), allow_holes=False)
            final_bytes = len(fpath.read_bytes())
        else:
            body, _, sealed, _ = load_draft(ws / ".mirage_wb", task)
            if not sealed:
                return {"task_id": task.task_id, "z3_pass": False, "hidden_pass": False, "hidden_passed": 0, "hidden_total": len(task.hidden_cases), "error": "not_sealed"}
            ast = BrickAST(task.brick_name, task.params, task.return_ty, body)
            final_bytes = len(format_expr_r4(body).encode("utf-8"))
        tb = check_brick_strict(ast, env)
        if tb.name != task.brick_name or tb.params != task.params or tb.return_ty != task.return_ty:
            raise KernelError("type", "T021_SIG", "Signature mismatch")
        z3_res = verify_full_z3(tb, task, env)
        passed = 0
        for args_dict, expected in task.hidden_cases:
            if eval_brick(tb, args_dict, env) == expected:
                passed += 1
        return {
            "task_id": task.task_id,
            "z3_pass": True,
            "hidden_pass": passed == len(task.hidden_cases),
            "hidden_passed": passed,
            "hidden_total": len(task.hidden_cases),
            "merkle_hash": tb.merkle_hash,
            "node_count": tb.node_count,
            "final_bytes": final_bytes,
            "obligations_proved": z3_res["obligations_checked"],
        }
    except KernelError as exc:
        return {"task_id": task.task_id, "z3_pass": False, "hidden_pass": False, "hidden_passed": 0, "hidden_total": len(task.hidden_cases), "error": f"{exc.code}: {exc.message}"}


def summarize_telemetry(ws: pathlib.Path, mode: str, tids: tuple[str, ...]) -> dict[str, dict[str, object]]:
    log_path = ws / "telemetry.jsonl"
    out: dict[str, dict[str, object]] = {tid: {"attempts": 0, "total_ops": 0, "delta_bytes_total": 0, "partial_accepts": 0, "errors": []} for tid in tids}
    if not log_path.exists():
        return out
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        tid = rec.get("task_id")
        if tid not in out:
            continue
        out[tid]["total_ops"] += 1
        op = rec.get("op")
        if op == "open" and rec.get("status") == "PARTIAL_ACCEPTED":
            out[tid]["partial_accepts"] += 1
        if (mode == "f1" and op == "check") or (mode == "f3" and op == "fill"):
            out[tid]["attempts"] += 1
            out[tid]["delta_bytes_total"] += int(rec.get("delta_bytes", 0))
            if rec.get("partial_accepted"):
                out[tid]["partial_accepts"] += 1
            if not rec.get("ok") and rec.get("status") not in {"OPEN_HOLES", "SEALED"}:
                codes = rec.get("diag_codes") or ([rec.get("code")] if rec.get("code") else [])
                out[tid]["errors"].extend(c for c in codes if c)
    return out


def cmd_grade(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    suite = getattr(args, "suite", "core")
    env, tasks, tids = load_suite_world(suite)
    telem = summarize_telemetry(ws, args.mode, tids)
    rows: list[dict[str, object]] = []
    for tid in tids:
        row = grade_single_task(ws, args.mode, tasks[tid], env)
        row.update(telem[tid])
        rows.append(row)
    print(json.dumps({"mode": args.mode, "suite": suite, "workspace": str(ws), "tasks": rows}, indent=2))
    return 0


def load_spike01_pinned_task3():
    if str(SPIKE01_DIR) not in sys.path:
        sys.path.insert(0, str(SPIKE01_DIR))
    from tasks import TaskSpec, build_task3

    orig = build_task3()
    dt = "(- now (Bucket_last_tick state))"
    refilled_smt = (
        f"(ite (= refill_per_tick 0) (Bucket_tokens state) "
        f"(ite (>= {dt} capacity) capacity "
        f"(ite (> (+ (Bucket_tokens state) (* {dt} refill_per_tick)) capacity) capacity "
        f"(+ (Bucket_tokens state) (* {dt} refill_per_tick)))))"
    )
    wait_smt = (
        "(ite (>= ref cost) 0 "
        "(ite (= refill_per_tick 0) (- 1) "
        "(div (+ (- cost ref) (- refill_per_tick 1)) refill_per_tick)))"
    )
    pinned_ok = (
        f"(=> res_is_ok (let ((ref {refilled_smt})) "
        f"(and (= (StepOut_allowed res_ok) (>= ref cost)) "
        f"(= (Bucket_tokens (StepOut_next res_ok)) (ite (>= ref cost) (- ref cost) ref)) "
        f"(= (Bucket_last_tick (StepOut_next res_ok)) now) "
        f"(= (StepOut_wait_ticks res_ok) {wait_smt}))))"
    )
    pinned_err = (
        "(=> (not res_is_ok) "
        "(ite (< now (Bucket_last_tick state)) (= (res_err_val res) LimiterErr_ClockRegression) "
        "(ite (<= cost 0) (= (res_err_val res) LimiterErr_InvalidCost) "
        "(and (> cost capacity) (= (res_err_val res) LimiterErr_CostExceedsCapacity)))))"
    )
    pinned_guard = (
        "(=> (and (>= now (Bucket_last_tick state)) (> cost 0) (<= cost capacity)) res_is_ok)"
    )
    posts = orig.postconditions_smt + (
        ("pinned_exact_transition", pinned_ok),
        ("pinned_exact_error", pinned_err),
        ("pinned_ok_when_valid", pinned_guard),
    )
    return dataclasses.replace(orig, postconditions_smt=posts)


def cmd_setup_h15(args: argparse.Namespace) -> int:
    if str(SPIKE01_DIR) not in sys.path:
        sys.path.insert(0, str(SPIKE01_DIR))
    from guides import get_guide

    ws = pathlib.Path(args.dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    task3 = load_spike01_pinned_task3()
    (ws / "GUIDE.md").write_text(get_guide(args.cell), encoding="utf-8")
    (ws / "TASKS.md").write_text("# Spike 02 H15 Retest — Pinned Ambiguity-Free Contract\n\n" + task3.prompt_md, encoding="utf-8")
    write_exec_wrapper(ws / "check", f"check-h15 --workspace '{ws}' --cell '{args.cell}'")
    print(json.dumps({"ok": True, "cell": args.cell, "dir": str(ws)}))
    return 0


def cmd_check_h15(args: argparse.Namespace) -> int:
    if str(SPIKE01_DIR) not in sys.path:
        sys.path.insert(0, str(SPIKE01_DIR))
    from ir import SpikeError, check_brick
    from mirage_s1 import parse_for_cell
    from z3_verify import verify_brick_z3

    ws = pathlib.Path(args.workspace).resolve()
    task3 = load_spike01_pinned_task3()
    attempt = count_events(ws, "task3", "check") + 1
    if attempt > MAX_F1_ATTEMPTS:
        print(json.dumps({"ok": False, "code": "CLI_LIMIT", "message": "Max 6 attempts reached"}))
        return 1
    fpath = pathlib.Path(args.file)
    if not fpath.is_absolute():
        fpath = ws / fpath
    src = fpath.read_text(encoding="utf-8")
    t0 = time.perf_counter()
    try:
        ast = parse_for_cell(args.cell, src)
        tb = check_brick(ast, task3.tenv, args.cell.endswith("_e1"))
        if tb.name != task3.brick_name or tb.params != task3.params or tb.return_ty != task3.return_ty:
            raise SpikeError("type", "T021_SIG", "Signature mismatch")
        z3_res = verify_brick_z3(tb, task3)
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"mode": "h15_pinned", "cell": args.cell, "op": "check", "task_id": "task3", "attempt": attempt, "ok": True, "phase": "pass", "code": "OK", "obligations_proved": z3_res["obligations_checked"], "elapsed_ms": ms})
        print(json.dumps({"ok": True, "task_id": "task3", "attempt": attempt, "merkle_hash": tb.merkle_hash, "obligations_proved": z3_res["obligations_checked"], "elapsed_ms": ms}))
        return 0
    except SpikeError as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_telemetry(ws, {"mode": "h15_pinned", "cell": args.cell, "op": "check", "task_id": "task3", "attempt": attempt, "ok": False, "phase": exc.phase, "code": exc.code, "message": exc.message[:240], "elapsed_ms": ms})
        out: dict[str, object] = {"ok": False, "task_id": "task3", "attempt": attempt, "phase": exc.phase, "code": exc.code, "message": exc.message}
        if exc.detail:
            out["detail"] = exc.detail
        print(json.dumps(out, indent=2))
        return 1


def cmd_grade_h15(args: argparse.Namespace) -> int:
    if str(SPIKE01_DIR) not in sys.path:
        sys.path.insert(0, str(SPIKE01_DIR))
    from ir import SpikeError, check_brick, eval_brick as eval_s1_brick
    from mirage_s1 import parse_for_cell
    from z3_verify import verify_brick_z3

    ws = pathlib.Path(args.workspace).resolve()
    task3 = load_spike01_pinned_task3()
    ext = "json" if args.cell.startswith("r3_") else "brick"
    fpath = ws / f"task3.{ext}"
    if not fpath.exists():
        print(json.dumps({"cell": args.cell, "z3_pass": False, "hidden_pass": False, "error": "missing_file"}))
        return 0
    try:
        ast = parse_for_cell(args.cell, fpath.read_text(encoding="utf-8"))
        tb = check_brick(ast, task3.tenv, args.cell.endswith("_e1"))
        verify_brick_z3(tb, task3)
        passed = sum(1 for a, exp in task3.hidden_cases if eval_s1_brick(tb, a) == exp)
        attempts = count_events(ws, "task3", "check")
        print(json.dumps({"cell": args.cell, "z3_pass": True, "hidden_pass": passed == len(task3.hidden_cases), "hidden_passed": passed, "hidden_total": len(task3.hidden_cases), "attempts": attempts, "merkle_hash": tb.merkle_hash}))
    except SpikeError as exc:
        print(json.dumps({"cell": args.cell, "z3_pass": False, "hidden_pass": False, "error": f"{exc.code}: {exc.message}"}))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mirage_s2")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_set = sub.add_parser("setup")
    p_set.add_argument("--mode", choices=["f1", "f3"], required=True)
    p_set.add_argument("--suite", choices=["core", "stress"], default="core")
    p_set.add_argument("--dir", required=True)
    p_chk = sub.add_parser("check")
    p_chk.add_argument("--suite", choices=["core", "stress"], default="core")
    p_chk.add_argument("--workspace", required=True)
    p_chk.add_argument("task_id")
    p_chk.add_argument("file")
    p_wb = sub.add_parser("wb")
    p_wb.add_argument("--suite", choices=["core", "stress"], default="core")
    p_wb.add_argument("--workspace", required=True)
    p_wb.add_argument("wb_cmd", choices=["open", "fill", "inspect", "seal"])
    p_wb.add_argument("task_id")
    p_wb.add_argument("hole_id", nargs="?", default=None)
    p_wb.add_argument("expr", nargs="?", default=None)
    p_wb.add_argument("--stdin", action="store_true")
    p_wb.add_argument("--batch", action="store_true")
    p_wb.add_argument("--file", default=None)
    p_gr = sub.add_parser("grade")
    p_gr.add_argument("--suite", choices=["core", "stress"], default="core")
    p_gr.add_argument("--workspace", required=True)
    p_gr.add_argument("--mode", choices=["f1", "f3"], required=True)
    sub.add_parser("run-ambiguity")
    p_sh15 = sub.add_parser("setup-h15")
    p_sh15.add_argument("--cell", choices=["r1_e2", "r2_e2", "r3_e2"], required=True)
    p_sh15.add_argument("--dir", required=True)
    p_ch15 = sub.add_parser("check-h15")
    p_ch15.add_argument("--workspace", required=True)
    p_ch15.add_argument("--cell", choices=["r1_e2", "r2_e2", "r3_e2"], required=True)
    p_ch15.add_argument("task_id")
    p_ch15.add_argument("file")
    p_gh15 = sub.add_parser("grade-h15")
    p_gh15.add_argument("--workspace", required=True)
    p_gh15.add_argument("--cell", choices=["r1_e2", "r2_e2", "r3_e2"], required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "wb":
        return cmd_wb(args)
    if args.cmd == "grade":
        return cmd_grade(args)
    if args.cmd == "run-ambiguity":
        print(json.dumps(run_ambiguity_suite(), indent=2))
        return 0
    if args.cmd == "setup-h15":
        return cmd_setup_h15(args)
    if args.cmd == "check-h15":
        return cmd_check_h15(args)
    return cmd_grade_h15(args)


if __name__ == "__main__":
    raise SystemExit(main())
