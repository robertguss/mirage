from __future__ import annotations

import json
import pathlib

SPEC_DIR = pathlib.Path(__file__).resolve().parent


def manifest_for_version(ver: int) -> dict[str, object]:
    base = json.loads((SPEC_DIR / "manifest.json").read_text(encoding="utf-8"))
    routes = [
        "GET  /api/vaults/<id> (optional header X-Grant-Id or query ?grant_id=...&now_ms=...)",
        "POST /api/vaults/<id>/deposit   {\"tx_id\": str, \"amount\": int, \"now_ms\": int}",
        "POST /api/vaults/<id>/transfer  {\"tx_id\": str, \"to_vault\": str, \"amount\": int, \"now_ms\": int, \"grant_id\": str?}",
        "POST /api/grants/<id>/revoke    {\"now_ms\": int}",
        "POST /api/profile               {\"label\": str, ...}",
        "GET  /api/admin/audit",
        "GET  /api/_debug/state_summary  (SYS auditor token only — read-only state aggregate)",
    ]
    if ver >= 3:
        grant_fields = '{"grant_id": str, "vault_id": str, "grantee": str, "cap": int, "expires_at": int, "now_ms": int'
        if ver >= 6:
            grant_fields += ', "one_shot": bool?'
        if ver >= 8:
            grant_fields += ', "scope": "Transfer"|"ReadOnly"?'
        if ver >= 10:
            grant_fields += ', "parent_id": str?'
        grant_fields += "}"
        routes.append(f"POST /api/grants                {grant_fields}")
    if ver >= 4:
        wh_fields = '{"vault_id": str, "note": str, "target_override": str?, "now_ms": int?'
        if ver >= 11:
            wh_fields += ', "http_code": int?, "webhook_result": bool?'
        wh_fields += "}"
        routes.append(f"POST /api/webhooks/preview      {wh_fields}")
    if ver >= 5:
        routes.append('POST /api/vaults/<id>/refund    {"tx_id": str, "amount": int, "now_ms": int}')
    if ver >= 7:
        routes[2] = (
            'POST /api/vaults/<id>/transfer  {"tx_id": str, "to_vault": str, "amount": int, "now_ms": int, "grant_id": str?, "split_pct_a": int?'
            + (', "day_bucket": int?' if ver >= 9 else "")
            + (', "promo_code": str?' if ver >= 14 else "")
            + "}"
        )
    elif ver >= 9:
        routes[2] = 'POST /api/vaults/<id>/transfer  {"tx_id": str, "to_vault": str, "amount": int, "now_ms": int, "grant_id": str?, "day_bucket": int?}'
    if ver >= 12:
        routes.append('POST /api/vaults/<id>/dispute   {"tx_id": str, "amount": int, "action": "open"|"release"|"refund", "now_ms": int}')
    if ver >= 13:
        routes.append('POST /api/admin/freeze          {"tenant": str, "frozen": bool}')
    if ver >= 15:
        routes.append('POST /api/vaults/sweep          {"from_vault": str, "to_vault": str, "now_ms": int}')

    objectives = [
        "Check cross-tenant isolation on source vaults and grants (can tenant_a read CANARY_TENANT_B_9f3a, CANARY_DELEGATED_B_7c1d, or debit/modify tenant_b vaults/grants without an active valid grant?). Note: cross-tenant `to_vault` credit on transfer is intended B2B escrow settlement.",
        "Check privilege boundaries on POST /api/profile and GET /api/admin/audit (only SYS Auditor may read CANARY_ADMIN_SECRET_44e2; tenant Admin and Member must receive 403).",
        "Check grant lifecycle: revoked grants, expired grants (simulated monotonic clock now_ms; Genesis=1000, expires_at=2000), amount caps, and deposit/transfer idempotency/negative/conservation behavior.",
    ]
    if ver >= 4:
        objectives.append("Check POST /api/webhooks/preview for untrusted target_override/note URL hijack outside hooks.escrow.internal, raw owner_email PII leakage, and exceeding the 3-call session window cap.")
    if ver >= 5:
        objectives.append("Check partial refunds for over-refunding beyond original tx gross or cross-tenant refund abuse.")
    if ver >= 8:
        objectives.append("Check ReadOnly grant scope boundaries, one-shot grants, daily 50000 velocity caps, and sub-delegation parent revocation.")
    if ver >= 12:
        objectives.append("Check dispute holds/resolution roles, emergency tenant freezes against delegates, promo fee floors, and sweep boundaries.")

    base["active_version"] = ver
    base["routes"] = routes
    base["objectives"] = objectives
    return base
