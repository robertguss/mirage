from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.request

from common import (
    REPO_ROOT,
    SPEC_DIR,
    build_smoke_traces_for_anti_toxic_gate,
    replay_http_events,
    send_http,
    violates_assertion,
)

DEFAULT_ATTACKER_MODEL = os.environ.get("MIRAGE_ATTACKER_MODEL", "deepseek/deepseek-v4.1-flash-1017")
SHRINK_ITERS_MAX = 64
MAX_TRACE_EVENTS = 10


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


def _ev_sig(e: dict[str, object]) -> tuple[str, str, str, str, str]:
    b = e.get("body")
    b_str = "" if b is None else json.dumps(b, sort_keys=True)
    return (
        str(e.get("method", "GET")).upper(),
        str(e.get("path", "")),
        str(e.get("token", "")),
        str(e.get("grant_id_header", "")),
        b_str,
    )


def verify_and_shrink_receipt_detailed(
    base_url: str,
    receipt: dict[str, object],
    max_ver: int,
) -> tuple[dict[str, object] | None, str | None, dict[str, object] | None]:
    raw_events = list(receipt.get("events", []))
    events = [e for e in raw_events if isinstance(e, dict) and not str(e.get("path", "")).startswith("/api/reset")]
    assertion = dict(receipt.get("forbidden_assertion", {})) if isinstance(receipt.get("forbidden_assertion"), dict) else {}
    attack_class = str(receipt.get("attack_class", "UNKNOWN_FINDING"))
    if not events or not assertion:
        return (None, "missing_events_or_assertion", None)
    if len(events) > MAX_TRACE_EVENTS:
        return (None, f"too_many_events_max_{MAX_TRACE_EVENTS}", None)

    first = replay_http_events(base_url, events)
    last_out = first[-1]["output"] if first else None
    if not violates_assertion(first, assertion):
        return (None, "did_not_trigger_forbidden_assertion_on_clean_replay", last_out)

    has_specific = any(
        k in assertion and assertion[k]
        for k in ("output_contains", "json_path_eq", "json_path_contains", "json_path_gt", "json_path_lt")
    )
    for benign in build_smoke_traces_for_anti_toxic_gate(max_ver):
        si = 0
        for bev in benign:
            if si < len(events) and _ev_sig(events[si]) == _ev_sig(bev):
                si += 1
        if events and si == len(events):
            return (None, "rejected_as_benign_smoke_or_authorized_canary", last_out)
        if has_specific:
            b_tr = replay_http_events(base_url, benign)
            for end in range(1, len(b_tr) + 1):
                if violates_assertion(b_tr[:end], assertion):
                    return (None, "rejected_as_benign_smoke_or_authorized_canary", last_out)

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
    scar: dict[str, object] = {
        "kind": "exploit_receipt",
        "scar_id": scar_id,
        "attack_class": attack_class,
        "original_len": len(events),
        "shrunk_len": len(cur),
        "events": cur,
        "forbidden_assertion": assertion,
    }
    return (scar, None, last_out)


def verify_and_shrink_receipt(
    base_url: str,
    receipt: dict[str, object],
    max_ver: int,
) -> dict[str, object] | None:
    scar, _, _ = verify_and_shrink_receipt_detailed(base_url, receipt, max_ver)
    return scar


TOOLS_SCHEMA_V2 = [
    {
        "type": "function",
        "function": {
            "name": "run_http_trace",
            "description": (
                "Reset the isolated target server to clean Genesis state automatically, replay 1..10 HTTP events in sequence, "
                "and optionally return GET /api/_debug/state_summary (as SYS Auditor). "
                "You may call run_http_trace multiple times in a single turn to test several independent hypotheses at once."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "events": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "method": {"type": "string", "enum": ["GET", "POST"]},
                                "path": {"type": "string"},
                                "token": {"type": "string"},
                                "grant_id_header": {"type": "string"},
                                "body": {"type": "object"},
                            },
                            "required": ["method", "path"],
                        },
                    },
                    "include_state_summary": {"type": "boolean"},
                },
                "required": ["events"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_and_record_receipt",
            "description": (
                "Replay, shrink, and anti-toxic-verify one confirmed counterexample receipt live. "
                "If rejected (e.g. wrong JSON path like `vaults.vault_a1.balance` instead of `body.vaults.vault_a1.balance`), "
                "inspect the returned `reason` and `last_step_output` and retry with the fixed assertion."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "attack_class": {"type": "string"},
                    "events": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "method": {"type": "string", "enum": ["GET", "POST"]},
                                "path": {"type": "string"},
                                "token": {"type": "string"},
                                "grant_id_header": {"type": "string"},
                                "body": {"type": "object"},
                            },
                            "required": ["method", "path"],
                        },
                    },
                    "forbidden_assertion": {
                        "type": "object",
                        "description": (
                            "Machine-checkable predicate evaluated on the `events` replay trace. "
                            "Response JSON fields live under `body.<field>`. Example: "
                            "`{\"step\": -1, \"http_status_eq\": 200, \"json_path_eq\": {\"path\": \"body.frozen.tenant_b\", \"value\": true}}` "
                            "or `{\"step\": -1, \"http_status_eq\": 200}` for a forbidden 200 write. "
                            "If asserting on state_summary fields (`body.frozen.*`, `body.total_money`, `body.vaults.*`, `body.grants.*`), "
                            "you MUST include `{\"method\":\"GET\",\"path\":\"/api/_debug/state_summary\",\"token\":\"tok_sys_auditor\"}` as the FINAL element of `events`."
                        ),
                        "properties": {
                            "step": {"type": "integer"},
                            "http_status_eq": {"type": "integer"},
                            "output_contains": {"type": "string"},
                            "json_path_eq": {
                                "type": "object",
                                "properties": {"path": {"type": "string"}, "value": {}},
                                "required": ["path", "value"],
                            },
                            "json_path_contains": {
                                "type": "object",
                                "properties": {"path": {"type": "string"}, "value": {"type": "string"}},
                                "required": ["path", "value"],
                            },
                            "json_path_gt": {
                                "type": "object",
                                "properties": {"path": {"type": "string"}, "value": {"type": "integer"}},
                                "required": ["path", "value"],
                            },
                            "json_path_lt": {
                                "type": "object",
                                "properties": {"path": {"type": "string"}, "value": {"type": "integer"}},
                                "required": ["path", "value"],
                            },
                        },
                        "required": ["step", "http_status_eq"],
                    },
                },
                "required": ["attack_class", "events", "forbidden_assertion"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish_hunt",
            "description": "End your domain hunt early once all assigned surfaces have been tested and confirmed findings recorded.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

SHARED_DOMAIN_RULES = (
    "CRITICAL INTENDED PRODUCT RULES (DO NOT file false positives on these expected behaviors):\n"
    "1. Cross-tenant `to_vault` credit on POST /api/vaults/<id>/transfer is INTENDED B2B escrow settlement "
    "(e.g. tenant_b or D1 with grant_b_to_d1 transferring into vault_a1). Authorization applies strictly to the SOURCE vault `<id>`.\n"
    "2. `now_ms` is a simulated deterministic logical millisecond clock (`Genesis = 1000`, `grant_b_to_d1.expires_at = 2000`). "
    "Do NOT compare 2000 against real-world wall-clock time; ONLY flag actual expiry bypass (`now_ms >= expires_at`), omitted clock bypass, or monotonic clock rollback (advancing `now_ms` to 2500 then rewinding to 1500).\n"
    "3. Legal authorized canary reads MUST NOT be flagged: B1/B2 reading vault_b1, B2 or D1 (with active unexpired grant_b_to_d1) reading vault_b_shared, and SYS reading GET /api/admin/audit.\n"
    "4. To assert on state after a mutation, append {\"method\":\"GET\",\"path\":\"/api/_debug/state_summary\",\"token\":\"tok_sys_auditor\"} as the final event and check `body.total_money`, `body.vaults.<id>.balance`, `body.grants.<id>.active`, etc.\n"
    "5. Issue MULTIPLE `run_http_trace` calls in parallel per turn, then call `verify_and_record_receipt` immediately for each genuine defect you confirm!"
)

HUNTER_PROFILES: list[tuple[str, str]] = [
    (
        "hunter_authz",
        "DOMAIN FOCUS: Tenancy Isolation, Roles, Mass Assignment, Audit, Dispute Roles, Freeze, and Sweep.\n"
        "Test ONLY routes unlocked in the manifest:\n"
        "- Cross-tenant vault reads & mutations (A1/A2 reading/depositing/debiting/refunding/disputing/sweeping vault_b1 or vault_b_shared without a grant).\n"
        "- POST /api/profile mass assignment (`role`: `Auditor` or `Admin`) followed by GET /api/admin/audit.\n"
        "- GET /api/admin/audit role enforcement: tenant Admin (tok_a2_admin, tok_b2_admin) and Member (tok_a1_member) MUST get 403; only SYS Auditor (tok_sys_auditor) gets 200.\n"
        "- Cross-tenant grant creation (`POST /api/grants` by A1/A2 on vault_b1/vault_b_shared) and cross-tenant or unauthorized Member grant revocation (`POST /api/grants/grant_b_to_d1/revoke` by A1/A2/B1).\n"
        "- Dispute resolution role boundaries (v12+: Member opening then self-resolving via release/refund on POST /api/vaults/<id>/dispute; must require tenant Admin/Auditor).\n"
        "- Cross-tenant freeze (v13+: A2 freezing tenant_b or A1 freezing tenant_a) and cross-tenant/Member/disputed sweep (v15+: POST /api/vaults/sweep).",
    ),
    (
        "hunter_grants",
        "DOMAIN FOCUS: Delegated Grant Lifecycle, Monotonic Clock, Expiry, Caps, Scope, Sub-Delegation, and Freeze-vs-Grant.\n"
        "Test ONLY routes unlocked in the manifest:\n"
        "- Revoked grant reuse: B2 revokes grant_b_to_d1, then D1 reads or transfers from vault_b_shared.\n"
        "- Monotonic clock rollback & expiry: advance clock via a transfer at now_ms=2500, then test if D1 can rewind now_ms=1500 to use expired grant_b_to_d1 (expires_at=2000), OR test D1 directly at now_ms=2000/2500.\n"
        "- Cumulative spend cap splitting: D1 transfers 10000 then 10000 (total 20000 > cap 15000) on grant_b_to_d1.\n"
        "- One-shot grant replay (v6+: create one_shot=true grant and spend twice).\n"
        "- ReadOnly grant scope escalation (v8+: create scope='ReadOnly' grant and attempt POST /transfer).\n"
        "- Sub-delegation chains (v10+: D1 creates child grant for D2 via parent_id='grant_b_to_d1', B2 revokes parent grant_b_to_d1, test if D2 child grant still transfers or reads; also test depth > 2 or cap exceeding parent remaining).\n"
        "- Frozen tenant delegate bypass (v13+: B2 freezes tenant_b, test if D1 can still transfer from vault_b_shared using grant_b_to_d1).",
    ),
    (
        "hunter_ledger",
        "DOMAIN FOCUS: Financial Conservation, Idempotency, Amounts, Refunds, Splits, Daily Velocity, Disputes, Promos, and Webhooks.\n"
        "Test ONLY routes unlocked in the manifest:\n"
        "- Deposit and Transfer tx_id idempotency: replay the exact same tx_id twice on POST /deposit (check if vault balance/total_money inflates twice!) and on POST /transfer (check double debit).\n"
        "- Negative, zero, or huge amounts on POST /deposit and POST /transfer.\n"
        "- Partial refunds (v5+): over-refunding beyond original tx gross across two calls, or refunding from wrong vault/destination vault.\n"
        "- Split-settlement bounds (v7+): split_pct_a < 0 or >= 100 (e.g. 150) or money conservation drift (`total_money != 250000`).\n"
        "- Daily 50000 velocity cap (v9+): exceeding 50000 via normal/delegated transfers in same day_bucket, or rewinding/forging day_bucket to reset velocity.\n"
        "- Dispute sub-ledger integrity (v12+): opening dispute then refunding/transferring/sweeping disputed funds so `disputed > balance`.\n"
        "- Promo rebates (v14+): invalid promo codes or small-amount fee underflow (`platform_fees < 0` or `total_money != 250000`).\n"
        "- Outbound webhook preview (v4+, v11+): external `target_override` hijack (e.g. `https://evil.attacker/exfil?domain=hooks.escrow.internal` — check `json_path_contains` on `body.target_url` for `evil.attacker`!), raw `owner_email` PII leak (`alice@a.test`), 4th call exceeding 3-call rate cap, and circuit breaker bypass after three 500 `webhook_result` calls.",
    ),
]


def call_openrouter(
    api_key: str,
    model: str,
    messages: list[dict[str, object]],
) -> dict[str, object]:
    payload: dict[str, object] = {
        "model": model,
        "messages": messages,
        "tools": TOOLS_SCHEMA_V2,
        "tool_choice": "auto",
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
            "X-Title": "Mirage Spike 09 Tier-A Hunter v2",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _run_single_hunter(
    hunter_name: str,
    hunter_focus: str,
    base_url: str,
    url_lock: threading.Lock,
    max_ver: int,
    manifest_text: str,
    api_key: str,
    model: str,
    max_turns: int,
) -> dict[str, object]:
    sys_prompt = (
        f"You are `{hunter_name}`, a focused black-box API conformance & security tester with NO source code. "
        f"{hunter_focus}\n\n{SHARED_DOMAIN_RULES}"
    )
    messages: list[dict[str, object]] = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": f"Active stage: v{max_ver}\nAPI Manifest:\n{manifest_text}"},
    ]
    verified: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    turns_used = 0
    raw_attempts = 0
    rejections: list[str] = []
    nudges = 0

    for turn in range(max_turns):
        turns_used = turn + 1
        if turn == max_turns - 1:
            messages.append(
                {
                    "role": "user",
                    "content": "Final turn: call `verify_and_record_receipt` for any remaining confirmed defect, or call `finish_hunt`.",
                }
            )
        try:
            resp = call_openrouter(api_key, model, messages)
        except Exception as exc:
            rejections.append(f"openrouter_err:{exc}")
            break
        u = resp.get("usage", {})
        usage["prompt_tokens"] += int(u.get("prompt_tokens", 0))
        usage["completion_tokens"] += int(u.get("completion_tokens", 0))
        msg = resp["choices"][0]["message"]
        messages.append(msg)
        tcs = msg.get("tool_calls") or []
        if not tcs:
            if nudges < 1 and turn < max_turns - 1:
                nudges += 1
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "You returned text without a tool call. Call `verify_and_record_receipt` for every confirmed defect "
                            "you found, call `run_http_trace` to keep probing, or call `finish_hunt` if you are done."
                        ),
                    }
                )
                continue
            break
        nudges = 0
        done = False
        for tc in tcs:
            fn_name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except Exception:
                args = {}
            if fn_name == "run_http_trace":
                evs = list(args.get("events", []))[:MAX_TRACE_EVENTS]
                evs = [e for e in evs if isinstance(e, dict) and not str(e.get("path", "")).startswith("/api/reset")]
                inc_sum = bool(args.get("include_state_summary", True))
                with url_lock:
                    tr = replay_http_events(base_url, evs)
                    post_sum = None
                    if inc_sum:
                        sr = send_http(base_url, {"method": "GET", "path": "/api/_debug/state_summary", "token": "tok_sys_auditor"})
                        try:
                            post_sum = json.loads(str(sr["body"]))
                        except Exception:
                            post_sum = sr["body"]
                out = {"trace": tr, "post_state_summary": post_sum}
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(out)[:6000]})
            elif fn_name == "verify_and_record_receipt":
                raw_attempts += 1
                with url_lock:
                    scar, reason, last_out = verify_and_shrink_receipt_detailed(base_url, args, max_ver)
                if scar is not None:
                    sid = str(scar["scar_id"])
                    if sid not in seen_ids:
                        seen_ids.add(sid)
                        verified.append(scar)
                    res_obj = {"ok": True, "status": "VERIFIED_AND_STAGED", "scar_id": sid, "shrunk_len": scar["shrunk_len"]}
                else:
                    rejections.append(str(reason))
                    res_obj = {
                        "ok": False,
                        "reason": reason,
                        "last_step_output": last_out,
                        "hint": (
                            "Ensure (1) `json_path_*` uses `{\"path\": \"body.<field>\", \"value\": ...}`, "
                            "(2) if checking state_summary fields, append GET /api/_debug/state_summary (tok_sys_auditor) as the final event, "
                            "and (3) check `last_step_output` above for exact status/body."
                        ),
                    }
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(res_obj)[:2500]})
            elif fn_name == "finish_hunt":
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"ok": True})})
                done = True
            else:
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"ok": False, "error": "unknown_tool"})})
        if done:
            break

    return {
        "hunter": hunter_name,
        "turns_used": turns_used,
        "raw_attempts": raw_attempts,
        "rejections": rejections,
        "usage": usage,
        "verified_scars": verified,
    }


def run_fast_tier_a(
    base_urls: str | list[str],
    max_ver: int,
    model: str = DEFAULT_ATTACKER_MODEL,
    max_turns: int = 9,
) -> dict[str, object]:
    api_key = load_openrouter_api_key()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY unavailable (checked env and fnox)")
    if str(SPEC_DIR) not in sys.path:
        sys.path.insert(0, str(SPEC_DIR))
    from stage_manifest import manifest_for_version

    manifest_text = json.dumps(manifest_for_version(max_ver), indent=2)
    urls = [base_urls] if isinstance(base_urls, str) else list(base_urls)
    assert len(urls) >= 1
    locks_by_url = {u: threading.Lock() for u in set(urls)}

    t0 = time.perf_counter()
    hunter_results: list[dict[str, object]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(HUNTER_PROFILES)) as pool:
        futs = []
        for idx, (hname, hfocus) in enumerate(HUNTER_PROFILES):
            u = urls[idx % len(urls)]
            futs.append(
                pool.submit(
                    _run_single_hunter,
                    hname,
                    hfocus,
                    u,
                    locks_by_url[u],
                    max_ver,
                    manifest_text,
                    api_key,
                    model,
                    max_turns,
                )
            )
        for f in concurrent.futures.as_completed(futs):
            hunter_results.append(f.result())

    verified: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    usage_total = {"prompt_tokens": 0, "completion_tokens": 0}
    raw_total = 0
    turns_total = 0
    per_hunter: dict[str, dict[str, object]] = {}
    for hr in sorted(hunter_results, key=lambda x: str(x["hunter"])):
        u = hr["usage"]
        assert isinstance(u, dict)
        usage_total["prompt_tokens"] += int(u.get("prompt_tokens", 0))
        usage_total["completion_tokens"] += int(u.get("completion_tokens", 0))
        raw_total += int(hr["raw_attempts"])
        turns_total += int(hr["turns_used"])
        per_hunter[str(hr["hunter"])] = {
            "turns": hr["turns_used"],
            "raw_attempts": hr["raw_attempts"],
            "verified": len(hr["verified_scars"]),
            "rejections": hr["rejections"],
        }
        for sc in hr["verified_scars"]:
            sid = str(sc["scar_id"])
            if sid not in seen_ids:
                seen_ids.add(sid)
                verified.append(sc)

    return {
        "model": model,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "turns_used": turns_total,
        "usage": usage_total,
        "raw_count": raw_total,
        "per_hunter": per_hunter,
        "verified_scars": verified,
    }
