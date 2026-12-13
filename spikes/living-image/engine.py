import json
import sys
from pathlib import Path


def rejection(rules, policy):
    if len(policy) != len(rules):
        raise ValueError("incomplete policy")
    for i, events in enumerate(rules):
        if events.keys() != policy[i].keys():
            raise ValueError("event set changed")
        for event, options in events.items():
            action = policy[i][event]
            if action not in options:
                return {
                    "state": i,
                    "event": event,
                    "tried": action,
                    "legal": list(options),
                }
    return None


def simulate(image, policy, events):
    state = image["live"]["state"]
    score = 0
    actions = []
    for event in events:
        action = policy[state][event]
        state = image["rules"][state][event][action]
        score += image["reward"][action]
        actions.append(action)
    return {"state": state, "score": score, "actions": actions}


def feedback(image, case):
    fork = {**image, "live": {"state": case["start"]}}
    first, second = image["policies"]
    start, event = case["start"], case["event"]
    observed, proposed = first[start][event], second[start][event]
    known = case["reply"]
    replies = [known[proposed]] if proposed in known else case["possible_replies"]

    def score(policy, reply):
        return simulate(fork, policy, [event, reply, *case["tail"]])["score"]

    baseline = score(first, known[observed])
    alternatives = {reply: score(second, reply) for reply in replies}
    outcomes = {
        "first" if baseline > total else "second" if baseline < total else "tie"
        for total in alternatives.values()
    }
    return {
        "first": baseline,
        "after_action": proposed,
        "second_by_reply": alternatives,
        "winner": outcomes.pop() if len(outcomes) == 1 else "undetermined",
    }


def advance(image, events):
    live = image["live"]
    controller = image["selector"][live["control"]]
    active = 0 if controller["first"] else 1
    trials = [simulate(image, policy, events) for policy in image["policies"]]
    first, second = [trial["score"] for trial in trials]
    signal = "Tie" if first == second else "First" if first > second else "Second"
    chosen = trials[active]
    image["last_day"] = {
        "start": live["state"],
        "events": events,
        "policy": active,
        "scores": [first, second],
        "actions": chosen["actions"],
    }
    live["day"] += 1
    live["state"] = chosen["state"]
    live["score"] += chosen["score"]
    live["control"] = controller["next"][signal]


def resume(image, days):
    for scar in image["scars"]:
        options = image["rules"][scar["state"]][scar["event"]]
        if options.get(scar["action"]) != scar["expected_next"]:
            raise ValueError(scar)
    for policy in image["policies"]:
        if failure := rejection(image["rules"], policy):
            raise ValueError(failure)
    for events in days:
        advance(image, events)
    return image


if __name__ == "__main__":
    checkpoint = json.loads(Path(sys.argv[1]).read_text())
    json.dump(resume(checkpoint, json.load(sys.stdin)), sys.stdout)
