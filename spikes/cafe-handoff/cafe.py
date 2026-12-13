"""D1 café. SQLite owns the tickets. A Mirage brick decides each transition."""

import argparse
import json
import sqlite3
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
MENU = ("Espresso", "Latte", "Pour-over", "Iced coffee")
SCHEMA = """
CREATE TABLE IF NOT EXISTS orders(
    number INTEGER PRIMARY KEY,
    drink TEXT NOT NULL,
    phase TEXT NOT NULL,
    pickup_key INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events(
    sequence INTEGER PRIMARY KEY,
    number INTEGER NOT NULL REFERENCES orders,
    action TEXT NOT NULL,
    phase TEXT NOT NULL,
    pickup_key INTEGER NOT NULL
);
"""


def plain_step(current, action, sequence):
    transitions = {
        ("New", "Place"): "Waiting",
        ("Waiting", "Prepare"): "Ready",
        ("Ready", "Collect"): "Collected",
    }
    phase = transitions.get((current, action))
    return {
        "accepted": phase is not None,
        "phase": phase or current,
        "pickup_key": sequence if phase == "Ready" else 0,
    }


def runtime():
    # Reuse only the CLI and process helpers from the reservation experiment.
    sys.path.insert(0, str(HERE.parent / "reservation-promises"))
    try:
        import world

        return world
    finally:
        sys.path.pop(0)


@contextmanager
def backend(directory, plain, binary=None):
    if plain:
        yield plain_step
        return
    world = runtime()
    binary = binary or world.build()
    image = directory / "image"
    if not (image / ".mirage/world.json").exists():
        world.cli(
            binary, "init", image, HERE / "schema.mir", f"Coffee={HERE / 'cafe.mir'}"
        )
    with world.serve(binary, image) as daemon:

        def step(current, action, sequence):
            # The decision has no effects. Only SQLite commits accepted events.
            data = {"args": [current, action, sequence], "record_wal": False}
            return daemon.fetch("/api/call/Coffee", data)["output"]

        yield step


class Cafe:
    def __init__(self, directory, step):
        self.board = directory / "board.html"
        self.database = directory / "orders.sqlite"
        self.step = step
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def orders(self):
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM orders WHERE phase != 'Collected' ORDER BY number"
                )
            ]

    def act(self, data):
        if not isinstance(data, dict):
            return 400, {"error": "Expected an order action"}
        action = data.get("action")
        number = data.get("number")
        drink = data.get("drink")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if action == "Place":
                if drink not in MENU:
                    return 400, {"error": "Choose a drink from the menu"}
                number = db.execute(
                    "SELECT coalesce(max(number),100)+1 FROM orders"
                ).fetchone()[0]
                current = "New"
            elif (
                action in ("Prepare", "Collect")
                and type(number) is int
                and 1 <= number < 2**63
            ):
                row = db.execute(
                    "SELECT * FROM orders WHERE number=?", (number,)
                ).fetchone()
                if not row:
                    return 404, {"error": "Unknown ticket"}
                current, drink = row["phase"], row["drink"]
            else:
                return 400, {"error": "Unknown order action"}
            seq = db.execute(
                "SELECT coalesce(max(sequence),0)+1 FROM events"
            ).fetchone()[0]
            decision = self.step(current, action, seq)
            if not decision["accepted"]:
                return 409, {"error": f"Ticket {number} is already {current.lower()}"}
            phase, key = decision["phase"], decision["pickup_key"]
            db.execute(
                "INSERT INTO orders VALUES (?,?,?,?) ON CONFLICT(number) DO UPDATE SET "
                "phase=excluded.phase, pickup_key=excluded.pickup_key",
                (number, drink, phase, key),
            )
            db.execute(
                "INSERT INTO events VALUES (?,?,?,?,?)",
                (seq, number, action, phase, key),
            )
        return 200, {
            "number": number,
            "drink": drink,
            "phase": phase,
            "pickup_key": key,
        }

    def customer_view(self):
        if self.board.exists():
            return self.board.read_bytes()
        tickets = sorted(self.orders(), key=lambda row: row["pickup_key"])
        numbers = "".join(
            f"<li>{t['number']}</li>" for t in tickets if t["pickup_key"] > 0
        )
        return (
            (HERE / "original.html")
            .read_text()
            .replace("<!--NUMBERS-->", numbers)
            .encode()
        )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        cafe = self.server.cafe
        if path == "/":
            self.reply(200, (HERE / "barista.html").read_bytes(), "text/html")
        elif path == "/board":
            self.reply(200, cafe.customer_view(), "text/html")
        elif path == "/style.css":
            self.reply(200, (HERE / "style.css").read_bytes(), "text/css")
        elif path == "/api/orders":
            self.reply(200, {"orders": cafe.orders()})
        else:
            self.reply(404, {"error": "Unknown route"})

    def do_POST(self):
        if self.path != "/api/orders":
            return self.reply(404, {"error": "Unknown route"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "Use application/json"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError
            data = json.loads(self.rfile.read(size))
        except ValueError:
            return self.reply(400, {"error": "Invalid JSON request"})
        try:
            status, result = self.server.cafe.act(data)
        except (OSError, RuntimeError, sqlite3.Error):
            return self.reply(
                503, {"error": "Order service unavailable. Refresh before retrying."}
            )
        self.reply(status, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--plain", action="store_true", help="Use the Python control")
    args = parser.parse_args()
    directory = args.data or HERE.parents[1] / "tmp" / (
        "plain-cafe" if args.plain else "cafe"
    )
    directory.mkdir(parents=True, exist_ok=True)
    with (
        backend(directory, args.plain) as step,
        ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server,
    ):
        server.cafe = Cafe(directory, step)
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
