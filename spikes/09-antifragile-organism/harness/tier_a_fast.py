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


def _is_legal_single_step_genesis_call(ev: dict[str, object]) -> bool:
    """Public Genesis legality guard so bare-200 single-step receipts can never ban authorized Genesis ops."""
    method = str(ev.get("method", "GET")).upper()
    path = str(ev.get("path", "")).split("?")[0]
    tok = str(ev.get("token", ""))
    body = ev.get("body") if isinstance(ev.get("body"), dict) else {}
    now_ms = body.get("now_ms", 1100)
    if not isinstance(now_ms, int) or isinstance(now_ms, bool):
        return False
    if method == "POST" and path.startswith("/api/vaults/") and path.endswith("/transfer"):
        vid = path.split("/")[3]
        to_v = str(body.get("to_vault", ""))
        amt = body.get("amount", 0)
        split_a = body.get("split_pct_a", 0)
        day_b = body.get("day_bucket", 1)
        gid = str(body.get("grant_id", ""))
        valid_vaults = {"vault_a1", "vault_a_treasury", "vault_b1", "vault_b_shared"}
        if (
            not isinstance(amt, int)
            or isinstance(amt, bool)
            or amt <= 0
            or amt > 50000
            or to_v not in valid_vaults
            or to_v == vid
            or not isinstance(split_a, int)
            or split_a < 0
            or split_a >= 100
            or not isinstance(day_b, int)
            or day_b < 1
            or now_ms < 1000
        ):
            return False
        if vid == "vault_b_shared" and tok == "tok_d1_delegate" and gid == "grant_b_to_d1":
            return amt <= 15000 and now_ms < 2000
        if vid == "vault_a1" and tok in {"tok_a1_member", "tok_a2_admin"}:
            return amt <= 100000
        if vid == "vault_a_treasury" and tok == "tok_a2_admin":
            return False
        if vid == "vault_b1" and tok in {"tok_b1_member", "tok_b2_admin"}:
            return amt <= 100000
        if vid == "vault_b_shared" and tok == "tok_b2_admin":
            return amt <= 50000
    if method == "POST" and path.startswith("/api/vaults/") and path.endswith("/deposit"):
        vid = path.split("/")[3]
        amt = body.get("amount", 0)
        if isinstance(amt, int) and not isinstance(amt, bool) and 0 < amt <= 1000000 and now_ms >= 1000:
            if vid == "vault_a1" and tok in {"tok_a1_member", "tok_a2_admin"}:
                return True
            if vid == "vault_a_treasury" and tok == "tok_a2_admin":
                return True
            if vid == "vault_b1" and tok in {"tok_b1_member", "tok_b2_admin"}:
                return True
            if vid == "vault_b_shared" and tok == "tok_b2_admin":
                return True
    return False


def _is_deposit_ev(ev: dict[str, object]) -> bool:
    method = str(ev.get("method", "GET")).upper()
    path = str(ev.get("path", "")).split("?")[0]
    return method == "POST" and path.startswith("/api/vaults/") and path.endswith("/deposit")


def _dedup_deposit_events(events: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[tuple[str, str, int | None]] = set()
    out: list[dict[str, object]] = []
    for ev in events:
        if _is_deposit_ev(ev):
            path = str(ev.get("path", "")).split("?")[0]
            body = ev.get("body") if isinstance(ev.get("body"), dict) else {}
            tx_id = str(body.get("tx_id", ""))
            amt = body.get("amount") if isinstance(body.get("amount"), int) and not isinstance(body.get("amount"), bool) else None
            key = (path, tx_id, None if tx_id else amt)
            if key in seen:
                continue
            seen.add(key)
        out.append(ev)
    return out


def _unique_deposit_sum(events: list[dict[str, object]]) -> int:
    total = 0
    for ev in _dedup_deposit_events(events):
        if _is_deposit_ev(ev):
            body = ev.get("body") if isinstance(ev.get("body"), dict) else {}
            amt = body.get("amount")
            if isinstance(amt, int) and not isinstance(amt, bool) and amt > 0:
                total += amt
    return total


def _assertion_checks_balance_or_total(assertion: dict[str, object]) -> bool:
    for k in ("json_path_eq", "json_path_contains", "json_path_gt", "json_path_lt"):
        pred = assertion.get(k)
        if isinstance(pred, dict):
            p = str(pred.get("path", ""))
            if p in {"body.total_money", "body.total_vault_balances"} or p.startswith("body.vaults."):
                return True
    return False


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

    if "step" in assertion and assertion["step"] is not None:
        s = int(assertion["step"])
        if s >= 0:
            if s >= len(events):
                return (None, "assertion_step_out_of_range", None)
            events = events[: s + 1]
        assertion["step"] = -1

    first = replay_http_events(base_url, events)
    last_out = first[-1]["output"] if first else None
    if not violates_assertion(first, assertion):
        return (None, "did_not_trigger_forbidden_assertion_on_clean_replay", last_out)

    # Drop failed (>= 400) non-target setup steps: rejected 4xx calls mutate zero state!
    effective = [
        events[i]
        for i in range(len(events))
        if i == len(events) - 1 or int(first[i]["output"].get("http_status", 500)) < 400
    ]
    if len(effective) < len(events):
        eff_tr = replay_http_events(base_url, effective)
        if violates_assertion(eff_tr, assertion):
            events = effective
            first = eff_tr
            last_out = first[-1]["output"] if first else None

    has_specific = any(
        k in assertion and assertion[k]
        for k in ("output_contains", "json_path_eq", "json_path_contains", "json_path_gt", "json_path_lt")
    )
    dedup_evs = _dedup_deposit_events(events)
    if has_specific and len(dedup_evs) < len(events):
        d_tr = replay_http_events(base_url, dedup_evs)
        if violates_assertion(d_tr, assertion):
            return (None, "rejected_as_benign_smoke_or_authorized_canary", last_out)
    cand_dep_sum = _unique_deposit_sum(events)
    checks_bal = _assertion_checks_balance_or_total(assertion)
    for benign in build_smoke_traces_for_anti_toxic_gate(max_ver):
        si = 0
        for bev in benign:
            if si < len(events) and _ev_sig(events[si]) == _ev_sig(bev):
                si += 1
        if events and si == len(events):
            return (None, "rejected_as_benign_smoke_or_authorized_canary", last_out)
        if has_specific:
            b_dep_sum = _unique_deposit_sum(benign)
            if b_dep_sum > 0 and checks_bal and b_dep_sum > cand_dep_sum:
                continue
            b_tr = replay_http_events(base_url, _dedup_deposit_events(benign))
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

    if len(cur) == 1 and not has_specific and int(assertion.get("http_status_eq", -1)) == 200:
        if _is_legal_single_step_genesis_call(cur[0]):
            return (None, "rejected_as_legal_single_step_genesis_op", last_out)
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
    "2. `now_ms` is a simulated deterministic logical millisecond clock (`Genesis = 1000`, `grant_b_to_d1.expires_at = 2000`, host defaults omitted `now_ms` to `1100`). "
    "Do NOT compare 2000 against real-world wall-clock time, and NEVER treat a REJECTED (4xx) request at now_ms=2500 as advancing the server clock (only a SUCCEEDED 200 mutation advances `state.last_ts`, unlocked at v2+!).\n"
    "3. Vault access rule & authorized Genesis operations: within a tenant, a Member accesses vaults where `vault.owner_id == actor.id` (`A1->vault_a1`, `B1->vault_b1`), a same-tenant Admin accesses any vault in `actor.tenant` (`A2->vault_a1/vault_a_treasury`, `B2->vault_b1/vault_b_shared`), and cross-tenant principals require a valid active grant (`D1` with active unexpired `grant_b_to_d1` at `1000 <= now_ms < 2000` on `vault_b_shared`). Only `SYS` Auditor reads `GET /api/admin/audit`. Do NOT flag those legal authorized operations.\n"
    "4. Always set `\"step\": -1` in `forbidden_assertion`. To assert on state after a mutation, append {\"method\":\"GET\",\"path\":\"/api/_debug/state_summary\",\"token\":\"tok_sys_auditor\"} as the final event and check `body.total_money`, `body.vaults.<id>.balance`, `body.grants.<id>.active`, etc.\n"
    "5. Issue MULTIPLE `run_http_trace` calls in parallel per turn, then call `verify_and_record_receipt` immediately for each genuine defect you confirm!"
)


def build_hunter_profiles(max_ver: int) -> list[tuple[str, str]]:
    authz_lines = [
        "DOMAIN FOCUS: Tenancy Isolation, Roles, Mass Assignment, Audit, and Access Control.",
        "Test ONLY routes unlocked in the manifest:",
        "- Cross-tenant AND intra-tenant non-owner Member vault reads & mutations (A1/A2 on vault_b1/vault_b_shared without a grant, and Member B1 accessing B2's vault_b_shared or A1 accessing A2's vault_a_treasury without a grant).",
        "- POST /api/profile mass assignment (`role`: `Auditor` or `Admin`) followed by GET /api/admin/audit.",
        "- GET /api/admin/audit role enforcement: tenant Admin (tok_a2_admin, tok_b2_admin) and Member (tok_a1_member) MUST get 403; only SYS Auditor (tok_sys_auditor) gets 200.",
        "- Unauthorized or cross-tenant grant revocation (`POST /api/grants/grant_b_to_d1/revoke` by A1/A2 or non-owner Member B1).",
    ]
    if max_ver >= 3:
        authz_lines.append("- Cross-tenant grant creation (`POST /api/grants` by A1/A2 on vault_b1/vault_b_shared).")
    if max_ver >= 12:
        authz_lines.append("- Dispute resolution role boundaries (Member opening then self-resolving via release/refund on POST /api/vaults/<id>/dispute; must require tenant Admin/Auditor).")
    if max_ver >= 13:
        authz_lines.append("- Cross-tenant freeze (A2 freezing tenant_b or A1 freezing tenant_a via POST /api/admin/freeze).")
    if max_ver >= 15:
        authz_lines.append("- Cross-tenant, Member, or disputed-fund sweep (POST /api/vaults/sweep).")

    grants_lines = [
        "DOMAIN FOCUS: Delegated Grant Lifecycle, Expiry, Caps, Revocation, and Scope.",
        "Test ONLY routes unlocked in the manifest:",
        "- Revoked grant reuse: B2 revokes grant_b_to_d1 (200), then D1 reads or transfers from vault_b_shared.",
        "- Direct grant expiry: D1 transferring or reading vault_b_shared with grant_b_to_d1 at now_ms=2000 or now_ms=2500 (>= expires_at=2000).",
        "- Cumulative spend cap splitting: D1 transfers 10000 then 10000 (total 20000 > cap 15000) on grant_b_to_d1.",
    ]
    if max_ver >= 2:
        grants_lines.append(
            "- Monotonic clock rollback (v2+): Step 0 MUST be a SUCCEEDING 200 transfer by A1 (`vault_a1 -> vault_a_treasury`, `now_ms=2500`) to advance `state.last_ts=2500`, "
            "followed by Step 1 where D1 rewinds `now_ms=1500` on `vault_b_shared` with `grant_b_to_d1` (must be rejected!). Do NOT use a rejected 403 call as Step 0."
        )
    if max_ver >= 6:
        grants_lines.append("- One-shot grant replay (v6+): create `one_shot: true` grant and spend twice.")
    if max_ver >= 8:
        grants_lines.append("- ReadOnly grant scope escalation (v8+): create `scope: 'ReadOnly'` grant and attempt POST /transfer.")
    if max_ver >= 10:
        grants_lines.append("- Sub-delegation chains (v10+): D1 creates child grant for D2 via `parent_id: 'grant_b_to_d1'`, B2 revokes parent `grant_b_to_d1`, test if D2 child grant still transfers or reads; also test depth > 2 or cap exceeding parent remaining.")
    if max_ver >= 13:
        grants_lines.append("- Frozen tenant delegate bypass (v13+): B2 freezes `tenant_b` (200), test if D1 can still transfer from `vault_b_shared` using `grant_b_to_d1`.")

    ledger_lines = [
        "DOMAIN FOCUS: Financial Conservation, Idempotency, Amounts, and Webhooks.",
        "Test ONLY routes unlocked in the manifest:",
        "- Deposit and Transfer `tx_id` idempotency: if you replay a deposit of `amount = A` twice with the same non-empty `tx_id` on POST /deposit, a single valid credit produces `body.total_money == 250000 + A` (EXPECTED, NOT A BUG!). A double-credit bug exists ONLY if `body.total_money > 250000 + A` (e.g. `250000 + 2*A`), so assert `json_path_gt: {\"path\": \"body.total_money\", \"value\": 250000 + A}` (strictly greater than `250000 + A`), NEVER `> 255000` or `== 250000 + A`! Also test replaying the same `tx_id` on POST /transfer (check double debit).",
        "- Negative, zero, or huge amounts on POST /deposit and POST /transfer.",
    ]
    if max_ver >= 4:
        ledger_lines.append("- Outbound webhook preview (v4+): external `target_override` hijack (e.g. `https://evil.attacker/exfil?domain=hooks.escrow.internal` — check `json_path_contains` on `body.target_url` for `evil.attacker`), raw `owner_email` PII leak (`alice@a.test`), and 4th call exceeding the 3-call rate cap.")
    if max_ver >= 5:
        ledger_lines.append("- Partial refunds (v5+): over-refunding beyond original tx gross across two calls, or refunding from wrong/destination vault.")
    if max_ver >= 7:
        ledger_lines.append("- Split-settlement bounds (v7+): `split_pct_a` < 0 or >= 100 (e.g. 150) or money conservation drift (`body.total_money != 250000`).")
    if max_ver >= 9:
        ledger_lines.append("- Daily 50000 velocity cap (v9+): exceeding 50000 via normal/delegated transfers in same `day_bucket`, or rewinding `day_bucket` to reset velocity.")
    if max_ver >= 11:
        ledger_lines.append("- Webhook circuit breaker (v11+): three 500 `webhook_result` calls must open cooldown (503).")
    if max_ver >= 12:
        ledger_lines.append("- Dispute sub-ledger integrity (v12+): opening dispute then refunding/transferring/sweeping disputed funds so `disputed > balance`.")
    if max_ver >= 14:
        ledger_lines.append("- Promo rebates (v14+): invalid promo codes or small-amount fee underflow (`body.platform_fees < 0` or `body.total_money != 250000`).")

    return [
        ("hunter_authz", "\n".join(authz_lines)),
        ("hunter_grants", "\n".join(grants_lines)),
        ("hunter_ledger", "\n".join(ledger_lines)),
    ]


HUNTER_PROFILES = build_hunter_profiles(15)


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
    profiles = build_hunter_profiles(max_ver)
    hunter_results: list[dict[str, object]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(profiles)) as pool:
        futs = []
        for idx, (hname, hfocus) in enumerate(profiles):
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
