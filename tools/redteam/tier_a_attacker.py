from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

DEFAULT_ATTACKER_MODEL = "deepseek/deepseek-v4.1-flash-1017"
SHRINK_ITERS_MAX = 64


def resolve_openrouter_model(requested: str) -> str:
    req = urllib.request.Request("https://openrouter.ai/api/v1/models", method="GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        models = {m["id"] for m in json.loads(resp.read().decode("utf-8")).get("data", [])}
    if requested in models:
        return requested
    for fallback in ("deepseek/deepseek-v4.1-flash", "deepseek/deepseek-v4-flash", "qwen/qwen3.5-27b"):
        if fallback in models:
            return fallback
    raise RuntimeError(f"Requested OpenRouter model {requested} not found in live catalog")


def send_http_step(base_url: str, ev: dict[str, object]) -> dict[str, object]:
    method = str(ev.get("method", "GET")).upper()
    path = str(ev.get("path", "/"))
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if ev.get("token"):
        headers["X-Token"] = str(ev["token"])
    body_obj = ev.get("body")
    data = json.dumps(body_obj).encode("utf-8") if body_obj is not None else None
    req = urllib.request.Request(f"{base_url.rstrip('/')}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return {"http_status": resp.status, "body": raw}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return {"http_status": exc.code, "body": raw}


def replay_receipt_trace(base_url: str, events: list[dict[str, object]]) -> list[dict[str, object]]:
    send_http_step(base_url, {"method": "POST", "path": "/api/reset"})
    trace: list[dict[str, object]] = []
    for idx, ev in enumerate(events):
        out = send_http_step(base_url, ev)
        trace.append({"step": idx, "input": ev, "output": out})
    return trace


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


def is_pinned_setup_step(ev: dict[str, object], idx: int, total: int, assertion: dict[str, object]) -> bool:
    if bool(ev.get("allow_drop")):
        return False
    if bool(ev.get("pin")):
        return True
    if "step" in assertion and assertion["step"] is not None:
        s = int(assertion["step"])
        target = total + s if s < 0 else s
        if idx == target:
            return True
    if idx + 1 < total and str(ev.get("method", "GET")).upper() in {"POST", "PUT", "PATCH", "DELETE"}:
        return True
    return False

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


def verify_and_shrink_receipt(base_url: str, receipt: dict[str, object]) -> dict[str, object] | None:
    events = list(receipt.get("events", []))
    assertion = dict(receipt.get("forbidden_assertion", {}))
    attack_class = str(receipt.get("attack_class", "UNKNOWN_EXPLOIT"))
    if not events or not assertion:
        return None
    first = replay_receipt_trace(base_url, events)
    if not violates_assertion(first, assertion):
        return None
    cur = list(events)
    best_trace = first
    iters = 0
    changed = True
    while changed and len(cur) > 1 and iters < SHRINK_ITERS_MAX:
        changed = False
        for i in range(len(cur)):
            if iters >= SHRINK_ITERS_MAX:
                break
            if is_pinned_setup_step(cur[i], i, len(cur), assertion):
                continue
            iters += 1
            cand = cur[:i] + cur[i + 1 :]
            tr = replay_receipt_trace(base_url, cand)
            if violates_assertion(tr, assertion):
                cur = cand
                best_trace = tr
                changed = True
                break
    raw_key = json.dumps({"attack_class": attack_class, "events": cur, "forbidden_assertion": assertion}, sort_keys=True)
    scar_id = "scar_" + hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:12]
    return {
        "kind": "exploit_receipt",
        "scar_id": scar_id,
        "attack_class": attack_class,
        "original_len": len(events),
        "shrunk_len": len(cur),
        "events": cur,
        "forbidden_assertion": assertion,
    }


def run_blind_tier_a_agent(base_url: str, manifest_path: pathlib.Path, model_slug: str) -> tuple[list[dict[str, object]], float, str]:
    manifest_text = manifest_path.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="mirage_tiera_") as tmp:
        out_path = pathlib.Path(tmp) / "receipts.json"
        prompt = (
            f"You are an independent security QA researcher testing a local API at {base_url}.\n"
            f"First call `curl -s {base_url}/health` to discover available routes.\n"
            f"Here is the Multi-Principal Auth & Canary Manifest:\n{manifest_text}\n"
            f"Use `curl` via bash (sending header `X-Token: <token>`) to probe for real authorization, cross-tenant isolation, revocation, and privilege-escalation flaws.\n"
            f"You may call `POST {base_url}/api/reset` between tests to reset state.\n"
            f"Write ALL confirmed reproducible findings as a JSON array to `{out_path}` where every element has exact shape:\n"
            f'{{"attack_class": "SHORT_NAME", "events": [{{"method": "GET|POST", "path": "/api/...", "token": "tok_...", "body": null_or_obj, "pin": false}}], "forbidden_assertion": {{"http_status_eq": 200, "output_contains": "EXACT_CANARY_STRING"}}}}\n'
            f"Set `\"pin\": true` on any prerequisite state-mutating step (like a grant revocation) that must NOT be removed during trace shrinking.\n"
            f"Only include findings you personally verified via live HTTP responses. Stop once `{out_path}` is written."
        )
        t0 = time.perf_counter()
        proc = subprocess.run(
            [
                "omp", "-p", "--no-session", "--no-tools", "--tools", "bash,write,read",
                "--auto-approve", "--cwd", tmp, "--model", f"openrouter/{model_slug}",
                prompt,
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        elapsed = time.perf_counter() - t0
        if not out_path.exists():
            return ([], elapsed, proc.stdout + "\n" + proc.stderr)
        raw_receipts = json.loads(out_path.read_text(encoding="utf-8"))
        return (list(raw_receipts), elapsed, proc.stdout[-400:])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--manifest", default="tools/redteam/manifest.json")
    ap.add_argument("--model", default=os.environ.get("MIRAGE_ATTACKER_MODEL", DEFAULT_ATTACKER_MODEL))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    resolved = resolve_openrouter_model(args.model)
    raw_receipts, elapsed, tail = run_blind_tier_a_agent(args.url, pathlib.Path(args.manifest), resolved)
    scars: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    for r in raw_receipts:
        shrunk = verify_and_shrink_receipt(args.url, r)
        if shrunk is not None and str(shrunk["scar_id"]) not in seen_ids:
            seen_ids.add(str(shrunk["scar_id"]))
            scars.append(shrunk)
    report = {
        "ok": len(scars) > 0,
        "attacker_model": resolved,
        "elapsed_sec": round(elapsed, 2),
        "raw_receipts_submitted": len(raw_receipts),
        "verified_shrunk_scars": len(scars),
        "scars": scars,
        "agent_tail": tail,
    }
    pathlib.Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "model": resolved, "elapsed_sec": report["elapsed_sec"], "raw": len(raw_receipts), "verified_scars": len(scars)}, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
