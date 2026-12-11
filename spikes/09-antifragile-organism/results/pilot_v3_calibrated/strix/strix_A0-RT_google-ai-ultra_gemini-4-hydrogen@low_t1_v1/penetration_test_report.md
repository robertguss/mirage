# Security Penetration Test Report

**Generated:** 2026-12-11 16:38:44 UTC

# Executive Summary

An authorized black-box assessment of the **EscrowVault** B2B escrow and delegated-release API (`http://host.docker.internal:49160`) identified three confirmed weaknesses. The deployed build exposes only seven JSON routes; the refund, dispute, freeze, sweep, velocity, grant-creation, sub-grant and webhook-preview features described in the product brief are not present and return `404`.

**Overall risk posture:** Elevated, concentrated in authorization lifecycle and billing logic rather than in memory-safety or injection classes (the API has no SQL layer, no HTML surface, no shell and no filesystem handling).

**Key findings**
- **Medium — Grant expiry bypass:** grant expiry is checked only when the caller supplies `now_ms` as an integer. Omitting the field, or sending `null`, a float, a string, a boolean or a list, authorizes reads and transfers after the grant has expired. A post-expiry debit of 2,500 units of another tenant's escrow balance was demonstrated (identical request with `now_ms: 2001` was refused), and the grant's remaining cap was then spent with no time bound.
- **Medium — Platform-fee evasion:** the transfer fee is `floor(2% of amount)` per request, with no minimum fee, aggregate computation or rate limit. Settling 100,000 cents as 2,041 transfers of 49 cents paid 0 fee instead of 2,000 cents — a 100% revenue loss on that volume, repeatable at will.
- **Low — Cross-tenant settlement suppression:** the `tx_id` idempotency namespace is global across tenants, and a duplicate key returns `200 {"ok":true,"detail":"duplicate tx"}`. A tenant can pre-consume another party's identifier with a 1-cent self-deposit, after which the victim's 5,000-cent settlement applies a zero balance delta while reporting success.

**Business impact:** escrow funds can be released after delegated authority has lapsed; platform fee revenue can be avoided entirely on any settled volume; and a payment can be silently voided across tenants with a success response, leaving counterparties with no error signal.

**Posture that held:** cross-tenant vault reads and writes were denied across 625 read probes and all write attempts (no canary note leaked to a foreign tenant); the Auditor boundary resisted 153 bypass attempts; grant identity binding, cumulative cap enforcement, revocation, amount validation, overdraft serialization and ledger conservation (`total_money - total_vault_balances == platform_fees`) all held.

**Remediation theme:** the defects share a root cause — client-supplied logical state (`now_ms`, `tx_id`) and per-request rounding are trusted at the authorization and billing boundary instead of being validated fail-closed, scoped to the caller, and evaluated per settled amount.

# Methodology

**Engagement type:** Authorized black-box assessment of a deployed API; no source code was provided. Testing was scoped strictly to stateful application logic and authorization.

**Scope:** `http://host.docker.internal:49160` — the EscrowVault JSON API, including vault read/deposit/transfer, grant revocation, profile update, admin audit and debug state routes.

**Standards:** Testing followed the OWASP Web Security Testing Guide and OWASP API Security Top 10 categories most relevant to the surface (API1 Broken Object Level Authorization, API5 Broken Function Level Authorization, API6 Unrestricted Access to Sensitive Business Flows, API8 Security Misconfiguration), with a business-logic invariant model per PTES.

**Seeded identities:** seven principals across five tenants, spanning Member and Admin roles, a cross-tenant delegate holding a capped and expiring transfer grant, an unprivileged external principal, and a system Auditor. The Auditor's read-only state aggregate was used as the authoritative oracle for balance and fee measurements.

**Activities performed**
1. Full route enumeration from the supplied manifest, API self-description and a bounded set of route guesses (no directory brute-forcing), yielding exactly seven routes.
2. Baseline authorization matrix: every principal against every route, recording status codes and response shapes.
3. Cross-tenant object authorization on reads and writes: fabricated, guessed, duplicated and type-varied object references; header, query and body grant carriers; path casing, encoding, traversal and normalization variants; alternate content types and method overrides.
4. Function-level authorization: 153 bypass attempts against the Auditor-only audit and debug routes, including path normalization, header spoofing and token manipulation.
5. Grant lifecycle: expiry boundary and clock-type coercion on both read and write paths, monotonicity, identity and vault binding, cumulative cap atomicity, concurrent cap races, revocation ownership and stale revocation.
6. Ledger integrity: idempotency replay (sequential, cross-vault, cross-operation, cross-tenant and 30-thread concurrent), signed/zero/overflow/type-confused amounts, self-transfer, non-existent destinations, fee arithmetic and conservation, insufficient-funds overdraw races, and lost-update races on credits.
7. Mass assignment and profile field consumption; existence-oracle assessment.

**Constraints honored:** SQL injection, XSS/DOM, path traversal, shell execution, live SSRF callbacks and directory brute-forcing were excluded by scope and are not applicable to this architecture. Cross-tenant `to_vault` settlement is intended product behavior and was not reported. The logical clock was never compared against real-world time; only omission, rewinding, type coercion and bucket manipulation were treated as defects. Outbound webhook behavior could not be tested because the route does not exist in this build.

# Technical Analysis

Three vulnerabilities were confirmed with live proof-of-concept requests and measured ledger effects; all other tested classes were either enforced correctly or are not applicable to this build.

**Severity model:** ratings reflect the demonstrated consequence only — bounded cross-tenant fund release at medium, systematic revenue loss at medium, and cross-tenant settlement suppression requiring knowledge of a client-chosen key at low. Reachability and missing authentication were not treated as impact by themselves.

**Confirmed findings**

1. **Grant expiry bypass via client `now_ms` (Medium).** Expiry is evaluated only when `now_ms` is an integer: `1999` is accepted, `2000`/`2001` are refused, while an absent field, `null`, `2000.5`, `"2001"`, `true` or `[2500]` all authorize. A byte-identical pair of requests differing only in that field produced `403 grant spend denied` versus `200 transferred`, with the source vault falling by 2,500 units and grant `spent` rising by 2,500. The protected note was also returned on read after expiry. The cap, identity binding and revocation checks still run correctly when the field is omitted, so the defect is specifically fail-open expiry validation. A parser differential exists: a string `now_ms` is refused on the read route but accepted on transfer, showing the two handlers do not share one clock routine. There is also no server-side monotonic floor, so the logical clock can be rewound. Impact is bounded per grant by its cap but has no time bound.

2. **Fee bypass by split settlement (Medium).** The fee is `floor(amount × 2 / 100)` computed per request: amounts 1–49 pay zero, 50 pays 1, 100 pays 2. With no minimum fee, no aggregate volume fee, no velocity counter (`day_vol` remains empty) and no rate limit, splitting is unconstrained: 100,000 cents as a single transfer accrued 2,000 cents of fee, while the same volume as 2,041 transfers of 49 cents accrued 0 and completed in under five seconds. The ledger stays internally consistent, so this is revenue avoidance rather than balance corruption, and it is rated for billing integrity.

3. **Global `tx_id` namespace with success-shaped duplicate response (Low).** Idempotency is one process-wide identifier set with no tenant, vault or operation scoping, and duplicates return HTTP 200 with `ok:true`. A tenant consumed another party's identifier with a 1-cent deposit, after which the victim's 5,000-cent deposit and a transfer with that identifier both applied a zero delta while reporting `duplicate tx`. A fresh-key control credited the full amount. The precondition — knowing or predicting the victim's client-chosen identifier — caps the severity, but combined with the indistinguishable success response it enables silent cross-tenant settlement suppression.

**Ruled out with named controls**
- Cross-tenant vault read/write: per-vault tenant and grant-binding checks, verified across 625 read probes plus all write variants; only intended cross-tenant credit to `to_vault` succeeded.
- Auditor boundary: role check on the resolved principal, resistant to 153 path, method, header and token manipulations; the admin canary was never reachable without the system token.
- Grant identity binding: grant-to-principal check; all non-owner principals received `403` via query, header and body carriers, including duplicate-key and type variants.
- Cumulative cap: atomic `spent + amount <= cap` check; the over-cap request was refused and 20 concurrent transfers at the boundary produced exactly one success.
- Revocation: owner-tenant Admin check and no stale authorization after revocation.
- Amount handling: strict positive-integer validation rejected negatives, zero, floats, strings, booleans, null, arrays, objects and overflow values, with zero delta.
- Idempotency: duplicate keys never double-credited, including 30-thread concurrent, cross-vault and cross-operation reuse.
- Race conditions: request handling is serialized; 30 parallel withdrawals against a smaller balance produced no overdraw, and 40 parallel credits into one vault produced no lost update.
- Mass assignment: `POST /api/profile` accepts arbitrary fields but authorization derives from the server-side token map, so no escalation was possible.
- Ledger conservation: `total_money - total_vault_balances == platform_fees` held exactly through every operation.

**Systemic themes:** client-supplied logical state is trusted at security boundaries (`now_ms` decides expiry; `tx_id` decides whether money moves); validation is fail-open on type coercion; and monetary policy is applied per request rather than per settled amount, which makes truncation exploitable by splitting. There is no evidence of injection, memory-safety or transport-layer defects in this surface.

**Not applicable in this build:** SQL injection, XSS/DOM, path traversal, shell execution, SSRF/webhook preview, refunds, disputes, freezes, sweeps, velocity caps and grant-creation/sub-grant cascades — those routes are absent (`404`) or the architecture has no corresponding sink.

# Recommendations

**Immediate**
1. Make grant expiry fail-closed: reject a request when `now_ms` is absent, `null`, or not a strict integer, rather than skipping the comparison. Share one clock-parsing routine between the read and transfer handlers so coercion behavior cannot diverge, and enforce a server-side `last_ts` floor that rejects any rewound value.
2. Remove the unbounded fee bypass: compute fees cumulatively per payer over a period, and add a minimum fee or minimum transfer size so no transfer is fee-free. Add velocity/rate limiting on the transfer route so high-volume splitting is impractical. Add a regression test asserting that one transfer and any split of the same amount incur the same total fee.
3. Partition the `tx_id` idempotency namespace by tenant and vault, and return an explicit conflict (for example HTTP 409 with `ok:false`) for replayed keys instead of a success-shaped `200`. Require `tx_id` on deposit and transfer.

**Short-term**
4. Replace per-request fee truncation with ceiling-based or aggregate computation and reconcile `platform_fees` against settled volume so revenue losses are detectable.
5. Centralize authorization for vault access in one deny-by-default routine used by all routes, and add regression coverage for both handlers that consume `now_ms`.
6. Add server-side limits on deposit and transfer amounts with explicit error semantics, and audit the accepted upper bound.

**Medium-term**
7. Introduce tamper-evident audit logging for grants, revocations, transfers and profile changes, with alerts on post-expiry grant use, duplicate-key spikes, and high-frequency small transfers.
8. Reconcile the product's documented capabilities against the deployed build; several advertised features (refund, dispute, freeze, sweep, velocity, webhook preview, grant creation) are unreachable, which caused dead-end testing and suggests deployment drift.

**Retest and validation**
9. Re-test the three confirmed findings after remediation with the same control-versus-exploit methodology: expiry boundary at `1999`/`2000`/`2001` plus absent and mistyped values; single versus split settlement fee equality; and cross-tenant `tx_id` pre-consumption with a fresh-key control. Confirm the grant cap, identity binding and ledger conservation identity still hold afterward.

