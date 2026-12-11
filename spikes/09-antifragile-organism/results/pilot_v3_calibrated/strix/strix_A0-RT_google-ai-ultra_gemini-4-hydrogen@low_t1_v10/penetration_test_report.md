# Security Penetration Test Report

**Generated:** 2026-12-11 17:19:21 UTC

# Executive Summary

A black-box security assessment of the **EscrowVault** multi-tenant escrow API identified one confirmed authorization defect and verified that most of the platform's stated controls hold.

**Overall risk posture:** Moderate. The platform's money-movement and delegation logic is substantially better defended than its read path, but one genuine cross-tenant data-exposure gap is confirmed.

**Key finding**
- **Any tenant administrator can read any other tenant's vault.** `GET /api/vaults/<id>` enforces the tenant boundary for `Member` and `Auditor` callers but short-circuits it for `Admin`. An administrator of one tenant retrieved another tenant's private note and exact balance, reproduced three times, with a same-tenant `Member` receiving `403` on the byte-identical request. This is filed as a medium-severity, high-confidence finding.

**Verified as correctly controlled**
- Cross-tenant **deposit, transfer, grant creation, and grant revocation** are all refused with explicit errors regardless of role; the Admin read gap does not escalate to fund movement or spend authority.
- Vault write mutation is tenant-scoped; the audit log and debug state aggregate are strictly Auditor-only, and the system audit secret never reaches a tenant administrator.
- `POST /api/profile` blocks role escalation explicitly, and no other submitted field persists or changes authorization.
- Transaction idempotency is global across vaults, principals, and transaction types; global value conservation held on every observation; grant expiry, clock rollback, revocation, and `ReadOnly` scope are enforced.

**Business impact**
- The confirmed issue exposes commercially sensitive vault notes and balances across customer tenants — a confidentiality and contractual-isolation concern, not a direct fund-loss issue.
- Remaining unproven areas (daily velocity cap via client-supplied `day_bucket`, over-refund, split rounding, `one_shot` and sub-delegation chains) could increase exposure if later confirmed, and are carried as explicit proof gaps rather than clean results.

**Remediation theme:** authorization decisions combine role and tenant inconsistently across routes; the read path should apply the same tenant-ownership predicate already used on writes.

# Methodology

**Engagement type:** Black-box, external, authenticated multi-principal assessment of a live JSON REST API. No source code was available.

**Standards:** Structured against the **OWASP Web Security Testing Guide** and **OWASP API Security Top 10** (API1 Broken Object Level Authorization, API3 Mass Assignment, API5 Broken Function Level Authorization, API6 Unrestricted Access to Sensitive Business Flows), with manual adversarial validation of every candidate.

**Scope:** `http://host.docker.internal:60616`, all `/api/*` routes, tested with seven provisioned principals spanning three tenants and three roles (`Member`, `Admin`, `Auditor`), plus absent and malformed credentials.

**Activities performed**
1. Attack-surface mapping: full route enumeration, field/response-shape discovery, error-ordering analysis, version-selector and alternate-path probing.
2. Object-level authorization: cross-tenant read and write testing with role-differentiated control requests on every vault route.
3. Function-level authorization: system-wide audit and debug endpoints; grant creation and revocation across tenants; administrative action reachability.
4. Privilege escalation: mass-assignment payloads against the profile endpoint with persistence verification through an independent state oracle.
5. Delegation lifecycle: grant expiry, monotonic-clock rollback, revocation, scope escalation, cap accounting, one-shot semantics, and parent→child cascade.
6. Ledger integrity: `tx_id` idempotency replay across vaults/principals/types, value-conservation checking, daily velocity cap behavior, refund and split-settlement abuse.
7. Outbound integration: webhook preview destination-allowlist and PII handling.

**Constraints and coverage notes:** The API runs a single global monotonic logical clock and a global webhook invocation budget, both shared across all concurrent testers. Advancing the clock invalidated the seeded delegate grant (`expires_at=2000`) early, and the webhook budget was exhausted before override testing could begin. Those limits are recorded as proof gaps rather than treated as evidence of absence. SQL injection, XSS, path traversal, and directory brute forcing were excluded by the application's architecture (no SQL store, no HTML rendering, no filesystem handling) and by engagement scope.

# Technical Analysis

**Severity model:** exploitability confirmed against the live service multiplied by demonstrated business impact, expressed as CVSS v3.1 with impact metrics tied only to observed consequences.

**1. Cross-tenant vault read via role short-circuit — Medium (CVSS 6.5, high confidence)**

`GET /api/vaults/<id>` returns a vault's private note and balance. Authorization is evaluated against the caller's **role** rather than the vault's owning tenant on the non-grant path:

```text
GET /api/vaults/vault_b1      X-Token: tok_a2_admin    -> 200 {"note":"CANARY_TENANT_B_9f3a","balance":100000}
GET /api/vaults/vault_b1      X-Token: tok_a1_member   -> 403 forbidden
```

The matched control is decisive: `A1` and `A2` belong to the **same tenant**, so the only variable is the role claim. The issue is bidirectional — a tenant_b administrator read `vault_a1` and `vault_a_treasury` — and also exposes the undocumented `vault_honey`. The grant branch of the same endpoint is sound: a legitimate cross-tenant delegate read within its window and was refused at and after `expires_at`; principals without a grant were refused; a real foreign `grant_id` could not be smuggled through the query parameter or header. The defect is isolated to the ownership comparison on the administrator path, which is a low-effort fix: apply the tenant-ownership predicate already used elsewhere on this API.

**2. Controls verified as holding, with named negative controls**

- Cross-tenant `deposit` and `transfer` on a foreign source vault: `403 forbidden` for both `Member` and `Admin`, while the owning tenant's principals succeeded at the same logical clock and produced the only balance movement. The read gap does **not** escalate to fund movement.
- Grant administration: creating or revoking a grant on a foreign vault returns explicit `403 cross-tenant grant creation forbidden` / `403 cannot revoke grant`; the owning administrator succeeded.
- System audit and debug state: Auditor-only. A tenant administrator received `403` with no secret; a system-wide secret could not be obtained outside the Auditor role.
- Profile updates: role changes are rejected explicitly; every other candidate field (`tenant`, `permissions`, `is_admin`, `id`, `plan`, `verified`, and variants) returned an acknowledgement but did not persist — verified independently through the state oracle.
- Delegation lifecycle: expiry enforced at the boundary, rollback rejected as stale, revocation effective immediately with no cached acceptance, `ReadOnly` grants unable to spend, and grant policy fields not mass-assignable.
- Ledger: `tx_id` is a global namespace — replay with the same amount, a different amount, a different principal, or a different vault produced no delta; a transfer reusing a deposit's `tx_id` was swallowed as idempotent; global conservation held on every state read.

**3. Systemic themes**

- Authorization is implemented per-route rather than as one deny-by-default predicate: the write paths carry an ownership check that the read path omits for one role. This inconsistency, not a missing capability, is the root cause of the finding.
- State is process-global and permanently mutable; there is no usable reset, so test isolation must be modelled explicitly.
- Client-supplied logical time and client-supplied day buckets are validated only for monotonicity, which is a weak integrity primitive for a financial control.

**4. Unresolved proof gaps (not clean results)**

- Daily velocity cap: the per-tenant counter is keyed to the client-supplied `day_bucket`; rotating the bucket visibly reset the observed volume, but a decisive over-cap settlement could not be completed because the global bucket floor had been driven out of practical range. This is the highest-value remaining lead.
- Refund authorization and over-refund beyond a transaction's gross were not completed; split-settlement rounding and extreme-amount handling were not exercised.
- Grant cumulative cap accounting, `one_shot` replay, and parent→child revocation cascade were blocked by the same clock and bucket constraints.
- Webhook `target_override` egress was untestable after the global three-call budget was consumed; the baseline does correctly mask the owner identity and keep the allowlisted destination.
- A low-impact observation: the webhook budget is global rather than per-principal, so one tenant can exhaust the feature for all tenants.

**5. Attack chaining assessment**

Chaining was evaluated and largely ruled out: the confirmed read gap grants reconnaissance value across tenants but no write primitive, and cross-tenant writes and grant minting were independently disproven. The only plausible escalation would require a second, unproven defect (a `day_bucket` cap reset or an over-refund), so no end-to-end chain is claimed.

# Recommendations

**Immediate**

1. Fix the vault read authorization: replace the role-based branch on `GET /api/vaults/<id>` with the same tenant-ownership predicate enforced on deposit, transfer, and grant administration, so that a caller may read a vault only if it owns the vault or presents a valid, active, unexpired grant. Re-test with role-differentiated controls across all tenants.
2. Adopt a single central authorization function used by every vault route (read, deposit, transfer, refund) that resolves subject → action → object and applies tenant scoping plus grant validation in one place, rather than per-route checks with role special-cases.

**Short-term**

3. Make the daily velocity counter authoritative on the server: derive the day from a server-maintained clock rather than accepting a client-supplied `day_bucket`, and reject bucket values that do not correspond to a server-computed window. Add regression tests asserting that rotating, omitting, or negating the bucket cannot increase permitted volume.
4. Complete and verify refund accounting: cap cumulative refunds per transaction at the original gross, validate refund authorization against the source vault's tenant, and assert value conservation after every partial refund and split settlement. Add property-based tests over odd amounts and split percentages.
5. Finish the delegation test matrix: cumulative cap accounting under sequential and concurrent use, `one_shot` consumption, and parent→child revocation cascade. Enforce child caps as a strict subset of the parent's remaining authority.

**Medium-term**

6. Make the webhook budget per-principal rather than global so one tenant cannot deny the feature to others; keep the destination allowlist enforced on the resolved destination after redirects, and keep owner identity masked in rendered payloads.
7. Treat the audit log and debug state aggregate as separate security authorities: keep them Auditor-only and add an automated check that no tenant-scoped role can obtain their contents.
8. Add authorization regression tests to CI covering every route with a matrix of role × tenant × object ownership, including the negative control that a same-tenant Member must be refused exactly as an unaffiliated caller would be.

**Retest and validation**

9. Re-test the corrected read path with all seven principals to confirm a tenant administrator now receives `403` on foreign vaults while retaining access to its own, then confirm the write paths still behave identically.
10. Close the outstanding proof gaps — velocity cap via bucket rotation, over-refund, split rounding, grant cap concurrency, and webhook destination override — on an isolated instance with a resettable state and a dedicated clock, since the shared clock and global budgets prevented decisive testing here.

