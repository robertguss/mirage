"""Check the live decision table, six Mirage clauses and SQLite atomicity."""

import json
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from cafe import HERE, Cafe, backend, plain_step, runtime


def check_service(data, decide):
    app = Cafe(data, decide)
    assert app.act({"action": "Place", "drink": "Latte"})[0] == 200
    assert app.act({"action": "Collect", "number": 101})[0] == 409
    barrier = Barrier(2)

    def mark_ready():
        barrier.wait(timeout=5)
        return app.act({"action": "Prepare", "number": 101})[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(
            task.result() for task in [pool.submit(mark_ready) for _ in range(2)]
        )
    assert statuses == [200, 409]
    before = app.orders()
    assert before == [
        {"number": 101, "drink": "Latte", "phase": "Ready", "pickup_key": 2}
    ]
    # Stop the event write after the order has changed. Both writes must roll back.
    with app.connect() as db:
        db.execute(
            "CREATE TRIGGER stop BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'offline'); END"
        )
    try:
        app.act({"action": "Collect", "number": 101})
    except sqlite3.IntegrityError as exc:
        assert str(exc) == "offline"
    else:
        raise AssertionError("Expected the simulated failure")
    assert app.orders() == before
    with app.connect() as db:
        assert db.execute("SELECT count(*) FROM events").fetchone()[0] == 2
        db.execute("DROP TRIGGER stop")
    assert app.act({"action": "Collect", "number": 101})[0] == 200
    assert app.act({"action": "Collect", "number": 101})[0] == 409
    assert app.orders() == []


def check(data):
    binary = runtime().build()
    with backend(data, False, binary) as decide:
        source = data / "whole.mir"
        source.write_text(
            (HERE / "schema.mir").read_text() + "\n" + (HERE / "cafe.mir").read_text()
        )
        (verified,) = json.loads(
            subprocess.check_output([binary, "check", source, "--z3"])
        )["bricks"]
        result = verified["z3"]
        assert result["ok"] and result["obligations_checked"] == 6
        image = data / "image"

        def active_hash():
            return json.loads((image / ".mirage/world.json").read_text())[
                "active_hashes"
            ]["Coffee"]

        assert verified["brick"]["merkle_hash"] == active_hash()
        phases = ["New", "Waiting", "Ready", "Collected"]
        cases = list(product(phases, ["Place", "Prepare", "Collect"], [1, 99]))
        for args in cases:
            assert decide(*args) == plain_step(*args), args
        check_service(data, decide)
    with backend(data, False, binary) as reopened:
        assert verified["brick"]["merkle_hash"] == active_hash()
        assert reopened("Waiting", "Prepare", 99)["pickup_key"] == 99
        assert Cafe(data, reopened).orders() == []
    print(
        json.dumps(
            {
                "operation": active_hash(),
                "obligations": result["obligations_checked"],
                "transitions_checked": len(cases),
                "concurrent_prepare": [200, 409],
                "atomic_rollback": True,
                "reopened": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    with TemporaryDirectory() as folder:
        check(Path(folder))
