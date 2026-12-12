import argparse
import json
import random
import shutil
import subprocess
import sys
import tempfile
from copy import deepcopy
from itertools import chain
from pathlib import Path
from statistics import mean

from build import HERE, build
from engine import advance, feedback, rejection, resume, simulate
from project import fixed_policies

SEEDS = range(32, 64)
UPGRADE_AFTER = 5


def check_freedom(image):
    rules = image["rules"]
    west, east = image["policies"]
    frozen = [
        {event: {action: rules[i][event][action]} for event, action in row.items()}
        for i, row in enumerate(west)
    ]
    assert rejection(frozen, west) is None
    assert rejection(frozen, east) is not None
    missing = [
        {"state": i, "event": event, "action": action, "expected_next": target}
        for i, row in enumerate(rules)
        for event, options in row.items()
        for action, target in options.items()
        if action not in frozen[i][event]
    ]
    assert len(missing) == 4
    image["scars"].append({"proposal": "freeze first policy", **missing[0]})
    broken = deepcopy(west)
    broken[image["live"]["state"]]["Order"] = "Decline"
    failure = rejection(rules, broken)
    assert failure and failure["legal"] == ["ShipWest", "ShipEast"]
    image["scars"].append(
        {
            "proposal": "decline with stock",
            "state": failure["state"],
            "event": failure["event"],
            "action": failure["tried"],
            "expected_next": None,
        }
    )
    for scar in image["scars"]:
        damaged = deepcopy(image)
        options = damaged["rules"][scar["state"]][scar["event"]]
        if scar["expected_next"] is None:
            options[scar["action"]] = scar["state"]
        else:
            del options[scar["action"]]
        try:
            resume(damaged, [])
        except ValueError as error:
            assert error.args == (scar,)
        else:
            raise AssertionError(scar)
    return {
        "inputs": sum(map(len, rules)),
        "lost_options": len(missing),
        "scars": image["scars"],
    }


def check_feedback(image):
    case = {
        "start": image["states"].index({"west": 2, "east": 1}),
        "event": "Order",
        "reply": {"ShipWest": "RestockWest"},
        "possible_replies": ["RestockWest", "RestockEast"],
        "tail": ["Order"] * 4,
    }
    unresolved = feedback(image, case)
    assert unresolved["winner"] == "undetermined"
    for reply, winner in (("RestockWest", "first"), ("RestockEast", "second")):
        model = {**case["reply"], "ShipEast": reply}
        resolved = feedback(image, {**case, "reply": model})
        assert resolved["winner"] == winner
    image["simulation"] = {"case": case, "observed": unresolved}
    return unresolved


def workload(seed, regime):
    stream = random.Random(seed)
    weather = random.Random(1000 + seed)
    days = []
    for day in range(30):
        if regime == "shift":
            east = day >= 15
        elif regime == "alternate":
            east = day % 2 == 1
        elif regime == "random":
            east = weather.choice([False, True])
        else:
            raise ValueError(regime)
        primary, other = "RestockWest", "RestockEast"
        if east:
            primary, other = other, primary
        events = []
        for _ in range(100):
            if stream.randrange(100) < 55:
                events.append("Order")
            else:
                events.append(primary if stream.randrange(100) < 90 else other)
        days.append(events)
    return days


def fixed(base, first):
    return {
        **base,
        "live": {**base["live"], "control": 0},
        "selector": [
            {"first": first, "next": dict.fromkeys(["First", "Tie", "Second"], 0)}
        ],
    }


def upgrade(image, candidate):
    old = image["selector"]
    if [row.keys() for row in old] != [row.keys() for row in candidate]:
        raise ValueError("incompatible control states")
    for before, after in zip(old, candidate, strict=True):
        if any(before[key] != after[key] for key in before if key != "next"):
            raise ValueError("control state meanings changed")
        if before["next"].keys() != after["next"].keys():
            raise ValueError("incompatible observations")
        if not all(0 <= target < len(candidate) for target in after["next"].values()):
            raise ValueError("unknown target")
    image["selector"] = candidate


def trial(base, candidate, days):
    arms = {
        "west": fixed(base, True),
        "east": fixed(base, False),
        "follow": deepcopy(base),
        "revised": deepcopy(base),
    }
    for i, events in enumerate(days):
        if i == UPGRADE_AFTER:
            assert arms["follow"] == arms["revised"]
            upgrade(arms["revised"], candidate)
        for image in arms.values():
            advance(image, events)
    return {name: image["live"]["score"] for name, image in arms.items()}


def study(base, candidate, regime):
    policies = list(fixed_policies(base["rules"]))
    assert len(policies) == 16
    assert all(rejection(base["rules"], policy) is None for policy in policies)
    rows = []
    for seed in SEEDS:
        days = workload(seed, regime)
        row = trial(base, candidate, days)
        events = list(chain.from_iterable(days))
        scores = [simulate(base, p, events)["score"] for p in policies]
        for i, name in enumerate(("west", "east")):
            assert row[name] == scores[policies.index(base["policies"][i])]
        row["best_fixed_in_hindsight"] = max(scores)
        rows.append(row)
    delta = [row["revised"] - row["follow"] for row in rows]
    return {
        "mean_shipped": {name: mean(row[name] for row in rows) for name in rows[0]},
        "revised_beats_every_fixed": sum(
            row["revised"] > row["best_fixed_in_hindsight"] for row in rows
        ),
        "revised_vs_follow": {
            "wins": sum(d > 0 for d in delta),
            "ties": delta.count(0),
            "losses": sum(d < 0 for d in delta),
        },
    }


def check_projection(image):
    rules = image["rules"]
    inputs = [(i, event) for i, row in enumerate(rules) for event in row]
    with tempfile.TemporaryDirectory() as folder:
        emitted = Path(folder) / "dispatch.rs"
        binary = Path(folder) / "dispatch"
        shutil.copy(HERE / "project.py", folder)
        (Path(folder) / "spec.json").write_text(json.dumps({"rules": rules}))
        source = subprocess.check_output(
            [sys.executable, "-I", "project.py", "spec.json"],
            cwd=folder,
            timeout=10,
        )
        emitted.write_bytes(source)
        subprocess.run(
            ["rustc", "--edition=2021", emitted, "-o", binary],
            cwd=folder,
            timeout=30,
            check=True,
        )
        output = subprocess.check_output(
            [binary],
            input="".join(f"{i} {e}\n" for i, e in inputs),
            text=True,
            cwd=folder,
            timeout=10,
        )
    policy = [{} for _ in rules]
    for (i, event), reply in zip(inputs, output.splitlines(), strict=True):
        action, target = reply.split()
        assert rules[i][event][action] == int(target)
        policy[i][event] = action
    assert policy not in image["policies"]
    assert rejection(rules, policy) is None
    return len(inputs)


def restart(base, candidate, save):
    days = workload(SEEDS.start, "alternate")
    image = resume(deepcopy(base), days[:UPGRADE_AFTER])
    upgrade(image, candidate)
    encoded = json.dumps(image, indent=2) + "\n"
    with tempfile.TemporaryDirectory() as folder:
        runner = shutil.copy(HERE / "engine.py", folder)
        (Path(folder) / "image.json").write_text(encoded)
        resumed = subprocess.check_output(
            [sys.executable, "-I", runner, "image.json"],
            cwd=folder,
            input=json.dumps(days[UPGRADE_AFTER:]),
            text=True,
            timeout=10,
        )
    expected = resume(image, days[UPGRADE_AFTER:])
    assert json.loads(resumed) == expected
    assert (
        feedback(json.loads(resumed), image["simulation"]["case"])
        == image["simulation"]["observed"]
    )
    assert expected["live"]["day"] == len(days)
    checks = check_projection(json.loads(encoded))
    if save:
        save.write_text(encoded)
    return {"after_resume": expected["live"], "rust_inputs_checked": checks}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path, help="Write the day-five checkpoint")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    base, candidate = build()
    report = {
        "freedom": check_freedom(base),
        "feedback": check_feedback(base),
        "restart": restart(base, candidate, args.save),
        "seeds": [SEEDS.start, SEEDS.stop - 1],
        "regimes": {
            name: study(base, candidate, name)
            for name in ("shift", "alternate", "random")
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
