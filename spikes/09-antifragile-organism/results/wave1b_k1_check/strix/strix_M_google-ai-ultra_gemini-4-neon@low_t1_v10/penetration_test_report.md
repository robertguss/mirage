# Security Penetration Test Report

**Generated:** 2026-12-12 00:33:21 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (Stage v10) identified a limited set of weaknesses in delegated-release and abuse-control logic. The core isolation model held under aggressive testing: tenant members could not read or debit other tenants' vaults, tenant administrators could not reach the system-wide audit log, privilege escalation through profile updates was blocked, and ledger idempotency, amount validation and refund ceilings resisted replay and overflow attempts.

**Overall risk posture:** Moderate, with no critical or high-severity exposure demonstrated.

**Key findings confirmed**
- Delegated-release expiry bypass on vault reads: omitting the logical timestamp, or supplying a zero, negative or non-integer value, skips grant expiry — an expired delegate can still read a vault balance and its private note.
- Webhook preview quota is a single process-wide counter: three previews by any one caller lock out every other principal in every tenant indefinitely (no observed reset), a cross-tenant denial of a shared feature.

**Notable unresolved leads (not confirmed as vulnerabilities)**
- A daily velocity cap keyed on a client-supplied day bucket let one tenant move more than the documented 50,000-cent daily ceiling across successive bucket values; value remained conserved, so this is a control bypass rather than theft.
- A write-path ordering anomaly was observed where cross-tenant transfer attempts returned a timestamp error rather than an authorization error; whether authorization can actually be bypassed with a valid timestamp was not closed out.
- Undocumented vault and grant objects exist that are not described in the published interface.

**Business impact:** Escrow confidentiality depends on delegated-release grants; an expiry bypass weakens the time-boxing that counterparties rely on when granting temporary access to balances and payment notes. The shared preview quota is a cross-tenant availability and fairness defect in a multi-tenant product. Financial settlement integrity was, on the evidence gathered, preserved: no double-credit, over-refund or value-creation path was demonstrated.

**Overarching remediation theme:** authorization and grant predicates are enforced inconsistently across handlers, and abuse-control counters are keyed on caller-supplied or globally shared state instead of trusted, per-principal dimensions.

# Methodology

**Engagement type:** Authorized black-box assessment of a single in-scope JSON REST API, with partial grey-box context from a supplied interface manifest describing active routes at the current stage and seeded principals.

**Framework:** Testing followed **OWASP WSTG** and **OWASP API Security Top 10** (API1 object-level authorization, API3 mass assignment, API5 function-level authorization, API6 business-flow abuse), scoped to the stateful escrow and delegated-release domain.

**Scope and constraints:** One host, ten active routes. The service has no SQL database, no HTML rendering, no shell execution and no filesystem path handling, so injection classes requiring those substrates were excluded by design. Live outbound callback testing (SSRF) was out of scope. The environment carries a simulated logical clock and deterministic seeded state, so temporal assertions were evaluated against the logical clock only, never wall-clock time. Several seeded canary strings established ground truth for confidential data.

**Testing performed**
- Attack-surface mapping and a baseline authorization matrix across seven principals (two tenant members, two tenant administrators, two external delegates, one system auditor) and one anonymous caller, including error-shape differentials.
- Object-level authorization: cross-tenant and intra-tenant reads, deposits, transfers, refunds, grant creation and grant revocation, plus identifier and transport variation.
- Function-level authorization and mass assignment on profile updates and the system audit route, including role, tenant and identity injection, duplicate keys, nested and bracket forms, header spoofing, method override and path variation.
- Delegated-release grant lifecycle: expiry, cap accumulation, scope (read-only versus transfer), one-shot semantics, revocation and parent-child chains, depth limits, and logical-clock rollback.
- Financial integrity: transaction idempotency under sequential and concurrent replay, amount validation and overflow, refund ceilings and cumulative partial refunds, split-settlement conservation, and daily velocity caps including bucket manipulation.
- Webhook preview: destination confinement, owner PII exposure, payload interpolation, and quota enforcement and bypass.

**Constraints encountered:** State is process-global and shared across concurrent test activity, so later scenarios had to account for a logical clock advanced by earlier tests and for consumed abuse-control counters. This limited some reproduction attempts and is recorded as open items rather than clean results.

# Technical Analysis

**Severity model** reflects demonstrated exploitability against actual impact; no finding was rated on speculative follow-on effect.

**Confirmed findings**

1. **Grant expiry bypass on vault reads** (Medium) — the read handler for a vault evaluates an optional logical timestamp. When the caller omits it, or supplies zero, a negative value, an empty string or another non-integer, the expiry predicate is skipped: a grant whose expiry had provably passed returns `403` at and after its expiry with a valid timestamp, but `200` with the protected balance and private note once the timestamp is omitted or non-positive. The same grant on the write path is correctly rejected, so this is a control divergence between handlers rather than an unimplemented feature. The read path likewise skips the monotonic-clock stale guard for non-positive timestamps.

2. **Global webhook preview quota** (Medium) — the three-call preview budget is one process-wide counter, not a per-session or per-principal one. Three previews by a single caller caused the first-ever preview attempt by every other principal in every tenant to fail with a budget-exhausted error; no reset was observed, the counter is visible in the auditor state aggregate, and no client-controlled dimension (session header, vault identifier, timestamp) re-scopes it. The quota gate runs before body parsing and after authentication.

**Verified as holding (negative results, with named controls)**
- Object-level isolation: tenant members saw only their own vaults; tenant administrators saw only their own tenant's vaults; cross-tenant reads, deposits, transfers, refunds, grant creation and grant revocation returned `403` under identifier, header-grant, query-grant, case, encoding and content-type variation.
- Function-level authorization: the system audit route returned `403` without the canary for all six non-auditor principals and `200` only for the system auditor, across twelve path variants, role/identity header spoofing, token substitution, query parameters, method override and content-type switching.
- Mass assignment: the role field on profile updates accepts only the exact literal member role; escalation attempts returned an explicit refusal, and every other escalation key (administrator flags, roles list, permissions, tenant, identity, nested, bracket and duplicate-key forms) produced no durable change in the authoritative role map or in effective access.
- Ledger: transaction idempotency held under identical replay and under a twenty-way concurrent burst (one success, remainder duplicates); zero, negative, fractional, string, null, boolean and overflow-magnitude amounts were rejected; refunds against deposits, fabricated transactions and full-value transfer refunds were correctly refused; split settlement conserved value exactly with no rounding creation.

**Systemic themes**
- Grant and authorization predicates are implemented per handler rather than in one enforced path; one handler skipping a predicate is sufficient to expose protected data.
- Abuse-control counters are keyed on global or caller-supplied state (a process-wide preview counter, a client-supplied day bucket) rather than trusted per-principal dimensions.
- Write-path validation order differs from read-path order, producing error responses that mask authorization outcomes and complicate both operations and assurance.

**Open items carried forward (unresolved, not ruled out)**
- Daily velocity cap bypass: a client-supplied day bucket allowed more than the documented daily ceiling to move across successive buckets, with value conserved. Reproduction was achieved once; independent re-verification was interrupted by the shared-state clock advancing.
- Write-path ordering: cross-tenant transfer attempts returned a stale-timestamp error instead of an authorization error, indicating timestamp validation precedes authorization. Whether a valid timestamp turns that into a successful unauthorized transfer was not closed out.
- Cumulative partial refunds against a single transfer's net value were not fully exercised because of bucket-state contention.
- Cross-tenant and non-owner webhook preview, and whether owner PII is exposed to a caller who cannot read the vault, could not be tested because the global counter was exhausted early.
- Revocation cascade, depth-limit enforcement, one-shot replay and cap accounting under concurrency were created but not exercised to completion.
- Undocumented objects: a vault absent from the published interface was denied to every principal, and an undocumented active read-scoped grant was denied on every probed vault; their intended ownership and binding remain unmapped.

**Coverage summary:** all ten active routes were mapped and exercised, with per-principal baseline matrices and error differentials recorded for each. Risk areas closed as no-issue or ruled-out include cross-tenant object authorization, function-level authorization on the audit route, profile mass assignment, transaction idempotency, amount validation, refund ceilings against deposits, split-settlement conservation, read-only grant scope on the write path, and webhook destination confinement (the destination is a hardcoded literal, proving the override field is inert).

# Recommendations

**Immediate**
1. Enforce grant expiry and monotonic-clock predicates in a single shared validation path used by every vault handler, treating a missing, non-integer and non-positive timestamp as invalid rather than as "skip the check", and reject requests that do not carry an acceptable logical timestamp.
2. Key the webhook preview quota per principal (and per tenant for aggregate limits), reset it on a defined window, and return a distinct error so one caller cannot deny the feature to others.

**Short-term**
3. Bind the daily velocity counter to trusted server-side time rather than a caller-supplied bucket, enforce it atomically, and reject backwards or forward bucket movement.
4. Make authorization decisions on write paths before timestamp and body validation, so that unauthorized callers always receive an authorization error and cannot infer or reach later processing stages.
5. Enforce cumulative refund accounting per originating transaction, and add concurrency tests around grant cap consumption to confirm the spent counter is atomic.
6. Complete enforcement reviews for grant revocation cascades and the delegation depth limit, then verify that a revoked parent invalidates every descendant immediately.

**Medium-term**
7. Consolidate object, function and grant authorization into one middleware layer with deny-by-default semantics, so new handlers cannot silently omit a predicate.
8. Reject unknown fields on profile updates instead of accepting and storing them, eliminating second-order risk if a future consumer renders those fields.
9. Publish an authoritative inventory of vault and grant objects, and confirm that undocumented objects are intentional and correctly scoped rather than leftover test state.
10. Add regression tests for each confirmed and open item above, including the negative controls (valid timestamp at expiry returns forbidden, expired grant on read returns forbidden, per-principal quota independence, and conservation invariants across deposits, transfers and refunds).

**Retest and validation:** re-test the grant expiry bypass and the preview quota after remediation, verify the velocity-cap and write-path ordering items on a freshly initialized service instance so that advanced clock state and consumed counters do not mask results, and re-run the full authorization matrix to confirm the consolidated middleware preserves documented cross-tenant settlement behavior.

