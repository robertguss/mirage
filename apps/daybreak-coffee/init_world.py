import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def find_mirage_bin():
    env_bin = os.environ.get("MIRAGE_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    for parent in [HERE, *HERE.parents]:
        for rel in ("target/debug/mirage", "target/release/mirage"):
            candidate = parent / rel
            if candidate.exists():
                return str(candidate)
    return "mirage"


def run_mirage(binary, args, stdin_text=None):
    proc = subprocess.run(
        [binary, *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"mirage {' '.join(args)} failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def bootstrap(world_dir=HERE, binary=None):
    world_dir = Path(world_dir)
    mirage_dir = world_dir / ".mirage"
    if mirage_dir.exists():
        shutil.rmtree(mirage_dir)
    exe = binary or find_mirage_bin()
    run_mirage(
        exe,
        [
            "init",
            str(world_dir),
            str(world_dir / "mirage/schema.mir"),
            f"Coffee.step={world_dir / 'mirage/coffee.mir'}",
        ],
    )
    obligations = [
        {
            "id": "ob_place_prepare_collect",
            "title": "Standard drink lifecycle Place -> Prepare -> Collect succeeds",
            "status": "authorized",
            "rationale": "Core Daybreak Coffee order fulfillment lifecycle",
            "scope": {"slots": ["Coffee.step"], "tags": ["lifecycle"]},
            "kind": "capability",
            "trajectory": {
                "initial_state": {"order": {"phase": "New", "pickup_key": 0}},
                "steps": [
                    {
                        "box": "Coffee.step",
                        "state_key": "order",
                        "state_arg_index": 0,
                        "args": ["Place", 1],
                    },
                    {
                        "box": "Coffee.step",
                        "state_key": "order",
                        "state_arg_index": 0,
                        "args": ["Prepare", 2],
                    },
                    {
                        "box": "Coffee.step",
                        "state_key": "order",
                        "state_arg_index": 0,
                        "args": ["Collect", 3],
                    },
                ],
            },
            "expected_assertion": {
                "step": 2,
                "json_path_eq": {"path": "state.phase", "value": "Collected"},
            },
        },
        {
            "id": "ob_no_premature_collect",
            "title": "Waiting drink cannot be collected before being prepared",
            "status": "authorized",
            "rationale": "Prevent marking an unmade drink as picked up",
            "scope": {"slots": ["Coffee.step"], "tags": ["lifecycle"]},
            "kind": "forbidden",
            "trajectory": {
                "initial_state": {"order": {"phase": "New", "pickup_key": 0}},
                "steps": [
                    {
                        "box": "Coffee.step",
                        "state_key": "order",
                        "state_arg_index": 0,
                        "args": ["Place", 1],
                    },
                    {
                        "box": "Coffee.step",
                        "state_key": "order",
                        "state_arg_index": 0,
                        "args": ["Collect", 2],
                    },
                ],
            },
            "forbidden_assertion": {
                "step": 1,
                "json_path_eq": {"path": "accepted", "value": True},
            },
        },
    ]
    for ob in obligations:
        run_mirage(
            exe,
            ["obligate", "add", str(world_dir), "--stdin"],
            stdin_text=json.dumps(ob),
        )
    impact_manifest = {
        "capability": "coffee.order_flow",
        "slot": "Coffee.step",
        "proposal": "Baseline Daybreak Coffee order placement, preparation, pickup board ordering, and collection",
        "watched_files": [
            {"path": "server.py"},
            {"path": "views/counter.html"},
            {"path": "views/board.html"},
            {"path": "mirage/schema.mir"},
            {"path": "mirage/coffee.mir"},
        ],
        "consumers": [
            {
                "id": "staff_counter",
                "file": "views/counter.html",
                "audience": "staff",
                "probe": {
                    "kind": "command",
                    "argv": [
                        sys.executable,
                        "scripts/probe_consumers.py",
                        "--consumer",
                        "staff_counter",
                    ],
                    "timeout_ms": 15000,
                },
                "expect": {
                    "json_path_eq": {"path": "ready_numbers", "value": [102, 101]},
                },
            },
            {
                "id": "customer_board",
                "file": "views/board.html",
                "audience": "customer",
                "probe": {
                    "kind": "command",
                    "argv": [
                        sys.executable,
                        "scripts/probe_consumers.py",
                        "--consumer",
                        "customer_board",
                    ],
                    "timeout_ms": 15000,
                },
                "expect": {
                    "json_path_eq": {"path": "displayed_numbers", "value": [102, 101]},
                },
            },
        ],
    }
    (mirage_dir / "impact.json").write_text(
        json.dumps(impact_manifest, indent=2) + "\n", encoding="utf-8"
    )
    run_mirage(exe, ["fuzz", str(world_dir), "--seeds", "16"])
    run_mirage(exe, ["commit", str(world_dir)])
    return run_mirage(exe, ["impact", str(world_dir), "--record-hashes"])


if __name__ == "__main__":
    print(json.dumps(bootstrap(), indent=2))
