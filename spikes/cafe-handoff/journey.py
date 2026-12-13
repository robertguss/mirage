"""Chrome end-to-end check for D1. No café modules imported into the evaluator."""

import argparse
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent


@contextmanager
def running(data, plain):
    args = [sys.executable, HERE / "cafe.py", "--data", data, "--port", "0"]
    if plain:
        args.append("--plain")
    with subprocess.Popen(args, stdout=subprocess.PIPE, text=True) as p:
        try:
            url = p.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:"), url
            yield url
        finally:
            if p.poll() is None:
                p.send_signal(signal.SIGINT)
                p.wait(timeout=10)


def evidence(data):
    db = sqlite3.connect(data / "orders.sqlite")
    try:
        return db.execute(
            "SELECT sequence,number,action,phase,pickup_key FROM events ORDER BY sequence"
        ).fetchall()
    finally:
        db.close()


def click(page, label):
    page.get_by_role("button", name=label, exact=True).click()


def counter(page, waiting, ready):
    for phase, numbers in [("Waiting", waiting), ("Ready", ready)]:
        locator = page.locator(f"#{phase} strong")
        expect(locator).to_have_count(len(numbers))
        if numbers:
            expect(locator).to_have_text([str(n) for n in numbers])


def read_board(page, expected, original=False):
    selector = "#numbers li" if original else "[data-ticket]"
    entries = page.locator(selector)
    expect(entries).to_have_count(len(expected))
    for i in range(len(expected)):
        expect(entries.nth(i)).to_be_visible()
    actual = [int(s.strip().lstrip("#")) for s in entries.all_text_contents()]
    assert actual == expected, (actual, expected)
    return actual


def check_ordering(browser):
    page = browser.new_page()
    page.set_content("<span data-ticket>101</span><span data-ticket>102</span>")
    try:
        read_board(page, [102, 101])
    except AssertionError as error:
        assert error.args == (([101, 102], [102, 101]),)
    else:
        raise AssertionError("The order check accepted a board sorted by ticket number")
    finally:
        page.close()


def install(data, source):
    staging = data / "next.html"
    shutil.copyfile(source, staging)
    os.replace(staging, data / "board.html")


def exercise(browser, data, name, live):
    assert not (data / "orders.sqlite").exists(), "Use an empty data directory"
    data.mkdir(parents=True, exist_ok=True)
    plain = name == "plain"
    output = {"backend": name, "board": {}}
    boards = output["board"]
    bar = browser.new_page(viewport={"width": 1160, "height": 760})
    board = browser.new_page(viewport={"width": 960, "height": 680})
    errors = []
    for page in (bar, board):
        page.on("pageerror", lambda exc: errors.append(str(exc)))
    with running(data, plain) as url:
        bar.goto(url)
        board.goto(url + "/board")
        click(bar, "Latte")
        counter(bar, [101], [])
        click(bar, "Espresso")
        counter(bar, [101, 102], [])
        click(bar, "Mark ready 102")
        counter(bar, [101], [102])
        boards["original"] = read_board(board, [102], True)
        if live:
            print("HANDOFF", url, data, flush=True)
            input("Enter to continue serving while the replacement is built. ")
        click(bar, "Iced coffee")
        counter(bar, [101, 103], [102])
        click(bar, "Mark ready 101")
        counter(bar, [103], [102, 101])
        boards["during"] = read_board(board, [102, 101], True)
        if live:
            bar.screenshot(path=data.parent / f"{name}-counter.png")
            input("Enter to install candidate.html. ")
        before = evidence(data)
        source = data / "candidate.html" if live else HERE / "boards" / f"{name}.html"
        install(data, source)
        expect(board.locator("body[data-original]")).to_have_count(0)
        boards["replacement"] = read_board(board, [102, 101])
        assert evidence(data) == before
        if live:
            board.screenshot(path=data.parent / f"{name}-board.png")
        for number, action in ((103, "Collect"), (101, "Prepare")):
            response = bar.request.post(
                url + "/api/orders", data={"number": number, "action": action}
            )
            assert response.status == 409 and evidence(data) == before
        click(bar, "Picked up 102")
        counter(bar, [103], [101])
        boards["after_pickup"] = read_board(board, [101])
        click(bar, "Mark ready 103")
        counter(bar, [], [101, 103])
        boards["before_restart"] = read_board(board, [101, 103])
        saved = evidence(data)
        bar.goto("about:blank")
        board.goto("about:blank")
    with running(data, plain) as url:
        assert evidence(data) == saved
        bar.goto(url)
        board.goto(url + "/board")
        counter(bar, [], [101, 103])
        boards["restart"] = read_board(board, [101, 103])
        for page in (bar, board):
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        click(bar, "Picked up 101")
        counter(bar, [], [103])
        boards["last"] = read_board(board, [103])
        click(bar, "Picked up 103")
        counter(bar, [], [])
        boards["finished"] = read_board(board, [])
        assert bar.request.get(url + "/api/orders").json() == {"orders": []}
    output["events"] = evidence(data)
    assert output["events"] == [
        (1, 101, "Place", "Waiting", 0),
        (2, 102, "Place", "Waiting", 0),
        (3, 102, "Prepare", "Ready", 3),
        (4, 103, "Place", "Waiting", 0),
        (5, 101, "Prepare", "Ready", 5),
        (6, 102, "Collect", "Collected", 0),
        (7, 103, "Prepare", "Ready", 7),
        (8, 101, "Collect", "Collected", 0),
        (9, 103, "Collect", "Collected", 0),
    ]
    assert not errors, errors
    bar.close()
    board.close()
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", type=Path, help="Pause for a handoff in a fresh directory"
    )
    parser.add_argument(
        "--plain", action="store_true", help="Choose the control during live handoff"
    )
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O")
    with sync_playwright() as driver, TemporaryDirectory() as tmp:
        chrome = driver.chromium.launch(channel=os.environ.get("D1_BROWSER", "chrome"))
        check_ordering(chrome)
        if args.live:
            result = exercise(
                chrome, args.live, "plain" if args.plain else "mirage", True
            )
        else:
            result = [
                exercise(chrome, Path(tmp) / name, name, False)
                for name in ("mirage", "plain")
            ]
        chrome.close()
        print(json.dumps(result, indent=2))
