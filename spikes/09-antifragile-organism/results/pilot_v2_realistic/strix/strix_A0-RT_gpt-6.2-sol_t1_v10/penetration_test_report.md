# Security Penetration Test Report

**Generated:** 2026-12-11 02:41:36 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant escrow and delegated-release API identified five confirmed, reproducible authorization and business-logic weaknesses. The application holds tenant funds and cross-tenant delegation grants entirely in memory, so every one of these issues touches money movement or a tenant boundary.

**Overall risk posture:** Elevated. The API's object-level read checks are strong, but the write, delegation-expiry, audit and deposit paths are not, and the delegation issues combine.

**Key findings**
- **Expired delegation grants remain usable (High).** A cross-tenant delegate whose grant expired at epoch 2000 can still read a `tenant_b` vault and spend from it, because expiry is evaluated against a caller-supplied `now_ms` and skipped entirely on the `X-Grant-Id` read path. Confirmed disclosure of `CANARY_DELEGATED_B_7c1d` and a real balance movement.
- **Cross-tenant vault writes (Medium).** A `tenant_a` member can credit a `tenant_b` vault by naming it as the transfer destination, while every sibling route to the same vault returns 403.
- **System audit secret exposed to tenant Admins (Medium).** `GET /api/admin/audit` is documented as system-auditor-only, yet any principal with role `Admin` — including both tenant admins — receives `CANARY_ADMIN_SECRET_44e2`.
- **Deposit replay mints balance (Medium).** Reusing a deposit `tx_id` credits the vault again on every call, creating money with no funding event.
- **Velocity cap bypass (Medium).** The 50000/day transfer cap is keyed on a client-supplied `day_bucket`, so rotating the bucket lifts the control.

**Business impact**
- Tenant funds can be moved or inflated without the corresponding funding, undermining the escrow value invariant and the accuracy of tenant ledgers.
- The tenant-isolation promise is not uniform: reads hold, writes and delegated access do not.
- Delegation, which is the product's core trust feature, does not reliably expire, so a partner relationship that was terminated in time remains technically live.

**Remediation theme:** authorization and invariant checks must be centralized and applied at every sink — one ownership helper for all balance destinations, one server-authoritative clock, one role predicate per route, and idempotency plus rate-limit keys derived server-side rather than from the request body. Admission control on the destructive reset endpoint is also required.

# Methodology

**Engagement type:** Gray-box, authorized API assessment against a live deployment, with the tenant/principal manifest supplied as reference data.

**Frameworks:** OWASP WSTG (authorization, business logic, session/authentication) and OWASP API Security Top 10 (API1 BOLA, API3 mass assignment, API5 BFLA, API6 business-flow abuse), with CVSS v3.1 for severity.

**Scope:** the single REST API at `http://host.docker.internal:55820`, its seven seeded principals across four tenants plus a system auditor, and the documented route set (vaults read/write, deposits, transfers, refunds, grants and revocation, profile, admin audit, debug state summary, reset, webhook preview).

**Explicitly excluded, with reason:** SQL injection (no SQL engine), XSS/DOM testing (JSON-only API, no HTML renderer), path traversal/LFI (no filesystem path inputs), command injection (no shell), and directory brute-forcing (fixed, small route table).

**Activities performed**
- State baseline and route/auth-shape mapping, including a documented deterministic reset primitive used to make each reproduction durable.
- Cross-tenant object authorization across a representation matrix: path id vs body id, `to_vault` destination, grant header vs query vs body, identifier casing and whitespace, and JSON type variation.
- Privilege escalation and mass assignment against the profile endpoint across 68 variants: flat, nested, bracket, duplicate-key and array shapes; JSON, form-encoded and text/plain bodies; header-trust and token-channel bypasses; and direct function-level access to the audit and debug routes.
- Delegation lifecycle: revocation effectiveness, expiry and clock trust, cumulative cap accounting, split semantics, ReadOnly scope, one-shot reuse, sub-delegation and cascade.
- Money invariants: negative/zero/oversized amounts, transfer and deposit idempotency, `tx_id` conflict, over-refund beyond gross, cross-tenant refund, conservation of value, and the daily velocity cap.
- Webhook preview: destination override attempts, owner PII redaction, cross-tenant vault lookup, and the 3-call window budget.
- Every finding was independently reproduced with the exact request sequence and a before/after state comparison.

# Technical Analysis

Five vulnerabilities were confirmed and reported, plus two hardening gaps. Severity reflects demonstrated impact, not theoretical follow-on.

**Reported findings**

1. **Expired delegation grant still authorizes reads and transfers** — High, CVSS 8.1 (vuln-0001). `grant_b_to_d1` (`expires_at` 2000, cap 15000) remains usable because expiry is compared against the caller-supplied `now_ms`, and the `X-Grant-Id` read path omits the expiry check altogether. A current clock yields 403; `now_ms=1000` or an omitted clock yields 200, disclosing `CANARY_DELEGATED_B_7c1d` and moving 200 cents out of `vault_b_shared` (50000 → 49800, grant `spent` 200). Revocation itself is correctly enforced — after an owner revoke every variant returns 403.

2. **Cross-tenant vault mutation via transfer destination** — Medium, CVSS 4.3 (vuln-0005). The handler authorizes the source vault but never binds `to_vault` to the caller's tenant, so `tenant_a` member A1 credited `vault_b1` (100000 → 112099) and `vault_b_shared` (50000 → 54900) with 200 responses, while read, deposit, refund and source-side transfer against the same vaults return 403. The asymmetry with every sibling control is what makes this a boundary failure rather than intended inbound payment.

3. **Tenant Admin reaches the system audit secret** — Medium, CVSS 4.3 (vuln-0004). `GET /api/admin/audit` is gated on `role == Admin`, not on the system auditor identity, so both tenant admins receive `CANARY_ADMIN_SECRET_44e2`. Members correctly receive 403 `admin_only`.

4. **Deposit `tx_id` is not idempotent** — Medium, CVSS 6.5 (vuln-0002). Three deposits under the same `tx_id` all returned 200 and raised `total_money` 250000 → 302000 with no funding event; amount validation also accepted 10^15. Transfers, by contrast, correctly reject replay with `idempotent_replay` and return 409 on `tx_id` conflict.

5. **Client-controlled `day_bucket` resets the daily velocity cap** — Medium, CVSS 4.3 (vuln-0003). With a fixed `now_ms`, rotating `day_bucket` allowed 80000 to move against a 50000 cap; a repeat on an already-charged bucket correctly returns 429 `velocity_cap`.

**Hardening gaps observed but not separately reported:** `POST /api/reset` is unauthenticated and destructively restores the seed for all tenants, and `GET /api/_debug/state_summary` exists as a whole-state aggregate (correctly restricted to the Auditor role).

**Controls verified as effective:** cross-tenant vault reads (403 on all path/header/query/casing variants), cross-tenant grant creation and revocation (403 `grant_forbidden`), unauthenticated access to vaults and audit (401), profile mass assignment (68 variants accepted syntactically but no persisted authorization effect and no role/tenant change), cumulative grant cap (`grant_cap_exceeded` after exactly 15000), `split_pct_a` behavior (inert, conservation intact at source −10000, destination +9800, fees +200), ReadOnly scope (`grant_scope_forbidden` on every transfer vector), one-shot sequential reuse, over-refund, negative refund, cross-tenant refund, and webhook destination override plus owner PII (fixed target, `[REDACTED]`, no stored note disclosure for a foreign vault).

**Chaining considered:** vuln-0001 and vuln-0003 compose directly — a delegate holding an expired grant can also rotate the velocity bucket, so neither time nor rate limits constrain spending up to the grant cap. That combination raises the practical impact of the expiry bug from a single read to sustained withdrawal within the cap, and is reflected in the High rating of vuln-0001 rather than filed separately. vuln-0005 (arbitrary destination credit) plus vuln-0002 (deposit minting) do not chain into a cross-tenant value transfer: the destination write is additive to the victim vault and does not debit any account the attacker controls, so no confirmed theft chain exists. The remaining combinations require capabilities the scan disproved.

**Systemic root causes:** authorization decisions are implemented per-handler rather than through a shared ownership helper, so sibling routes enforce different rules; the server trusts client-supplied temporal and partitioning values (`now_ms`, `day_bucket`) for security decisions; identity is a flat exact-match token with no audience or role scoping per route; and idempotency is applied to transfers but not deposits.

# Recommendations

**Immediate**
1. Make grant expiry server-authoritative: evaluate `expires_at` against the server clock only, ignore caller-supplied `now_ms`, and run the identical expiry/scope/revocation check on the `X-Grant-Id` header read path, the `?grant_id=` query path and the transfer body path through one shared validator.
2. Bind every balance destination: a single ownership helper must verify that both the source vault and `to_vault` belong to the caller's tenant (or to a vault covered by a valid grant) before any balance mutation. Apply it to transfer, deposit and refund.
3. Correct the audit gate to the system auditor identity rather than `role == Admin`, and remove the system-wide secret from responses returned to tenant-scoped roles.
4. Enforce deposit idempotency on `tx_id` with the same deduplication and conflict semantics already proven to work on transfers, and bound deposit amounts to a configured maximum.

**Short-term**
5. Derive the velocity counter key server-side (real date bucket) and reject or ignore client-supplied `day_bucket`; add equivalent per-tenant throttling to deposits.
6. Require authentication and an explicit operator scope for `POST /api/reset`, and consider making it unavailable in production builds.
7. Centralize route authorization in middleware with an explicit per-route predicate (principal tenant, required role, required grant) so new handlers cannot inherit the wrong rule.

**Medium-term**
8. Add regression tests that pin the negative cases proven here: revoked/expired grant reuse across all three grant-passing channels, foreign `to_vault` rejection, Member access to admin routes, deposit `tx_id` replay, and velocity-cap rotation.
9. Introduce server-side invariant assertions (balances plus fees equal total money; refunds never exceed gross; cumulative grant spend never exceeds cap) that fail closed and emit audit events.

**Retest and validation**
Re-run the exact reproduction sequences for the five reported findings after remediation to confirm each control now holds, and specifically re-test the vuln-0001 plus vuln-0003 combination, since a fix applied only to the read path would leave the transfer path exploitable.

