"""B1/B2. Run from this directory or the repo root. See retention-protocol.md."""

import json
import subprocess
from collections import deque
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from handoff import collect, scar
from histories import EMPTY, EVENTS, calendar, explore, reference, request, unpack
from run import incident, policy
from world import HERE, build, cli, serve

STEPS = [("Alice", "Move", 2), ("Bob", "Book", 2)]
RULES = HERE / "move-contracts.json"
CHECKS = ("native", "fixed", "b1", "conditional", "full", "b1_and_full")


def visible(accepted, state):
    return [accepted, [hour for hour, _ in state]]


def observation(out):
    return visible(out["accepted"], unpack(out["state"]))


def candidates(answer):
    """Only the admission function changes. All edits retain the six common clauses."""
    other = "reissue" if answer == "carry" else "carry"
    base = policy(answer)
    yield "unchanged", policy(answer, answer)
    yield "equivalent", base.replace("x.left == 0 && x.right == 0", "x.right == 0 && x.left == 0")
    yield "reversal", policy(other)
    # Only change what happens on transfer alongside one shared reservation.
    on_occupied = 2 if answer == "carry" else 0
    prefix, body = base.split("\n{\n")
    variant = f"""    guard (!(x.previous == 1 && x.today == 2 &&
        ((x.left == 2 && x.right == 0) || (x.right == 2 && x.left == 0)))) else {{
        {on_occupied}
    }};"""
    yield "occupied_only", prefix + "\n{\n" + variant + "\n" + body
    yield (
        "no_sharing",
        base.split("    if (x.left == 0 && x.right == 0)")[0]
        + ("    if (x.left == 0 && x.right == 0) { issued } else { 0 }\n}\n"),
    )


def learn(binary, directory, answer):
    """Acquire the history from the approved service, then close that process."""
    world = directory / "approved"
    initial = directory / "start.mir"
    initial.write_text(policy("v1") + "\n" + (HERE / "calendar.mir").read_text())
    cli(binary, "init", world, HERE / "schema.mir", f"Room={initial}")
    with serve(binary, world) as service:
        incident(service)
        service.publish(policy("v2"))
        roots = list(explore(service, [EMPTY], 1, "exclusive"))
        service.publish(policy(answer, answer))
        events, outcomes = collect(service, STEPS)
        expected = [observation(out) for out in outcomes]
        assert expected[0][0] and expected[1][0] == (answer == "reissue")
        start = events[0]["args"][0]
        service.control("state", {"key": "room", "value": start})
        service.control("admit_scar", scar("move_final", events, 1, "ok.accepted", not expected[1][0]))
        service.check(scars=2)
    memory = {
        "initial": start,
        "requests": [ev["args"][1] for ev in events],
        "expected": expected,
        "decision": answer,
    }
    (directory / "case.json").write_text(json.dumps(memory))
    return roots, events


def replay(client, memory):
    """B1. The only calendar supplied is the starting one, restored with the image."""
    assert client.control("state") == {"room": memory["initial"]}
    observed = [observation(client.request(event)) for event in memory["requests"]]
    return {"accepted": observed == memory["expected"], "observed": observed}


def prove(binary, projected, contract, clauses, path):
    """B2. Check the projected body under the independent contract on its original domain."""
    header, body = projected["source"].split("\n{\n")
    if (
        header.splitlines()[0] != contract["signature"]
        or projected["brick"]["requires_count"]
        or projected["box"] != contract["slot"]
    ):
        raise ValueError("This experiment requires the original unrestricted admission interface")
    # No candidate preconditions, local verdicts or candidate-authored clauses enter this check.
    source = [projected["scoped_schema"], contract["signature"]]
    source.extend("    ensures " + clause for clause in clauses)
    path.write_text("\n".join(source) + "\n{\n" + body)
    p = subprocess.run(
        [binary, "check", path, "--z3"], check=False, text=True, capture_output=True, timeout=30
    )
    data = json.loads(p.stdout)
    if "bricks" not in data:
        raise RuntimeError(data)
    result = data["bricks"][0]["z3"]
    finding = {"accepted": result["ok"], "obligations": result["obligations_checked"]}
    if result["ok"]:
        assert p.returncode == 0 and finding["obligations"] == len(clauses)
    elif result["failed_code"] == "Z020_POSTCONDITION":
        finding["counterexample"] = {
            k[3:]: v for k, v in result["counterexample"].items() if k.startswith("x__")
        }
    elif result["failed_code"] == "Z009_SOLVER_TIMEOUT":
        finding["accepted"] = None
    else:
        raise RuntimeError(result)
    return finding


def adjudicate(client, roots, answer):
    """Check customer-visible outcomes for every finite continuation in the model."""
    pending = deque((root, root, root, []) for root in roots)
    seen = {(s, s) for s in roots}
    cache = {}
    witness = None
    while pending:
        actual, expected, start, steps = pending.popleft()
        for event in EVENTS:
            key = actual, event
            if key not in cache:
                out = client.request(request(event, 2), calendar(actual))
                cache[key] = out["accepted"], unpack(out["state"])
            ok, after = cache[key]
            want, target = reference(expected, event, 2, answer)
            if witness is None and visible(ok, after) != visible(want, target):
                witness = {
                    "start": start,
                    "steps": steps + [event],
                    "expected": visible(want, target),
                    "actual": visible(ok, after),
                }
            if (after, target) not in seen:
                seen.add((after, target))
                pending.append((after, target, start, steps + [event]))
    return {
        "pairs": len(seen),
        "transitions": len(seen) * len(EVENTS),
        "candidate_calls": len(cache),
        "witness": witness,
    }


def compare(binary, directory, name, source, roots, events):
    world = copytree(directory / "approved", directory / name)
    memory = json.loads((directory / "case.json").read_text())
    contract = json.loads(RULES.read_text())
    rule = contract["decisions"][memory["decision"]]
    with serve(binary, world) as trial:
        stage = trial.stage(source)
        result = subprocess.run(
            [binary, "fuzz", world, "--seeds", "16"], check=False, text=True, capture_output=True, timeout=30
        )
        report = json.loads(result.stdout)
        assert report["scars_checked"] == 2 and stage["z3"]["ok"]
        if report["ok"]:
            assert result.returncode == 0 and report["events_replayed"] > 3
        else:
            assert report["blocked_by"].startswith("SCAR:"), report

    # Keep native rejection separate from observing a candidate's actual behavior.
    # Construct the same isolated test rig for every row, including rejected candidates.
    lab = directory / (name + "-measure")
    program = directory / "candidate.mir"
    program.write_text(source + "\n" + (HERE / "calendar.mir").read_text())
    cli(binary, "init", lab, HERE / "schema.mir", f"Room={program}")
    proposed = cli(binary, "status", world)["manifest"]["candidate_hashes"]
    assert proposed == cli(binary, "status", lab)["manifest"]["active_hashes"]
    with serve(binary, lab) as trial:
        trial.control("state", {"key": "room", "value": memory["initial"]})
        scoped = cli(binary, "scope", lab, contract["slot"])
        assert stage["merkle_hash"] == scoped["brick"]["merkle_hash"]
        program.write_text(scoped["scoped_schema"] + "\n" + scoped["source"])
        recompiled = cli(binary, "check", program)["bricks"][0]["brick"]
        assert recompiled["merkle_hash"] == stage["merkle_hash"]
        fixed = [observation(trial.request(event, state)) for state, event in (e["args"] for e in events)]
        b1 = replay(trial, memory)
        laws = [rule["conditional"], rule["eligibility"]]
        partial = prove(binary, scoped, contract, laws[:1], directory / "conditional.mir")
        full = prove(binary, scoped, contract, laws, directory / "full.mir")
        outcome = adjudicate(trial, roots, memory["decision"])
    checks = {
        "native": report["ok"],
        "fixed": fixed == memory["expected"],
        "b1": b1["accepted"],
        "conditional": partial["accepted"],
        "full": full["accepted"],
        "b1_and_full": b1["accepted"] and full["accepted"],
    }
    return {
        "candidate": name,
        "hash": stage["merkle_hash"],
        "checks": checks,
        "native": {
            "obligations": stage["z3"]["obligations_checked"],
            "blocked_by": report["blocked_by"],
            "scars": report["scars_checked"],
            "events": report["events_replayed"],
        },
        "fixed": fixed,
        "chained": b1["observed"],
        "conditional": partial,
        "full": full,
        "oracle": outcome,
    }


def score(rows, check):
    totals = {"caught": 0, "missed": 0, "false_rejections": 0, "valid_passes": 0, "unknown": 0}
    for row in rows:
        accepted = row["checks"][check]
        if accepted is None:
            totals["unknown"] += 1
        elif row["oracle"]["witness"] is not None:
            totals["missed" if accepted else "caught"] += 1
        else:
            totals["valid_passes" if accepted else "false_rejections"] += 1
    return totals


def experiment(binary):
    results = {"contract": json.loads(RULES.read_text()), "cases": {}}
    rows = []
    for answer in ("carry", "reissue"):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            roots, events = learn(binary, directory, answer)
            memory = json.loads((directory / "case.json").read_text())
            trials = [
                compare(binary, directory, name, source, roots, events) for name, source in candidates(answer)
            ]
            assert len(roots) == 13
            assert len({row["hash"] for row in trials}) == len(trials)
            results["cases"][answer] = {"case": memory, "trials": trials}
            rows.extend(trials)
    results["scores"] = {name: score(rows, name) for name in CHECKS}
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so validation is enabled")
    print(json.dumps(experiment(build()), indent=2))
