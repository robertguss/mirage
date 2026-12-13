"""C1.1. Change the information in the recipe, holding the evaluator fixed."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import decisions, longer, short
from evaluate import HERE, compare, digest, encode, resolve_witnesses, run

STUDY = HERE / "ablation"
GROUPS = {
    "neither": ("h1", "h7"),
    "example": ("h2", "h5"),
    "decision": ("h3", "h8"),
    "both": ("h4", "h6"),
}


def checked_recipe(group, v1, v2):
    expected = dict(v1)
    if group in ("decision", "both"):
        expected["decision"] = v2["decision"]
    if group in ("example", "both"):
        expected["examples"] = v2["examples"]
    data = (STUDY / "inputs" / f"{group}.json").read_bytes()
    assert json.loads(data) == expected
    return digest(data), expected["examples"]


def changed_errors(held, owner, baseline, example):
    """Compare paired disagreements. Later actions may depend on the first mismatch."""

    def mistakes(rows):
        return {
            i: next(
                got for got, want in zip(rows[i], owner[i], strict=True) if got != want
            )
            for i in held
            if rows[i] != owner[i]
        }

    before, after = mistakes(baseline), mistakes(example)
    fixed = before.keys() - after.keys()
    introduced = after.keys() - before.keys()
    return {
        "still_wrong": len(before.keys() & after.keys()),
        "corrected_refusals": sum(not before[i] for i in fixed),
        "corrected_approvals": sum(before[i] for i in fixed),
        "new_refusals": sum(not after[i] for i in introduced),
        "new_approvals": sum(after[i] for i in introduced),
    }


def measure(directory):
    baseline = json.loads((HERE / "results/observations.json").read_text())
    v1, v2 = [json.loads((HERE / "recipes" / f"v{v}.json").read_text()) for v in (1, 2)]
    histories = short() + longer()
    assert digest(encode(histories)) == baseline["corpus_sha256"]
    examples = [tuple(e["events"]) for e in v2["examples"]]
    inputs = histories + examples
    payload = encode(inputs)
    held = [i for i, h in enumerate(histories) if h not in examples]
    subsets = {
        "short": [i for i in held if len(histories[i]) <= 4],
        "longer": [i for i in held if len(histories[i]) > 4],
    }
    references = {
        p: [decisions(h, p) for h in histories]
        for p in ("sealed", "continuous", "permanent")
    }
    results = {}
    answers = {}
    for group, jobs in GROUPS.items():
        recipe_hash, shown = checked_recipe(group, v1, v2)
        for job in jobs:
            folder = STUDY / "programs" / job
            source = folder / "main.go"
            rows = run(source, payload, inputs, directory)
            outputs = rows[: len(histories)]
            answers[job] = outputs
            results[job] = {
                "input": group,
                "recipe_sha256": recipe_hash,
                "source_sha256": digest(source.read_bytes()),
                "notes_sha256": digest((folder / "assumptions.md").read_bytes()),
                "decisions_sha256": digest(encode(outputs)),
                "supplied_examples_passed": [
                    rows[len(histories) + i] == e["allowed"]
                    for i, e in enumerate(shown)
                ],
                "outside_v1": sum(
                    row != decisions(h, observed=row)
                    for h, row in zip(histories, outputs, strict=True)
                ),
                "matches_on_full_corpus": [
                    name for name, ref in references.items() if outputs == ref
                ],
                "against_owner_excluding_examples": {
                    name: compare(
                        [histories[i] for i in indices],
                        [references["sealed"][i] for i in indices],
                        [outputs[i] for i in indices],
                    )
                    for name, indices in subsets.items()
                },
            }
    witnesses = resolve_witnesses(
        baseline["probe"]["1"]["ambiguous_inputs"], histories, answers
    )
    assert [list(w["events"]) for w in witnesses] == [
        w["events"] for w in baseline["witnesses"]
    ]
    return {
        "protocol_sha256": digest((STUDY / "protocol.md").read_bytes()),
        "prompt_sha256": digest((STUDY / "prompt.txt").read_bytes()),
        "corpus_sha256": baseline["corpus_sha256"],
        "histories_excluding_examples": {name: len(s) for name, s in subsets.items()},
        "witnesses": witnesses,
        "effect_of_example_without_decision": {
            f"{a} vs {b}": changed_errors(
                held, references["sealed"], answers[a], answers[b]
            )
            for a in GROUPS["neither"]
            for b in GROUPS["example"]
        },
        "programs": results,
    }


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to keep the checks enabled.")
    with TemporaryDirectory() as tmp:
        print(json.dumps(measure(Path(tmp)), indent=2, sort_keys=True))
