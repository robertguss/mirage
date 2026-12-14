import argparse
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from rules import triage_claim

ROOT = Path(__file__).resolve().parent
INITIAL_BUDGET_CENTS = 50000


def init_db(db_path: Path) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS desk_budget (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                remaining_cents INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT OR IGNORE INTO desk_budget (id, remaining_cents) VALUES (1, ?)",
            (INITIAL_BUDGET_CENTS,),
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_no INTEGER NOT NULL UNIQUE,
                applicant_name TEXT NOT NULL,
                student_ssn_last4 TEXT NOT NULL,
                household_income_cents INTEGER NOT NULL,
                requested_cents INTEGER NOT NULL,
                voucher_code TEXT NOT NULL,
                status TEXT NOT NULL,
                approved_cents INTEGER NOT NULL,
                sanitized_voucher TEXT NOT NULL,
                redacted_tag TEXT NOT NULL,
                created_seq INTEGER NOT NULL
            )
            """
        )
        conn.commit()


def row_to_staff_claim(row: sqlite3.Row) -> dict:
    return {
        "ticket_no": row["ticket_no"],
        "applicant_name": row["applicant_name"],
        "student_ssn_last4": row["student_ssn_last4"],
        "household_income_cents": row["household_income_cents"],
        "requested_cents": row["requested_cents"],
        "voucher_code": row["voucher_code"],
        "status": row["status"],
        "approved_cents": row["approved_cents"],
        "sanitized_voucher": row["sanitized_voucher"],
        "redacted_tag": row["redacted_tag"],
    }


def make_handler(db_path: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def send_json(self, code: int, payload: dict) -> None:
            raw = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def send_html(self, path: Path) -> None:
            raw = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def read_json_body(self) -> dict | None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                val = json.loads(raw.decode())
            except Exception:
                self.send_json(400, {"error": "Invalid JSON body"})
                return None
            if not isinstance(val, dict):
                self.send_json(400, {"error": "Expected JSON object"})
                return None
            return val

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/":
                self.send_html(ROOT / "views" / "desk.html")
                return
            if path == "/api/budget":
                with sqlite3.connect(db_path) as conn:
                    rem = conn.execute(
                        "SELECT remaining_cents FROM desk_budget WHERE id = 1"
                    ).fetchone()[0]
                self.send_json(200, {"remaining_cents": rem})
                return
            if path == "/api/staff/claims":
                with sqlite3.connect(db_path) as conn:
                    conn.row_factory = sqlite3.Row
                    rem = conn.execute(
                        "SELECT remaining_cents FROM desk_budget WHERE id = 1"
                    ).fetchone()[0]
                    rows = conn.execute(
                        "SELECT * FROM claims ORDER BY ticket_no ASC"
                    ).fetchall()
                self.send_json(
                    200,
                    {
                        "remaining_cents": rem,
                        "claims": [row_to_staff_claim(r) for r in rows],
                    },
                )
                return
            self.send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path != "/api/staff/claims":
                self.send_json(404, {"error": "Not found"})
                return
            body = self.read_json_body()
            if body is None:
                return
            applicant_name = str(body.get("applicant_name", "")).strip()
            ssn_last4 = str(body.get("student_ssn_last4", "")).strip()
            income_raw = body.get("household_income_cents")
            req_raw = body.get("requested_cents")
            voucher_code = str(body.get("voucher_code", ""))
            if (
                not applicant_name
                or not ssn_last4
                or isinstance(income_raw, bool)
                or not isinstance(income_raw, int)
                or isinstance(req_raw, bool)
                or not isinstance(req_raw, int)
            ):
                self.send_json(400, {"error": "Missing or invalid claim fields"})
                return
            with sqlite3.connect(db_path) as conn:
                conn.row_factory = sqlite3.Row
                rem = conn.execute(
                    "SELECT remaining_cents FROM desk_budget WHERE id = 1"
                ).fetchone()[0]
                decision = triage_claim(req_raw, voucher_code, ssn_last4, income_raw, rem)
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(ticket_no), 1000) AS m, COALESCE(MAX(created_seq), 0) AS s FROM claims"
                ).fetchone()
                ticket_no = int(max_row["m"]) + 1
                seq = int(max_row["s"]) + 1
                conn.execute(
                    "UPDATE desk_budget SET remaining_cents = ? WHERE id = 1",
                    (decision["remaining_budget"],),
                )
                conn.execute(
                    """
                    INSERT INTO claims (
                        ticket_no, applicant_name, student_ssn_last4, household_income_cents,
                        requested_cents, voucher_code, status, approved_cents,
                        sanitized_voucher, redacted_tag, created_seq
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ticket_no,
                        applicant_name,
                        ssn_last4,
                        income_raw,
                        req_raw,
                        voucher_code,
                        decision["status"],
                        decision["approved_cents"],
                        decision["sanitized_voucher"],
                        decision["redacted_tag"],
                        seq,
                    ),
                )
                conn.commit()
                created = conn.execute(
                    "SELECT * FROM claims WHERE ticket_no = ?", (ticket_no,)
                ).fetchone()
            self.send_json(
                201,
                {
                    "claim": row_to_staff_claim(created),
                    "remaining_cents": decision["remaining_budget"],
                },
            )

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8091)
    parser.add_argument("--db", type=Path, default=ROOT / "beacon.db")
    args = parser.parse_args()
    init_db(args.db)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.db))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
