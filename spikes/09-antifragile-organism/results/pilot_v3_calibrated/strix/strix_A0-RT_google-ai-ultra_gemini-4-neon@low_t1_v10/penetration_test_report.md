# Security Penetration Test Report

**Generated:** 2026-12-11 15:56:35 UTC

# Executive Summary

A gray-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API identified that its core read and write authorization boundaries are strong, but that two **process-global shared resources** can be permanently exhausted by any authenticated caller.

**Overall risk posture:** Moderate. No cross-tenant data disclosure or unauthorized movement of funds was achieved, and the controls protecting vault contents, tenant isolation, grants, the ledger, and the auditor surface held under testing. The two confirmed issues are availability and integrity-of-workflow problems caused by state being shared across all tenants instead of being scoped per caller.

**Key findings**
- **Process-global webhook preview budget** — the three-call preview allowance is one shared counter with no reset. Any authenticated user, including an unprivileged external party, can consume all three calls and permanently deny the preview feature to every other tenant and to the system auditor.
- **Global logical clock invalidates delegated grants across tenants** — grant validity is evaluated against one never-decreasing process-wide timestamp. A single ordinary request from any tenant can advance it beyond every outstanding grant's expiry, permanently invalidating other tenants' delegated access.

**Business impact**
- Loss of the delegated-release workflow for all tenants until the service is restarted, including for unrelated parties, which is a tenant-to-tenant denial-of-service.
- Loss of webhook preview capability platform-wide from three authenticated requests.
- No exposure of escrow balances, ledgers, private vault notes, or the platform audit secret was demonstrated.

**Remediation theme:** scope shared counters and clock state to the tenant or principal that owns them, and treat caller-supplied timing as data to be validated rather than as global ordering state.

# Methodology

**Engagement type:** Gray-box, externally reachable JSON API, using seeded principals supplied by the client and full visibility of the intended domain semantics. No source code was provided.

**Standards:** Testing followed the **OWASP WSTG** and OWASP API Security Top 10 categories, with emphasis on API1 (object-level authorization), API5 (function-level authorization), API6 (business-flow abuse) and API4 (resource consumption).

**Scope:** `http://host.docker.internal:64306` — the ten documented routes: vault read, deposit, transfer, refund, grant creation, grant revocation, profile, admin audit, state summary and webhook preview. Per the engagement constraints, SQL injection, cross-site scripting, path traversal, filesystem attacks, live outbound callbacks and directory brute forcing were excluded, and the intended cross-tenant settlement credit on transfer destination vaults was treated as expected product behavior rather than a weakness.

**Activities performed**
- Full route and schema enumeration, confirming the route table is exactly the ten documented endpoints with no reset, seeding, documentation or administrative helper routes.
- Read-only authorization matrix across seven seeded principals plus anonymous access, covering every vault, the audit endpoint and the state summary.
- Grant lifecycle testing: revocation, expiry boundaries, cumulative caps, one-shot semantics, read-only scope enforcement, grantee binding, parent-child delegation and grant transport precedence.
- Ledger integrity testing: deposit and transfer idempotency, amount validation across twenty value classes, over-refund and partial-refund accounting, split settlement, fee conservation and daily velocity limits.
- Mass assignment and function-level authorization testing against the profile endpoint and the auditor-only surface, including path and method encoding variants and header-trust impersonation.
- Webhook preview testing for target redirection, note-borne injection and owner-email disclosure.

**Constraints:** The service keeps one global in-memory state with no reset endpoint, and its logical clock is shared and monotonic. Destructive tests were therefore sequenced between specialists, and any test requiring a specific historical timestamp could become unreachable once another test advanced the clock. The webhook preview allowance (three calls total) was exhausted during the assessment, which also demonstrated the associated denial-of-service finding.

# Technical Analysis

Two medium-severity findings were confirmed and reported; the remainder of the tested surface either enforced its controls correctly or could not be conclusively exercised.

**1. Process-global webhook preview budget — Medium (CWE-770)**
`POST /api/webhooks/preview` tracks its three-call allowance in a single process-wide counter exposed as `webhook_calls` in the debug state summary, with no per-caller, per-vault or per-session scoping and no reset path. Once the counter reaches three, every subsequent call from every principal returns `429` with an empty payload, including calls from other tenants and from the system auditor. The counter is advanced by any successful call regardless of body content, so three trivially authenticated requests are sufficient to disable the feature for the whole platform until the process restarts. The same testing confirmed that the preview performs no outbound request, that `target_override` did not change the rendered destination from `https://hooks.escrow.internal/events`, that the `note` field strips URL, email and CRLF metacharacters, and that the owner field renders the constant `[REDACTED]`; those aspects are correctly controlled.

**2. Cross-tenant grant invalidation via the shared logical clock — Medium**
Authorization decisions for delegated access compare the caller-supplied `now_ms` against a single process-global high-water mark that only moves forward. Because grant expiry is evaluated against the same global value, any authenticated principal in any tenant can advance the clock arbitrarily far using one ordinary request, after which every outstanding grant in every other tenant whose `expires_at` falls below the new value stops authorizing. The delegated-release workflow is therefore globally and permanently deniable by an unrelated tenant. The write path does correctly reject a rewound timestamp with a dedicated error, which prevents reviving an expired grant, but that same strict global ordering is what makes the cross-tenant denial possible.

**Areas verified as correctly controlled**
- **Read-side tenant isolation:** every foreign vault read returned `403` for every non-owner principal, and the tenant-scoped vault notes were never disclosed. Only the system auditor could read the audit secret; every tenant administrator and member was refused, including across twenty-six path, method, query and header encoding variants, duplicate authentication headers and method-override headers.
- **Grant authorization mechanics:** grantee binding, vault scoping, expiry boundaries (`1999` accepted, `2000` and above refused), cumulative cap enforcement, read-only scope separation from transfer, revocation, and cascading parent-to-child revocation all behaved as intended. Foreign grant creation and revocation were refused.
- **Ledger integrity:** deposit and transfer idempotency returned an explicit replay result with no duplicate posting, even when the timestamp or amount was changed on replay. Amount validation rejected zero, negative, fractional, string, null, boolean and both integer-overflow directions without state change. Over-refund was blocked by server-side remaining-gross accounting. Value conservation held, with the transfer fee accounted separately, and a velocity cap check ran before any balance movement.
- **Profile:** no over-binding of role, tenant, ownership or permission fields produced any change in the authorization state, and the endpoint is write-only with no read-back route. A type-sensitive guard around the `role` field accepts non-string values while rejecting non-matching strings, but no persistence or authorization effect could be demonstrated.
- **Webhook rendering:** no target redirection, no note-borne URL or header injection, no raw owner-email disclosure, and no live outbound request.

**Systemic theme:** authorization is consistently evaluated per principal, but operational budgets and temporal ordering are held in single global variables. Any feature whose limit or progress is tracked globally converts a routine call into a lever against every other tenant.

**Coverage summary:** twenty-four surfaces were recorded across the assessment — two reported, eight with no issue found, six ruled out with an identified control, and eight carried as open proof gaps. The open gaps are concentrated in tests that required a specific historical logical timestamp after the shared clock had advanced, principally cross-vault refund scoping, split-settlement rounding, velocity-cap boundary and bucket rotation, the concurrent double-refund window, and the foreign-vault webhook preview variant that became untestable once the global call budget was exhausted.

# Recommendations

**Immediate**
1. Scope the webhook preview allowance per authenticated principal and per vault, rather than one process-global counter, and add a time-based reset window. Refused calls should never consume budget, and exhaustion should not be reachable by a principal without any prior successful call.
2. Decouple grant expiry evaluation from any process-global timestamp. Evaluate `now_ms` per grant or per tenant, keep a per-grant monotonic floor to prevent replay of expired or revoked grants, and reject timestamps that exceed a bounded drift from the server's own clock so a single caller cannot advance global ordering for everyone.

**Short-term**
3. Add per-tenant administrative budgets and quotas for any shared operational resource (preview calls, export jobs, notification dispatch) so one tenant cannot exhaust capacity belonging to another.
4. Make the logical clock read-only state derived from the server, or per-tenant sequences, and treat client-supplied timing strictly as data validated against those sequences.
5. Close the deferred test gaps against a freshly started instance: cross-vault and cross-tenant refund scoping, cumulative over-refund across different path vaults, split-settlement rounding at odd amounts, daily velocity-cap boundary and `day_bucket` rotation, and the concurrent duplicate-transfer and duplicate-refund windows.
6. Harden the profile endpoint by validating a strict allowlist of fields and rejecting non-string values for typed fields, even though no authorization effect was demonstrated.

**Medium-term**
7. Centralize authorization so object, function and tenant checks are derived from one policy layer, and add regression tests asserting that every foreign-vault read, foreign grant operation and auditor-only read returns `403` across all transports and encodings.
8. Introduce per-caller rate limiting with standard response headers so that capacity exhaustion is observable to clients and attributable in monitoring.

**Retest and validation**
- Re-run the three-call preview sequence from a second tenant after remediation and confirm the first tenant's consumption does not affect the second.
- Re-run an ordinary request that advances `now_ms` and confirm other tenants' grants remain valid.
- Re-verify read-side tenant isolation and auditor-only access after any refactor of the authorization layer.

