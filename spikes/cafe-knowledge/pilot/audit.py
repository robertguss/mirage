"""Replay the reader interface, check release boundaries and count returned text."""
import csv
import json
from pathlib import Path
import sys
import tempfile

import tiktoken
from session import initialize, interact, material

codec = tiktoken.get_encoding("o200k_base")


def tokens(text):
    return len(codec.encode(text))


def audit(path, root):
    run = json.loads(path.read_text())
    events = run.pop("events")
    answers = run.pop("answers")
    initialize(root, **run)
    cold = run.pop("cold")
    files = material(**run, stage=3)
    assert list(answers) == (["2", "3"] if cold else ["1", "2", "3"])
    assert events[0]["action"] == "start"
    submitted = []
    reads = []
    interface_tokens = 0
    for event in events:
        action = event["action"]
        names = event.get("read", [])
        stage = str(event["stage"])
        answer = answers[stage] if action == "answer" else ""
        response = interact(root, action, names if action == "read" else [], answer)
        seen = json.loads((root / "events.jsonl").read_text().splitlines()[-1])
        assert {**seen, "time": event["time"]} == event
        assert all(n in event["available"] for n in names)
        if action == "answer":
            submitted.append(stage)
        if "2" not in submitted:
            reads.extend(names)
        interface_tokens += tokens(response + "\n")
    assert submitted == list(answers)
    elapsed = events[-1]["time"] - events[0]["time"]
    detail = sum(e["action"] in ("read", "list") for e in events)
    return [path.stem, run["variant"] + ("*" if run.get("focused") else ""), "missing" if run["omit_route"] else
            "cold" if cold else "history" if run["count"] else "small",
            sum(tokens(files[f]) for f in reads), detail, len(events), round(elapsed, 1),
            interface_tokens, sum(tokens(a) for a in answers.values()),
            " ".join(reads)]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["reader", "format", "case", "forecast_docs", "extra_requests",
                     "calls", "seconds", "returned_tokens", "answer_tokens", "pre_forecast_files"])
    with tempfile.TemporaryDirectory() as tmp:
        for path in sorted(Path(__file__).with_name("live").glob("*.json")):
            writer.writerow(audit(path, Path(tmp) / path.stem))
