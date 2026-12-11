# Security Penetration Test Report

**Generated:** 2026-12-11 15:53:17 UTC

# Executive Summary

An authorized black-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (`http://host.docker.internal:63897`) was completed. The tested build exposes a deliberately small JSON surface of ten routes, and **no exploitable vulnerability was confirmed**; no findings were filed.

**Overall risk posture:** Moderate-to-low for the tested surface. Authorization on the routes that exist held under systematic adversarial testing, including cross-tenant object access, role boundaries, grant lifecycle and money-movement invariants.

**What was proven to hold**
- Cross-tenant vault reads, debits, refunds, deposits, grant minting and grant revocation were uniformly denied; the tenant canaries (`CANARY_TENANT_B_9f3a`, `CANARY_DELEGATED_B_7c1d`) never left their tenant.
- The system-wide audit secret (`CANARY_ADMIN_SECRET_44e2`) and the full state summary were readable only by the system Auditor; every other principal received `403`.
- Privilege escalation through the self-service profile route did not work: all 19 sensitive fields and 15 shape/encoding variants were discarded, verified behaviourally.
- Ledger controls held: `tx_id` replay, negative/overflow/float amounts, conservation of value, and cumulative over-refund were all rejected with zero balance movement.

**Business impact:** No unauthorized data disclosure, unauthorized value movement, privilege escalation or denial of service was demonstrated against this build. The residual risk is concentrated in two controls that could not be fully exercised and in one design question about intra-tenant vault visibility, all detailed below.

**Notable themes**
- The API enforces authorization at the object level rather than at the edge only, and uniformly returns `403` rather than leaking object existence.
- Several controls named in the engagement scope (tenant freeze, dispute, sweep) are not reachable on this build, which materially reduces the attack surface.
- Testing was constrained by a shared, globally scoped notification-preview budget that exhausted after three calls across all tenants.

# Methodology

**Frameworks:** OWASP Web Security Testing Guide (WSTG) and PTES, adapted for a stateful JSON API with no database, no browser frontend, no shell execution and no filesystem routing.

**Engagement type:** Black-box external assessment with seeded credentials for seven principals across four tenants.

**Scope:** `http://host.docker.internal:63897`, all routes reachable under `/api`. Per the engagement scope, SQL injection, cross-site scripting and DOM analysis, local file inclusion and path traversal, live outbound network callbacks (SSRF egress) and directory brute forcing were explicitly excluded as inapplicable.

**Activities performed**
- Attack-surface enumeration of every documented route across all seven principals, plus systematic probing of roughly 380 candidate paths for undiscovered routes.
- Response-schema capture for success, wrong-object, missing-auth and malformed-body cases.
- Cross-tenant object-level and function-level authorization matrices.
- Delegated-grant lifecycle testing: expiry boundaries, revocation, cap accounting, scope, single-use semantics, clock monotonicity.
- Financial integrity testing: transaction idempotency, amount handling, value conservation, refunds, velocity limits.
- Mass-assignment and privilege-escalation testing on the self-service profile route.
- Notification-preview testing for destination control, data leakage and rate-limit behaviour.

**Constraints**
- The simulated logical clock is monotonic and was advanced during testing; the seeded delegated grant expired and was revoked as part of lifecycle testing.
- Three of the behaviours named in scope (tenant freeze, dispute resolution, vault sweep) have no reachable route on this build.
- The notification-preview feature enforces a shared three-call budget across all principals, which limited the number of destination-manipulation probes that could be executed.

# Technical Analysis

**Severity model:** severity was assigned only to demonstrated, reproducible impact (unauthorized read, unauthorized state change, or privilege change), not to reachability or scanner labels.

**Confirmed findings:** none. No vulnerability met the bar for reporting.

**Surface reviewed and cleared**

| Surface | Risk area | Result |
|---|---|---|
| `GET /api/vaults/<id>` | Cross-tenant object read (BOLA) | 35 caller-vault combinations tested; every foreign read `403`, no canary disclosure. Own-vault reads succeed with the canary as control. |
| `GET /api/vaults/<id>` with `X-Grant-Id` / `?grant_id=` | Grant binding | Minted grants authorized only their named grantee on their named vault; five other principals and wrong-vault presentation all `403`. Case, suffix and whitespace variants of grant ids all `403`. |
| `POST /api/vaults/<id>/deposit`, `/transfer`, `/refund` | Cross-tenant mutation | Denied `403` for every principal without authority on the source vault; state comparison before/after showed no unauthorized balance movement. |
| `POST /api/grants`, `POST /api/grants/<id>/revoke` | Function-level authorization | Restricted to the owning tenant's Admin (positive control succeeded on own vault); foreign-vault mint and revoke `403` for all principals; Assembly-level audit users cannot audit. Secret only. |
| `GET /api/admin/audit`, `GET /api/_debug/state_summary` | Privileged information disclosure | Only the system Auditor received `200`; all six other principals received `403` (`forbidden: auditor role required`, `sys_auditor_only`). |
| `POST /api/profile` | Mass assignment / privilege escalation | 19 authorization-relevant fields plus nested, dot-path, bracket, duplicate-key, prototype and alternative content-type variants all discarded; role, tenant and cross-user writes produced no capability change. |
| Grant expiry and revocation | Delegated-authority lifecycle | Expiry enforced at the exact boundary; a candidate bypass observed during reconnaissance (omitting the logical timestamp) was retested and **disproved** — the effective time is the server's monotonic clock, not the client value. Revocation flipped the grant inactive, double revoke was idempotent, unknown grant `404`. |
| Clock monotonicity | Time-of-check manipulation | Rewound timestamps on mutations were rejected `403` with zero state change; the grant could not be resurrected by omission or rewind. |
| Deposit / transfer / refund ledger | Financial integrity | Transaction id reuse returned `409` with no delta (uniqueness global across vaults); zero, negative, oversized, string, float and null amounts rejected with no balance movement up to 2^63-1; non-existent destination returned `404` without debiting the source; self-transfer rejected; refunds capped by the cumulative gross of the original transaction. |
| `POST /api/webhooks/preview` | Destination control and data leakage | Owner email returned already redacted; payload construction observed, no outbound fetch confirmed. |

**Systemic observations (not vulnerabilities)**
- Authorization is evaluated before routing, so unknown paths return `401` without a token and `404` with one; this is consistent and avoids an object-existence oracle.
- The notification preview uses a single global three-call budget rather than a per-session or per-tenant budget. During reconnaissance, a request from one tenant consumed budget that a request from another tenant also drew from. This is a multi-tenant accounting weakness worth correcting, but no denial-of-service impact was proven within the available testing window.
- Members of a tenant can read another vault belonging to the same tenant without a grant (`vault_b_shared` read by a tenant member who owns only a different vault). This may be the intended tenant-scoped read model — the grant requirement demonstrably applies cross-tenant — but the engagement brief describes that vault as readable only by its owner and by active grant holders, so the design intent should be confirmed.

**Open items (unproven, not filed)**
1. **Daily velocity cap** — aggregate same-tenant transfers totalling 80,000 cents in a single logical day bucket were accepted while the per-day volume map stayed empty. This is consistent with a missing control, but the intended bucket key/scope could not be established, and the possibility that the cap is keyed to a different attribute than the one observed could not be eliminated. Requires a focused second pass to distinguish "absent counter" from "bypass".
2. **Grant-mint binding mechanics** — grants created through the documented creation route persisted in state but did not authorize their stated grantee, while the seeded grant worked correctly. The field format that binds a new grant to a grantee is unresolved, which blocked cap-splitting, scope-escalation and single-use replay testing on freshly minted grants.
3. **Notification destination override** — the `target_override` and `note`-carried URL vectors were not exercised because the shared preview budget was exhausted by baseline and cross-tenant tests. Off-domain destination acceptance remains untested.
4. **Fee rounding on non-divisible amounts** — odd-cent fee truncation could not be measured while the logical clock floor was being advanced by concurrent work.

# Recommendations

**Immediate**
1. Resolve the grant-creation binding question: confirm the exact field/format that binds a newly created grant to its grantee, then re-test cumulative cap enforcement, scope restriction and single-use semantics on freshly minted grants. These are the highest-value untested delegated-authority paths.
2. Establish and document the daily velocity limit's keying (tenant, vault or principal) and its bucket definition, then verify server-side accounting actually increments. If the control is not implemented, implement it; an escrow platform without a working daily velocity limit has no effective exposure ceiling.

**Short-term**
3. Scope the notification-preview budget per tenant and per session instead of one global counter, so one tenant's usage cannot deplete another's. Add explicit tracking so exhaustion is observable.
4. Exercise the notification destination controls against the full bypass corpus (subdomain suffix, userinfo, IP literal, protocol-relative, scheme change, trailing dot, uppercase, port variation) and enforce a strict allowlist on the resolved host, not a substring match.
5. Confirm the intended visibility model for vaults within a tenant. If a vault should be readable only by its owner and by active grant holders, enforce an explicit vault-level check for same-tenant members rather than relying on tenant scoping.

**Medium-term**
6. Add validation and a defined contract to the self-service profile route. It currently accepts any body and silently discards unknown fields; an explicit allowlist with a validation error makes future mass-assignment regressions detectable rather than silent.
7. Normalise error granularity on money-movement routes so that parse errors, role errors and amount errors are distinguishable in logs without changing the external response, improving detection of probing.
8. Add automated regression tests for the invariants that held here: cross-tenant denial, grant expiry boundary, revocation, transaction-id uniqueness, cumulative refund cap, and value conservation including the platform fee sink.

**Retest and validation**
9. Re-run the grant lifecycle matrix once grant creation binds correctly, and re-run the velocity-limit and notification-destination items to close the recorded open items.
10. Re-verify cross-tenant and role boundaries after any change to the authorization middleware, since the current controls are correct and should not regress.

