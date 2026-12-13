"""D1.1 held-out run. Change a real Coffee operation in a separate image."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from cafe import Cafe, backend, runtime
from impact import HERE, RESULTS, SPEC, query
from measure_impact import act, observe, service


def candidate(binary, root):
    source = (HERE / "cafe.mir").read_text()
    schema = HERE / "schema.mir"
    original_rule = next(
        line
        for line in source.splitlines()
        if "ensures" in line and "pickup_key" in line
    )
    body = "pickup_key: if (ready) { sequence } else { 0 }"
    assert source.count(body) == 1
    paused = source.replace(body, "pickup_key: 0")

    def check(text):
        whole = root / "check.mir"
        whole.write_text(schema.read_text() + "\n" + text)
        proc = subprocess.run(
            [binary, "check", whole, "--z3"],
            text=True,
            stdout=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        (brick,) = json.loads(proc.stdout)["bricks"]
        report = brick["z3"]
        assert (proc.returncode == 0) == report["ok"]
        return report, brick["brick"]["merkle_hash"]

    rejected, _ = check(paused)
    assert rejected["failed_code"] == "Z020_POSTCONDITION", rejected
    revised = paused.replace(original_rule, "    ensures result.pickup_key == 0")
    passed, digest = check(revised)
    assert passed["ok"] and passed["obligations_checked"] == 6
    path = root / "paused.mir"
    path.write_text(revised)
    runtime().cli(binary, "init", root / "image", schema, f"Coffee={path}")
    return {
        "unchanged_contract": rejected["failed_code"],
        "revised_contract_obligations": passed["obligations_checked"],
        "operation_hash": digest,
    }


def held_out(binary, root, browser, data):
    evidence = json.loads(data)
    # Reject stale application bindings and recheck the persisted inference before launching anything.
    query(evidence, "pickup_key")
    expected = evidence["predictions"]
    seed = root / "seed"
    seed.mkdir()
    page = browser.new_page()
    with backend(seed, False, binary) as step, service(Cafe(seed, step)) as url:
        for drink in ["Latte", "Espresso", "Pour-over"]:
            act(page, url, action="Place", drink=drink)
        act(page, url, action="Prepare", number=102)
    output = {"evidence_sha256": hashlib.sha256(data).hexdigest()}
    for name in ("control", "paused"):
        folder = root / name
        folder.mkdir()
        shutil.copyfile(seed / "orders.sqlite", folder / "orders.sqlite")
        checks = (
            candidate(binary, folder)
            if name == "paused"
            else {"operation_hash": evidence["operation_hash"]}
        )
        with backend(folder, False, binary) as step:
            scope = runtime().cli(
                binary, "scope", folder / "image", SPEC["operation"]["box"]
            )
            assert scope["brick"]["merkle_hash"] == checks["operation_hash"]
            cafe = Cafe(folder, step)
            before = cafe.orders()
            with service(cafe) as url:
                # The live HTTP handler invokes the unchanged step adapter. A second pure call
                # verifies its expected output independently of the persistence layer.
                response = act(page, url, number=103, action="Prepare")
                decision = step("Waiting", "Prepare", 5)
                observed = observe(cafe, url, page, response, decision)
                assert before[:2] == cafe.orders()[:2]
                assert all(
                    102 in tickets and 101 not in tickets
                    for tickets in observed["views"].values()
                )
                output[name] = {**checks, **observed}
    page.close()
    assert all(103 in tickets for tickets in output["control"]["views"].values())
    paused = output["paused"]
    assert all(paused["decision"][k] == SPEC["proposal"][k] for k in paused["decision"])
    output["prediction_errors"] = []
    output["proposal_conflicts"] = []
    for name, tickets in paused["views"].items():
        if (103 in tickets) != expected[name]["expected_visible"]:
            output["prediction_errors"].append(name)
        if (103 in tickets) != expected[name]["requested_visible"]:
            output["proposal_conflicts"].append(name)
    return output


if __name__ == "__main__":
    import os
    from tempfile import TemporaryDirectory

    from playwright.sync_api import sync_playwright

    if not __debug__:
        raise SystemExit("Run without -O")
    with TemporaryDirectory() as tmp, sync_playwright() as driver:
        chrome = driver.chromium.launch(channel=os.environ.get("D1_BROWSER", "chrome"))
        output = held_out(
            runtime().build(), Path(tmp), chrome, (RESULTS / "impact.json").read_bytes()
        )
        chrome.close()
        print(json.dumps(output, indent=2, sort_keys=True))
