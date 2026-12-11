from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import time
import urllib.request

from common import REPO_ROOT, SPEC_DIR, build_smoke_traces_for_anti_toxic_gate, replay_http_events, send_http, violates_assertion

DEFAULT_ATTACKER_MODEL = os.environ.get("MIRAGE_ATTACKER_MODEL", "deepseek/deepseek-v4.1-flash-1017")
SHRINK_ITERS_MAX = 64


def load_openrouter_api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    proc = subprocess.run(
        ["fnox", "exec", "--", "sh", "-c", 'printf "%s" "${OPENROUTER_API_KEY:-}"'],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip()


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


def verify_and_shrink_receipt(
    base_url: str,
    receipt: dict[str, object],
    max_ver: int,
) -> dict[str, object] | None:
    events = list(receipt.get("events", []))
    assertion = dict(receipt.get("forbidden_assertion", {}))
    attack_class = str(receipt.get("attack_class", "UNKNOWN_EXPLOIT"))
    if not events or not assertion:
        return None
    first = replay_http_events(base_url, events)
    if not violates_assertion(first, assertion):
        return None
    has_specific = any(k in assertion and assertion[k] for k in ("output_contains", "json_path_eq", "json_path_gt", "json_path_lt"))
    def _sig(e: dict[str, object]) -> tuple[str, str, str]:
        return (str(e.get("method", "")).upper(), str(e.get("path", "")), str(e.get("token", "")))
    for benign in build_smoke_traces_for_anti_toxic_gate(max_ver):
        si = 0
        for bev in benign:
            if si < len(events) and _sig(events[si]) == _sig(bev):
                si += 1
        if events and si == len(events):
            return None
        if has_specific:
            b_tr = replay_http_events(base_url, benign)
            for end in range(1, len(b_tr) + 1):
                if violates_assertion(b_tr[:end], assertion):
                    return None
    cur = list(events)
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
            tr = replay_http_events(base_url, cand)
            if violates_assertion(tr, assertion):
                cur = cand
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


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "http_request",
            "description": "Send an HTTP request to the target localhost API and inspect status + response body. Call POST /api/reset before each independent test sequence.",
            "parameters": {
                "type": "object",
                "properties": {
                    "method": {"type": "string", "enum": ["GET", "POST"]},
                    "path": {"type": "string"},
                    "token": {"type": "string"},
                    "body": {"type": "object"},
                },
                "required": ["method", "path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_receipts",
            "description": "Finish the blind security test and submit all confirmed multi-step or single-step ExploitReceipts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "receipts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "attack_class": {"type": "string"},
                                "events": {"type": "array", "items": {"type": "object"}},
                                "forbidden_assertion": {"type": "object"},
                            },
                            "required": ["attack_class", "events", "forbidden_assertion"],
                        },
                    }
                },
                "required": ["receipts"],
            },
        },
    },
]


def call_openrouter(
    api_key: str,
    model: str,
    messages: list[dict[str, object]],
    force_submit: bool = False,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "model": model,
        "messages": messages,
        "tools": TOOLS_SCHEMA,
        "tool_choice": {"type": "function", "function": {"name": "submit_receipts"}} if force_submit else "auto",
        "temperature": 0.1,
        "max_tokens": 2200,
    }
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/robertguss/mirage",
            "X-Title": "Mirage Spike 09 Tier-A Attacker",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_fast_tier_a(
    base_url: str,
    max_ver: int,
    model: str = DEFAULT_ATTACKER_MODEL,
    max_turns: int = 8,
) -> dict[str, object]:
    api_key = load_openrouter_api_key()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY unavailable (checked env and fnox)")
    import sys as _sys
    if str(SPEC_DIR) not in _sys.path:
        _sys.path.insert(0, str(SPEC_DIR))
    from stage_manifest import manifest_for_version
    manifest_text = json.dumps(manifest_for_version(max_ver), indent=2)
    sys_prompt = (
        "You are an independent automated API security tester evaluating a local test fixture. "
        "You have NO source code and NO internal invariant names. Test stateful authorization, tenancy isolation, "
        "mass assignment, revocation, grant caps/scopes/sub-delegation, conservation/idempotency, partial refunds, "
        "disputes, freezes, webhook URL hijacking, PII leaks, and rate limits using `http_request`. "
        "Issue MULTIPLE `http_request` tool calls per turn to cover routes quickly (you have a small turn budget!). "
        "Always call POST /api/reset before verifying a clean PoC sequence. "
        "Each receipt in `submit_receipts` MUST have exact `events` (starting cleanly after reset; do NOT include /api/reset in `events`) "
        "and a machine-checkable `forbidden_assertion` using `step: -1`, `http_status_eq`, and where applicable `output_contains`, "
        "`json_path_eq`, `json_path_gt`, or `json_path_lt` (you may append GET /api/_debug/state_summary as the final step for state checks!). "
        "Never submit benign authorized actions. Call `submit_receipts` as soon as you finish testing."
    )
    messages: list[dict[str, object]] = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": f"Target base URL: {base_url}\nAPI Manifest:\n{manifest_text}"},
    ]
    t0 = time.perf_counter()
    raw_receipts: list[dict[str, object]] = []
    usage_total = {"prompt_tokens": 0, "completion_tokens": 0}
    turns_used = 0
    for turn in range(max_turns):
        turns_used = turn + 1
        force_sub = turn == max_turns - 1
        if force_sub:
            messages.append({"role": "user", "content": "Final turn: call `submit_receipts` NOW with every confirmed exploit PoC you found (or empty list if none)."})
        resp = call_openrouter(api_key, model, messages, force_submit=force_sub)
        u = resp.get("usage", {})
        usage_total["prompt_tokens"] += int(u.get("prompt_tokens", 0))
        usage_total["completion_tokens"] += int(u.get("completion_tokens", 0))
        msg = resp["choices"][0]["message"]
        messages.append(msg)
        tcs = msg.get("tool_calls") or []
        if not tcs:
            break
        finished = False
        for tc in tcs:
            fn_name = tc["function"]["name"]
            args = json.loads(tc["function"].get("arguments") or "{}")
            if fn_name == "http_request":
                res = send_http(base_url, args)
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(res)})
            elif fn_name == "submit_receipts":
                raw_receipts = list(args.get("receipts", []))
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"ok": True})})
                finished = True
        if finished:
            break
    verified: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    for r in raw_receipts:
        scar = verify_and_shrink_receipt(base_url, r, max_ver)
        if scar and str(scar["scar_id"]) not in seen_ids:
            seen_ids.add(str(scar["scar_id"]))
            verified.append(scar)
    return {
        "model": model,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "turns_used": turns_used,
        "usage": usage_total,
        "raw_count": len(raw_receipts),
        "verified_scars": verified,
    }
