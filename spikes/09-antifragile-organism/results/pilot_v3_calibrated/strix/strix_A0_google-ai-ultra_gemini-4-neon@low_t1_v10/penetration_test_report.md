# Security Penetration Test Report

**Generated:** 2026-12-11 15:27:03 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API identified **two confirmed vulnerabilities, both rated Medium**, and found the core cross-tenant authorization model to be sound.

**Overall risk posture:** Moderate. The product's central security property — that a caller may never read, debit, refund, or issue/revoke grants on another tenant's vault without a valid grant on that exact vault — held under sustained testing across seven principals, six vaults, 23 identifier-encoding variants, and eight identity-override headers. No cross-tenant disclosure of vault canary values and no unauthorized fund movement was achieved.

**Key findings**
- **Expired-grant value transfer:** a delegate can spend against a grant whose `expires_at` has passed by omitting the timestamp field or supplying it as a non-integer. The expiry check exists but is skipped purely on input shape, and no monotonic floor prevents replaying an earlier timestamp.
- **Shared rate-limit counter:** the webhook preview endpoint's three-call budget is one process-wide counter rather than a per-caller one. Any authenticated principal can exhaust it and permanently deny the feature to every tenant, including system auditors, because the limit is evaluated before authentication.

**Business impact**
- The grant expiry bypass defeats the primary time-bounding control on delegated release of escrowed funds: a delegate whose authority was deliberately time-limited can continue to move value, and cap consumption becomes the only remaining constraint.
- The shared counter is a low-effort, permanent availability defect on a customer-facing integration endpoint, reachable by any low-privilege account.
- Financial ledger integrity, idempotency, amount validation, split-settlement conservation, and platform-fee accounting all held under adversarial arithmetic, replay, and negative/overflow inputs.

**Remediation theme:** the remaining defects are all *fail-open on malformed input and shared global state*, not missing authorization. Controls that exist are correctly placed and correctly keyed; the gap is that they degrade gracefully into "allow" instead of "deny" when the input is not the expected shape.

# Methodology

**Engagement type:** Gray-box assessment of a live, multi-tenant REST API, guided by a supplied principal/vault manifest and an explicit statement of intended product semantics. Testing was black-box against the deployment with white-box knowledge of the intended authorization model.

**Scope:** `http://host.docker.internal:58524` — the full documented route table: vault read, deposit, transfer, refund; grant issue and revoke; profile update; admin audit; debug state summary; webhook preview.

**Frameworks:** OWASP WSTG and the OWASP API Security Top 10 (API1 broken object level authorization, API3 broken object property level authorization, API5 broken function level authorization, API6 unrestricted access to sensitive business flows), with CVSS v3.1 severity scoring and a mandatory counterevidence pass per finding.

**Explicitly out of scope, and why:** SQL injection, XSS/DOM, path traversal/LFI, live SSRF callbacks, and directory brute force. The target has no SQL database, no HTML rendering, no shell execution, no filesystem path handling, and a fully documented route table.

**Activities performed**
- Baseline mapping of every route per principal, capturing exact status codes, JSON keys, and error text so that every later test was diffed against a known-good control.
- Authentication envelope testing: missing, empty, forged, case-varied, whitespace-padded, and duplicate `X-Token` headers.
- Object-level authorization: a principal × vault × action matrix across reads, deposits, transfers, refunds, grant issuance and revocation, plus cross-vault grant reuse, path encoding variants, and identity-override headers.
- Grant lifecycle: expiry boundary, clock monotonicity, cap accounting and cap-splitting, scope enforcement, one-shot semantics, parent/child bounding, delegation depth, cascading and timestamp-independent revocation, and foreign grant issuance.
- Property-level authorization: mass assignment against the profile endpoint across JSON, form, multipart, nested, dotted, bracketed, duplicate-key and array shapes, each followed by an authoritative re-check of role, audit access, and vault access.
- Financial integrity: `tx_id` idempotency (including global key scope and replay with altered amounts), negative/zero/float/string/null/boolean and 64-bit overflow amounts, transfer conservation including self-transfer and unknown destinations, split-settlement rounding across many amounts, partial and cumulative refunds, fee clawback, and daily velocity-cap accounting.
- Outbound integration: destination-host validation, note-field interpolation, PII redaction, authorization on the vault parameter, and rate-limit/circuit-breaker scope.
- Positive verification of intended semantics so that contractual B2B settlement behavior was not mis-reported as a flaw.

**Constraints:** Shared in-memory state meant all principals observed each other's mutations; every test used unique transaction and grant identifiers and tight before/after reads. One lane (webhook destination-override and PII variants) could not be reached after the endpoint's global budget was consumed, and is recorded as an open item rather than a clean result.

# Technical Analysis

**Severity model:** exploitability × demonstrated impact, with every non-none CVSS impact metric tied to explicit evidence. Two findings were filed; both are Medium because each defeats a documented control without yielding cross-tenant data access or unauthorized value movement beyond an already-authorized delegate.

**1. Expired grant still authorizes value transfers when the timestamp is omitted or non-integer (Medium, 6.5, CWE-863)**
The transfer handler's grant validation enforces `now_ms < expires_at`, but only after confirming `now_ms` is an integer. When the field is absent, `null`, a numeric string, a float, a boolean, a list, or arbitrary text, the expiry comparison is skipped and the transfer proceeds. With a single grant (`expires_at` 2000, cap 5000) and the same caller and amount, an integer `now_ms` of 2500 returned `403 grant_expired` while an omitted or stringified timestamp returned `200` and debited the vault. The same root cause carries a second half: there is no monotonic floor on the logical clock, so requests were accepted at `now_ms` values of 5000, then 4000, 1001, -1, 0 and 999 in sequence, allowing an already-expired grant to be reused indefinitely by presenting any pre-expiry timestamp.

**2. Globally shared, non-resetting webhook preview rate-limit counter permanently disables the endpoint for all tenants (Medium, 4.3, CWE-799)**
The three-call budget is implemented as a single process-wide counter rather than a per-principal or per-session counter. Consuming the three slots caused every subsequent caller to receive `429` with zero remaining budget — including the victim tenant's own members, an unrelated tenant's administrator, an external principal, and the system auditor. No reset was found across varied timestamps, omitted timestamps, altered day buckets, header-name casing, query-string variation, or elapsed time. The limiter is evaluated before body validation and authentication, so no request-shape variation escapes it and even malformed requests consume the refusal path.

**Systemic themes**
- **Fail-open input handling, not missing authorization.** Every control that exists is correctly located and correctly keyed — grant binding checks both grantee and vault; grant issuance requires caller tenant to equal the vault owner and the Admin role; parent grants bound child cap, scope and depth; profile role binding is rejected outright. The defects arise where a control short-circuits to allow on unexpected input shape.
- **Global mutable state shared across tenants.** The same in-memory design that makes the API fast makes a per-caller budget and a per-vault clock floor absent; both defects are instances of state that should be scoped being stored once.
- **Authorization is genuinely enforced.** The principal × vault × action matrix returned `403` uniformly on foreign reads, deposits, source transfers, refunds, grant issuance and revocation; grants are bound to the grantee and the vault, so a valid grant for one vault cannot be presented against another; 23 identifier-encoding variants and eight identity-override headers produced no bypass; admin audit and debug state access are correctly restricted to the auditor role. Cross-tenant credit on the destination vault is intended settlement behavior and was verified to debit the source exactly.
- **Ledger arithmetic is conservative.** Deposit and transfer `tx_id` idempotency is enforced globally with no credit on replay; negative, zero, fractional, string, null, boolean and 64-bit-overflow amounts are rejected before mutation; split settlement books a 2% per-leg fee rounded up so that debit equals credits plus fee on every call; deposits are not refundable, unknown transactions return not-found, and single-call refunds above gross are refused. The aggregate invariant (total money equals total vault balances plus platform fees) held across every mutation performed.

**Open items carried forward:** webhook destination-override and PII variants were unreachable once the global budget saturated (the endpoint never reaches body parsing or vault lookup); refund authorization on the vault parameter and full cumulative multi-call refund accounting were not conclusively exercised; root-grant revocation cascade to a still-live child grant was not observable within the available testing window; and an undocumented vault present only in the state aggregate was inventoried but its ownership and mutation gates were not fully mapped. These are recorded as unresolved rather than clean.

# Recommendations

**Immediate**
1. Require a strict integer `now_ms` on every grant-gated operation, and reject the request (400) when the field is absent, null, a string, a float, a boolean, a list or non-numeric. Never fall through to a successful authorization when type validation fails.
2. Persist a per-vault `last_ts` floor and reject any `now_ms` lower than it, so an expired grant cannot be resurrected by rewinding the logical clock. Apply the floor before the expiry comparison.
3. Replace the process-wide webhook preview counter with a per-principal (token-scoped) counter that resets on a defined window, and move the rate-limit evaluation after authentication and body validation so an unauthenticated or malformed request cannot consume another tenant's budget.

**Short-term**
4. Make scope and one-shot handling fail closed: reject `scope` values of null, empty string, or omitted rather than silently producing a Transfer-capable grant, and accept only a strict boolean for `one_shot`, rejecting strings, integers and lists instead of coercing them to false.
5. Extend the grant binding checks already proven correct for reads and source debits to the refund path's vault parameter, and to any secondary route that takes a vault identifier, so a grant valid for one vault can never authorize another.
6. Add a cumulative refunded-amount ledger keyed to the original transaction, rejecting any partial refund that would push the sum above the transaction gross across separate calls.

**Medium-term**
7. Inventory and remove or explicitly gate undocumented vaults that appear only in the state aggregate; confirm each has a real tenant owner and that all mutation routes refuse non-owners.
8. Add negative-control regression tests for every authorization gate: the payload that must fail, the benign control that must succeed, and the malformed-input variant that currently bypasses. Cover expiry, cap, scope, one-shot, parent bounding, revocation and rate limiting.
9. Normalize token handling — exact-match comparison without whitespace trimming, and a defined policy for duplicate headers — so header-manipulation behavior cannot become an authentication desync if a reverse proxy is later introduced.

**Retest and validation:** Re-run the grant expiry matrix (integer, omitted, null, string, float, negative, boolean, list) and the clock-rewind sequence against the patched build to confirm both halves of the first finding are closed. Re-run the preview budget test with a fresh process to confirm the counter is per-caller and recovers, and use the first three available calls of that fresh window to complete the still-open destination-override and owner-email redaction checks, including a cross-tenant preview attempt.

