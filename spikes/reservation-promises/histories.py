"""Independent booking rules and exhaustive finite state comparisons."""
from collections import deque
from itertools import product

PEOPLE = ("Alice", "Bob", "Cy")
EVENTS = tuple(product(PEOPLE, ("Book", "Move", "Cancel", "Available"), (1, 2)))
EMPTY = ((0, 0),) * len(PEOPLE)


def calendar(state):
    return {who.lower(): {"hour": hour, "issued": issued}
            for who, (hour, issued) in zip(PEOPLE, state)}


def unpack(data):
    return tuple((data[k]["hour"], data[k]["issued"]) for k in map(str.lower, PEOPLE))


def request(event, day):
    who, action, hour = event
    return {"who": who, "action": action, "hour": hour, "day": day}


def reference(state, event, day, policy):
    """Ordinary Python implementation. Keep a set of other customers at the requested time."""
    who, action, hour = event
    customer = PEOPLE.index(who)
    current, issued = state[customer]
    next_state = list(state)
    if action == "Cancel":
        if hour != current:
            return False, state
        next_state[customer] = (0, 0)
        return True, tuple(next_state)

    if action == "Move":
        if not current or current == hour:
            return False, state
        if policy in ("reissue", "exclusive"):
            issued = day
    elif current:
        return False, state
    else:
        issued = day

    others = [date for slot, date in state if slot == hour]
    seats = 1 if policy == "exclusive" or 1 in others or issued == 1 else 2
    if len(others) >= seats:
        return False, state
    if action != "Available":
        next_state[customer] = (hour, issued)
    return True, tuple(next_state)


def explore(client, roots, day, policy):
    """Each edge is evaluated by the actual service without mutating its live state."""
    before = client.control("state")
    pending = deque(roots)
    graph = {}
    while pending:
        state = pending.popleft()
        if state in graph:
            continue
        graph[state] = {}
        for event in EVENTS:
            actual = client.request(request(event, day), calendar(state))
            edge = actual["accepted"], unpack(actual["state"])
            expected = reference(state, event, day, policy)
            assert edge == expected, (policy, state, event, edge, expected)
            graph[state][event] = edge
            if edge[1] not in graph:
                pending.append(edge[1])
    assert before == client.control("state")
    return graph


def witness(left, right, root):
    """Compare customer outcomes across diverging internal states, in increasing path length."""
    pending = deque([(root, root, [])])
    seen = {(root, root)}
    while pending:
        a, b, path = pending.popleft()
        for event in EVENTS:
            x, na = left[a][event]
            y, nb = right[b][event]
            steps = path + [list(event)]
            if x != y or [t[0] for t in na] != [t[0] for t in nb]:
                return {"steps": steps, "left": x, "right": y}
            if (na, nb) not in seen:
                seen.add((na, nb))
                pending.append((na, nb, steps))
    return None
