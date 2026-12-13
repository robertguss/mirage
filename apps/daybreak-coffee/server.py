import argparse
import json
import os
import socket
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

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


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def find_mirage_bin():
    env_bin = os.environ.get("MIRAGE_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    for parent in [HERE, *HERE.parents]:
        for rel in ("target/debug/mirage", "target/release/mirage"):
            candidate = parent / rel
            if candidate.exists():
                return str(candidate)
    return "mirage"


def http_json(url, payload=None, timeout=5.0):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except ValueError:
            body = {"error": raw}
        return err.code, body


@contextmanager
def mirage_daemon(world_dir, binary=None):
    port = find_free_port()
    exe = binary or find_mirage_bin()
    proc = subprocess.Popen(
        [exe, "serve", str(world_dir), "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    ready = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err = proc.stderr.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"mirage serve exited early: {err}")
        try:
            status, _ = http_json(f"{base_url}/api/_mirage/status", timeout=0.5)
            if status == 200:
                ready = True
                break
        except OSError:
            time.sleep(0.05)
    if not ready:
        proc.terminate()
        proc.wait(timeout=3)
        raise RuntimeError("mirage serve failed to become ready")
    try:
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)


def make_mirage_stepper(base_url):
    def step(order_state, action, sequence):
        status, body = http_json(
            f"{base_url}/api/call/Coffee.step",
            {"args": [order_state, action, sequence], "record_wal": False},
        )
        if status != 200 or not body.get("ok"):
            raise RuntimeError(f"Mirage decision failed: {status} {body}")
        return body["output"]

    return step


class CafeStore:
    def __init__(self, db_path, stepper):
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
    parser.add_argument("--world", type=Path, default=HERE)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--mirage-url", type=str, default=None)
    parser.add_argument("--mirage-bin", type=str, default=None)
    args = parser.parse_args()
    db_path = args.data / "orders.sqlite"
    if args.mirage_url:
        stepper = make_mirage_stepper(args.mirage_url)
        with ThreadingHTTPServer(("127.0.0.1", args.port), CafeHandler) as srv:
            srv.cafe = CafeStore(db_path, stepper)
            print(f"http://127.0.0.1:{srv.server_port}", flush=True)
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
        return
    with (
        mirage_daemon(args.world, args.mirage_bin) as base_url,
        ThreadingHTTPServer(("127.0.0.1", args.port), CafeHandler) as srv,
    ):
        srv.cafe = CafeStore(db_path, make_mirage_stepper(base_url))
        print(f"http://127.0.0.1:{srv.server_port}", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
