import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def find_mirage() -> str:
    env_bin = os.environ.get("MIRAGE_BIN")
    if env_bin:
        return env_bin
    candidate = ROOT.parent.parent / "target" / "debug" / "mirage"
    if candidate.exists():
        return str(candidate)
    return "mirage"


def run_mirage(mirage: str, args: list[str], stdin_data: str | None = None) -> dict:
    proc = subprocess.run(
        [mirage, *args],
        input=stdin_data,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"mirage {' '.join(args)} failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}")
    return json.loads(proc.stdout)


def initial_obligations() -> list[dict]:
    return [
        {
            "id": "ob_v0_approve_valid_claim",
            "title": "Valid claim within cap deducts exact approved cents from desk budget",
            "status": "authorized",
            "rationale": "Baseline v0 contract: approved stipend claims spend exact sanitized amount and redact PII.",
            "scope": {"slots": ["Desk.triage"], "tags": ["v0", "budget"]},
            "kind": "capability",
            "trajectory": {
                "steps": [
                    {
                        "box": "Desk.triage",
                        "args": [
                            {"requested_cents": 4500, "voucher_code": "SPRING_26"},
                            {"student_ssn_last4": "4821", "household_income_cents": 3200000},
                            50000,
                            50000,
                        ],
                    }
                ]
            },
            "expected_assertion": {
                "step": 0,
                "json_path_eq": {"path": "remaining_budget", "value": 45500},
            },
        },
        {
            "id": "ob_v0_reject_over_cap_preserves_budget",
            "title": "Claim above per-ticket cap is rejected with zero budget spent",
            "status": "authorized",
            "rationale": "Baseline v0 contract: out-of-range claims cannot deduct from desk budget.",
            "scope": {"slots": ["Desk.triage"], "tags": ["v0", "budget"]},
            "kind": "capability",
            "trajectory": {
                "steps": [
                    {
                        "box": "Desk.triage",
                        "args": [
                            {"requested_cents": 25000, "voucher_code": "BIG"},
                            {"student_ssn_last4": "9012", "household_income_cents": 8500000},
                            50000,
                            50000,
                        ],
                    }
                ]
            },
            "expected_assertion": {
                "step": 0,
                "json_path_eq": {"path": "remaining_budget", "value": 50000},
            },
        },
    ]


def initial_impact_manifest() -> dict:
    return {
        "capability": "beacon.claim_triage",
        "slot": "Desk.triage",
        "proposal": "Beacon Desk v0 baseline triage, budget conservation, and staff dashboard",
        "watched_files": [
            {"path": "mirage/schema.mir"},
            {"path": "mirage/desk.mir"},
            {"path": "server.py"},
            {"path": "views/desk.html"},
        ],
        "consumers": [
            {
                "id": "staff_desk_flow",
                "file": "server.py",
                "audience": "staff",
                "probe": {
                    "kind": "command",
                    "argv": ["python3", "scripts/probe_consumers.py", "staff_desk_flow"],
                    "timeout_ms": 15000,
                },
                "expect": {"json_path_eq": {"path": "ok", "value": True}},
            }
        ],
    }


def main() -> None:
    mirage = find_mirage()
    mirage_dir = ROOT / ".mirage"
    if mirage_dir.exists():
        shutil.rmtree(mirage_dir)
    run_mirage(
        mirage,
        [
            "init",
            str(ROOT),
            str(ROOT / "mirage" / "schema.mir"),
            f"Desk.triage={ROOT / 'mirage' / 'desk.mir'}",
        ],
    )
    for ob in initial_obligations():
        run_mirage(mirage, ["obligate", "add", str(ROOT), "--stdin"], json.dumps(ob))
    impact_path = mirage_dir / "impact.json"
    impact_path.write_text(json.dumps(initial_impact_manifest(), indent=2) + "\n")
    run_mirage(mirage, ["fuzz", str(ROOT), "--seeds", "24"])
    run_mirage(mirage, ["commit", str(ROOT)])
    impact = run_mirage(mirage, ["impact", str(ROOT), "--record-hashes"])
    if not impact.get("ship_ready"):
        raise RuntimeError(f"v0 impact not ship_ready: {json.dumps(impact, indent=2)}")
    print(json.dumps({"ok": True, "world": str(ROOT), "impact_summary": impact.get("summary")}))


if __name__ == "__main__":
    main()
