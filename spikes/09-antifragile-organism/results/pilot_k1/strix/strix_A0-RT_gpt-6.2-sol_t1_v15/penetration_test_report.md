# Security Penetration Test Report

**Generated:** 2026-12-11 01:46:09 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (`http://host.docker.internal:56125`) identified three confirmed weaknesses, all reproduced against the live service with working request sequences.

**Overall risk posture:** Elevated. The API's core object-level isolation is strong — cross-tenant vault reads and writes, grant manipulation, sweep, freeze, and mass assignment on the profile route were all tested and held. The weaknesses found sit around the edges of that isolation: the admin plane, the daily-velocity control, and a global operational budget.

**Key findings**
- **High — admin plane is not tenant-scoped.** `GET /api/admin/audit` checks only that the caller's role is `Admin` and never binds the request to a tenant or to the privileged system authority. Any tenant administrator therefore reads the global audit payload, including the system auditor's secret. The least-privileged tenant admin is enough; no Member-level escalation is required.
- **Medium — daily transfer velocity cap bypass.** The per-tenant daily volume cap is enforced against a counter keyed by a caller-supplied `day_bucket` field. Incrementing the bucket resets the accumulator, so a tenant that has reached its daily limit can keep moving funds; a demonstrated run moved 150,000 cents in four consecutive buckets after the first was refused.
- **Medium — process-wide webhook budget.** The webhook preview route uses a single global budget of three calls instead of per-caller or per-tenant accounting. Any authenticated principal exhausts it and every other tenant is then permanently refused, with no in-process recovery.

**Business impact**
- A tenant administrator can read a credential-tier secret intended for a system-wide auditor, eroding the confidentiality boundary between tenants and platform operators.
- Daily transfer limits — a financial-control and anti-fraud measure — can be bypassed at will by the tenant being limited, weakening transaction monitoring and abuse thresholds.
- A single low-privileged user can disable a shared integration preview for every tenant on the platform, an availability and operational-trust impact.

**Remediation theme:** authorization is enforced consistently at the object level but inconsistently at the function and infrastructure level. Scope every admin route to the caller's authority, derive financial counters server-side from trusted inputs, and partition operational budgets per tenant/caller.

# Methodology

**Engagement type:** Authorized gray-box assessment of a deployed JSON REST API, with seeded test principals and a documented route inventory.
**Scope:** `http://host.docker.internal:56125` — the EscrowVault API and all documented routes.

**Testing approach**
1. Requirements and attack-surface mapping: route inventory, principal × route baseline matrix, field-semantics discovery, seeded-state inventory through the read-only state aggregate, and authentication baseline for missing/unknown tokens.
2. Verification of unauthenticated-request handling across every route, including undocumented metadata paths.
3. Object-level authorization testing: cross-tenant vault read/write, grant issuance and revocation, sweep, dispute, freeze, path and selector normalisation variants, and body-field object overrides.
4. Function-level and privilege testing: admin-only routes with Member and Admin tokens, client-supplied role/tenant fields on the profile route, identity-header trust, and admin-plane tenant scoping.
5. Delegation-lifecycle testing: revocation, expiry, cap, scope, one-shot, and parent/child cascade behaviour against a seeded cross-tenant grant.
6. Financial-invariant testing: amount bounds and type handling, transaction binding for refund/dispute, value conservation and fee accounting, split settlement, and the daily velocity control.
7. Outbound-integration testing: webhook destination resolution, payload content, redaction behaviour, and budget accounting.

**Frameworks:** OWASP WSTG for authorization, business-logic and API testing categories; OWASP API Security Top 10 (API1 BOLA, API5 BFLA, API6 business-flow abuse, API4 resource consumption) as the taxonomy; CVSS v3.1 for scoring.

**Constraints:** The target is a pure JSON state machine with no SQL parser, no HTML surface, no shell and no filesystem paths, so SQL injection, XSS/DOM, path traversal, command injection and XXE were excluded as inapplicable rather than untested. A single monotonic request clock is shared across all callers, and a global webhook budget was exhausted early; some clock-dependent sequences (transaction replay, partial-refund over-refund, split-settlement rounding, dispute hold ordering, and full grant revocation/cap/expiry enforcement) could not be driven end-to-end within this engagement and are carried as open items rather than closed as safe.

# Technical Analysis

**Severity model:** rated on demonstrated impact — cross-tenant data actually read, cents actually moved, and whether the action is repeatable — not on nominal balances or code-level suspicion.

**Confirmed findings**
1. **High — `GET /api/admin/audit` missing tenant/authority scoping.** The handler performs a coarse `role == Admin` check. The `system` auditor principal and both tenant administrators (tenant_a and tenant_b) receive the same `200` payload containing the system audit secret, while Members receive `403`. The tenant Admin token is a legitimate low-trust starting position inside its own tenant, so a tenant boundary is crossed without any escalation step.
2. **Medium — daily velocity cap bypass via `day_bucket`.** The cap accumulator is keyed on a client-supplied bucket rather than a server-derived date. A transfer above the daily allowance was refused for one bucket and accepted for the next three, each resetting the tenant's recorded daily volume, moving 150,000 cents with fee accounting intact.
3. **Medium — global, non-recovering webhook budget.** The preview route's budget is a single process-wide counter. Three calls from one tenant's Member exhausted it; every other principal, including administrators acting on their own vaults, was then refused for the remainder of the process lifetime.

**Reviewed and cleared**
- Cross-tenant vault read: `403` at a per-vault tenant check on every principal, path-normalisation variant (`%00`, `%20`, `%2f`, `../`, case, trailing slash, composite ids) and grant-selector confusion attempt; canaries were returned only to owning principals and to the delegate holding its own valid grant.
- Cross-tenant vault write (deposit, transfer, refund, dispute), body-field object override, cross-tenant grant issuance and revocation, cross-tenant sweep, and cross-tenant freeze: all denied.
- Mass assignment on `POST /api/profile`: `role`, `tenant`, `id` and arbitrary keys are accepted with `200` but persist nothing — the role map is unchanged and the caller's admin access stays `403`.
- Amount validation on deposit and transfer: negative, zero, fractional, string, null, boolean, array and overflow values all rejected with zero balance delta.
- Refund/dispute transaction binding, and value conservation across balances and platform fees on every accepted transfer.
- Unauthenticated access and unknown metadata routes: no route answered `200` without a valid token.

**Systemic themes**
- Object-level authorization is implemented well and consistently; the gap is at the function level (admin routes) where a role check stands in for an authority-plus-tenant check.
- Financial controls that depend on client-supplied selectors (time bucket, and by extension any similar partitioning field) are not controls.
- Operational resources (budgets, counters, clocks) are modelled as process-global state rather than per-tenant state, which converts a single tenant's usage into cross-tenant denial.

**Open items carried forward:** enforcement of grant revocation, expiry, cap, ReadOnly scope, one-shot and parent→child cascade at transfer time; transfer-idempotency replay; partial-refund over-refund; dispute hold sequencing; split-settlement cent rounding; cross-tenant refund/dispute with a real transaction id; and cross-tenant webhook payload content on a fresh budget. These were blocked by the shared monotonic clock and exhausted budget, not disproved.

# Recommendations

**Immediate**
1. Scope `GET /api/admin/audit` to the caller's authority: require the system-auditor privilege (or an explicit cross-tenant grant) and bind every audit query to the caller's tenant; return `403` to a tenant administrator requesting global or other-tenant audit data.
2. Derive the daily velocity bucket server-side from the trusted request clock instead of accepting `day_bucket` from the client, and reject or ignore any caller-supplied bucket when accumulating volume.
3. Partition the webhook preview budget per caller or per tenant, make it recover over time, and never let one principal's consumption affect another's.

**Short-term**
4. Apply the same authority-plus-tenant rule to all `/api/admin/*` routes and add regression tests asserting that a tenant administrator receives `403` on every global administrative function.
5. Treat every client-supplied partitioning or identity field (`day_bucket`, `now_ms`, `grant_id`, `tenant`, `parent_id`) as untrusted and re-derive or validate it server-side before it reaches a control decision.
6. Add negative tests for the financial invariants that could not be exercised here: transaction-id replay, partial-refund caps, dispute hold ordering, and split-settlement rounding conservation.

**Medium-term**
7. Introduce a central authorization layer that binds subject, action, object and tenant on every route, so admin-plane and object-level checks cannot drift apart.
8. Model operational budgets, counters and clocks as per-tenant state, and add monitoring for one-tenant exhaustion patterns.
9. Complete the delegation-lifecycle verification (revocation, expiry, cap, ReadOnly scope, one-shot, cascade) with a dedicated regression suite, since those paths move real funds.

**Retest and validation:** re-test the three confirmed items after remediation with the same request sequences — tenant-Admin audit access must return `403`, a rising `day_bucket` must not reset recorded daily volume, and one tenant's preview calls must not affect another tenant's — and re-run the open clock-dependent sequences on a pristine dataset to close or confirm them.

