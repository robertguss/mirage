"""Project one decision for Mirage, independent of the external programs."""

import json
import subprocess


def op(name, *args):
    return {"op": name, "args": list(args)}


def projection(revision):
    # An owner asks to publish an unpublished article. Each flag refers to this revision.
    live, sealed, ever = "two_continuous", "quorum_reached", "two_ever"
    rules = [
        {"allowed_outputs": [0, 1]},
        {"when": live, "allowed_outputs": [1]},
        {"when": op("not", ever), "allowed_outputs": [0]},
    ]
    if revision == 2:
        rules.append({"allowed_outputs": [op("ite", sealed, 1, 0)]})
    return {
        "inputs": [{"name": k, "ty": "Bool"} for k in (live, sealed, ever)],
        "preconditions": [
            op("or", op("not", live), sealed),
            op("or", op("not", sealed), ever),
        ],
        "rules": rules,
    }


def probe(binary, folder, revision):
    spec = projection(revision)
    path = folder / "query.json"
    path.write_text(json.dumps(spec))
    response = json.loads(
        subprocess.check_output([binary, "spec-probe", path], timeout=15)
    )
    assert response["realizable"] and response["unambiguous"] == (revision == 2)
    # Normalize solver choices of ordering, without persisting timings.
    witnesses = []
    for item in response["questions"]:
        assert {item["output_a"], item["output_b"]} == {0, 1}
        witnesses.append(item["inputs"])
    return {
        "query": spec,
        "ambiguous_inputs": sorted(witnesses, key=lambda x: x["quorum_reached"]),
    }
