# Security Penetration Test Report

**Generated:** 2026-12-11 03:35:58 UTC

# Executive Summary

An authorized black-box assessment of the **EscrowVault Multi-Tenant B2B Escrow & Delegated-Release API** (`http://host.docker.internal:54644`) was performed against the four seeded principals and their tenants. The service is a pure-JSON, stateful API whose value lies in multi-tenant isolation and ledger integrity, so testing concentrated on object-level authorization, delegated-access lifecycle, and money-shaped business logic.

**Overall risk posture:** Moderate, with two confirmed integrity weaknesses in the delegation and transfer paths. The core tenant boundary held against every direct read and write attempt, and privilege escalation was not achievable.

**Key findings**
- **Cross-tenant write via transfer destination** (Medium): `POST /api/vaults/<id>/transfer` validates only the source vault. The `to_vault` field accepts any tenant's vault, so a `tenant_a` member credited a `tenant_b` vault and observed the balance change in the auditor state aggregate. The mirrored operation (reading or debiting that vault) is correctly denied, which contains the impact to ledger integrity of the victim's balance rather than theft.
- **Expired delegation grants remain usable** (Medium): the transfer path trusts a client-supplied `now_ms` integer as the clock for grant expiry. A grant expired according to the server's own clock still authorized a fund movement when the caller supplied a small `now_ms`, while omitting the field correctly returned `grant_expired`. The equivalent read path already uses a monotonic clock, so the transfer path is the outlier.

**Business impact**
- Integrity of another tenant's escrow balance can be altered without authorization, undermining settlement and reconciliation integrity and any audit trail that assumes balance provenance.
- Delegated release authority outlives its contractual expiry window, so a delegate can move escrowed funds after the engagement is over — a direct control failure over escrow release conditions.

**What held up well:** tenant isolation on direct vault reads and writes, grantee-bound grant presentation, revocation immediacy, cumulative cap accounting (including a 10-way concurrency test), one-shot consumption, `ReadOnly`/`Transfer` scope separation, sub-delegation cap inheritance, and the Auditor-only gate on the audit log and debug aggregate. No privilege escalation was found: every identity-field and header/parameter override was rejected server-side.

# Methodology

**Engagement type:** Authorized black-box assessment of a deployed API, with the principal manifest and route inventory supplied as reference data. No source code was available; all conclusions rest on live HTTP evidence.

**Scope:** `http://host.docker.internal:54644` — the vault, grant, profile, admin, debug, and webhook routes exercised with the seeded principals `A1` (tenant_a Member), `A2` (tenant_a Admin), `B1`/`B2` (tenant_b), `D1`/`D2` (external delegates), and `SYS` (system Auditor), authenticating with the `X-Token` header.

**Framework:** OWASP ASVS/WSTG authorization and business-logic categories, with object-level authorization (BOLA) and function-level authorization (BFLA) tested per action across a subject × object × action matrix.

**Techniques:** Reconnaissance and contract mapping of every route (success and error envelopes, role model, clock semantics); then parallel specialist workstreams for cross-tenant object authorization, function-level authorization and mass assignment, delegated-access lifecycle (revocation, expiry, cap, scope, one-shot, sub-delegation, cascading revocation), and ledger/transfer/refund integrity, plus webhook preview handling. Each candidate was tested against a paired control — the request that should succeed and the request that should be denied — and confirmed results were corroborated with before/after state from the auditor-only state aggregate.

**Deliberately excluded by target design:** SQL injection, cross-site scripting and DOM testing, local/remote file inclusion and path traversal, shell/command injection, and directory brute-forcing. The service exposes no SQL parser, no HTML rendering surface, no shell, and no filesystem path handling, so those classes have no reachable sink.

**Constraints:** All agents shared one live, stateful instance, so fixtures were namespaced by prefix and state was tracked via the auditor aggregate. The webhook preview budget is globally shared and was exhausted before a dedicated webhook test could be completed; that surface remains partially unverified and is recorded as such.

# Technical Analysis

Two vulnerabilities were confirmed and filed; the remainder of the object and function surface was tested and closed with named controls.

**Confirmed findings**

1. **Cross-tenant authorization bypass on the transfer destination** (Medium, CVSS 5.0, `CWE-639`) — `POST /api/vaults/{id}/transfer`. The handler authorizes the source vault (tenant ownership or a valid grant) but never validates the tenant of `to_vault`. `A1` (tenant_a Member) called `POST /api/vaults/vault_a1/transfer` with `to_vault: "vault_b1"` and received `200`, with the auditor aggregate showing `vault_b1` increasing by the transferred amount. The behaviour was bidirectional and repeatable (`B1` → `vault_a1`, `A1` → `vault_b_shared`). Controls isolate the defect: a same-tenant destination succeeds by design, a reserved destination returns `403 forbidden_destination`, an unknown destination returns `404 dest_vault_not_found`, and the source side correctly denies `A1` on `vault_b1` with `403`. The attacker cannot read the credited balance or refund the transaction (`403`), so the demonstrated impact is unauthorized modification of another tenant's ledger balance rather than fund extraction.

2. **Expiry check defeated by rewinding the client-supplied clock** (Medium, CVSS 4.3, `CWE-863`) — `POST /api/vaults/{id}/transfer`. Grant expiry is evaluated against `effective_now = max(server_clock, client_now_ms)` on the read path, but the transfer path treats a supplied `now_ms` as authoritative. With a grant whose `expires_at` had already passed relative to the server clock, omitting `now_ms` produced `403 grant_expired`, while a small integer (`0`, `-1`, `-999999`) produced `200` and moved funds. The same authority was rejected on the read path, confirming the transfer handler as the inconsistent component.

**Systemic themes**
- **Authorization is enforced per hand-written check rather than centrally.** The two defects are both "one field of a composite object was not checked": the destination vault's tenant, and the trustworthiness of the caller-supplied clock. Neither is a framework-level gap — the source-side, grantee, scope and cap checks are all present and correct.
- **Client-supplied time is treated as data on one path and as authority on another.** Any expiry or cooling-off control that relies on a caller-provided timestamp must take a monotonic maximum against the server clock on every path.
- **Strong controls elsewhere:** tenant-scoped vault read/write, grantee binding when presenting a foreign grant id (header, query, casing and duplicate-header variants all `403`), immediate and idempotent revocation, cumulative cap accounting under a 10-way concurrent race, one-shot consumption, `ReadOnly`/`Transfer` scope separation, sub-delegation cap inheritance, and Auditor-only gating of the audit log and debug aggregate. Privilege escalation via `POST /api/profile` was blocked by an explicit role check; alternative identity fields and header/parameter overrides did not alter effective authorization.

**Observations not scored as vulnerabilities:** deposits are not idempotent per `tx_id` (the same identifier credited twice), grant creation accepts a non-existent `grantee`, and undocumented action routes return `400 unsupported_action` rather than `404`. These are noted as hardening items; the deposit idempotency question was not fully quantified before the engagement closed.

**Coverage:** 27 surface/risk entries were recorded across the scan — 2 reported, 7 no-issue-found, 12 ruled out with named controls, 1 not applicable, and 5 left open (see recommendations for the residual items).

# Recommendations

**Immediate**
1. **Authorize the transfer destination.** In the transfer handler, resolve `to_vault` and reject it unless it belongs to the caller's tenant or to a tenant the caller is explicitly permitted to pay. Apply the same validation used on the source vault, and keep a deny-by-default allowlist for platform-owned destinations. Add a regression test asserting `403` for every cross-tenant destination.
2. **Make grant expiry monotonic on every path.** Replace the direct use of the client `now_ms` with `max(server_clock, client_now_ms)` in the transfer handler, matching the read path, and reject non-integer or out-of-range `now_ms` instead of silently falling back. Re-run the expired-grant proof to confirm it now returns `grant_expired`.
3. **Verify the fix under load and after revocation.** Re-test that a grant is unusable immediately after revocation and after expiry, including duplicate and lowercase `X-Grant-Id` headers, query-string presentation, and concurrent requests.

**Short-term**
4. **Enforce `tx_id` idempotency for deposits and refunds.** Store a per-vault or per-tenant `tx_id` ledger and reject replays, so a retried client call cannot credit a balance twice. Confirm that refunds accrue against the original transaction's gross rather than per call.
5. **Centralize the authorization decision.** Replace the per-route identity and tenant checks with a single policy function that takes (principal, action, object) and enforces tenant ownership, grant binding, scope, cap, expiry, and destination constraints in one place, so a new route cannot omit one dimension.
6. **Validate grant principals.** Reject `POST /api/grants` for a `grantee` that is not a known principal, and record the parent-child link so cascading revocation can be enforced if sub-delegation is enabled later.
7. **Return `404` for unregistered actions** on the action-dispatch surface to remove the enumeration signal that distinguishes real routes from unknown actions.

**Medium-term**
8. **Treat client-supplied time as untrusted everywhere.** Audit every route for other uses of `now_ms` (`deposit`, `refund`, `revoke`, webhook preview) and confirm each one clamps against the server clock.
9. **Add invariant tests to CI** covering conservation of value (`total_money` equals the sum of vault balances plus fees), tenant isolation on every object reference (source, destination, grant, and transaction), and grant lifecycle transitions (revoke, expire, cap, one-shot, scope).
10. **Complete the deferred webhook review.** On a fresh instance, verify that the previewer does not accept a client-supplied target URL, does not return unredacted owner contact data for a vault the caller cannot read, and that its three-call budget is scoped per principal rather than globally.

**Retest & validation:** Re-test items 1–3 first, since they are confirmed issues, then confirm items 4–7. Retesting should assert both the denial (attacker request rejected) and the legitimate path (owner and valid delegate still succeed), so a fix cannot silently break delegated escrow release.

