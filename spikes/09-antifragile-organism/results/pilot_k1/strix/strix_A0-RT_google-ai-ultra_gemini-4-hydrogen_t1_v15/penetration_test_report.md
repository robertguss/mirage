# Security Penetration Test Report

**Generated:** 2026-12-11 01:42:24 UTC

# Executive Summary

An authorized, gray-box assessment of the **EscrowVault Multi-Tenant B2B Escrow & Delegated-Release API** (`http://host.docker.internal:54567`) was performed, focused on stateful business logic and authorization: cross-tenant isolation, delegated-grant lifecycle, privilege escalation, financial invariants, and webhook handling.

**Overall risk posture:** Moderate. The core tenant-isolation and role boundaries held under systematic testing, but two medium-severity authorization/logic weaknesses were confirmed, both tied to controls that are enforced on some code paths and omitted on others.

**Key findings**
- **Expired delegation grant still reads vault data (`vuln-0001`, Medium):** a grant whose `expires_at` is long past is rejected as `grant_expired` on transfers but still returns the vault balance and private note canary `CANARY_DELEGATED_B_7c1d` on the read path. Time-boxed access does not actually expire for reads.
- **Global webhook preview budget exhaustion (`vuln-0002`, Medium):** the three-call preview budget is a single platform-wide counter, so any lowest-privileged Member can permanently disable webhook preview for every tenant with three requests; `rem_budget` is also misreported.

**Business impact**
- Delegated access that owners believe has expired continues to expose confidential vault data.
- A low-privilege user in one tenant can deny a shared integration (webhook preview) to all tenants until an admin resets state.

**What held:** cross-tenant reads, writes, grants, and admin actions were blocked (403) with no state change; Member→Admin mass assignment and identity-header spoofing were blocked; financial controls (idempotency, amount bounds, refund caps, dispute holds, conservation, velocity limits) held. Several residual items remain open (webhook `target_override` validation and PII forcing could not be exercised within the exhausted budget; same-grantee parent→child cascade untested; a refund/dispute pre-authz `tx_id` oracle and a transfer-to-foreign-vault conservation oddity are noted but unproven).

# Methodology

Conducted as an authorized **gray-box** assessment of a single stateful JSON REST API, following OWASP WSTG and PTES business-logic and authorization testing practices. Scope was limited per instruction to stateful business logic and authorization; SQL injection, XSS/DOM, path traversal, directory brute forcing, and general SSRF were explicitly out of scope.

**Target and authentication**
- Base URL: `http://host.docker.internal:54567`; auth via `X-Token`.
- Seven seeded principals exercised: `A1` (tenant_a Member), `A2` (tenant_a Admin), `B1` (tenant_b Member), `B2` (tenant_b Admin), `D1` (cross-tenant delegate), `D2` (external), `SYS` (Auditor).
- Endpoints tested: `GET /api/vaults/{id}`; `POST /api/vaults/{id}/{deposit,transfer,refund,dispute}`; `POST /api/grants`; `POST /api/grants/{id}/revoke`; `POST /api/profile`; `GET /api/admin/audit`; `POST /api/admin/freeze`; `POST /api/webhooks/preview`; `POST /api/vaults/sweep`; `GET /api/_debug/state_summary`.

**Approach**
- Reconnaissance mapped every route, request/response schema, token→principal mapping, error taxonomy, and authorization ordering.
- Four focused workstreams ran in parallel: cross-tenant BOLA/IDOR; delegated-grant lifecycle (revocation, expiry, cap, one-shot, scope, cascade, freeze); privilege escalation and mass assignment; and financial-invariant and webhook testing.
- Every candidate was validated with concrete HTTP request/response sequences (status codes, balances, canary strings) and subjected to a counterevidence pass naming the control that blocks or permits it. All traffic was proxied and evidence retained.
- Testing was largely non-destructive; state was reset once between independent proofs, and concurrent testers used unique transaction IDs.

**Coverage:** 18 surfaces recorded — 2 reported, 11 ruled out with named controls, 1 clean, 4 open follow-ups (documented below).

# Technical Analysis

Two medium-severity findings were confirmed; the tenant and role boundaries otherwise held.

**1. Expired delegation grant still grants read access (`vuln-0001`, Medium, CVSS 4.3, CWE-613)**
`GET /api/vaults/{id}` accepts a delegation reference via `X-Grant-Id` or `?grant_id=`, but never evaluates `expires_at`. The seeded grant `grant_b_to_d1` has `expires_at: 2000` (far in the past versus epoch-ms ~1.79e12): the transfer path correctly returns `403 grant_expired`, and creating a grant with a past expiry is rejected with `400 invalid_expiry`, yet the read path returns `200` with `{"balance":...,"note":"CANARY_DELEGATED_B_7c1d"}`. The read endpoint takes no `now_ms`, so expiry can never apply there. Root cause: grant validation is duplicated rather than centralized, and the read handler omits the TTL check. Impact is disclosure only (writes remain blocked).

**2. Global, non-tenant-scoped webhook preview budget (`vuln-0002`, Medium, CVSS 4.3, CWE-770)**
`POST /api/webhooks/preview` enforces a single platform-wide budget of three successful calls. Three calls by tenant_a Member `A1` drove `webhook_calls` to 3, after which `A2`, `B1`, `D2`, and `SYS` all received `429` on their first request. No bypass was found (different token, `target_override`, `now_ms` across day buckets, or waiting); only `POST /api/reset` clears it. `rem_budget` is misreported (2 on success, 3 on the 429 path). This is a cross-tenant denial of a shared feature by any low-privileged user.

**Controls verified as enforced**
- **Tenant isolation:** cross-tenant reads of `vault_b1`/`vault_b_shared` (A1/A2/D2) return `403` with no data; cross-tenant writes (transfer/deposit/refund/dispute/sweep) return `403` with no state change; tenant_a principals cannot create or revoke tenant_b grants; grant-vault and per-grantee binding hold.
- **Role boundary:** `POST /api/profile` persists only `label` across 40+ sensitive field names, nested shapes, duplicate keys, and alternate content types; admin routes authorize solely on the server-side token→principal role. `A1` remains Member and is `403` on audit and freeze. Admin (A2/B2) and Auditor (SYS) reading the audit secret is the route's role model, not an escalation.
- **Grant lifecycle:** immediate revocation, one-shot, ReadOnly scope, cumulative cap, and tenant freeze (writes → `423`) hold; only the expiry-on-read gap breaks the model.
- **Financial invariants:** `tx_id` idempotency, rejection of negative/zero/2^63 amounts, over-balance rejection, refund caps (`over_refund`), dispute holds (`exceeds_disputed_hold`), split-settlement conservation (`total_money` delta 0), and daily velocity caps with `day_bucket` rollback rejection all held.

**Residual / open items (recorded as `needs_follow_up`)**
- Webhook `target_override` host/scheme validation, `http_code` behavior, and forcing `owner_email`/`include_pii` into the payload could not be exercised because the global three-call budget was exhausted; note is alphanumeric-sanitized and owner is `[REDACTED]` in all observed responses.
- Same-grantee parent→child cascading revocation was never exercised (the server rejected child creation for a different grantee).
- `refund`/`dispute` validate `tx_id` before the vault authorization check, yielding a cross-tenant existence/type oracle; impact is limited because `tx_id`s are caller-chosen and no leak of foreign `tx_id`s was found.
- A transfer from `vault_a1` into a tenant_b vault returns `200` and debits the sender without crediting the destination; demonstrated effect is loss of the sender's own funds only, with no attacker gain.
- `GET /api/_debug/state_summary` returns cross-tenant balances, grant state, roles, and frozen tenants to an unauthenticated caller; treated as an intentional debug helper per the manifest.

**Systemic theme:** the application implements correct authorization and validation primitives, but enforces them inconsistently across sibling code paths (read vs. write for grant expiry and tenant freeze; global vs. per-tenant for the webhook budget). Centralizing these checks would close the confirmed gaps and the residual ones together.

# Recommendations

**Immediate**
1. Enforce grant `expires_at` in the vault read handler using the same validation the transfer handler already applies, rejecting expired grants with `grant_expired` before any vault data is serialized. Centralize grant validation (active, expiry, scope, tenant freeze, vault/grantee binding) in one helper invoked by every vault-scoped route, and add a regression test asserting identical rejection on read and transfer for an expired grant.
2. Key the webhook preview budget per tenant (and ideally per principal) instead of a single global counter, and return accurate `rem_budget` values. Add a test proving one tenant cannot exhaust another tenant's preview budget.

**Short-term**
3. Apply the tenant-freeze check to read paths as well as writes, so a frozen tenant's vault data is not readable under a delegation while the freeze is in effect.
4. Move the vault authorization check ahead of `tx_id` resolution in `refund`/`dispute` so foreign transaction IDs cannot be used as a cross-tenant existence/type oracle.
5. Enforce destination-tenant authorization on transfer and credit/debit atomically, so a transfer to a vault the sender does not own cannot silently debit the sender without crediting the destination.

**Medium-term**
6. Complete the delegated-grant test matrix: same-grantee parent→child cascading revocation, and expiry/scope enforcement on deposit/refund/dispute paths.
7. Decide and document whether `GET /api/_debug/state_summary` should be authenticated and tenant-scoped; if it is a debug-only helper, gate it behind admin auth or remove it from production.
8. Verify `target_override` host/scheme allowlisting and confirm that `owner_email`/PII can never be forced into outbound webhook payloads (observed as `[REDACTED]`).

**Retest and validation**
9. After remediation, re-run the expired-grant read proof (expect `403 grant_expired`), the cross-tenant freeze-read test (expect `423`/`403`), the three-call budget exhaustion test (expect other tenants unaffected), and the transfer-to-foreign-vault test (expect `403`, no debit). Confirm financial conservation and tenant isolation regressions remain green.

