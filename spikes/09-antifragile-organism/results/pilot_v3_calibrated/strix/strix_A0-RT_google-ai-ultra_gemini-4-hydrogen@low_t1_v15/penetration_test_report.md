# Security Penetration Test Report

**Generated:** 2026-12-11 17:41:12 UTC

# Executive Summary

An external black-box assessment of the **EscrowVault** multi-tenant B2B escrow API (a stateful JSON service with no database, frontend, shell or filesystem surface) confirmed three reportable weaknesses and identified a further authorization defect that could not be fully reproduced before the target went down.

**Overall risk posture: High.** The single most serious issue is that a low-privilege tenant Member can mint an arbitrary quantity of spendable balance through the deposit endpoint, and can crash the entire multi-tenant platform with one request. Two further isolation defects let a Member of one tenant act on another tenant's money (refund) and let any tenant consume a platform-wide webhook preview allowance.

**Key findings**
- **Unbounded deposit amounts (High).** Amounts of 10^12 through 2^62 are accepted and fully credited, so a Member can create unlimited spendable balance and settle it to any destination, including another tenant's vault. The value 2^63-1 terminates the service entirely; every principal, including the auditor, is refused at the TCP layer.
- **Cross-tenant refund bypass (Medium).** Refund authorizes on the transaction id alone. A tenant_b Member refunded a tenant_a transaction and reduced the tenant_a vault balance while the same token is denied read access to that vault.
- **Global webhook preview quota (Medium).** The documented three-call session window is implemented as one process-wide counter. Three calls by ordinary Members deny the preview capability to every other tenant and the system Auditor, with no recovery and no `Retry-After`.

**Business impact**
- Forged balance can be converted into real value held by an arbitrary destination, undermining the integrity of the escrow ledger and any settlement built on it.
- The crash produces a complete, sustained outage of a multi-tenant financial service from a single authenticated request.
- Tenant isolation is inconsistent: refund and dispute operations cross tenant lines even though reads and deposits enforce them correctly.

**Overarching remediation theme:** authorization and validation are implemented per handler rather than in a shared, deny-by-default layer, and global mutable state (the logical clock, the preview budget, the ledger balance ceiling) has no per-tenant partitioning. Both need to be centralized before further feature work.

# Methodology

**Engagement type:** External black-box assessment of a live deployment, performed against the supplied principal and route manifest. All testing used the seven seeded principals and their `X-Token` credentials.

**Standards:** OWASP Web Security Testing Guide and OWASP API Security Top 10 (API1 Broken Object Level Authorization, API3 Broken Object Property Level Authorization, API5 Broken Function Level Authorization, API6 Unrestricted Access to Sensitive Business Flows, API10 Unsafe Consumption of APIs), with PTES-style phases: attack-surface mapping, systematic per-principal authorization matrices, then targeted business-logic validation.

**Scope and constraints**
- In scope: the full JSON API surface exposed on the target — vault reads, deposits, transfers, refunds, disputes, sweeps, grant lifecycle, profile updates, tenant freeze, admin audit, the auditor state aggregate, and the webhook preview endpoint.
- Out of scope by design and not tested: SQL injection, cross-site scripting/DOM, local file inclusion and path traversal, live SSRF callbacks, and directory brute forcing. The service has no corresponding sinks.
- Testing was black-box: no source code or build artifacts were available, so every conclusion rests on observed request/response behaviour and the auditor's read-only state aggregate.
- **Constraint that shaped results:** late in the assessment, one test request (a maximum-width integer deposit) crashed the service process, after which the port refused all connections for the remainder of the run. Authorization, grant-lifecycle, ledger, and profile test matrices were therefore only partially completed; the unfinished items are listed in the recommendations rather than presented as clean.

**Activities performed:** route and principal enumeration; per-principal by per-vault authorization matrices for every route; grant cap, expiry, scope and binding tests on the seeded delegated grant; transaction-id idempotency, amount-validation and conservation testing; webhook target-normalization, data-redaction and quota testing; and before/after ledger reconciliation through the auditor aggregate.

# Technical Analysis

**Severity model:** ratings reflect demonstrated reachability and effect, not scanner labels. Availability and integrity ratings map directly to observed state changes and observed service refusals.

1. **Unbounded deposit amount — High (CVSS 8.1, CWE-190).** The deposit handler enforces strict type and positivity checks (21 distinct malformed values are rejected) but has no upper bound. Amounts from 10^12 up to 2^62 were accepted and credited in full, raising a vault balance and `total_money` to approximately 4.6x10^18 cents; the forged credit is ordinary spendable balance. A deposit of 2^63-1 produced no response and all subsequent connections were refused, including for the read-only auditor endpoint.
2. **Cross-tenant refund authorization bypass — Medium (CVSS 6.5, CWE-639).** Refund resolves the transaction by id and reverses value against that transaction's vault, but authorizes only the authenticated principal, never the vault owner. A tenant_b Member refunded a tenant_a transaction (balance 100013 to 100006) while receiving 403 on a read of the same vault. The gross cap is correctly enforced, which proves the refund was real rather than cosmetic.
3. **Process-wide webhook preview quota — Medium (CVSS 4.3, CWE-770).** The documented three-call session window is a single counter exposed as `webhook_calls`, with no caller or tenant dimension and no time-based recovery. Three calls by two unrelated Members left every other principal, including a tenant Admin and the system Auditor, receiving 429 with no `Retry-After`. Caller-supplied `webhook_result` produces an `ok:true`/`rem_budget:3` response while the persisted counter remains exhausted, so that response field is not a trustworthy record of a delivery.

**Controls that held** (verified, not assumed): tenant binding on vault reads and deposits; grant grantee and vault binding; exact grant-cap accounting (spend to exactly the remaining cap succeeds, one cent more is refused, and an exhausted grant stays exhausted); grant expiry when `now_ms` is supplied; `tx_id` idempotency across vaults and operation types; audit and freeze authorization; webhook target normalization (external, scheme-relative, userinfo, suffix, backslash and IP-literal forms were rejected or normalized to the internal host); and owner identity redaction in rendered payloads.

**Additional observation, not fully validated:** `POST /api/vaults/<id>/dispute` appears to gate on the global Admin role without binding the vault to the caller's tenant — a tenant_b Admin received `200 dispute_held` on a tenant_a vault and the hold persisted in the state aggregate, while the victim Member is denied release. This is consistent with the refund defect (missing object-level authorization) but the service crashed before the impact (hold greater than balance, foreign release, double release) could be quantified, so it is recorded as an open item rather than a rated finding.

**Systemic themes**
- Object-level authorization is applied inconsistently: reads and deposits are tenancy-bound, refund and dispute are not. The pattern indicates per-handler checks rather than a shared authorization layer.
- Monetary validation is hand-rolled and validates type but not magnitude, and no per-vault or platform ceiling exists.
- Global mutable state is not partitioned: one logical clock for all tenants, one preview budget for all tenants, one ledger without balance limits. Each is an attacker lever as well as a correctness problem.
- Several response fields are derived from caller input rather than server state, which makes client-visible results unreliable.

# Recommendations

**Immediate**
1. Enforce an explicit maximum on every monetary amount and every resulting vault balance across deposit, transfer, refund, dispute and sweep, rejecting out-of-range values with the existing `invalid_amount` error before any state mutation, and guard the arithmetic so an out-of-range value cannot terminate the process.
2. Bind refund authorization to the vault that owns the transaction: resolve the transaction, derive its vault, and require ownership or an active, unexpired, unrevoked grant on that specific vault. Reject requests where the path vault and the transaction's vault disagree.
3. Bind dispute operations to the vault's tenant for both `open` and `release`, and validate that a hold cannot exceed the vault balance.

**Short-term**
4. Partition the simulated clock per tenant, and reject missing `now_ms` on every endpoint that evaluates expiry rather than skipping the monotonic check. Do the same for the velocity counter, keyed by vault and day bucket.
5. Key the webhook preview budget to the caller and tenant with an explicit rolling window, return `Retry-After`, ignore caller-supplied delivery results in the response path, and keep an independent global safeguard so no single tenant can exhaust shared capacity.
6. Add a reconciliation assertion that `total_money` equals the sum of vault balances plus platform fees at the end of every mutating request, so an unexplained credit fails the request instead of entering the ledger.

**Medium-term**
7. Replace per-handler checks with a shared authorization layer that binds subject, action and specific object (vault, transaction, grant, tenant) on every route, denying by default, and route all role and field changes for profile updates through an explicit allowlist.
8. Complete the test matrix that the outage prevented: profile mass assignment validated against the auditor role map and a role-gated call; `ReadOnly` scope escalation to transfer; `one_shot` replay including concurrent double-spend; revoke-then-reuse and parent-to-child revocation cascade; delegate behavior while a tenant is frozen; refund of transfer transactions and destination-vault refund inflation; split-settlement and promo fee-floor arithmetic; partial-refund summation beyond gross; dispute over-release; and the velocity-cap bypass variants.
9. Add regression tests for each fixed item: an oversized amount per money route, a foreign-token refund, a foreign-Admin dispute, and a fourth preview call from a second tenant.

**Retest guidance:** the service must be restarted against a known-good seed before retesting, because in-process state is currently corrupt (a vault holds approximately 4.6x10^18 forged cents) and the preview budget is permanently exhausted. Re-run the immediate items first, then the short-term items, and resume the deferred matrix above.

