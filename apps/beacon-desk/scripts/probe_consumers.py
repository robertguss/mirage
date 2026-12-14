import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


def wait_server(base_url: str, proc: subprocess.Popen) -> None:
    deadline = time.time() + 10.0
    while time.time() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate()
            raise RuntimeError(f"server exited early: {out.decode()} {err.decode()}")
        try:
            code, _ = http_json(f"{base_url}/api/budget")
            if code == 200:
                return
        except Exception:
            time.sleep(0.05)
    raise RuntimeError("Timed out waiting for Beacon Desk server")


def probe_staff_desk_flow() -> dict:
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="beacon_probe_") as tmp:
        db_path = Path(tmp) / "probe.db"
        cmd = [sys.executable, str(ROOT / "server.py"), "--port", str(port), "--db", str(db_path), "--world", str(ROOT)]
        mirage_bin = os.environ.get("MIRAGE_BIN")
        if mirage_bin:
            cmd.extend(["--mirage-bin", mirage_bin])
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            wait_server(base_url, proc)
            with urllib.request.urlopen(f"{base_url}/", timeout=5.0) as html_resp:
                html = html_resp.read().decode()
            c1, r1 = http_json(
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
            c2, r2 = http_json(f"{base_url}/api/staff/claims")
            ok = (
                "Beacon Desk" in html
                and c1 == 201
                and r1["claim"]["status"] == "Approved"
                and r1["claim"]["approved_cents"] == 4500
                and r1["claim"]["redacted_tag"] == "[REDACTED]"
                and r1["remaining_cents"] == 45500
                and c2 == 200
                and len(r2["claims"]) == 1
                and r2["remaining_cents"] == 45500
            )
            return {"consumer": "staff_desk_flow", "ok": ok, "remaining_cents": r2["remaining_cents"]}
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


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "staff_desk_flow"
    if target == "staff_desk_flow":
        print(json.dumps(probe_staff_desk_flow()))
        return
    print(json.dumps({"ok": False, "error": f"Unknown probe '{target}'"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
