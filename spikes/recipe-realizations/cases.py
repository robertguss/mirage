"""Generate test histories and model the journal's independent editorial decision."""

from itertools import permutations, product

PEOPLE = "ABC"
EVENTS = (
    *(f"{actor} endorse" for actor in PEOPLE),
    *(f"O {op} {actor}" for op in ("appoint", "remove") for actor in PEOPLE),
    "O revise",
    "O publish",
    "A appoint C",
    "B remove A",
    "C publish",
    "A revise",
)


def short():
    return [events for n in range(5) for events in product(EVENTS, repeat=n)]


def longer():
    """Rotate the reviewers. Deduplicate setup and remove all short cases."""
    cases = set()
    for a, b, c in permutations(PEOPLE):
        first, second = f"{a} endorse", f"{b} endorse"
        out, back = f"O remove {a}", f"O appoint {a}"
        start = ("O appoint C",) if "C" in (a, b) else ()
        for middle in (
            (first, second, out),
            (first, second, out, f"O remove {b}"),
            (first, second, out, back),
            (first, out, second),
            (first, out, back, second),
            (first, out, back, second, first),
            (first, out, second, f"O appoint {c}", f"{c} endorse"),
            (first, second, out, "O revise", second),
            (first, first, out, back, first),
            (first, "O endorse", second, f"{c} remove {a}"),
        ):
            for end in (
                ("O publish",),
                ("O publish", "O revise", second, "O publish"),
                (f"{a} publish", "O publish", first),
                ("O revise", "O publish", back, first, second, "O publish"),
            ):
                events = start + middle + end
                if len(events) > 4:
                    cases.add(events)
    return sorted(cases, key=lambda h: (len(h), h))


def decisions(events, policy="sealed", observed=None):
    """Membership periods are identified by the step of appointment.

    In permissive V1 mode follow the candidate when publication is unspecified.
    This prevents penalizing a valid alternative on subsequent terminal events.
    """
    terms = {"A": 0, "B": 0}
    signatures = {}
    approved = published = False
    output = []
    for step, event in enumerate(events):
        who, op, *target = event.split()
        allowed = False
        if not published:
            if op == "endorse":
                allowed = who in terms
                if allowed:
                    signatures[who] = terms[who]
            elif who == "O":
                if op == "appoint" and target[0] not in terms:
                    terms[target[0]] = step + 1
                    allowed = True
                elif op == "remove" and target[0] in terms:
                    del terms[target[0]]
                    allowed = True
                elif op == "revise":
                    signatures.clear()
                    approved = False
                    allowed = True
                elif op == "publish":
                    live = (
                        sum(terms.get(p) == term for p, term in signatures.items()) >= 2
                    )
                    ever = len(signatures) >= 2
                    if observed is not None:
                        allowed = live or (ever and observed[step])
                    else:
                        allowed = {
                            "sealed": approved,
                            "continuous": live,
                            "permanent": ever,
                        }[policy]
                    published = allowed
            if op == "endorse" and allowed:
                approved |= (
                    sum(terms.get(p) == term for p, term in signatures.items()) >= 2
                )
        output.append(allowed)
    return output
