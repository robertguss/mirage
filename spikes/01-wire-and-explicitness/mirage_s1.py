from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import time
from pathlib import Path

from guides import CELL_IDS, get_guide
from ir import BrickAST, SpikeError, TypedBrick, check_brick, eval_brick
from parse_json import parse_json
from parse_sexpr import parse_sexpr
from parse_ssa import parse_ssa
from parse_text import parse_text
from tasks import TaskSpec, get_all_tasks
from z3_verify import verify_brick_z3

SCRIPT_DIR = Path(__file__).resolve().parent


def cell_meta(cell: str) -> tuple[str, bool]:
    assert cell in CELL_IDS
    rep, exp = cell.split("_")
    return (rep, exp == "e1")


def parse_for_cell(cell: str, source: str) -> BrickAST:
    rep, explicit = cell_meta(cell)
    if rep == "r1":
        return parse_ssa(source, explicit)
    if rep == "r2":
        return parse_sexpr(source, explicit)
    if rep == "r3":
        return parse_json(source, explicit)
    assert rep == "r4"
    return parse_text(source, explicit)


def verify_source(cell: str, task: TaskSpec, source: str) -> tuple[dict[str, object], TypedBrick | None]:
    _, explicit = cell_meta(cell)
    t0 = time.monotonic()
    stats = {
        "bytes": len(source.encode("utf-8")),
        "chars": len(source),
        "lines": len([ln for ln in source.splitlines() if ln.strip()]),
    }
    try:
        ast = parse_for_cell(cell, source)
        if ast.name != task.brick_name:
            raise SpikeError("type", "T020_BRICK_NAME", f"Expected brick '{task.brick_name}', got '{ast.name}'")
        typed = check_brick(ast, task.tenv, explicit)
        if typed.params != task.params:
            raise SpikeError("type", "T021_PARAMS", f"Expected params {list(task.params)}, got {list(typed.params)}")
        if typed.return_ty != task.return_ty:
            raise SpikeError("type", "T022_RET", f"Expected return {task.return_ty}, got {typed.return_ty}")
        z3_res = verify_brick_z3(typed, task)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return (
            {
                "ok": True,
                "cell": cell,
                "task": task.task_id,
                "canonical_hash": typed.merkle_hash,
                "node_count": typed.node_count,
                "obligations_proved": z3_res["obligations_checked"],
                "elapsed_ms": elapsed_ms,
                **stats,
            },
            typed,
        )
    except SpikeError as err:
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return (
            {
                "ok": False,
                "cell": cell,
                "task": task.task_id,
                "phase": err.phase,
                "code": err.code,
                "message": err.message,
                "detail": err.detail,
                "elapsed_ms": elapsed_ms,
                **stats,
            },
            None,
        )


def run_hidden_tests(typed: TypedBrick, task: TaskSpec) -> dict[str, object]:
    passed = 0
    failures: list[dict[str, object]] = []
    for idx, (inp, expected) in enumerate(task.hidden_cases):
        try:
            got = eval_brick(typed, inp)
        except SpikeError as err:
            failures.append({"case": idx, "error": err.code, "message": err.message})
            continue
        if got == expected:
            passed += 1
        else:
            failures.append({"case": idx, "expected": expected, "got": got})
    total = len(task.hidden_cases)
    return {"passed": passed, "total": total, "all_passed": passed == total, "failures": failures[:5]}


def append_telemetry(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def cmd_check(args: argparse.Namespace) -> int:
    tasks = get_all_tasks()
    assert args.task in tasks
    task = tasks[args.task]
    source = Path(args.file).read_text(encoding="utf-8")
    res, _ = verify_source(args.cell, task, source)
    if args.telemetry:
        tpath = Path(args.telemetry)
        prior = 0
        if tpath.exists():
            for ln in tpath.read_text(encoding="utf-8").splitlines():
                if ln.strip() and json.loads(ln).get("task") == args.task:
                    prior += 1
        entry = {"ts_ms": int(time.time() * 1000), "attempt": prior + 1, **res}
        append_telemetry(tpath, entry)
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0 if res["ok"] else 1


def cmd_grade(args: argparse.Namespace) -> int:
    tasks = get_all_tasks()
    work_dir = Path(args.dir)
    out: dict[str, object] = {"cell": args.cell, "dir": str(work_dir), "tasks": {}}
    all_ok = True
    ext = ".json" if args.cell.startswith("r3_") else ".brick"
    for tid, task in tasks.items():
        fpath = work_dir / f"{tid}{ext}"
        if not fpath.exists():
            out["tasks"][tid] = {"exists": False, "check_ok": False, "hidden_ok": False}
            all_ok = False
            continue
        source = fpath.read_text(encoding="utf-8")
        res, typed = verify_source(args.cell, task, source)
        if typed is None:
            out["tasks"][tid] = {"exists": True, "check_ok": False, "hidden_ok": False, "check": res}
            all_ok = False
            continue
        ht = run_hidden_tests(typed, task)
        out["tasks"][tid] = {
            "exists": True,
            "check_ok": True,
            "hidden_ok": ht["all_passed"],
            "hidden_passed": ht["passed"],
            "hidden_total": ht["total"],
            "hidden_failures": ht["failures"],
            "bytes": res["bytes"],
            "chars": res["chars"],
            "lines": res["lines"],
            "node_count": res["node_count"],
            "canonical_hash": res["canonical_hash"],
        }
        if not ht["all_passed"]:
            all_ok = False
    out["all_passed"] = all_ok
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0 if all_ok else 1


def cmd_setup(args: argparse.Namespace) -> int:
    assert args.cell in CELL_IDS
    out_dir = Path(args.dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = ".json" if args.cell.startswith("r3_") else ".brick"
    (out_dir / "GUIDE.md").write_text(get_guide(args.cell), encoding="utf-8")
    tasks = get_all_tasks()
    tasks_md = (
        f"# Mirage Spike 01 Tasks (`{args.cell}`)\n\n"
        f"Write three bricks in this directory: `task1{ext}`, `task2{ext}`, and `task3{ext}`.\n"
        f"Check each file with `./check task1 task1{ext}`, `./check task2 task2{ext}`, and `./check task3 task3{ext}`.\n"
        "You must NOT read any files outside this directory. Only `GUIDE.md`, `TASKS.md`, and `./check` are permitted.\n\n"
        + "\n".join(t.prompt_md for t in tasks.values())
    )
    (out_dir / "TASKS.md").write_text(tasks_md, encoding="utf-8")
    checker = out_dir / "check"
    checker.write_text(
        "#!/bin/sh\n"
        f'exec python3 -B "{SCRIPT_DIR / "mirage_s1.py"}" check --cell "{args.cell}" '
        f'--telemetry "{out_dir / "telemetry.jsonl"}" --task "$1" --file "$2"\n',
        encoding="utf-8",
    )
    os.chmod(checker, os.stat(checker).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(json.dumps({"ok": True, "cell": args.cell, "dir": str(out_dir), "ext": ext}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="mirage_s1")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_chk = sub.add_parser("check")
    p_chk.add_argument("--cell", choices=CELL_IDS, required=True)
    p_chk.add_argument("--task", required=True)
    p_chk.add_argument("--file", required=True)
    p_chk.add_argument("--telemetry", default="")
    p_grd = sub.add_parser("grade")
    p_grd.add_argument("--cell", choices=CELL_IDS, required=True)
    p_grd.add_argument("--dir", required=True)
    p_set = sub.add_parser("setup")
    p_set.add_argument("--cell", choices=CELL_IDS, required=True)
    p_set.add_argument("--dir", required=True)
    args = parser.parse_args()
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "grade":
        return cmd_grade(args)
    return cmd_setup(args)


if __name__ == "__main__":
    sys.exit(main())
