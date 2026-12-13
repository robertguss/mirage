"""Run the reservation experiment with the workspace's own Mirage binary."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path

from handoff import follow_up
from histories import EMPTY, EVENTS, calendar, explore, reference, request, unpack, witness
from world import HERE, SLOT, build, cli, serve

SCAR = "exclusive_double_booking"
TERMS = {"carry": 1, "reissue": 2}
ALICE = ("Alice", "Book", 1)
BOB = ("Bob", "Book", 1)


def policy(name, answer=None):
    text = (HERE / f"{name}.mir").read_text()
    if answer is None:
        return text
    # Only constrain successful transfers of pre-change confirmations to day 2.
    law = "x.previous != 1 || x.today != 2 || result == 0 || result == " + str(TERMS[answer])
    head, body = text.split("\n{\n", 1)
    return f"{head}\n    ensures {law}\n{{\n{body}"


def incident(live):
    live.control("state", {"key": "room", "value": calendar(EMPTY)})
    first = live.request(request(ALICE, 1))
    assert first["accepted"]
    second = request(BOB, 1)
    bad = live.request(second)
    assert bad["accepted"] and bad["state"]["alice"]["hour"] == bad["state"]["bob"]["hour"] == 1

    scar = {
        "scar_id": SCAR,
        "kind": "reservation",
        "events": [{"box": SLOT, "args": [first["state"], second]}],
        "forbidden_assertion": {"step": 0, "json_path_eq": {"path": "ok.accepted", "value": True}},
    }
    live.control("admit_scar", scar)
    live.check(blocked_by=SCAR)
    # Compensate explicitly, leaving the earlier confirmation in force.
    canceled = live.request(request(("Bob", "Cancel", 1), 1))
    assert canceled["accepted"] and canceled["state"] == first["state"]
    return scar


def check_live(live, state, event, day, terms):
    allowed, expected = reference(state, event, day, terms)
    result = live.request(request(event, day))
    assert (result["accepted"], unpack(result["state"])) == (allowed, expected), (event, result)
    assert live.control("state") == {"room": calendar(expected)}
    return expected


def compare(binary, baseline, original, roots, root, report):
    graphs = {"exclusive": explore(original, roots, 2, "exclusive")}
    for name in TERMS:
        # Stage and exercise each alternative in a separate copy of the same quiet V2 image.
        path = shutil.copytree(baseline, baseline.parent / name)
        with serve(binary, path) as trial:
            report[name] = trial.publish(policy(name))
            graphs[name] = explore(trial, roots, 2, name)
        assert original.control("state") == {"room": calendar(root)}
        assert original.control("status")["version"] == 2

    report["day_2"] = {name: counts(graph) for name, graph in graphs.items()}
    report["unchanged_vs_carry"] = witness(graphs["exclusive"], graphs["carry"], root)
    control = report["unchanged_vs_carry"]
    assert control and not control["left"] and control["right"], control
    difference = witness(graphs["carry"], graphs["reissue"], root)
    # Pin the observed witness so the human-readable question and follow-up stay valid.
    assert difference == {
        "steps": [["Alice", "Move", 2], ["Bob", "Book", 2]], "left": False, "right": True,
    }, difference
    report["unresolved"] = {
        "steps": difference["steps"],
        "carry": difference["left"],
        "reissue": difference["right"],
        "question": "Does an old booking keep exclusive use when it moves to another time?",
    }
    return graphs


def counts(graph):
    return {"states": len(graph), "transitions": len(graph) * len(EVENTS)}


def evaluate_answers(binary, baseline, report):
    # The only input that changes between rows is the owner's answer.
    report["with_move_law"] = {}
    for answer in TERMS:
        path = shutil.copytree(baseline, baseline.parent / ("answer-" + answer))
        with serve(binary, path) as trial:
            results = {}
            for candidate in TERMS:
                if candidate == answer:
                    proof = trial.stage(policy(candidate, answer))["z3"]
                    assert proof["ok"] and proof["obligations_checked"] == 7, proof
                    trial.check()
                    results[candidate] = "accepted"
                    trial.control("rollback", {})
                else:
                    reject = trial.stage(policy(candidate, answer), expected=400)
                    assert reject["code"] == "Z020_POSTCONDITION", reject
                    case = reject["details"]["counterexample"]
                    example = {k[3:]: v for k, v in case.items() if k.startswith("x__")}
                    assert example["previous"] == 1 and example["today"] == 2, example
                    results[candidate] = {"rejected": reject["code"], "example": example}
            report["with_move_law"][answer] = results


def experiment(binary, directory, answer):
    report = {}
    world = directory / "live"
    init = directory / "init.mir"
    init.write_text(policy("v1") + "\n" + (HERE / "calendar.mir").read_text())
    cli(binary, "init", world, HERE / "schema.mir", f"Room={init}")
    init.unlink()
    with serve(binary, world) as live:
        scar = incident(live)
        report["v2"] = live.publish(policy("v2"))
        root = reference(EMPTY, ALICE, 1, "exclusive")[1]
        remaining = check_live(live, root, BOB, 1, "exclusive")
        assert remaining == root
        prior = explore(live, [EMPTY], 1, "exclusive")
        report["day_1"] = counts(prior)

        live.stage(policy("v1"))
        report["capacity_only"] = live.check(blocked_by=SCAR)["blocked_by"]
        live.control("rollback", {})
        baseline = shutil.copytree(world, directory / "v2")
        shutil.copyfile(HERE / "request.md", baseline / "request.md")
        graphs = compare(binary, baseline, live, prior, root, report)
        evaluate_answers(binary, baseline, report)
        if answer == "undecided":
            assert live.control("status")["version"] == 2
            report["live"] = {"version": 2, "decision": "deferred"}
            return report

        report["live"] = live.publish(policy(answer, answer))
        report["live"]["fixture"] = answer
        assert live.control("state") == {"room": calendar(root)}
        actual = explore(live, prior, 2, answer)
        assert actual == graphs[answer]
        copy = shutil.copytree(world, directory / "follow-up")
        state = root
        for event in report["unresolved"]["steps"]:
            state = check_live(live, state, event, 2, answer)

    other = "reissue" if answer == "carry" else "carry"
    report["follow_up"] = follow_up(binary, copy, report["unresolved"]["steps"], policy(other))

    # No Mirage source, agent transcript or prior daemon is needed on reopen.
    with serve(binary, world) as reopened:
        assert reopened.control("state") == {"room": calendar(state)}
        assert json.loads((world / ".mirage/scars.json").read_text()) == [scar]
        reopened.check()
        scope = cli(binary, "scope", world, "Room.admit")
        assert scope["brick"]["ensures_count"] == 7
        after_restart = explore(reopened, prior, 2, answer)
        assert after_restart == actual
        report["reopened"] = {"scar": scar["scar_id"], "transitions": counts(actual)["transitions"]}
    return report


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so validation is enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terms", choices=["undecided", *TERMS], default="carry")
    parser.add_argument("--save", type=Path, help="Keep images and results in a new directory")
    opts = parser.parse_args()
    binary = build()
    with tempfile.TemporaryDirectory() as tmp:
        dest = opts.save or Path(tmp)
        if opts.save:
            dest.mkdir(parents=True, exist_ok=False)
        result = json.dumps(experiment(binary, dest.resolve(), opts.terms), indent=2)
        if opts.save:
            (dest / "results.json").write_text(result + "\n")
        print(result)
