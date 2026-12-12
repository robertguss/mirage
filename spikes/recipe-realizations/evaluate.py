"""Score frozen C1 programs. Run from the repository with Python 3.10+, Go, Node, Cargo and Z3."""

import hashlib
import json
import subprocess
import sys
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import decisions, longer, short
from probe import probe

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TARGETS = {
    "python-v1": "main.py",
    "node-v1": "main.mjs",
    "go-v1": "main.go",
    "go-v2": "main.go",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(lines):
    return "".join(
        json.dumps(item, separators=(",", ":")) + "\n" for item in lines
    ).encode()


def run(name, payload, cases, directory):
    source = HERE / "realizations" / name / TARGETS[name]
    if source.suffix == ".go":
        exe = directory / name
        subprocess.run(["go", "build", "-o", exe, source], check=True, timeout=120)
        command = [exe]
    else:
        command = [sys.executable if source.suffix == ".py" else "node", source]
    raw = subprocess.run(
        command,
        cwd=directory,
        input=payload,
        stdout=subprocess.PIPE,
        check=True,
        timeout=60,
    )
    answers = [json.loads(line) for line in raw.stdout.splitlines()]
    prefixes = {}
    for events, row in zip(cases, answers, strict=True):
        assert (
            isinstance(row, list)
            and len(row) == len(events)
            and all(type(v) is bool for v in row)
        )
        for index, value in enumerate(row, 1):
            prefix = events[:index]
            assert prefixes.setdefault(prefix, value) == value, (name, prefix)
    return answers


def compare(cases, expected, actual):
    failures = 0
    first = None
    for history, want, got in zip(cases, expected, actual, strict=True):
        if want != got:
            failures += 1
            if first is None:
                first = {"events": history, "expected": want, "actual": got}
    return {"mismatched_histories": failures, "first": first}


def controls(cases):
    policies = ("sealed", "continuous", "permanent", "deny_all")
    results = {}
    for policy in policies:
        wrong = outside = 0
        for h in cases:
            row = [False] * len(h) if policy == "deny_all" else decisions(h, policy)
            wrong += row != decisions(h)
            outside += row != decisions(h, observed=row)
        results[policy] = {"outside_v1": outside, "against_owner": wrong}
    assert results["sealed"] == {"outside_v1": 0, "against_owner": 0}
    for policy in ("continuous", "permanent"):
        assert (
            results[policy]["outside_v1"] == 0 and results[policy]["against_owner"] > 0
        )
    assert results["deny_all"]["outside_v1"] > 0
    return results


def resolve_witnesses(questions, cases, answers):
    """Ground each solver result in a shortest reachable editorial history.

    At a first publication attempt the three independent interpretations
    compute the three flags in the projection. No terminal outcome precedes it.
    """
    found = []
    for flags in questions:
        for index, history in enumerate(cases):
            if not history or history[-1] != "O publish" or "O publish" in history[:-1]:
                continue
            if flags == {
                "two_continuous": decisions(history, "continuous")[-1],
                "quorum_reached": decisions(history, "sealed")[-1],
                "two_ever": decisions(history, "permanent")[-1],
            }:
                found.append(
                    {
                        "inputs": flags,
                        "events": history,
                        "owner": decisions(history)[-1],
                        "observed": {
                            name: rows[index][-1] for name, rows in answers.items()
                        },
                    }
                )
                break
        else:
            raise AssertionError(f"No concrete history found for {flags}")
    return found


def evaluate(binary, directory, initial):
    versions = [1] if initial else [1, 2]
    names = [name for name in TARGETS if int(name[-1]) in versions]
    groups = {"short": short(), "longer": longer()}
    cases = groups["short"] + groups["longer"]
    assert len(set(cases)) == len(cases)
    recipes = {}
    for version in versions:
        data = (HERE / "recipes" / f"v{version}.json").read_bytes()
        spec = json.loads(data)
        assert spec["revision"] == version
        recipes[version] = spec
        # Do not let the choice of teaching examples change the graded corpus.
        for example in spec["examples"]:
            assert decisions(example["events"]) == example["allowed"]
    examples = recipes[versions[-1]]["examples"]
    assert examples[: len(recipes[1]["examples"])] == recipes[1]["examples"]
    taught = {tuple(e["events"]) for e in examples}
    inputs = cases + [tuple(e["events"]) for e in examples]
    payload = encode(inputs)
    report = {
        "protocol_sha256": digest((HERE / "protocol.md").read_bytes()),
        "corpus_sha256": digest(encode(cases)),
        "recipes": {
            v: digest((HERE / "recipes" / f"v{v}.json").read_bytes()) for v in versions
        },
        "probe": {v: probe(binary, directory, v) for v in versions},
        "controls": controls(groups["short"]),
        "candidates": {},
        "groups": {},
    }
    answers = {}
    for name in names:
        rows = run(name, payload, inputs, directory)
        answers[name] = rows[: len(cases)]
        report["candidates"][name] = {
            "source_sha256": digest(
                (HERE / "realizations" / name / TARGETS[name]).read_bytes()
            ),
            "decisions_sha256": digest(encode(answers[name])),
            "examples_passed": [
                row == ex["allowed"]
                for row, ex in zip(rows[len(cases) :], examples, strict=True)
            ],
        }
    questions = report["probe"][1]["ambiguous_inputs"]
    assert len(questions) == 2
    report["witnesses"] = resolve_witnesses(questions, groups["short"], answers)
    offset = 0
    for group, histories in groups.items():
        rows = {
            name: output[offset : offset + len(histories)]
            for name, output in answers.items()
        }
        offset += len(histories)
        expected = [decisions(h) for h in histories]
        shared = {
            name: [
                decisions(h, observed=row)
                for h, row in zip(histories, answers_for_name, strict=True)
            ]
            for name, answers_for_name in rows.items()
        }
        report["groups"][group] = {
            "histories": len(histories),
            "steps": sum(map(len, histories)),
            "histories_outside_examples": len(set(histories) - taught),
            "owner_mismatches_outside_examples": {
                name: sum(
                    actual != want and history not in taught
                    for history, actual, want in zip(
                        histories, row, expected, strict=True
                    )
                )
                for name, row in rows.items()
            },
            "outside_v1": {
                name: compare(histories, shared[name], row)
                for name, row in rows.items()
            },
            "against_owner": {
                name: compare(histories, expected, row) for name, row in rows.items()
            },
            "pairwise": {
                f"{a} vs {b}": compare(histories, rows[a], rows[b])[
                    "mismatched_histories"
                ]
                for a, b in combinations(names, 2)
            },
        }
    return report


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to keep checks enabled.")
    subprocess.run(
        ["cargo", "build", "--locked", "--bin", "mirage"], cwd=ROOT, check=True
    )
    with TemporaryDirectory() as tmp:
        report = evaluate(
            ROOT / "target/debug/mirage", Path(tmp), "--initial" in sys.argv
        )
        print(json.dumps(report, indent=2, sort_keys=True))
