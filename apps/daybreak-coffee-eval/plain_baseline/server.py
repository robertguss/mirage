import argparse
import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from rules import step_order

HERE = Path(__file__).resolve().parent
VIEWS = HERE / "views"
MENU = {
    "Espresso": 350,
    "Latte": 500,
    "Pour-over": 450,
    "Iced coffee": 425,
}
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS orders(
    number INTEGER PRIMARY KEY,
    drink TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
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


class CafeStore:
    def __init__(self, db_path, stepper=step_order):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.stepper = stepper
        with self.connect() as db:
            db.executescript(SCHEMA_SQL)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def active_orders(self):
        with self.connect() as db:
            rows = db.execute(
                "SELECT number, drink, price_cents, phase, pickup_key "
                "FROM orders WHERE phase != 'Collected' ORDER BY number"
            ).fetchall()
            return [dict(row) for row in rows]

    def public_board_orders(self):
        return self.active_orders()

    def act(self, payload):
        if not isinstance(payload, dict):
            return 400, {"error": "Expected a JSON object"}
        action = payload.get("action")
        number = payload.get("number")
        drink = payload.get("drink")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if action == "Place":
                if drink not in MENU:
                    return 400, {"error": "Choose a drink from the menu"}
                number = db.execute(
                    "SELECT coalesce(max(number), 100) + 1 FROM orders"
                ).fetchone()[0]
                price_cents = MENU[drink]
                current_state = {"phase": "New", "pickup_key": 0}
            elif (
                action in ("Prepare", "Collect")
                and isinstance(number, int)
                and not isinstance(number, bool)
                and 1 <= number < 2**63
            ):
                row = db.execute(
                    "SELECT number, drink, price_cents, phase, pickup_key "
                    "FROM orders WHERE number = ?",
                    (number,),
                ).fetchone()
                if row is None:
                    return 404, {"error": "Unknown ticket"}
                drink = row["drink"]
                price_cents = row["price_cents"]
                current_state = {
                    "phase": row["phase"],
                    "pickup_key": row["pickup_key"],
                }
            else:
                return 400, {"error": "Unknown order action"}
            seq = db.execute(
                "SELECT coalesce(max(sequence), 0) + 1 FROM events"
            ).fetchone()[0]
            decision = self.stepper(current_state, action, seq)
            if not decision["accepted"]:
                return 409, {
                    "error": f"Ticket {number} cannot {action.lower()} from {current_state['phase'].lower()}"
                }
            next_state = decision["state"]
            phase = next_state["phase"]
            pickup_key = next_state["pickup_key"]
            db.execute(
                "INSERT INTO orders(number, drink, price_cents, phase, pickup_key) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(number) DO UPDATE SET "
                "phase = excluded.phase, pickup_key = excluded.pickup_key",
                (number, drink, price_cents, phase, pickup_key),
            )
            db.execute(
                "INSERT INTO events(sequence, number, action, phase, pickup_key) "
                "VALUES (?, ?, ?, ?, ?)",
                (seq, number, action, phase, pickup_key),
            )
        return 200, {
            "number": number,
            "drink": drink,
            "price_cents": price_cents,
            "phase": phase,
            "pickup_key": pickup_key,
        }


class CafeHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def send_payload(self, status, body, content_type="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urlsplit(self.path).path
        store = self.server.cafe
        if path == "/":
            self.send_payload(200, (VIEWS / "counter.html").read_bytes(), "text/html")
        elif path == "/board":
            self.send_payload(200, (VIEWS / "board.html").read_bytes(), "text/html")
        elif path == "/style.css":
            self.send_payload(200, (VIEWS / "style.css").read_bytes(), "text/css")
        elif path == "/api/orders":
            self.send_payload(200, {"orders": store.active_orders()})
        elif path == "/api/board":
            self.send_payload(200, {"orders": store.public_board_orders()})
        elif path == "/api/health":
            self.send_payload(200, {"ok": True})
        else:
            self.send_payload(404, {"error": "Unknown route"})

    def do_POST(self):
        if urlsplit(self.path).path != "/api/orders":
            return self.send_payload(404, {"error": "Unknown route"})
        if self.headers.get_content_type() != "application/json":
            return self.send_payload(415, {"error": "Use application/json"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                raise ValueError
            payload = json.loads(self.rfile.read(size).decode("utf-8"))
        except ValueError:
            return self.send_payload(400, {"error": "Invalid JSON request"})
        try:
            status, result = self.server.cafe.act(payload)
        except (OSError, RuntimeError, sqlite3.Error) as err:
            return self.send_payload(503, {"error": str(err)})
        return self.send_payload(status, result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--port", type=int, default=8091)
    args = parser.parse_args()
    db_path = args.data / "orders.sqlite"
    with ThreadingHTTPServer(("127.0.0.1", args.port), CafeHandler) as srv:
        srv.cafe = CafeStore(db_path)
        print(f"http://127.0.0.1:{srv.server_port}", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
