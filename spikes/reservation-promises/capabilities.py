"""B2.1. Compare evidence of lost behavior separately from permission to change it."""

import json
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory

from histories import (
    EMPTY,
    EVENTS,
    PEOPLE,
    calendar,
    explore,
    reference,
    request,
    unpack,
)
from retention import candidates, learn, observation, visible
from run import policy
from world import HERE, build, cli, serve

EXAMPLE = (("Alice", "Book", 1), ("Bob", "Book", 1))


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one occurrence of {old!r}")
    return source.replace(old, new)


def variants():
    functions = dict(candidates("carry"))
    base = policy("carry", "carry")
    caller = (HERE / "calendar.mir").read_text()
    for name in ("unchanged", "equivalent", "no_sharing"):
        yield name, functions[name], caller

    # Keep moves under the existing terms even when new customers cannot buy a second seat.
    sales = "(action == Action::Book || action == Action::Available) && (left.hour == hour || right.hour == hour)"
    conditions = {
        "stop_new_sales": sales,
        "morning_only": sales + " && hour == 2",
        "exclude_cy": sales + " && who == Guest::Cy",
        "refuse_all": "true",
    }
    for name, denial in conditions.items():
        yield (
            name,
            base,
            replace_once(
                caller, "let accepted = valid", f"let accepted = !({denial}) && valid"
            ),
        )

    yield (
        "stale_cancel",
        base,
        replace_once(caller, "hour: 0, issued: 0", "hour: 0, issued: mine.issued"),
    )
    extra = "(left.hour == hour && right.hour == hour && left.issued == 2 && right.issued == 2)"
    yield (
        "third_seat",
        base,
        replace_once(
            caller, "cancel || issue != 0", f"cancel || issue != 0 || {extra}"
        ).replace(
            "hour: hour, issued: issue",
            f"hour: hour, issued: if ({extra}) {{ r.day }} else {{ issue }}",
        ),
    )


def capacity_rule(state, event):
    who, action, hour = event
    dates = [issued for slot, issued in state if slot == hour]
    return action == "Book" and state[PEOPLE.index(who)][0] == 0 and dates == [2]


def example_and_rule(step, roots):
    state = EMPTY
    for event in EXAMPLE:
        accepted, state = step(state, event)
        if not accepted:
            break
    example = accepted and [hour for hour, _ in state] == [1, 1, 0]

    eligible = 0
    refused = 0
    for state in roots:
        for event in EVENTS:
            if capacity_rule(state, event):
                eligible += 1
                accepted, after = step(state, event)
                expected = [hour for hour, _ in state]
                expected[PEOPLE.index(event[0])] = event[2]
                if not accepted or [hour for hour, _ in after] != expected:
                    refused += 1
    assert eligible > 0
    return {
        "example_passed": example,
        "eligible_inputs": eligible,
        "rule_failures": refused,
    }


def differences(old, new, roots):
    """Find shortest examples of each first observable difference on a common prefix."""
    pending = deque((root, root, root, []) for root in roots)
    seen = {(root, root) for root in roots}
    found = {}
    while pending:
        a, b, start, prefix = pending.popleft()
        for event in EVENTS:
            left, na = old(a, event)
            right, nb = new(b, event)
            if visible(left, na) != visible(right, nb):
                kind = (
                    "lost"
                    if left and not right
                    else "gained"
                    if right and not left
                    else "changed"
                )
                found.setdefault(
                    (kind, event[1]),
                    {
                        "kind": kind,
                        "start": start,
                        "steps": prefix + [event],
                        "before": visible(left, na),
                        "after": visible(right, nb),
                    },
                )
            elif (na, nb) not in seen:
                seen.add((na, nb))
                pending.append((na, nb, start, prefix + [event]))
    return list(found.values())


def approved_stop(state, event):
    """Reference for the simulated decision. Only new sales and their inquiries change."""
    _, action, hour = event
    if action in ("Book", "Available") and any(slot == hour for slot, _ in state):
        return False, state
    return reference(state, event, 2, "carry")


def live_history(client, example):
    client.control("state", {"key": "room", "value": calendar(example["start"])})
    return [
        observation(client.request(request(event, 2))) for event in example["steps"]
    ]


def assess(original, candidate, graph):
    cache = {}

    def step(state, event):
        if (state, event) not in cache:
            out = candidate.request(request(event, 2), calendar(state))
            cache[state, event] = out["accepted"], unpack(out["state"])
        return cache[state, event]

    result = example_and_rule(step, graph)
    changes = differences(lambda state, event: graph[state][event], step, graph)
    result["evaluations"] = len(cache)
    # All roots enter the queue together, so no longer path can hide a one-step difference.
    result["one_step_difference"] = any(len(c["steps"]) == 1 for c in changes)
    result["shortest_loss"] = min(
        (len(c["steps"]) for c in changes if c["kind"] == "lost"), default=None
    )
    result["changes"] = changes
    for example in changes:
        before = live_history(original, example)
        after = live_history(candidate, example)
        assert before[:-1] == after[:-1]
        assert before[-1] == example["before"] and after[-1] == example["after"]

    # Give the same candidate two independent evaluations only after collecting A, B and C.
    keep = differences(lambda s, e: reference(s, e, 2, "carry"), step, graph)
    stop = differences(approved_stop, step, graph)
    assert changes == keep
    result["matches_keep"] = not keep
    result["matches_stop_new_sales"] = not stop
    result["first_conflict_with_stop"] = stop[0] if stop else None
    result["total_candidate_previews"] = len(cache)
    return result


def experiment(binary):
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        roots, _ = learn(binary, directory, "carry")
        rows = {}
        with serve(binary, directory / "approved") as original:
            graph = explore(original, roots, 2, "carry")
            assert len(graph) == 55
            for name, rule, caller in variants():
                fixture = directory / "fixture.mir"
                fixture.write_text(rule + "\n" + caller)
                world = directory / name
                cli(binary, "init", world, HERE / "schema.mir", f"Room={fixture}")
                with serve(binary, world) as trial:
                    rows[name] = assess(original, trial, graph)
                    rows[name]["slots"] = cli(binary, "status", world)["manifest"][
                        "active_hashes"
                    ]
        return {
            "starting_calendars": len(graph),
            "requests_per_calendar": len(EVENTS),
            "cases": rows,
        }


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so validation is enabled")
    print(json.dumps(experiment(build()), indent=2))
