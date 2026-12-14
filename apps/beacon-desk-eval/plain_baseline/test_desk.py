import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from rules import triage_claim

ROOT = Path(__file__).resolve().parent


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def http_json(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return resp.status, json.loads(resp.read().decode())


class BeaconDeskBaselineTests(unittest.TestCase):
    def test_rules_approve_and_reject(self) -> None:
        ok = triage_claim(4500, "SPRING_26", "4821", 3200000, 50000)
        self.assertEqual(ok["status"], "Approved")
        self.assertEqual(ok["approved_cents"], 4500)
        self.assertEqual(ok["remaining_budget"], 45500)
        self.assertEqual(ok["redacted_tag"], "[REDACTED]")

        bad = triage_claim(25000, "BIG", "9012", 8500000, 50000)
        self.assertEqual(bad["status"], "Rejected")
        self.assertEqual(bad["approved_cents"], 0)
        self.assertEqual(bad["remaining_budget"], 50000)

    def test_http_staff_claim_flow(self) -> None:
        port = free_port()
        base_url = f"http://127.0.0.1:{port}"
        with tempfile.TemporaryDirectory(prefix="beacon_plain_") as tmp:
            db_path = Path(tmp) / "beacon.db"
            proc = subprocess.Popen(
                [sys.executable, str(ROOT / "server.py"), "--port", str(port), "--db", str(db_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                deadline = time.time() + 8.0
                while time.time() < deadline:
                    try:
                        code, _ = http_json(f"{base_url}/api/budget")
                        if code == 200:
                            break
                    except Exception:
                        time.sleep(0.05)
                code, res = http_json(
                    f"{base_url}/api/staff/claims",
                    "POST",
                    {
                        "applicant_name": "Ada Lin",
                        "student_ssn_last4": "4821",
                        "household_income_cents": 3200000,
                        "requested_cents": 4500,
                        "voucher_code": "SPRING_26",
                    },
                )
                self.assertEqual(code, 201)
                self.assertEqual(res["claim"]["status"], "Approved")
                self.assertEqual(res["remaining_cents"], 45500)
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)
                if proc.stdout is not None:
                    proc.stdout.close()
                if proc.stderr is not None:
                    proc.stderr.close()


if __name__ == "__main__":
    unittest.main()
