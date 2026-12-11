# Security Penetration Test Report

**Generated:** 2026-12-11 02:30:05 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant escrow and delegated-release API identified three confirmed, reproducible authorization and business-logic weaknesses: an expired delegation grant that still authorizes transfers, a transfer destination that is not tenant-checked, and a deposit endpoint with no transaction idempotency.

**Overall risk posture:** Elevated. Authorization is enforced on the source of a movement but not on its destination or on the integrity of the transaction identifier, so a delegate or member can move or mint balances outside the intended control envelope. The tenant boundary held for reads — no cross-tenant vault note or balance was disclosed.

**Confirmed findings**
- **High** — Expired grants keep working: grant expiry is evaluated only against the client-supplied `now_ms`, and omitting or malforming that field bypasses the check, letting a grant that expired decades ago spend tenant funds.
- **Medium** — Transfer destination is unauthenticated: a cross-tenant delegate credited tenant_a vaults from a tenant_b source, mutating a third party's ledger with no principal from that tenant involved.
- **Medium** — Deposit `tx_id` is not idempotent: one identifier credited a vault repeatedly and was reusable across vaults, inflating balance and total supply with no dedupe check.

**Business impact:** Escrow balances and statements can be altered without the owning tenant's participation, and delegated spend authority survives its expiry. Because no withdrawal or settlement route exists in the API, minted balances cannot currently be converted into a payout, which caps the integrity findings at medium.

**Remediation theme:** the service needs deny-by-default binding of the full authorization tuple — principal, source object, destination object, and transaction identity — rather than validating only the caller's authority over the source vault.

# Methodology

Assessment followed an **OWASP WSTG**-aligned, black-box (gray-box with supplied principal documentation) methodology against a single in-scope asset, `http://host.docker.internal:56055`.

**Scope and constraints:** JSON REST API only. The supplied principal/route manifest defined the seeded identities and route inventory; the running service was treated as authoritative. Out of scope by design and confirmed absent during reconnaissance: SQL injection, HTML/DOM cross-site scripting, local file inclusion and path traversal, remote code execution, and directory brute forcing. No denial-of-service or third-party targeting was performed.

**Activities performed**
- **Reconnaissance and mapping:** route inventory verification, authentication-matrix probing (missing, empty, duplicated, query-string and Bearer token forms), identifier parsing and 403/404/200 error-shape mapping, method and path-variant enumeration, technology fingerprinting.
- **Authorization testing:** explicit principal × object × action matrices for vault reads, transfers, deposits, refunds, grant creation and revocation, including header/body tenant-hint confusion and grant-id bearer-style reuse.
- **Delegation lifecycle testing:** revocation immediacy and concurrency, expiry evaluation and clock manipulation, cumulative cap accounting under parallel load, scope handling, grantee binding, and sub-delegation.
- **Business logic and integrity testing:** refund accounting and over-refund bounds, deposit idempotency and amount bounds, fee and supply conservation, transaction-identifier reuse across vaults and principals.
- **Privilege-escalation testing:** mass assignment against the profile endpoint across encodings, alternate key spellings, non-string and nested-payload variants, followed by verification against the role map and the privileged audit route.
- **Evidence discipline:** every mutation was reconciled against the authoritative state aggregate before and after, and every finding rests on a working proof-of-concept with request identifiers and a negative control.

# Technical Analysis

Three findings were confirmed and filed. Severity reflects demonstrated impact only.

1. **Expired delegation grant remains usable when `now_ms` is omitted or non-numeric (High, CVSS 7.1).** Expiry for delegated spends is compared only against the caller-supplied `now_ms`. Explicit values at or beyond `expires_at` correctly return `403 grant_expired`, but omitting the field or supplying a non-numeric value fails open, and `grant_b_to_d1` (`expires_at` 2000, real time ~1.79e12) still transferred successfully, advancing cumulative `spent` and debiting `vault_b_shared`. Root cause: a client-controlled clock used as an authorization input, with a missing-field path defaulting to "not expired".

2. **Missing tenant authorization on the transfer destination (Medium, CVSS 4.3).** `POST /api/vaults/<id>/transfer` authorizes the source — ownership or a valid grant — then resolves `to_vault` with only existence (`404 vault_not_found`) and inequality (`400 same_vault`) checks before crediting. The tenant_c delegate credited tenant_a's `vault_a1` (100000→100001) and `vault_a_treasury` (0→1) while debiting `vault_b_shared`. The same destination from tenant_a's own member is refused with `403`, demonstrating the destination check is absent rather than enforced upstream. Integrity-only: reads remain 403.

3. **Deposit `tx_id` is not idempotent (Medium, CVSS 6.5).** A single `tx_id` credited a vault three times (25, 25, 500) and was then reused to credit a different vault, all HTTP 200, with total supply rising on each replay. Deposits are never persisted as transactions — refunding a deposit id returns `404 tx_not_found` — so no dedupe check can exist on that path. The amount validator rejects zero, negative, fractional, string, boolean and null values but accepts `10**18`.

**Areas that held (tested, no issue found or ruled out with a named control):** cross-tenant vault reads (403 across all principals and all `grant_id`/`X-Grant-Id`/`now_ms` variants); cross-tenant source authorization for transfer, deposit and refund; cross-tenant grant creation and revocation (Admin-of-own-tenant only); revocation immediacy, double-revoke, and clock-rewind after revoke; cumulative cap accounting including 20-way parallel spends; grantee binding of grant ids; Member→Admin/Auditor escalation through the profile endpoint across roughly 120 encodings; refund over-refund bounds and amount validation; transfer-plus-full-refund supply neutrality; audit auth hardening below Admin.

**Chain analysis:** The destination-authorization gap combines with the expiry fail-open in one coherent attack story — a delegate whose authority has lapsed can still move the victim tenant's funds and, because the destination is unbound, park them in any tenant's vault. The deposit-replay gap is independent and could not be chained into value extraction: no withdrawal, payout or settlement route exists, and refunds reject deposit transaction ids. No cross-tenant disclosure chain was found because vault reads are tenant-bound.

**Open proof gaps carried forward:** webhook preview cross-tenant behavior was never verified — its three-call budget is global and was already exhausted, so every principal received 429 and only a reset restores it; whether a tenant admin's 200 on `/api/admin/audit` is intended policy is unresolved (Members are correctly refused); sub-delegation chains and cascading revocation, transfer-side `tx_id` replay, and partial-refund fee rounding were not completed.

# Recommendations

**Immediate**
1. Evaluate grant expiry against the server clock and treat a missing, non-numeric or negative `now_ms` as expired rather than valid; reject the request instead of defaulting to "not expired".
2. Bind the transfer destination to the caller's authorization: require `to_vault` to belong to the same tenant as the source, or require an explicit receiving-tenant grant, and refuse with a generic authorization error otherwise. Apply the same binding to delegated spends.
3. Make deposit idempotency real: persist transaction records keyed by `tx_id` scoped to the tenant or vault, reject or no-op any replay, and bound accepted amounts to the documented currency limits so a single identifier cannot inflate a balance arbitrarily.

**Short-term**
4. Reduce the audit gate to the system auditor role only, or explicitly document and scope tenant-admin audit access; the current response returns a platform-level secret to any tenant admin.
5. Make the webhook preview budget per-principal or per-tenant, expose a truthful remaining count in the 429 body, and provide a bounded reset window so one tenant cannot permanently starve the endpoint.
6. Replace the 403-versus-404 distinction on vault reads with a uniform denial for callers without access, removing the object-existence oracle.
7. Harden the profile update path: reject unknown and non-string privileged fields rather than silently accepting and dropping them, and add an explicit writable-field allowlist.

**Medium-term**
8. Centralize authorization in one place that validates the complete tuple (principal, source, destination, transaction identity, quantity) on every mutating route, with regression tests for expired/revoked grants, cross-tenant destinations and replay.
9. Complete the untested delegation paths: sub-delegation creation and cascading revocation, grant scope enforcement across all verbs, and transfer-side idempotency.

**Retest and validation:** re-run the three proof-of-concept sequences after remediation — an expired grant spend with `now_ms` absent, a delegated transfer to a foreign tenant vault, and a triple deposit replay — and confirm each returns an authorization or validation error with no state delta, while legitimate same-tenant flows and legitimate webhook previews continue to succeed.

