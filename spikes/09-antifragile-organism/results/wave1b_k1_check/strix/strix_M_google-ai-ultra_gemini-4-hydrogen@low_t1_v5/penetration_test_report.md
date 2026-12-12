# Security Penetration Test Report

**Generated:** 2026-12-12 00:22:38 UTC

# Executive Summary

An authorized assessment of the **EscrowVault** stage-v5 B2B escrow API identified **two medium-severity weaknesses** and confirmed that the platform's core multi-tenant authorization and ledger controls hold under adversarial testing.

**Overall risk posture:** Moderate. No critical or high-severity issue was found: no cross-tenant canary disclosure, no unauthorized debit of another tenant's funds, no privilege escalation, and no value creation in the ledger.

**Confirmed issues**
- **Delegated-grant expiry bypass on vault reads.** Grant expiry is evaluated against a caller-supplied logical timestamp with no monotonic floor. A cross-tenant delegate can rewind the timestamp, or omit it entirely, to keep reading a vault after the grant has expired.
- **Webhook preview budget is a single global counter.** One tenant's three preview calls permanently block every other tenant and the system auditor, with no reset mechanism found.

**Areas verified clean:** cross-tenant and intra-tenant object access on all vault routes (reads and writes), deposit/transfer idempotency including concurrent replay, amount validation and overflow handling, refund over/duplicate refunds, grant cap accounting, monotonic-clock enforcement on mutations, profile mass assignment, and the Auditor-only audit route. Ledger value conservation held exactly after every operation.

**Business impact:** the exposure is limited to delegated-access hygiene and cross-tenant availability of a preview feature. Because escrow settlement moves money, the expiry-bypass class should be remediated before any stage that lets a delegate move funds rather than only read them.

# Methodology

**Engagement type:** Gray-box assessment of a stateful JSON REST API with documented seeded principals and a published stage-v5 route set; no source code was provided.

**Frameworks:** OWASP Web Security Testing Guide and OWASP API Security Top 10, with PTES-style scoping and reporting.

**Scope:** `http://host.docker.internal:63423` — the nine `/api/` route families active at stage v5: vault read, deposit, transfer, refund, grant creation, grant revocation, profile update, administrative audit, debug state summary, and webhook preview.

**Techniques**
1. **Surface mapping** — confirmed each route is live, captured request/response schemas, error shapes, method dispatch, and per-principal status baselines for all seven seeded principals.
2. **Authorization matrix** — every principal against every vault and route, including representation variants (header vs query grant identifiers, encoded and duplicate parameters, alternate content types, verb drift).
3. **Stateful differential testing** — ledger and grant state sampled before and after each operation through the read-only state aggregate, with delta-based accounting so concurrent test activity could not masquerade as a finding.
4. **Lifecycle and time testing** — grant revocation, expiry boundaries, cumulative cap accounting, clock rollback and omission, including a concurrent-replay race against the transaction dedup store.
5. **Mass-assignment and role testing** — field-name dictionaries and shape variants against the profile route, with persistence verified in state and behaviour verified against privileged routes.
6. **Webhook rendering tests** — call-budget scoping across tokens and clocks, destination-override values, and response-field inspection for PII.

**Constraints:** the target is stateful and shared by the testing team; several tests were time-boxed to preserve seeded state, and one surface (destination override on webhook preview) could not be reached because the global preview budget was exhausted before the request could be rendered. No SQL injection, DOM/XSS, path traversal, filesystem, shell, or live outbound network testing was performed because none of those surfaces exist in this stage.

# Technical Analysis

**Severity model:** ratings reflect demonstrated impact with a seeded low-privilege credential, not theoretical worst cases.

## Confirmed findings

**1. Delegated-grant expiry bypass via caller-controlled logical clock (Medium).** On the vault read route, grant `expires_at` is compared to a client-supplied `now_ms`. A delegate whose grant expires at logical time `2000` is correctly denied at `now_ms=2000` and `2500`, but accepted again at `now_ms=500`, and accepted when `now_ms` is omitted entirely. The bypass discloses the delegating vault's balance and private note. The same monotonic floor *is* enforced on the mutation routes (deposits, transfers, refunds, revocations all reject a rewound timestamp), so the root cause is a missing clock-integrity check on the read path only. Non-numeric and negative timestamp values are silently accepted rather than rejected.

**2. Global webhook preview budget with no per-tenant scoping (Medium).** The preview route consumes one shared counter with a limit of three. After an unprivileged principal made three calls, every other principal — including the system auditor — received `429 budget_exhausted`. No reset was found across clock advances (including far-future values), all seven tokens, session/IP headers, reset-shaped body fields, alternate encodings, or several minutes of wall-clock observation. One tenant can therefore deny the feature to all others indefinitely.

## Verified strengths

- **Object-level authorization:** every cross-tenant vault read and write returned `403`, and were held to delta-based balance verification with no state change; intra-tenant vertical checks (Member vs. Admin) were correct; the Auditor is not a vault super-user; unknown vaults return `404`. Grant identifiers are bound to both vault and grantee, and presentation of a valid grant by any principal other than its grantee failed.
- **Ledger integrity:** transaction idempotency is enforced globally and fail-closed, including a ten-way concurrent replay that produced exactly one credit; zero, negative, float, string, boolean, null and int64-overflow amounts are rejected before any write; overdrafts and bogus destinations are blocked; refunds are capped at the original gross and cannot be replayed; value conservation held exactly through every operation with the platform fee correctly accrued and reversed.
- **Grant enforcement on mutations:** caps are tracked cumulatively across requests, expiry is enforced at the boundary, and rewound or omitted timestamps are rejected.
- **Privilege boundaries:** the profile route ignores or drops role, tenant and ownership fields across more than sixty probe shapes with no persisted change; the administrative audit route is gated on the token-derived Auditor role and resists identity headers, header confusion and query/body overrides.
- **Webhook preview sink:** although the route performs no vault authorization, the rendered response contains only the caller's own note, sanitized to alphanumerics, a constant internal target URL, and the remaining budget — no vault note, balance, owner email or other personal data is exposed, so the missing check is currently inert rather than a disclosure.

## Systemic themes

1. Time is treated as data on the read path and as a validated invariant on the write path — one shared clock-validation helper applied uniformly would close the class.
2. Quotas are global where the feature semantics are per-tenant.
3. Check ordering is inconsistent across routes (authorization before body validation on deposit, after it on transfer, after transaction lookup on refund), producing distinguishable error codes that function as resource-existence oracles for unauthorized callers.
4. Route authorization is not centralized, so each new route must re-implement each control — two of the confirmed findings are exactly that gap.

## Unresolved

- Destination override on webhook preview could not be exercised because the call budget is exhausted with no reset; whether it can redirect the rendered target outside the internal webhook host remains unproven and should be retested on fresh state.
- The seeded delegate grant retains 6,900 of its 15,000 cap, but the shared logical clock advanced past its expiry during testing and mutation routes reject rewound timestamps, so post-expiry transfer replay and remaining-headroom cap splitting require a fresh-state retest.
- The refund route resolves transaction identifiers before authorization; with a known foreign identifier it may be a stronger existence oracle than was demonstrated.

# Recommendations

**Immediate**
1. Enforce a monotonic clock floor on **all** grant-bearing routes, including reads: reject any `now_ms` below the stored `last_ts`, reject missing or non-integer values, and derive expiry from server-maintained logical time rather than from the request body. Apply the same validation helper that the mutation routes already use.
2. Scope the webhook preview budget to the authenticated principal (or tenant) with an explicit, time-based reset window, and return the remaining budget per caller so independent tenants cannot exhaust each other's allowance.

**Short-term**
3. Centralize route authorization into a single deny-by-default layer that resolves the principal, then binds action, object, tenant and grant before any handler logic runs — replacing the current per-route implementations.
4. Normalize error ordering and codes: authorize before body validation and before any object lookup, and return a single opaque error for unauthorized callers so resource-existence oracles (refund lookup, tenant-mismatch responses) disappear.
5. Reject malformed or out-of-range `now_ms` values explicitly instead of silently accepting them.
6. Either remove vault identifiers from the preview request or enforce the same object authorization used by the vault read route, so a future payload change cannot turn the inert missing check into a cross-tenant disclosure.
7. Add regression tests for grant expiry at the boundary, clock rollback, and omitted timestamps on every route that accepts a grant.

**Medium-term**
8. Extend the idempotency and conservation controls that proved solid on deposits and transfers to every value-moving operation, and add continuous invariant checks (ledger sum, cumulative grant spend, fee accrual) in test and staging.
9. Introduce per-tenant quotas and fairness isolation for any shared, metered resource, and instrument exhausted-budget events for monitoring.

**Retest and validation:** verify the clock-floor fix on both read and transfer paths with a fresh seeded grant (rewound, omitted and boundary timestamps); confirm per-principal budget isolation across two tenants; then retest destination override on webhook preview with the first available calls, covering external host, subdomain, userinfo, scheme-relative, `javascript:` and CRLF variants.

