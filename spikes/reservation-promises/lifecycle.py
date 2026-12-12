"""B2.2. Observe three ways to remember cancellation across a change in terms."""

import json
from itertools import permutations
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from capabilities import approved_stop, live_history, replace_once, variants
from histories import PEOPLE, reference, request
from retention import visible
from run import policy
from world import HERE, SLOT, build, cli, serve

INCIDENT = json.loads((HERE / "results/capabilities.json").read_text())["cases"][
    "stale_cancel"
]["changes"][0]


def scenarios():
    for who, other in permutations(PEOPLE, 2):
        for hour in (1, 2):
            target = 3 - hour
            absent = [(target, 2) if p == other else (0, 0) for p in PEOPLE]
            booked = list(absent)
            booked[PEOPLE.index(who)] = (hour, 1)
            for kind, steps in (
                ("direct", [(who, "Book", target)]),
                ("move", [(who, "Book", hour), (who, "Move", target)]),
            ):
                yield {
                    "name": f"{who}-{other}-{hour}-{kind}",
                    "start": booked,
                    "absent": absent,
                    "steps": [(who, "Cancel", hour), *steps],
                }


def expected(case, terms, cancel):
    state = tuple(case["start"] if cancel else case["absent"])
    outcomes = []
    for i, event in enumerate(case["steps"] if cancel else case["steps"][1:]):
        if terms == "wait" and cancel and i > 0:
            ok = False  # The actor must wait for the rest of the modeled day.
        elif terms == "paused":
            ok, state = approved_stop(state, event)
        else:
            ok, state = reference(state, event, 2, "carry")
        outcomes.append(visible(ok, state))
    return outcomes


def observe(client, terms, cases):
    rows = {}
    conflicts = []
    for case in cases:
        actual = live_history(client, case)
        control = live_history(
            client, {"start": case["absent"], "steps": case["steps"][1:]}
        )
        for cancel, observed in ((True, actual), (False, control)):
            want = expected(case, terms, cancel)
            if observed != want:
                conflicts.append(
                    {
                        "case": case["name"],
                        "canceled": cancel,
                        "expected": want,
                        "actual": observed,
                    }
                )
        cleared = [True, [h for h, _ in case["absent"]]]
        rows[case["name"]] = {
            "canceled": actual,
            "never_held": control,
            "same_options": actual == [cleared, *control],
        }
    return rows, conflicts


def score(rows, memory):
    original = memory["original"]
    frozen = [k for k, row in rows.items() if row["canceled"] != memory["repaired"][k]]
    differing = [k for k, row in rows.items() if not row["same_options"]]
    retired = memory.get("retirable")
    blocked = {
        "freeze": original in frozen,
        "delete": rows[original]["canceled"] != retired
        if retired is not None
        else None,
        "compare": bool(differing),
        "freeze_expanded": bool(frozen),
        "compare_original": original in differing,
        "compare_direct": any(k.endswith("-direct") for k in differing),
    }
    return {
        "blocked": blocked,
        "frozen_mismatches": len(frozen),
        "pair_mismatches": len(differing),
        "first_pair_difference": {"case": differing[0], **rows[differing[0]]}
        if differing
        else None,
    }


def swap(client, source):
    # Only the caller changes. We are measuring behavior in a disposable world.
    staged = client.control("swap", {"box": SLOT, "source": source, "z3": False})
    client.check(scars=0)
    committed = client.control("commit", {})
    assert committed["status"] == "COMMITTED", committed
    return staged["merkle_hash"]


def inspect(client, terms, digest, path, *, train=False):
    # Reopen the inputs and controls from disk even after the policy changes.
    if train:
        cases = list(scenarios())
        memory = {"original": cases[0]["name"], "cases": cases}
    else:
        memory = json.loads(path.read_text())
    rows, conflicts = observe(client, terms, memory["cases"])
    if train:
        assert not conflicts
        memory["repaired"] = {k: row["canceled"] for k, row in rows.items()}
        memory["retirable"] = memory["repaired"][memory["original"]]
        path.write_text(json.dumps(memory))
    return {
        "terms": terms,
        "request_hash": digest,
        "original": rows[memory["original"]],
        "policy_conflicts": len(conflicts),
        "first_policy_conflict": conflicts[0] if conflicts else None,
        **score(rows, memory),
    }


def rewrite(source):
    return replace_once(
        source,
        "left.hour == hour || right.hour == hour",
        "right.hour == hour || left.hour == hour",
    )


def stale(source, limited=False):
    issued = (
        "if (who == Guest::Cy && hour == 2) { mine.issued } else { 0 }"
        if limited
        else "mine.issued"
    )
    return replace_once(source, "hour: 0, issued: 0", "hour: 0, issued: " + issued)


def waiting(source):
    # An empty ticket with issue day 2 marks a cancellation for this fixed day.
    marked = replace_once(source, "hour: 0, issued: 0", "hour: 0, issued: r.day")
    return replace_once(
        marked,
        "let accepted = valid",
        "let accepted = (occupied || mine.issued == 0) && valid",
    )


def trial(binary, directory):
    image = directory / "room"
    path = directory / "memory.json"
    callers = {name: caller for name, _, caller in variants()}
    healthy = callers["unchanged"]
    paused = callers["stop_new_sales"]
    restored = replace_once(
        healthy, "occupied && mine.hour != hour", "mine.hour != hour && occupied"
    )
    fixture = directory / "start.mir"
    fixture.write_text(policy("carry", "carry") + "\n" + stale(healthy))
    cli(binary, "init", image, HERE / "schema.mir", f"Room={fixture}")
    results = {}
    seed = next(scenarios())
    assert json.loads(json.dumps([seed["start"], seed["steps"]])) == [
        INCIDENT["start"],
        INCIDENT["steps"],
    ]
    with serve(binary, image) as client:
        broken = live_history(client, seed)
        assert broken[-1] == INCIDENT["after"]
        repaired = swap(client, healthy)
        results["repair"] = inspect(client, "open", repaired, path, train=True)
        assert results["repair"]["original"]["canceled"][-1] == INCIDENT["before"]
        memory = json.loads(path.read_text())
        del memory["retirable"]
        path.write_text(json.dumps(memory))
        digest = swap(client, paused)
        results["pause"] = inspect(client, "paused", digest, path)
        # Save a real cancellation across shutdown, then finish the booking on restart.
        live_history(client, {"start": seed["start"], "steps": seed["steps"][:1]})
        saved = client.control("state")
    hashes = cli(binary, "status", image)["manifest"]["active_hashes"]
    assert hashes[SLOT] == digest
    with serve(binary, image) as client:
        assert client.control("state") == saved
        assert cli(binary, "status", image)["manifest"]["active_hashes"] == hashes
        resumed = client.request(request(seed["steps"][1], 2))
        assert not resumed["accepted"] and client.control("state") == saved
        rewritten = swap(client, rewrite(paused))
        assert rewritten != digest
        results["rewrite"] = inspect(client, "paused", rewritten, path)
    paused_image = copytree(image, directory / "paused")
    with serve(binary, image) as client:
        results["restore"] = inspect(client, "open", swap(client, restored), path)

    # Branch after each clean shutdown. A rejected candidate cannot affect another.
    for name, base, terms, source in (
        ("paused_recurrence", paused_image, "paused", stale(rewrite(paused))),
        ("recurrence", image, "open", stale(restored)),
        ("cy_only", image, "open", stale(restored, limited=True)),
        (
            "blanket_ban",
            image,
            "open",
            replace_once(
                restored,
                "cancel || issue != 0",
                "cancel || (issue != 0 && left.hour != hour && right.hour != hour)",
            ),
        ),
        ("waiting_period", image, "wait", waiting(restored)),
    ):
        with serve(binary, copytree(base, directory / name)) as client:
            results[name] = inspect(client, terms, swap(client, source), path)
    good = ("pause", "rewrite", "restore")
    bugs = ("paused_recurrence", "recurrence", "cy_only")
    for name in (*good, "waiting_period"):
        assert results[name]["policy_conflicts"] == 0, name
    for name in (*bugs, "blanket_ban"):
        assert results[name]["policy_conflicts"] > 0, name
    scores = {}
    for strategy in results["repair"]["blocked"]:
        scores[strategy] = {
            "legitimate_changes_blocked": [
                k for k in good if results[k]["blocked"][strategy]
            ],
            "recurrences_missed": [
                k for k in bugs if not results[k]["blocked"][strategy]
            ],
        }
    return {
        "incident": broken,
        "restart": {
            "calendar": saved,
            "hashes": hashes,
            "booking_accepted": resumed["accepted"],
        },
        "histories_per_case": len(memory["cases"]) * 2,
        "scores": scores,
        "results": results,
    }


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so validation is enabled")
    with TemporaryDirectory() as tmp:
        print(json.dumps(trial(build(), Path(tmp)), indent=2))
