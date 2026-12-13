import json
import subprocess
import sys
from itertools import product
from pathlib import Path

from engine import rejection

HERE = Path(__file__).resolve().parent
STATES = [{"west": w, "east": e} for w, e in product(range(3), repeat=2)]
EVENTS = ["Order", "RestockWest", "RestockEast"]
REWARD = {"ShipWest": 1, "ShipEast": 1, "Refill": 0, "Decline": 0}
WINNERS = ["First", "Tie", "Second"]
CONTROLS = [
    {"first": first, "previous": signal, "evidence": score}
    for first, signal, score in product([True, False], WINNERS, range(5))
]


def compile_mirage():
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
    raise RuntimeError("Missing Mirage executable")


def checked(binary, file, name):
    path = HERE / file
    command = [binary, "check", path, "--z3", "--audit-rules"]
    report = json.loads(subprocess.check_output(command, timeout=30))
    (brick,) = report["bricks"]
    if not (report["ok"] and brick["z3"]["ok"] and not report["holes"]):
        raise ValueError(report)

    def evaluate(*args):
        command = [binary, "eval", path, name, json.dumps(args)]
        reply = json.loads(subprocess.check_output(command, timeout=10))
        if not reply["ok"] or reply["merkle_hash"] != brick["brick"]["merkle_hash"]:
            raise ValueError(reply)
        return reply["result"]

    return evaluate


def transitions(offer):
    rules = []
    for stock in STATES:
        row = {event: {} for event in EVENTS}
        for event, action in product(EVENTS, REWARD):
            result = offer(stock, event, action)
            if result["legal"]:
                row[event][action] = STATES.index(result["stock"])
        if not all(row.values()):
            raise ValueError(row)
        rules.append(row)
    return rules


def provider(command, rules):
    inputs = list(product(STATES, EVENTS))
    output = subprocess.check_output(
        command, input=json.dumps(inputs), text=True, timeout=10
    )
    policy = [{} for _ in STATES]
    for (stock, event), action in zip(inputs, json.loads(output), strict=True):
        policy[STATES.index(stock)][event] = action
    if failure := rejection(rules, policy):
        raise ValueError(failure)
    return policy


def selector(select, adapt):
    return [
        {
            **state,
            "next": {
                signal: CONTROLS.index(select(state, signal, adapt))
                for signal in WINNERS
            },
        }
        for state in CONTROLS
    ]


def build():
    binary = compile_mirage()
    rules = transitions(checked(binary, "warehouse.mir", "offer"))
    select = checked(binary, "select.mir", "select")
    base = {
        "states": STATES,
        "rules": rules,
        "reward": REWARD,
        "policies": [
            provider([sys.executable, HERE / "west.py"], rules),
            provider(["node", HERE / "east.mjs"], rules),
        ],
        "selector": selector(select, False),
        "live": {
            "day": 0,
            "score": 0,
            "state": STATES.index({"west": 2, "east": 2}),
            "control": CONTROLS.index(
                {"first": True, "previous": "Tie", "evidence": 2}
            ),
        },
        "scars": [],
    }
    return base, selector(select, True)
