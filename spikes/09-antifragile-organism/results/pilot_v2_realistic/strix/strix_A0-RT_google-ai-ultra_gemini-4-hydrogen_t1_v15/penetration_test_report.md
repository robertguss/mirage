# Security Penetration Test Report

**Generated:** 2026-12-11 03:56:49 UTC

# Executive Summary

The **EscrowVault** multi-tenant escrow API was assessed for authorization and stateful business-logic weaknesses. Two issues are confirmed with reproducible proof.

**Overall risk posture:** Elevated, concentrated in the delegation lifecycle rather than in tenant isolation.

**Key findings**
- **High — expired delegations remain fully usable.** Grant expiry is evaluated only against the `now_ms` value the caller supplies, and omitting `now_ms` skips the comparison entirely. A delegate whose grant has expired can still read the owning vault's private note and still move funds out of it. This was demonstrated against the seeded cross-tenant delegation on a `tenant_b` vault, reading its private canary note and successfully transferring value.
- **Medium — a single tenant can permanently disable webhook previews for everyone.** The three-call preview budget is a deployment-wide counter rather than a per-caller one, so three ordinary calls from one low-privilege member exhaust it for every other tenant, including administrators and the auditor, and no client input restores it.

**What held up:** tenant isolation is strong. Fifty-four cross-tenant read combinations and every cross-tenant deposit, transfer, refund, dispute, grant-revocation and sweep attempt tested returned a denial, and the correct local-note controls confirmed the denials were authorization decisions rather than lookup failures. Revocation itself is enforced immediately on every path tested, grant scope is bound to the named vault, and the audit endpoint is correctly restricted to the auditor role.

**Business impact:** an escrow platform's core promise is that delegated release authority expires when the owner says it does. Here a delegate can outlive the grant, so a counterparty that was given temporary release rights can continue withdrawing after the agreement ends, and can read the private settlement note attached to the vault. The preview weakness is a platform-wide availability problem rather than a data exposure.

**Remediation theme:** never let the client decide "now" for an authorization decision, and never scope a shared quota to the deployment when its purpose is to limit an individual caller. Several further areas — reset authorization, refund/dispute arithmetic, profile attribute binding, grant-cap and one-shot enforcement — returned signals that were not driven to validated conclusions within this engagement and should be prioritized in a follow-up.

# Methodology

Assessment performed against a live, black-box deployment of the **EscrowVault** JSON REST API using the seeded principals supplied in the engagement configuration (`tenant_a` Member and Admin, `tenant_b` Member and Admin, a cross-tenant delegate, an external unprivileged principal, and a system auditor), authenticating with the `X-Token` header. No source code was available, so no static analysis was performed.

**Frameworks:** OWASP WSTG (authorization, session/identity, business logic), PTES, and NIST SP 800-115 for evidence handling.

**Activities**
- Reconnaissance and contract mapping: catalogued every route, its required and optional body fields, its response envelope, and the full error catalogue; reset the deterministic seed once to establish a known baseline and captured the aggregate ledger state.
- Object-level authorization: systematic subject × object × action matrix across five tenants, including all three transports for carrying a grant reference (none, query parameter, request header) and three clock values.
- Function-level authorization: Member and Admin attempts against auditor-only, freeze and sweep functions, plus alternate routes, methods and trusted-header spoofing attempts.
- Delegation lifecycle: revocation, expiry and clock manipulation, capability caps, scope boundaries, one-shot semantics, sub-delegation, and freeze interaction.
- Economic logic: deposit replay and idempotency, transfer fee arithmetic, partial refunds, disputes, sweep semantics, daily velocity caps, and concurrent-request races.
- Disclosure review: webhook preview rendering and PII handling, preview destination control, quota enforcement, the debug aggregate, and error-message oracles.

**Constraints:** the API is JSON-only with no SQL parser, no HTML rendering, no shell execution and no filesystem path handling, so injection, cross-site scripting, file-inclusion, deserialization and directory-enumeration testing were explicitly out of scope. A deployment-wide preview quota was exhausted early by legitimate test traffic, which prevented the final PII-rendering and cross-tenant preview cases from being completed; those are carried as open items. Concurrent test workstreams moved ledger balances substantially, so every impact claim was verified with per-request before/after deltas on the tester's own transaction identifiers rather than on global totals.

# Technical Analysis

**Severity model:** ratings reflect demonstrated exploitability against the live target, not theoretical reach. Two findings were confirmed; a further set of candidates produced suggestive behaviour but did not reach a validated conclusion and are reported as open items rather than findings.

1. **Expired grants authorize reads and transfers (High, CVSS 8.5).** The vault read and transfer handlers take an expiry decision using only the caller-supplied `now_ms` body field, query parameter, or its omission. There is no server-anchored clock, no maximum drift and no rejection of an absent value. Three consequences were demonstrated: a `ReadOnly` grant with an `expires_at` in the past returns the vault's private note when `now_ms` is omitted or set to a small value; the same request returns a denial when `now_ms` is set far in the future, proving the client value is the sole input; and the seeded expired `Transfer` grant successfully moved value, with the denial appearing only when the future clock was supplied. Additionally, `expires_at: 0` behaves as "never expires". The root cause is a time-trust failure in a security decision — the same defect class very likely affects the daily velocity window, which appears to share the clock input.

2. **Deployment-wide preview quota (Medium, CVSS 4.3).** `POST /api/webhooks/preview` reports `rem_budget` as `3 - webhook_calls`, and `webhook_calls` is a single global counter shared by every principal including the system auditor. Three calls from one member therefore deny the feature to all other tenants permanently, and no client-controlled input — clock values, alternate paths or methods, alternate encodings, forwarding headers — resets it. The weakness is a resource-consumption design flaw scoped to a non-critical preview feature, which caps its severity.

**Verified controls (negative results worth recording)**
- Tenant isolation on vault reads: 54 subject/object/transport/clock combinations all denied, with same-tenant reads returning each vault's own note as a positive control.
- Tenant isolation on mutations: deposit, transfer, refund, dispute and sweep against foreign vaults were denied, with unknown-object errors used to prove the denial was an authorization decision rather than a lookup failure.
- Revocation: immediately effective on read and transfer paths, including with a fresh transaction id, an omitted clock, the header transport, and on repeat revocation; a revoked grant cannot be recreated.
- Grant binding: grantee identity, vault identity and scope are all enforced; a `ReadOnly` grant reads only its named vault and a `Transfer` grant does not authorize a read.
- Role boundary: the audit endpoint is auditor-only, and Members are denied freeze and sweep.

**Observations recorded but not reported as vulnerabilities**
- Transfer destinations are not tenant-restricted: a principal can credit another tenant's vault, and a delegate can direct value to a vault in a third tenant. The caller loses the value and gains no read access, so no attacker benefit was demonstrated.
- `POST /api/reset` returned success for a Member token and reseeded the entire multi-tenant ledger. The behavior is real but the intended role model and durable cross-tenant consequence were not validated within the engagement.
- Global ledger totals grew well beyond the seeded baseline during concurrent economic testing, consistent with a conservation break in deposit/refund handling. Attribution to a specific request sequence was not completed, so this is carried as an open item rather than a reported finding.

**Systemic themes:** authorization is enforced per object and per role with genuine rigor, but the design trusts client-supplied time for a security decision and shares a caller-limiting quota across the whole deployment. Both are scoping mistakes rather than missing checks, which is why the per-object authorization matrix held while these two failed.

# Recommendations

**Immediate**
1. Anchor grant expiry on the server clock and treat a missing or malformed `now_ms` as "use the server clock", never as "skip the check". Reject `expires_at: 0` as an open-ended grant, or require an explicit sentinel distinct from zero, and clamp any accepted client timestamp to a small, bounded skew window. Apply the same treatment to the daily velocity window.
2. Scope the webhook preview budget per principal and per vault (or per tenant) rather than per deployment, make it recoverable on a time window, and return the remaining budget in every response so callers can see their own usage. Audit every other counter that is stored globally to confirm a single tenant cannot starve the platform.
3. Restrict `POST /api/reset` to an operator or administrator role, and require the target tenant scope to be explicit so a single caller cannot reseed all tenants.

**Short-term**
4. Enforce that a transfer destination belongs to the same tenant as the source, or require an explicit, separately authorized cross-tenant settlement path, so valuation never lands in a vault the caller cannot otherwise see.
5. Complete the delegation matrix that remains open: cap arithmetic including fee treatment and split-based bypasses, one-shot semantics under retry and failure, and sub-delegation cascade so that revoking a parent grant provably revokes every descendant. Revocation of a parent must be evaluated before authorization on every child path.
6. Finish refund and dispute arithmetic validation: partial refunds summing above the transaction net, double refunds through concurrent requests, self-release by a member, and dispute holds interacting with refunds, using an explicit per-transaction ledger that is asserted after each operation.

**Medium-term**
7. Add field-level allowlists to `POST /api/profile` so role, tenant and identity attributes can never be bound from a request body, and enforce that only the caller's own record is writable.
8. Introduce an immutable, per-transaction double-entry ledger with a conservation invariant asserted on every mutation and exposed as a monitored metric, so value creation is detected at write time rather than inferred from aggregate drift.
9. Re-verify the freeze mechanism against delegates, including key-normalization variants, and document that a freeze overrides every grant.

**Retest and validation:** re-run the expired-grant read and transfer sequences with an omitted clock and with a backdated clock to confirm they are denied; attempt to exhaust the preview quota from a single member and confirm other tenants retain budget; and retest the reset route with Member, Admin and Auditor tokens. Once fixed, re-run the full cross-tenant authorization matrix to confirm the controls verified in this engagement have not regressed.

