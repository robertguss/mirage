import itertools
import json
import subprocess
import tempfile
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVENTS = ("Fresh", "Retry", "Reset")
FLAGS = (False, True)
QUOTAS = tuple(itertools.product(range(3), FLAGS))
FIELDS = ("remaining", "retry")
ROOTS = {"new_window": (2, False), "imported": (2, True)}
FILLS = {
    "unchanged": "Decision { remaining: q.remaining, retry: q.retry, start: false }",
    "charged": """Decision {
            remaining: if (q.retry) { int_max(0, q.remaining - 1) } else { q.remaining },
            retry: false,
            start: q.retry
        }""",
    "assumes_spent": """Decision {
            remaining: q.remaining,
            retry: false,
            start: q.retry && q.remaining < 2
        }""",
    "free": "Decision { remaining: q.remaining, retry: false, start: q.retry }",
}
GRANT = "ensures e != Event::Retry || (result.start == q.retry && !result.retry)"


def build():
    result = subprocess.run(
        ["cargo", "build", "--locked", "--bin", "mirage", "--message-format=json"],
        cwd=HERE.parents[1],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        timeout=180,
    )
    for line in result.stdout.splitlines():
        entry = json.loads(line)
        if entry.get("executable") and entry["target"]["name"] == "mirage":
            return entry["executable"]
    raise RuntimeError("Cargo did not report a mirage executable")


def invoke(binary, *args, allow_postcondition=False):
    result = subprocess.run(
        [binary, *args], check=False, text=True, stdout=subprocess.PIPE, timeout=30
    )
    data = json.loads(result.stdout)
    if result.returncode == 0 and data["ok"]:
        return data
    if (
        allow_postcondition
        and result.returncode == 1
        and "bricks" in data
        and data["bricks"][0]["z3"]["failed_code"] == "Z020_POSTCONDITION"
    ):
        return data
    raise RuntimeError(result.stdout)


def evaluate(binary, path, name, *args):
    return invoke(binary, "eval", path, name, json.dumps(args))["result"]


def transitions(binary, path):
    table = {}
    for quota, event in itertools.product(QUOTAS, EVENTS):
        remaining, retry = quota
        q = {"remaining": remaining, "retry": retry}
        out = evaluate(binary, path, "admit", q, event)
        after = (out["remaining"], out["retry"])
        if after not in QUOTAS:
            raise ValueError(out)
        table[quota, event] = (after, out["start"])
    return table


def monitor(binary):
    path = HERE / "promise.mir"
    invoke(binary, "check", path, "--z3", "--audit-rules")
    return {
        args: evaluate(binary, path, "expect", *args)
        for args in itertools.product(FLAGS, EVENTS, FLAGS)
    }


def future_classes(old):
    classes = dict.fromkeys(QUOTAS, 0)
    for _ in QUOTAS:
        labels, refined = {}, {}
        for q in QUOTAS:
            signature = []
            for event in EVENTS:
                if event != "Retry":
                    after, start = old[q, event]
                    signature.append((start, classes[after]))
            refined[q] = labels.setdefault(tuple(signature), len(labels))
        if refined == classes:
            return classes
        classes = refined
    raise RuntimeError("Partition failed to stabilize")


def infer_preservation(old):
    classes = future_classes(old)
    for size in range(1, len(FIELDS) + 1):
        for indices in itertools.combinations(range(len(FIELDS)), size):
            equivalent = all(
                (classes[old[q, "Retry"][0]] == classes[after])
                == all(q[i] == after[i] for i in indices)
                for q, after in itertools.product(QUOTAS, repeat=2)
            )
            if equivalent:
                terms = [f"result.{FIELDS[i]} == q.{FIELDS[i]}" for i in indices]
                return "ensures e != Event::Retry || " + " && ".join(terms)
    raise ValueError("No exact field projection for future behavior")


def explore(old, new, promise, initial):
    root = (initial, initial, initial[1])
    seen = {root}
    queue = deque([(root, [])])
    checked = 0
    for _ in range(len(QUOTAS) ** 2 * len(FLAGS)):
        if not queue:
            break
        (a, b, owed), prefix = queue.popleft()
        for event in EVENTS:
            a1, old_start = old[a, event]
            b1, new_start = new[b, event]
            expected = promise[owed, event, old_start]
            step = {
                "event": event,
                "old_start": old_start,
                "new_start": new_start,
                "required_start": expected["start"],
                "old_left": a1[0],
                "new_left": b1[0],
            }
            checked += 1
            if new_start != expected["start"]:
                return {
                    "verdict": "counterexample",
                    "shortest_history": prefix + [step],
                }
            state = (a1, b1, expected["owed"])
            if state not in seen:
                seen.add(state)
                queue.append((state, prefix + [step]))
    if queue or checked != len(seen) * len(EVENTS):
        raise RuntimeError("Incomplete state exploration")
    return {
        "verdict": "holds_in_model",
        "reachable_states": len(seen),
        "transitions": checked,
    }


def verify_added_laws(binary, path, program, *laws):
    if program.count("\n{\n") != 1:
        raise ValueError("Expected a single admit body")
    strengthened = program.replace("\n{\n", "\n    " + "\n    ".join(laws) + "\n{\n")
    path.write_text(strengthened, encoding="utf-8")
    checked = invoke(binary, "check", path, "--z3", allow_postcondition=True)
    return checked["bricks"][0]["z3"]["failed_code"] or "passed"


def experiment(binary, directory):
    path = HERE / "quota.mir"
    template = path.read_text(encoding="utf-8")
    holes = invoke(binary, "check", path, "--allow-holes")["holes"]
    if holes != [{"name": "rerun", "expected_ty": "Decision"}]:
        raise ValueError(holes)
    promise = monitor(binary)
    programs, tables, reports = {}, {}, {}
    for name, fill in FILLS.items():
        path = directory / f"{name}.mir"
        programs[name] = template.replace("?rerun", fill)
        path.write_text(programs[name], encoding="utf-8")
        brick = invoke(binary, "check", path, "--z3", "--audit-rules")["bricks"][0]
        tables[name] = transitions(binary, path)
        reports[name] = {
            "original_hash": brick["brick"]["merkle_hash"],
            "original_obligations": brick["z3"]["obligations_checked"],
            "original_audit": brick["rule_audit"],
        }
    old = tables["unchanged"]
    rule = infer_preservation(old)
    outside = [key for key in old if key[1] != "Retry"]
    for name, new in tables.items():
        path = directory / f"{name}_with_laws.mir"
        reports[name].update(
            same_state_matches=sum(old[key] == new[key] for key in outside),
            same_state_cases=len(outside),
            history={k: explore(old, new, promise, q) for k, q in ROOTS.items()},
            preservation=verify_added_laws(binary, path, programs[name], rule),
            both_laws=verify_added_laws(binary, path, programs[name], rule, GRANT),
        )
    return {"inferred": rule, "supplied": GRANT, "candidates": reports}


def check_results(results):
    expected = {
        "unchanged": (["Fresh", "Retry"], ["Retry"]),
        "charged": (["Fresh", "Retry", "Fresh"], ["Fresh", "Retry", "Fresh"]),
        "assumes_spent": ([], ["Retry"]),
        "free": ([], []),
    }
    for name, cases in expected.items():
        report = results["candidates"][name]
        for root, events in zip(ROOTS, cases, strict=True):
            history = report["history"][root]
            actual = [step["event"] for step in history.get("shortest_history", [])]
            if actual != events or (history["verdict"] == "holds_in_model") != (
                not events
            ):
                raise AssertionError(report)
        if (
            report["same_state_matches"] != 12
            or report["original_audit"]["mutants_killed"] != 3
        ):
            raise AssertionError(report)
        if (report["preservation"] == "passed") != (name != "charged"):
            raise AssertionError(report)
        if (report["both_laws"] == "passed") != (name == "free"):
            raise AssertionError(report)
    for root, states in (("new_window", 5), ("imported", 7)):
        history = results["candidates"]["free"]["history"][root]
        if history["reachable_states"] != states or history[
            "transitions"
        ] != states * len(EVENTS):
            raise AssertionError(history)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        reports = experiment(build(), Path(tmp))
    check_results(reports)
    print(json.dumps(reports, indent=2))
