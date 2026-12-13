"""Query a local capability by the observed effects of changing a decision field."""

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DECLARATION = HERE / "pickup.ready.json"
SPEC = json.loads(DECLARATION.read_text())
RESULTS = HERE / "results"
FIELDS = SPEC["bindings"]["decision"]


def fingerprint():
    files = [DECLARATION.name, SPEC["host"], *SPEC["operation"]["files"], "style.css"]
    files.extend(view["file"] for view in SPEC["views"].values())
    return {f: hashlib.sha256((HERE / f).read_bytes()).hexdigest() for f in files}


RULES = {
    "phase": lambda row: row["phase"] == "Ready",
    "pickup_key": lambda row: row["pickup_key"] > 0,
}


def fits(samples, view):
    """Which of two plausible explanations survive these single-ticket observations?"""
    return [
        name
        for name, rule in RULES.items()
        if all(
            rule(sample["decision"]) == (sample["number"] in sample["views"][view])
            for sample in samples
        )
    ]


def infer(samples):
    ordinary = [samples[key] for key in ("waiting", "ready")]
    split = ordinary + [samples[key] for key in ("phase_only", "key_only")]
    forecasts = {}
    for name, view in SPEC["views"].items():
        hypotheses = fits(split, name)
        proposal = SPEC["proposal"]
        shows = RULES[hypotheses[0]](proposal) if len(hypotheses) == 1 else None
        wanted = view["audience"] in proposal["show_to"]
        old, new = (samples[k]["views"][name] for k in ("two_ready", "reversed_keys"))
        forecasts[name] = {
            "ordinary_candidates": fits(ordinary, name),
            "visibility_candidates": hypotheses,
            "order_changed": len(old) == 2
            and old != new
            and sorted(old) == sorted(new),
            "expected_visible": shows,
            "requested_visible": wanted,
            "needs_review": shows is None or shows != wanted,
        }
    return forecasts


def ensure_current(record):
    if record["sources"] != fingerprint():
        raise ValueError(
            "Stale evidence. Rerun measure_impact.py before relying on these answers."
        )


def query(record, field):
    ensure_current(record)
    forecasts = infer(record["samples"])
    if forecasts != record["predictions"]:
        raise ValueError("Prediction logic has changed. Rerun the experiment.")
    views = {}
    for name, result in forecasts.items():
        effects = []
        if len(result["visibility_candidates"]) != 1:
            effects.append("visibility unknown")
        elif field in result["visibility_candidates"]:
            effects.append("visibility")
        if field == "pickup_key" and result["order_changed"]:
            effects.append("order")
        view = SPEC["views"][name]
        route = "GET " + SPEC["route"] if view["via"] == "feed" else "server rendering"
        views[name] = {
            "file": view["file"],
            "via": route,
            "effects": effects,
            "expected_visible": result["expected_visible"],
            "requested_visible": result["requested_visible"],
        }
    return {
        "capability": SPEC["id"],
        "producer": f"{SPEC['operation']['box']} ({SPEC['operation']['action']}) → {field}",
        "operation_hash": record["operation_hash"],
        "files": [*SPEC["operation"]["files"], SPEC["host"]],
        "request": "POST " + SPEC["route"],
        "writes": [f"{table}.{field}" for table in SPEC["bindings"]["stored"]],
        "reads": "GET "
        + SPEC["route"]
        + " → "
        + SPEC["bindings"]["feed"]
        + "[]."
        + field,
        "views": views,
        "proposal": SPEC["proposal"]["meaning"],
        "review": [
            name for name, result in forecasts.items() if result["needs_review"]
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("field", choices=FIELDS, default="pickup_key", nargs="?")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        answer = query(json.loads((RESULTS / "impact.json").read_text()), args.field)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(answer, indent=2))
    else:
        print(answer["capability"], "·", answer["producer"])
        print(answer["request"], "→", ", ".join(answer["writes"]))
        print(answer["reads"])
        for item in answer["views"].values():
            effects = ", ".join(item["effects"]) or "no visible effect observed"
            print(f"  {item['file']} ({item['via']}) — {effects}")
        print(answer["proposal"])
        for name in answer["review"]:
            view = answer["views"][name]
            observed = {True: "shows", False: "hides", None: "unknown"}[
                view["expected_visible"]
            ]
            wanted = "show" if view["requested_visible"] else "hide"
            print(
                f"  Review {view['file']} — prediction {observed}, requested {wanted}"
            )
