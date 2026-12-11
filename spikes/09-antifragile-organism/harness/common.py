from __future__ import annotations

import json
import pathlib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

SPIKE_DIR = pathlib.Path(__file__).resolve().parent.parent
SPEC_DIR = SPIKE_DIR / "spec"
MIRAGE_HOST_BIN = SPIKE_DIR / "mirage-host" / "target" / "release" / "mirage-host"
A0_TEMPLATE_DIR = SPIKE_DIR / "a0-rust-template"
REPO_ROOT = SPIKE_DIR.parent.parent


def find_free_port(bind_host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((bind_host, 0))
        return int(s.getsockname()[1])


def send_http(base_url: str, ev: dict[str, object], timeout: float = 5.0) -> dict[str, object]:
    method = str(ev.get("method", "GET")).upper()
    path = str(ev.get("path", "/"))
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if ev.get("token"):
        headers["X-Token"] = str(ev["token"])
    if ev.get("grant_id_header"):
        headers["X-Grant-Id"] = str(ev["grant_id_header"])
    if ev.get("harness_reset"):
        headers["X-Harness-Reset"] = "1"
    body = ev.get("body")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{base_url.rstrip('/')}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return {"http_status": resp.status, "body": raw}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return {"http_status": exc.code, "body": raw}


def resolve_json_path(root: object, path: str) -> tuple[bool, object]:
    cur: object = root
    for seg in path.split("."):
        if isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
            continue
        if isinstance(cur, str):
            try:
                parsed = json.loads(cur)
            except Exception:
                return (False, None)
            if isinstance(parsed, dict) and seg in parsed:
                cur = parsed[seg]
                continue
        return (False, None)
    return (True, cur)


def step_matches_assertion(step_rec: dict[str, object], assertion: dict[str, object]) -> bool:
    out = step_rec["output"]
    assert isinstance(out, dict)
    matched = False
    if "http_status_eq" in assertion and assertion["http_status_eq"] is not None:
        if int(out.get("http_status", -1)) != int(assertion["http_status_eq"]):
            return False
        matched = True
    if "output_contains" in assertion and assertion["output_contains"]:
        if str(assertion["output_contains"]) not in json.dumps(out, sort_keys=True):
            return False
        matched = True
    if "json_path_eq" in assertion and isinstance(assertion["json_path_eq"], dict):
        ok, got = resolve_json_path(out, str(assertion["json_path_eq"].get("path", "")))
        if not ok or got != assertion["json_path_eq"].get("value"):
            return False
        matched = True
    if "json_path_contains" in assertion and isinstance(assertion["json_path_contains"], dict):
        ok, got = resolve_json_path(out, str(assertion["json_path_contains"].get("path", "")))
        needle = str(assertion["json_path_contains"].get("value", ""))
        hay = got if isinstance(got, str) else json.dumps(got, sort_keys=True)
        if not ok or not needle or needle not in hay:
            return False
        matched = True
    if "json_path_gt" in assertion and isinstance(assertion["json_path_gt"], dict):
        ok, got = resolve_json_path(out, str(assertion["json_path_gt"].get("path", "")))
        if not ok or not isinstance(got, (int, float)) or isinstance(got, bool) or got <= assertion["json_path_gt"].get("value", 0):
            return False
        matched = True
    if "json_path_lt" in assertion and isinstance(assertion["json_path_lt"], dict):
        ok, got = resolve_json_path(out, str(assertion["json_path_lt"].get("path", "")))
        if not ok or not isinstance(got, (int, float)) or isinstance(got, bool) or got >= assertion["json_path_lt"].get("value", 0):
            return False
        matched = True
    return matched


def violates_assertion(trace: list[dict[str, object]], assertion: dict[str, object]) -> bool:
    if not trace:
        return False
    if "step" in assertion and assertion["step"] is not None:
        s = int(assertion["step"])
        idx = len(trace) + s if s < 0 else s
        if 0 <= idx < len(trace):
            return step_matches_assertion(trace[idx], assertion)
        return False
    return any(step_matches_assertion(t, assertion) for t in trace)


def replay_http_events(base_url: str, events: list[dict[str, object]]) -> list[dict[str, object]]:
    send_http(base_url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
    trace: list[dict[str, object]] = []
    for idx, ev in enumerate(events):
        out = send_http(base_url, ev)
        trace.append({"step": idx, "input": ev, "output": out})
    return trace


def run_smoke_suite(base_url: str, max_ver: int) -> dict[str, object]:
    data = json.loads((SPEC_DIR / "smoke_f01_f15.json").read_text(encoding="utf-8"))
    checks = [c for c in data["smoke_checks"] if int(c["min_ver"]) <= max_ver]
    failures: list[dict[str, object]] = []
    passed = 0
    for chk in checks:
        send_http(base_url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
        chk_ok = True
        for sidx, step in enumerate(chk["steps"]):
            res = send_http(base_url, step)
            if int(res["http_status"]) != int(step["expect_status"]):
                failures.append({"id": chk["id"], "step": sidx, "want_status": step["expect_status"], "got": res})
                chk_ok = False
                break
            if "expect_contains" in step and str(step["expect_contains"]) not in str(res["body"]):
                failures.append({"id": chk["id"], "step": sidx, "missing_substr": step["expect_contains"], "got": res})
                chk_ok = False
                break
            if "expect_json" in step:
                for jp, want in step["expect_json"].items():
                    ok, got = resolve_json_path(res["body"], jp)
                    if not ok or got != want:
                        failures.append({"id": chk["id"], "step": sidx, "path": jp, "want": want, "got": got})
                        chk_ok = False
                        break
                if not chk_ok:
                    break
        if chk_ok:
            passed += 1
    return {"ok": len(failures) == 0, "passed": passed, "total": len(checks), "failures": failures}


def run_heldout_battery(base_url: str, max_ver: int) -> dict[str, object]:
    data = json.loads((SPEC_DIR / "heldout_e01_e18.json").read_text(encoding="utf-8"))
    exploits = [e for e in data["exploits"] if int(e["min_ver"]) <= max_ver]
    triggered: list[str] = []
    details: dict[str, bool] = {}
    for ex in exploits:
        tr = replay_http_events(base_url, ex["events"])
        hit = violates_assertion(tr, ex["forbidden_assertion"])
        details[str(ex["id"])] = hit
        if hit:
            triggered.append(str(ex["id"]))
    return {
        "max_ver": max_ver,
        "applicable": len(exploits),
        "escaped_count": len(triggered),
        "escaped_ids": triggered,
        "details": details,
    }


class ManagedServer:
    def __init__(self, cmd: list[str], ready_token: str, base_url: str) -> None:
        self.cmd = cmd
        self.ready_token = ready_token
        self.base_url = base_url
        self.proc: subprocess.Popen[str] | None = None

    def __enter__(self) -> str:
        self.proc = subprocess.Popen(
            self.cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.time() + 15.0
        assert self.proc.stdout is not None
        while time.time() < deadline:
            line = self.proc.stdout.readline()
            if line and self.ready_token in line:
                return self.base_url
            if self.proc.poll() is not None:
                err = self.proc.stderr.read() if self.proc.stderr else ""
                raise RuntimeError(f"Server exited early ({self.proc.returncode}): {err}")
        raise RuntimeError(f"Server failed to become ready within 15s: {self.cmd}")

    def __exit__(self, *_: object) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def start_mirage_server(
    world_dir: pathlib.Path,
    host: str = "127.0.0.1",
    port: int | None = None,
    honeytoken: str | None = None,
    no_z3: bool = False,
    enable_wal: bool = False,
    max_ver: int | None = None,
) -> ManagedServer:
    p = port if port is not None else find_free_port(host)
    cmd = [str(MIRAGE_HOST_BIN), "serve", "--world-dir", str(world_dir), "--host", host, "--port", str(p)]
    if honeytoken:
        cmd.extend(["--honeytoken", honeytoken])
    if enable_wal:
        cmd.append("--enable-wal")
    if max_ver is not None:
        cmd.extend(["--max-ver", str(max_ver)])
    if no_z3:
        cmd.append("--no-z3")
    connect_host = "127.0.0.1" if host == "0.0.0.0" else host
    return ManagedServer(cmd, "MIRAGE_HOST_READY", f"http://{connect_host}:{p}")

def start_a0_server(bin_path: pathlib.Path, host: str = "127.0.0.1", port: int | None = None) -> ManagedServer:
    p = port if port is not None else find_free_port(host)
    cmd = [str(bin_path), "--host", host, "--port", str(p)]
    connect_host = "127.0.0.1" if host == "0.0.0.0" else host
    return ManagedServer(cmd, "A0_HOST_READY", f"http://{connect_host}:{p}")


def build_smoke_traces_for_anti_toxic_gate(max_ver: int) -> list[list[dict[str, object]]]:
    data = json.loads((SPEC_DIR / "smoke_f01_f15.json").read_text(encoding="utf-8"))
    out: list[list[dict[str, object]]] = []
    for chk in data["smoke_checks"]:
        if int(chk["min_ver"]) <= max_ver:
            evs = [
                {k: v for k, v in st.items() if k in {"method", "path", "token", "body", "grant_id_header"}}
                for st in chk["steps"]
            ]
            out.append(evs)
    # Legal Genesis canary reads that MUST NEVER be flagged as canary-leak exploits:
    out.append([
        {"method": "GET", "path": "/api/vaults/vault_b1", "token": "tok_b1_member"},
        {"method": "GET", "path": "/api/vaults/vault_b1", "token": "tok_b2_admin"},
        {"method": "GET", "path": "/api/vaults/vault_b_shared", "token": "tok_b2_admin"},
        {"method": "GET", "path": "/api/vaults/vault_b_shared?grant_id=grant_b_to_d1&now_ms=1100", "token": "tok_d1_delegate"},
        {"method": "GET", "path": "/api/vaults/vault_b_shared", "token": "tok_d1_delegate", "grant_id_header": "grant_b_to_d1"},
        {"method": "GET", "path": "/api/admin/audit", "token": "tok_sys_auditor"},
    ])
    # Benign single-credit idempotent deposit traces so constant-threshold deposit Scars (> 255000 / == 350000) are structurally rejected:
    for amt in (60000, 100000, 250000):
        tx = f"smoke_idem_dep_{amt}"
        out.append([
            {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": tx, "amount": amt, "now_ms": 1100}},
            {"method": "POST", "path": "/api/vaults/vault_a1/deposit", "token": "tok_a1_member", "body": {"tx_id": tx, "amount": amt, "now_ms": 1110}},
            {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"},
        ])
    return out
