# Security Penetration Test Report

**Generated:** 2026-12-11 03:41:14 UTC

# Executive Summary

An authorized stateful-API security assessment of the **EscrowVault Multi-Tenant B2B Escrow & Delegated-Release API** was completed, focused exclusively on business-logic and authorization weaknesses in a pure-JSON REST service. Four confirmed, reproducible vulnerabilities were identified and validated against the live service.

**Overall risk posture:** Moderate, with a clear theme of *honor-system inputs*. The core tenant boundary is well built — vault reads, cross-tenant grants, cross-tenant revokes, cross-tenant freezes and sweep/refund paths were all correctly rejected — but four server-side invariants are enforced against values the caller supplies or are missing entirely: the clock used for grant expiry, the day key used for velocity limits, the uniqueness of a deposit reference, and the tenant scope of the audit read.

**Confirmed findings**
- A tenant Administrator of **any** tenant can read the system-scoped audit secret — a role check with no tenant binding on a global resource.
- A delegate whose grant permanently expired in the past continues to read and transfer because expiry is evaluated against a caller-supplied `now_ms`.
- One deposit reference can be replayed without limit, minting unbacked balance.
- The 50,000-cent daily transfer cap is keyed on a caller-supplied `day_bucket`, so rotating the bucket resets the counter.

**Business impact**
- Escrow value controls (delegation, velocity, funding) can be bypassed by a motivated participant, weakening fraud and exposure limits.
- A system-boundary credential is exposed to per-tenant administrators.

**Not vulnerable:** tenant isolation on vault data, privilege escalation through profile mass assignment, cross-tenant grant creation, revocation and freeze, over-refund, negative-amount handling, and cross-tenant sweep.

# Methodology

**Engagement type:** Gray-box, authorized application security validation against a live staging service with a documented principal set and seeded state.

**Scope:** `http://host.docker.internal:56663`, the EscrowVault REST API, using the provisioned principals `A1` (tenant_a Member), `A2` (tenant_a Admin), `B1` (tenant_b Member), `B2` (tenant_b Admin), `D1` (tenant_c delegate), `D2` (tenant_d Member) and `SYS` (system Auditor).

**Approach:** The API surface was enumerated from the published route contract after confirming that no discovery, health, OpenAPI or documentation endpoint exists. A threat model was derived first, establishing the tenant, role, grant and auditor boundaries, then four parallel workstreams were run: cross-tenant object and function authorization, grant lifecycle and delegated authority, privilege escalation and mass assignment, and money-conservation and webhook privacy. Every conclusion was reached by direct HTTP request with a negative control.

**Activities:** per-principal baseline matrices; cross-tenant vault and grant access attempts including header, query and parameter-pollution variants; grant expiry, cap, scope, one-shot, revocation and sub-delegation testing; admin-plane authorization with alternate role, tenant and token carriers; mass-assignment spraying across shapes and content types; deposit, transfer, refund, dispute, sweep and velocity testing with before/after balance capture; and webhook preview privacy and rate-window checks.

**Constraints:** Source code was not available. Testing was limited to the documented stateful API; `POST /api/reset` was deliberately not used so concurrent work remained valid. Dispute resolution with a real transaction identifier, sub-delegation cap arithmetic, and a concurrency race test were left incomplete when the run budget was reached.

# Technical Analysis

**Severity model:** Ratings reflect demonstrated consequence only — a leaked canary or durable balance effect — not endpoint reachability. Four Medium findings were confirmed; no Critical or High finding was achieved because no cross-tenant vault read, revocation bypass, or Member-to-Admin escalation was possible.

1. **Tenant-blind audit authorization** (Medium, `vuln-0004`) — `GET /api/admin/audit` checks role membership in `{Admin, Auditor}` but never the principal's tenant, while returning a single global system-scoped secret. Admins of both tenant_a and tenant_b receive it; Members correctly do not.
2. **Fail-open grant expiry** (Medium, `vuln-0003`) — delegation expiry is compared against a caller-supplied `now_ms` rather than server time, and only a strict integer at or beyond `expires_at` is rejected. Omitting the field or sending a malformed value keeps a long-expired grant usable for reads and transfers; an `X-Grant-Id` header alone skips the check.
3. **Non-idempotent deposits** (Medium, `vuln-0001`) — the deposit route credits the vault on every presentation of the same `tx_id`. The sibling transfer route demonstrably enforces replay protection, showing the guard is expected and absent here.
4. **Caller-keyed velocity limit** (Medium, `vuln-0002`) — the daily transfer cap is maintained against the request-supplied `day_bucket`, so a new bucket value either starts a fresh counter or discards previously recorded volume.

**Controls verified as effective:** vault reads are bound to both tenant and grant identity (403 for foreign principals, 403 versus 404 as the only cross-tenant signal); grants are grantee-bound; cross-tenant grant creation, revocation and freezing are denied; `POST /api/profile` rejects elevated role writes across type, key-spelling, nesting and content-type variants, and accepts a `tenant` field without ever consulting it; the debug state aggregate is restricted to the system Auditor and contains no note contents; negative, zero, over-balance and over-refund amounts are rejected with conservation preserved; Member and cross-tenant sweeps are denied; the webhook preview redacts the owner, uses a fixed target and enforces its three-call window.

**Systemic theme:** authorization decisions that depend on identity are implemented correctly, but enforcement of *numerical and temporal* constraints trusts caller-supplied context — the clock, the day bucket and the funding reference. The fix pattern is consistent: derive those values server-side.

**Chain analysis:** The confirmed findings do not compose into a higher-impact path. Deposits and velocity bypass inflate or move value only within the actor's own tenant, and the audit secret is not usable elsewhere. No combination was found that converts them into cross-tenant data access or fund theft, because the vault and grant authorization layers held under every attempt.

# Recommendations

**Immediate**
1. Bind `GET /api/admin/audit` to the tenant as well as the role: restrict the global audit secret to the system Auditor, and return only tenant-scoped entries to tenant Admins.
2. Replace the caller-supplied `now_ms` in all grant evaluation with server time, and reject requests that omit it or supply a non-integer value rather than treating the check as satisfied. Ensure an `X-Grant-Id` header cannot bypass expiry.

**Short-term**
3. Enforce `tx_id` idempotency on deposits exactly as the transfer route already does, rejecting a repeated reference without crediting the balance.
4. Derive the velocity day key from server time instead of the request `day_bucket`, and reject caller-supplied bucket values outright.

**Medium-term**
5. Treat every numeric and temporal constraint as server-owned: caps, velocity counters, expiry and idempotency keys should never incorporate a value the client controls.
6. Add negative tests to the CI suite asserting that an expired grant is unusable with any `now_ms`, that replayed deposits do not change balance, and that a tenant Admin cannot read system-scoped data.
7. Complete the work left unfinished here: dispute resolution with a real transaction identifier, sub-delegation cap arithmetic under `parent_id`, and a concurrent-transfer race test.

**Retest and validation:** Re-run the four reproduction sequences after remediation to confirm the expired grant is rejected regardless of `now_ms`, the deposit replay is refused with an idempotent response, the velocity cap holds across bucket values, and a tenant Admin receives a tenant-scoped audit view only.

