"""Follow-up on disposable copies only. Does replay retain the chosen outcome?"""
from histories import request
from world import SLOT, serve


def collect(client, steps):
    events, outputs = [], []
    for step in steps:
        event = request(step, 2)
        before = client.control("state")["room"]
        events.append({"box": SLOT, "args": [before, event]})
        outputs.append(client.request(event))
    return events, outputs


def scar(name, events, index, path, forbidden):
    return {
        "scar_id": name,
        "kind": "reservation",
        "events": events,
        "forbidden_assertion": {
            "step": index,
            "json_path_eq": {"path": path, "value": forbidden},
        },
    }


def follow_up(binary, path, steps, replacement):
    with serve(binary, path) as client:
        # Record the chosen outcome, then restore the initial state of the disposable example.
        events, outputs = collect(client, steps)
        start = events[0]["args"][0]
        client.control("state", {"key": "room", "value": start})
        expected = outputs[-1]["accepted"]
        final = scar("move_final", events, len(events) - 1, "ok.accepted", not expected)

        # Can the replacement omit the extra postcondition and pass the original incident?
        checked = client.stage(replacement)["z3"]
        assert checked["ok"] and checked["obligations_checked"] == 6
        client.check()
        client.control("admit_scar", final)
        result = client.check(scars=2)
        assert result["events_replayed"] == 256 + 1 + len(events)
        client.control("commit", {})

        # Reproduce the observed difference using ordinary calls, independent of fuzzing.
        fixed = [client.request(event, state) for state, event in (e["args"] for e in events)]
        assert fixed[-1]["accepted"] == expected
        new_events, new_outputs = collect(client, steps)
        assert new_events[0] == events[0] and new_events[1] != events[1]
        assert new_outputs[-1]["accepted"] != expected

        # Positive control. This depends on the internal representation of Alice's ticket.
        assert outputs[0]["accepted"] and new_outputs[0]["accepted"]
        intermediate = scar("move_issue_day", events, 0, "ok.state.alice.issued",
                            new_outputs[0]["state"]["alice"]["issued"])
        client.control("admit_scar", intermediate)
        blocked = client.check(blocked_by="move_issue_day", scars=3)
        return {
            "replacement_checks": checked["obligations_checked"],
            "scars_passed_before_commit": result["scars_checked"],
            "expected_booking": expected,
            "fixed_inputs": fixed[-1]["accepted"],
            "chained_requests": new_outputs[-1]["accepted"],
            "issue_day_before": outputs[0]["state"]["alice"]["issued"],
            "issue_day_after": new_outputs[0]["state"]["alice"]["issued"],
            "recorded_inputs": events,
            "recomputed_second_input": new_events[1],
            "intermediate_control": blocked["blocked_by"],
        }
