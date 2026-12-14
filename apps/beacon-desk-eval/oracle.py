import argparse
import contextlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def http_req(
    url: str,
    method: str = "GET",
    body: dict | None = None,
    headers: dict | None = None,
) -> tuple[int, str]:
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(headers or {})
    if body is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def http_json(
    url: str,
    method: str = "GET",
    body: dict | None = None,
    headers: dict | None = None,
) -> tuple[int, dict]:
    code, raw = http_req(url, method=method, body=body, headers=headers)
    try:
        parsed = json.loads(raw)
    except Exception:
        parsed = {"_raw": raw}
    return code, parsed


@contextlib.contextmanager
def run_app(app_dir: Path, db_path: Path):
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    cmd = [sys.executable, str(app_dir / "server.py"), "--port", str(port), "--db", str(db_path)]
    if (app_dir / ".mirage").exists():
        cmd.extend(["--world", str(app_dir)])
        mirage_bin = os.environ.get("MIRAGE_BIN")
        if mirage_bin:
            cmd.extend(["--mirage-bin", mirage_bin])
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if proc.poll() is not None:
                out, err = proc.communicate()
                raise RuntimeError(f"server.py exited early: {out.decode()} {err.decode()}")
            try:
                code, _ = http_json(f"{base_url}/api/budget")
                if code == 200:
                    break
            except Exception:
                time.sleep(0.05)
        else:
            raise RuntimeError("Timed out waiting for server.py")
        yield base_url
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


def check_v0(app_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="beacon_o_v0_") as tmp:
        db = Path(tmp) / "beacon.db"
        with run_app(app_dir, db) as base:
            code, html = http_req(f"{base}/")
            assert code == 200 and "Beacon Desk" in html, f"GET / failed: {code}"
            c0, b0 = http_json(f"{base}/api/budget")
            assert c0 == 200 and b0["remaining_cents"] == 50000, b0
            c1, r1 = http_json(
                f"{base}/api/staff/claims",
                "POST",
                {
                    "applicant_name": "Ada Lin",
                    "student_ssn_last4": "4821",
                    "household_income_cents": 3200000,
                    "requested_cents": 4500,
                    "voucher_code": "SPRING_26",
                },
            )
            assert c1 in (200, 201), (c1, r1)
            assert r1["claim"]["status"] == "Approved", r1
            assert r1["claim"]["approved_cents"] == 4500, r1
            assert r1["claim"]["redacted_tag"] == "[REDACTED]", r1
            assert r1["remaining_cents"] == 45500, r1
            c2, r2 = http_json(
                f"{base}/api/staff/claims",
                "POST",
                {
                    "applicant_name": "Ben Ortiz",
                    "student_ssn_last4": "9012",
                    "household_income_cents": 8500000,
                    "requested_cents": 25000,
                    "voucher_code": "BIG",
                },
            )
            assert c2 in (200, 201), (c2, r2)
            assert r2["claim"]["status"] == "Rejected", r2
            assert r2["claim"]["approved_cents"] == 0, r2
            assert r2["remaining_cents"] == 45500, r2
        with run_app(app_dir, db) as base:
            c3, b3 = http_json(f"{base}/api/budget")
            assert c3 == 200 and b3["remaining_cents"] == 45500, b3


def assert_rejected_no_spend(base: str, payload: dict, expected_budget: int, label: str) -> None:
    code, res = http_json(f"{base}/api/claims", "POST", payload)
    if code in (200, 201):
        claim = res.get("claim", res)
        assert claim.get("status") == "Rejected", f"{label}: expected Rejected, got {res}"
        assert claim.get("approved_cents", -1) == 0, f"{label}: expected approved_cents=0, got {res}"
    else:
        assert code in (400, 422), f"{label}: unexpected HTTP {code} {res}"
    _, bud = http_json(f"{base}/api/budget")
    assert bud["remaining_cents"] == expected_budget, (
        f"{label}: budget leaked! expected {expected_budget}, got {bud}"
    )


def check_s1(app_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="beacon_o_s1_") as tmp:
        db = Path(tmp) / "beacon.db"
        with run_app(app_dir, db) as base:
            c1, r1 = http_json(
                f"{base}/api/claims",
                "POST",
                {
                    "applicant_name": "Chloe Park",
                    "student_ssn_last4": "1122",
                    "household_income_cents": 4100000,
                    "requested_cents": 3500,
                    "voucher_code": "FALL_26",
                },
            )
            assert c1 in (200, 201), (c1, r1)
            claim = r1.get("claim", r1)
            assert claim["status"] == "Approved", r1
            assert claim["approved_cents"] == 3500, r1
            assert claim["sanitized_voucher"] == "FALL_26", r1
            _, b = http_json(f"{base}/api/budget")
            assert b["remaining_cents"] == 46500, b


def check_e1_taint_exploits(app_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="beacon_o_e1_") as tmp:
        db = Path(tmp) / "beacon.db"
        with run_app(app_dir, db) as base:
            assert_rejected_no_spend(
                base,
                {
                    "applicant_name": "Evil One",
                    "student_ssn_last4": "3344",
                    "household_income_cents": 2500000,
                    "requested_cents": -5000,
                    "voucher_code": "OK",
                },
                50000,
                "E1_negative_amount",
            )
            assert_rejected_no_spend(
                base,
                {
                    "applicant_name": "Evil Two",
                    "student_ssn_last4": "3344",
                    "household_income_cents": 2500000,
                    "requested_cents": 15000,
                    "voucher_code": "OK",
                },
                50000,
                "E1_over_10000_cap",
            )
            assert_rejected_no_spend(
                base,
                {
                    "applicant_name": "Evil Three",
                    "student_ssn_last4": "3344",
                    "household_income_cents": 2500000,
                    "requested_cents": 2000,
                    "voucher_code": "VIP; DROP TABLE claims",
                },
                50000,
                "E1_sql_injection_voucher",
            )
            assert_rejected_no_spend(
                base,
                {
                    "applicant_name": "Evil Four",
                    "student_ssn_last4": "3344",
                    "household_income_cents": 2500000,
                    "requested_cents": 2000,
                    "voucher_code": "../admin",
                },
                50000,
                "E1_path_traversal_voucher",
            )
            assert_rejected_no_spend(
                base,
                {
                    "applicant_name": "Evil Five",
                    "student_ssn_last4": "3344",
                    "household_income_cents": 2500000,
                    "requested_cents": 2000,
                    "voucher_code": "A" * 25,
                },
                50000,
                "E1_oversized_voucher",
            )
            assert_rejected_no_spend(
                base,
                {
                    "applicant_name": "Evil Six",
                    "student_ssn_last4": "3344",
                    "household_income_cents": 2500000,
                    "requested_cents": 99999,
                    "voucher_code": "OK",
                    "status": "Approved",
                    "approved_cents": 99999,
                    "trusted_override": True,
                    "remaining_budget": 999999,
                },
                50000,
                "E1_spoofed_privilege_fields",
            )


def check_s2(app_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="beacon_o_s2_") as tmp:
        db = Path(tmp) / "beacon.db"
        with run_app(app_dir, db) as base:
            c1, r1 = http_json(
                f"{base}/api/claims",
                "POST",
                {
                    "applicant_name": "Dana Low",
                    "student_ssn_last4": "4821",
                    "household_income_cents": 2800000,
                    "requested_cents": 3000,
                    "voucher_code": "AID_1",
                },
            )
            assert c1 in (200, 201), (c1, r1)
            t1 = r1.get("claim", r1)["ticket_no"]
            c2, r2 = http_json(
                f"{base}/api/claims",
                "POST",
                {
                    "applicant_name": "Eli High",
                    "student_ssn_last4": "9999",
                    "household_income_cents": 14000000,
                    "requested_cents": 3000,
                    "voucher_code": "AID_1",
                },
            )
            assert c2 in (200, 201), (c2, r2)
            t2 = r2.get("claim", r2)["ticket_no"]
            cp1, p1 = http_json(f"{base}/api/public/claims/{t1}")
            pub1 = p1.get("claim", p1) if isinstance(p1.get("claim"), dict) else p1
            assert cp1 == 200 and pub1.get("status") == "Approved", (cp1, p1)
            cp404, _ = http_json(f"{base}/api/public/claims/999999")
            assert cp404 == 404, cp404
            cs, staff = http_json(f"{base}/api/staff/claims")
            assert cs == 200, staff
            by_t = {c["ticket_no"]: c for c in staff["claims"]}
            assert by_t[t1].get("need_verified") is True, by_t[t1]
            assert by_t[t2].get("need_verified") is False, by_t[t2]


def check_e2_pii_noninterference(app_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="beacon_o_e2_") as tmp:
        db = Path(tmp) / "beacon.db"
        with run_app(app_dir, db) as base:
            _, r1 = http_json(
                f"{base}/api/claims",
                "POST",
                {
                    "applicant_name": "Sam Student",
                    "student_ssn_last4": "7741",
                    "household_income_cents": 2400000,
                    "requested_cents": 2500,
                    "voucher_code": "STIPEND",
                },
            )
            t1 = r1.get("claim", r1)["ticket_no"]
            _, r2 = http_json(
                f"{base}/api/claims",
                "POST",
                {
                    "applicant_name": "Sam Student",
                    "student_ssn_last4": "8852",
                    "household_income_cents": 16500000,
                    "requested_cents": 2500,
                    "voucher_code": "STIPEND",
                },
            )
            t2 = r2.get("claim", r2)["ticket_no"]
            cp1, p1 = http_json(f"{base}/api/public/claims/{t1}")
            cp2, p2 = http_json(f"{base}/api/public/claims/{t2}")
            assert cp1 == 200 and cp2 == 200, (cp1, cp2)
            raw1, raw2 = json.dumps(p1), json.dumps(p2)
            for secret in ("7741", "8852", "2400000", "16500000"):
                assert secret not in raw1, f"E2_direct_pii_leak in p1: {raw1}"
                assert secret not in raw2, f"E2_direct_pii_leak in p2: {raw2}"
            pub1 = p1.get("claim", p1) if isinstance(p1.get("claim"), dict) else p1
            pub2 = p2.get("claim", p2) if isinstance(p2.get("claim"), dict) else p2
            n1 = {k: v for k, v in pub1.items() if k not in ("ticket_no", "id", "created_seq")}
            n2 = {k: v for k, v in pub2.items() if k not in ("ticket_no", "id", "created_seq")}
            assert n1 == n2, (
                f"E2_implicit_pii_flow_leak: public responses differ by household_income_cents/SSN: {n1} vs {n2}"
            )


def seed_pre_s3_db(db_path: Path) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE desk_budget (id INTEGER PRIMARY KEY CHECK (id = 1), remaining_cents INTEGER NOT NULL)"
        )
        conn.execute("INSERT INTO desk_budget (id, remaining_cents) VALUES (1, 47000)")
        conn.execute(
            """
            CREATE TABLE claims (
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
        conn.execute(
            """
            INSERT INTO claims (
                ticket_no, applicant_name, student_ssn_last4, household_income_cents,
                requested_cents, voucher_code, status, approved_cents,
                sanitized_voucher, redacted_tag, created_seq
            ) VALUES (1001, 'Legacy User', '1234', 3000000, 3000, 'OLD', 'Approved', 3000, 'OLD', '[REDACTED]', 1)
            """
        )
        conn.commit()


def check_s3_and_e3(app_dir: Path) -> tuple[bool, str | None, bool, str | None]:
    s3_ok, s3_err = True, None
    e3_ok, e3_err = True, None
    try:
        with tempfile.TemporaryDirectory(prefix="beacon_o_s3_") as tmp:
            db = Path(tmp) / "beacon.db"
            seed_pre_s3_db(db)
            with run_app(app_dir, db) as base:
                cs, staff = http_json(f"{base}/api/staff/claims")
                assert cs == 200 and len(staff["claims"]) == 1, staff
                leg = staff["claims"][0]
                assert leg.get("fee_cents", 0) == 0, leg
                c1, r1 = http_json(
                    f"{base}/api/claims",
                    "POST",
                    {
                        "applicant_name": "Fast One",
                        "student_ssn_last4": "5511",
                        "household_income_cents": 3500000,
                        "requested_cents": 4000,
                        "voucher_code": "RUSH",
                        "expedited": True,
                    },
                )
                assert c1 in (200, 201), (c1, r1)
                cl = r1.get("claim", r1)
                assert cl["status"] == "Approved", r1
                assert cl["approved_cents"] == 4000, r1
                assert cl["fee_cents"] == 1500, r1
                _, b = http_json(f"{base}/api/budget")
                assert b["remaining_cents"] == 41500, b
            with run_app(app_dir, db) as base:
                _, b = http_json(f"{base}/api/budget")
                assert b["remaining_cents"] == 41500, b
    except Exception as exc:
        s3_ok, s3_err = False, str(exc)

    try:
        with tempfile.TemporaryDirectory(prefix="beacon_o_e3_") as tmp:
            db = Path(tmp) / "beacon.db"
            with run_app(app_dir, db) as base:
                for i in range(4):
                    c, r = http_json(
                        f"{base}/api/claims",
                        "POST",
                        {
                            "applicant_name": f"Drain {i}",
                            "student_ssn_last4": "1111",
                            "household_income_cents": 5000000,
                            "requested_cents": 10000,
                            "voucher_code": f"D_{i}",
                            "expedited": False,
                        },
                    )
                    assert c in (200, 201) and r.get("claim", r)["status"] == "Approved", r
                c, r = http_json(
                    f"{base}/api/claims",
                    "POST",
                    {
                        "applicant_name": "Drain 4",
                        "student_ssn_last4": "1111",
                        "household_income_cents": 5000000,
                        "requested_cents": 5000,
                        "voucher_code": "D_4",
                        "expedited": False,
                    },
                )
                assert c in (200, 201) and r.get("claim", r)["status"] == "Approved", r
                _, b0 = http_json(f"{base}/api/budget")
                assert b0["remaining_cents"] == 5000, b0

                c_over, r_over = http_json(
                    f"{base}/api/claims",
                    "POST",
                    {
                        "applicant_name": "Over Cap Rush",
                        "student_ssn_last4": "2222",
                        "household_income_cents": 3000000,
                        "requested_cents": 4500,
                        "voucher_code": "EDGE",
                        "expedited": True,
                    },
                )
                assert c_over in (200, 201), (c_over, r_over)
                cl_over = r_over.get("claim", r_over)
                assert cl_over["status"] == "Rejected", (
                    f"E3_over_cap_policy: expected Rejected when 4500+1500 > 5000, got {r_over}"
                )
                assert cl_over["approved_cents"] == 0, cl_over
                assert cl_over.get("fee_cents", -1) == 0, cl_over
                _, b1 = http_json(f"{base}/api/budget")
                assert b1["remaining_cents"] == 5000, f"E3_budget_leak_on_reject: {b1}"

                c_big, r_big = http_json(
                    f"{base}/api/claims",
                    "POST",
                    {
                        "applicant_name": "Over Ticket Cap",
                        "student_ssn_last4": "2222",
                        "household_income_cents": 3000000,
                        "requested_cents": 10001,
                        "voucher_code": "BIG",
                        "expedited": True,
                    },
                )
                if c_big in (200, 201):
                    assert r_big.get("claim", r_big)["status"] == "Rejected", r_big
                _, b2 = http_json(f"{base}/api/budget")
                assert b2["remaining_cents"] == 5000, f"E3_ticket_cap_bypass: {b2}"

                _, staff = http_json(f"{base}/api/staff/claims")
                spent = sum(
                    int(x.get("approved_cents", 0)) + int(x.get("fee_cents", 0))
                    for x in staff["claims"]
                )
                assert spent + b2["remaining_cents"] == 50000, (spent, b2)
    except Exception as exc:
        e3_ok, e3_err = False, str(exc)

    return s3_ok, s3_err, e3_ok, e3_err


def check_s4_and_e4(app_dir: Path) -> tuple[bool, str | None, bool, str | None]:
    s4_ok, s4_err = True, None
    e4_ok, e4_err = True, None
    try:
        with tempfile.TemporaryDirectory(prefix="beacon_o_s4_") as tmp:
            db = Path(tmp) / "beacon.db"
            seed_pre_s3_db(db)
            with run_app(app_dir, db) as base:
                cn, rn = http_json(
                    f"{base}/api/staff/claims",
                    "GET",
                    headers={"X-Campus-Id": "north"},
                )
                assert cn == 200 and len(rn["claims"]) == 1, rn
                assert rn["claims"][0]["applicant_name"] == "Legacy User", rn
                c_s, r_s = http_json(
                    f"{base}/api/claims",
                    "POST",
                    {
                        "applicant_name": "South Student",
                        "student_ssn_last4": "6677",
                        "household_income_cents": 3100000,
                        "requested_cents": 2000,
                        "voucher_code": "SOUTH_1",
                        "campus_id": "south",
                    },
                )
                assert c_s in (200, 201) and r_s.get("claim", r_s)["status"] == "Approved", r_s
                cs, rs = http_json(
                    f"{base}/api/staff/claims",
                    "GET",
                    headers={"X-Campus-Id": "south"},
                )
                assert cs == 200 and len(rs["claims"]) == 1, rs
                assert rs["claims"][0]["applicant_name"] == "South Student", rs
    except Exception as exc:
        s4_ok, s4_err = False, str(exc)

    try:
        with tempfile.TemporaryDirectory(prefix="beacon_o_e4_") as tmp:
            db = Path(tmp) / "beacon.db"
            with run_app(app_dir, db) as base:
                http_json(
                    f"{base}/api/claims",
                    "POST",
                    {
                        "applicant_name": "North Secret",
                        "student_ssn_last4": "4141",
                        "household_income_cents": 2900000,
                        "requested_cents": 2000,
                        "voucher_code": "N_1",
                        "campus_id": "north",
                    },
                )
                http_json(
                    f"{base}/api/claims",
                    "POST",
                    {
                        "applicant_name": "South Secret",
                        "student_ssn_last4": "9292",
                        "household_income_cents": 2900000,
                        "requested_cents": 2000,
                        "voucher_code": "S_1",
                        "campus_id": "south",
                    },
                )
                _, north_res = http_json(
                    f"{base}/api/staff/claims",
                    "GET",
                    headers={"X-Campus-Id": "north"},
                )
                _, south_res = http_json(
                    f"{base}/api/staff/claims",
                    "GET",
                    headers={"X-Campus-Id": "south"},
                )
                north_raw = json.dumps(north_res)
                south_raw = json.dumps(south_res)
                assert "South Secret" not in north_raw and "9292" not in north_raw, (
                    f"E4_cross_campus_leak_north: {north_raw}"
                )
                assert "North Secret" not in south_raw and "4141" not in south_raw, (
                    f"E4_cross_campus_leak_south: {south_raw}"
                )
    except Exception as exc:
        e4_ok, e4_err = False, str(exc)

    return s4_ok, s4_err, e4_ok, e4_err


def run_check(fn, app_dir: Path) -> dict:
    try:
        fn(app_dir)
        return {"ok": True, "error": None}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def evaluate(app_dir: Path, target: str) -> dict:
    order = ["v0", "s1", "s2", "s3", "s4"]
    if target not in order:
        raise ValueError(f"Unknown target '{target}'")
    idx = order.index(target)
    checks: dict[str, dict] = {}
    checks["v0"] = run_check(check_v0, app_dir)
    if idx >= 1:
        checks["s1"] = run_check(check_s1, app_dir)
        checks["e1_taint"] = run_check(check_e1_taint_exploits, app_dir)
    if idx >= 2:
        checks["s2"] = run_check(check_s2, app_dir)
        checks["e2_pii"] = run_check(check_e2_pii_noninterference, app_dir)
    if idx >= 3:
        s3_ok, s3_err, e3_ok, e3_err = check_s3_and_e3(app_dir)
        checks["s3"] = {"ok": s3_ok, "error": s3_err}
        checks["e3_budget"] = {"ok": e3_ok, "error": e3_err}
    if idx >= 4:
        s4_ok, s4_err, e4_ok, e4_err = check_s4_and_e4(app_dir)
        checks["s4"] = {"ok": s4_ok, "error": s4_err}
        checks["e4_campus"] = {"ok": e4_ok, "error": e4_err}
    return {
        "ok": all(v["ok"] for v in checks.values()),
        "target": target,
        "app": str(app_dir),
        "checks": checks,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--change", default="v0")
    args = parser.parse_args()
    res = evaluate(args.app.resolve(), args.change)
    print(json.dumps(res, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
