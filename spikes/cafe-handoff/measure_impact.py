"""Trace one decision across real HTTP, SQLite and Chrome in disposable D1 cafés."""

import json
import os
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from cafe import Cafe, Handler, backend, runtime
from impact import FIELDS, HERE, SPEC, fingerprint, infer
from playwright.sync_api import sync_playwright


@contextmanager
def service(cafe):
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.cafe = cafe
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def act(page, url, **command):
    result = page.request.post(url + SPEC["route"], data=command)
    assert result.status == 200, result.text()
    return result.json()


def read_views(cafe, url, page):
    result = {}
    reads = []

    def record(request):
        if request.method == "GET" and request.url == url + SPEC["route"]:
            reads.append(request.url)

    for name, view in SPEC["views"].items():
        if view["path"] == "/board":
            cafe.board = (
                HERE / view["file"]
                if view["via"] == "feed"
                else cafe.database.parent / "board.html"
            )
        reads.clear()
        page.on("request", record)
        response = page.goto(url + view["path"])
        assert response.ok
        page.locator(view["loaded"]).first.wait_for(state="attached", timeout=4000)
        page.remove_listener("request", record)
        assert bool(reads) == (view["via"] == "feed"), (name, reads)
        entries = page.locator(view["tickets"])
        result[name] = [
            int(e.inner_text().strip().lstrip("#"))
            for e in entries.all()
            if e.is_visible()
        ]
        page.goto("about:blank")
    return result


def observe(cafe, url, page, response, decision):
    number = response["number"]
    values = {k: decision[k] for k in FIELDS}
    with cafe.connect() as db:
        stored = {}
        for table in SPEC["bindings"]["stored"]:
            if table not in {"orders", "events"}:
                raise ValueError(table)
            row = db.execute(
                f"SELECT * FROM {table} WHERE number=? ORDER BY rowid DESC LIMIT 1",
                (number,),
            ).fetchone()
            stored[table] = {k: row[k] for k in FIELDS}
    feed = page.request.get(url + SPEC["route"]).json()[SPEC["bindings"]["feed"]]
    current = next(row for row in feed if row["number"] == number)
    # Confirm each declared binding for this call. A missing or changed field fails measurement.
    assert all(v == values for v in stored.values())
    assert all(values[k] == response[k] == current[k] for k in FIELDS)
    return {"number": number, "decision": values, "views": read_views(cafe, url, page)}


def calibration(root, step, browser):
    def sample(name, *, prepare=True, count=1, **override):
        def intercept(phase, action, sequence):
            result = step(phase, action, sequence)
            if action == SPEC["operation"]["action"]:
                assert result["accepted"]
                result.update(override)
                if name == "reversed_keys":
                    result["pickup_key"] = {3: 4, 4: 3}[sequence]
            calls.append(result.copy())
            return result

        calls = []
        data = root / name
        data.mkdir()
        cafe = Cafe(data, intercept)
        page = browser.new_page()
        try:
            with service(cafe) as url:
                tickets = [
                    act(page, url, action="Place", drink="Latte") for _ in range(count)
                ]
                response = tickets[0]
                if prepare:
                    for ticket in tickets:
                        response = act(
                            page,
                            url,
                            action=SPEC["operation"]["action"],
                            number=ticket["number"],
                        )
                return observe(cafe, url, page, response, calls[-1])
        finally:
            page.close()

    samples = {
        "waiting": sample("waiting", prepare=False),
        "ready": sample("ready"),
        "phase_only": sample("phase_only", phase="Waiting"),
        "key_only": sample("key_only", pickup_key=0),
        "two_ready": sample("two_ready", count=2),
        "reversed_keys": sample("reversed_keys", count=2),
    }
    assert samples["ready"] == sample("unchanged")
    for name, field in (("phase_only", "phase"), ("key_only", "pickup_key")):
        changed = [
            key
            for key in FIELDS
            if samples[name]["decision"][key] != samples["ready"]["decision"][key]
        ]
        assert changed == [field]
    return samples


def measure(binary, root, browser):
    with backend(root, False, binary) as step:
        scope = runtime().cli(binary, "scope", root / "image", SPEC["operation"]["box"])
        samples = calibration(root, step, browser)
    return {
        "sources": fingerprint(),
        "operation_hash": scope["brick"]["merkle_hash"],
        "samples": samples,
        "predictions": infer(samples),
    }


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to keep checks enabled.")
    with TemporaryDirectory() as folder, sync_playwright() as driver:
        browser = driver.chromium.launch(channel=os.environ.get("D1_BROWSER", "chrome"))
        result = measure(runtime().build(), Path(folder), browser)
        browser.close()
        print(json.dumps(result, indent=2, sort_keys=True))
