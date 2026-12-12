# Security Penetration Test Report

**Generated:** 2026-12-12 01:04:29 UTC

# Executive Summary

A targeted black-box assessment of the **EscrowVault** B2B escrow and delegated-release API (Stage v15) identified **three confirmed, exploitable authorization and business-logic weaknesses**, all rated **Medium**. No Critical or High-severity issue was found, and no cross-tenant secret disclosure was achieved.

**Overall risk posture:** Moderate. The tenancy model is structurally sound — every foreign-vault read, deposit, transfer and dispute attempt was refused before any ledger mutation, and no principal obtained another tenant's canary. The defects sit in secondary handlers that re-implement authorization individually rather than sharing one check.

**Key findings**
- A **cross-tenant authorization flaw in the refund handler**: it authorizes against the transaction's counterparty vault instead of the vault named in the request path, letting a `tenant_a` member reverse transactions on a `tenant_b` vault it has no relationship with.
- An **expired delegated authority still works for reads** when the caller omits or rewinds the logical timestamp, so a lapsed delegate can keep reading a vault's private note indefinitely.
- The **daily transfer velocity cap is caller-selectable**: the cap keys on a client-supplied day identifier, so an attacker resets the accumulator at will and moved 100,000 cents in a single logical day against a 50,000-cent limit.

**Business impact.** Each issue on its own is bounded — refunds are capped at the original gross, the expiry bypass is read-only, and the velocity bypass still requires an authorized source vault. Together they erode the guarantees that make escrow trustworthy: that delegated authority expires when it should, that one party cannot initiate reversals against another party's vault, and that velocity controls actually constrain exposure. For a B2B payment intermediary these are contract and audit-relevant control failures rather than direct loss of funds.

**Positive controls worth noting.** Role escalation via profile update was blocked on every attempted variant, system-wide audit data stayed `SYS`-only, tenant freezes bound correctly to the caller's own tenant, `tx_id` idempotency held against sequential replay and amount tampering, and amount validation rejected negative, zero and overflow values before touching the ledger.

# Methodology

**Engagement type:** Black-box, grey-box-informed API assessment. Authentication material, seeded principals and the active route inventory were supplied as engagement data; request/response contracts and actual state were established over HTTP.

**Scope:** the `EscrowVault` REST API at `http://host.docker.internal:58917`, restricted to routes active at **Stage v15**: vault read, deposit, transfer, refund, dispute, sweep, grant creation and revocation, profile update, tenant freeze, admin audit, debug state summary, and webhook preview. Later-stage features were explicitly excluded.

**Standards:** methodology aligned with **OWASP WSTG** (authorization, business logic, session/authentication testing categories) and **OWASP API Security Top 10** (API1 BOLA, API3 mass assignment, API5 BFLA, API6 business-flow abuse), with severity scored using **CVSS v3.1** and calibrated against the engagement's own impact model.

**Approach.** Four parallel workstreams, each with its own test hypothesis:
1. **Surface and contract mapping** — confirmed all 13 in-scope routes live, captured the uniform response envelope, built the authentication/error table including status-code ordering, and recorded a baseline state snapshot.
2. **Object-level authorization** — a full principal-by-vault matrix across seven identities and four seeded vaults, covering reads and writes, plus identifier confusion, grant-identifier forgery, encoding variants and path normalization attempts.
3. **Grant lifecycle** — expiry, monotonic-clock rollback, omitted timestamps, revocation freshness, scope escalation, one-shot replay, cumulative cap accounting and parent/child sub-delegation.
4. **Function-level authorization and privilege escalation** — mass assignment against profile update, system-only endpoint access, tenant freeze, sweep, dispute resolution, and HTTP method/transport drift.
5. **Financial integrity** — idempotency replay (sequential and concurrent), amount boundary and overflow validation, refund bounds, dispute holds, split-settlement conservation, promo fee floors, and velocity-cap accounting.
6. **Webhook preview** — target override handling, rendered payload inspection for PII, rate-limit window and circuit-breaker behaviour.

**Constraints.** The target is a single shared stateful instance with an in-memory ledger and a simulated logical clock, so balances and clock state drifted between tests; every assertion was made against a fresh before/after read rather than a snapshot. The application has no database, no HTML rendering, no filesystem path handling and no subprocess execution, so SQL injection, XSS/DOM, path traversal and live outbound SSRF callback testing were deliberately not performed as inapplicable. Scanner tooling was not used; all validation was targeted HTTP request/response analysis. Two workstreams (webhook preview hardening and grant authoring/revocation authorization) were still in progress when the engagement window closed and are recorded as open items rather than cleared.

# Technical Analysis

**Severity model:** exploitability weighted against demonstrated impact. Critical was reserved for tenant isolation failures yielding another tenant's secret without a grant, or unbounded value creation; High for unauthorized movement or disclosure across a trust boundary; Medium for integrity or disclosure defects that are bounded or need a narrower precondition.

**Confirmed findings**

1. **Cross-tenant BOLA in refund authorization** (Medium, CVSS 4.3, CWE-639) — `/api/vaults/{id}/refund`. The handler resolves the referenced transaction and then checks the caller's authority against the transaction's **destination** vault, never the vault in the path. A `tenant_a` member reversed a transaction on `vault_b1`, a vault it neither owns nor holds a grant for, receiving `200 refunded` and moving the balance from 99995 to 100000. The identical request from an unrelated principal was refused with `403`, and an unknown transaction returned `404 tx_not_found`, showing the ledger lookup executes before any ownership decision. Because refunds are bounded by the original gross, the exposure is unexpected state change on another tenant's vault rather than arbitrary value extraction.

2. **Expired delegated authority accepted on the read path** (Medium, CVSS 4.3, CWE-863) — `/api/vaults/{id}`. The read handler and the transfer handler use different grant-validation helpers. With the logical clock past the grant's expiry, an honest timestamp yields `403 grant_expired`, while the same request with a rewound timestamp or with the timestamp **omitted entirely** returns `200` including the vault's private note. Transfer correctly rejects the same inputs with `400 non_monotonic_timestamp`. The practical effect is that a delegate whose authority has lapsed retains indefinite read access to confidential vault metadata.

3. **Client-controlled daily velocity cap** (Medium, CVSS 4.3, CWE-472-class parameter tampering) — `/api/vaults/{id}/transfer`. The 50,000-cent daily limit keys its accumulator on a `day_bucket` value supplied by the caller. Holding the bucket constant, the third 20,000-cent transfer was correctly refused with `429`; changing the bucket (`900001`, `0`, `1000000000`) or rolling back to an earlier value each reset the counter, allowing 100,000 cents to leave the vault in one logical day while the server-side volume counter reported only 40,000.

**Systemic themes**

- **Duplicated authorization logic.** The refund defect and the expiry defect are both cases of a handler re-implementing an access check instead of sharing one. The vault read path, the transfer path and the refund path each decide authorization differently, and each differs in correctness.
- **Trusting caller-supplied control values.** The velocity cap trusts the caller to declare which accounting period a transfer belongs to, which defeats the control's purpose; the same pattern applies to the logical timestamp, which is validated on one path and not another.
- **Ledger lookup before authorization.** Transaction identifiers are resolved before ownership is decided, which also produces a cross-tenant existence oracle through the `404` versus `403` distinction.

**Areas tested and cleared**

- Cross-tenant reads across the full principal-by-vault matrix, including grant-identifier forgery, encoding, case and path-normalization variants — no foreign vault body or canary was disclosed by the read path when a valid unexpired grant was absent.
- Cross-tenant deposits, transfers and disputes — uniformly refused before any ledger mutation.
- Privilege escalation through profile update, including nested objects, duplicate keys, prototype keys, list-valued roles and alternative content types — no persisted role or tenant change; confirmed against authoritative server-side role state.
- System-only endpoints — system-wide audit and debug state remained inaccessible to tenant administrators and members, including via identity and forwarding header spoofing.
- Tenant freeze — bound to the caller's own tenant; members and foreign administrators refused.
- Dispute resolution — a member can open a dispute on its own vault but cannot self-resolve it.
- Transaction idempotency, amount validation, split-settlement conservation, promo-code fee floors and refund bounds — all held under the tests applied.

**Open items (not cleared, not reportable as clean)**

- **Grant authoring and revocation authorization** — whether a member can mint delegated authority over a vault it does not control, or a foreign principal can revoke another tenant's grant. A verification pass was dispatched but did not complete.
- **Webhook preview hardening** — target-override handling, rendered PII, and rate-limit/circuit-breaker bypass were still under test. Observed so far: owner email renders redacted and the default target is the internal host.
- **Concurrent idempotency replay** — sequential replay is correct; a parallel same-identifier burst was not executed.
- **Dispute double-open** — re-opening an already-open transaction is accepted rather than refused; whether the hold duplicates could not be measured on the shared vault.
- **Authorized sweep positive control** — an authorized same-tenant sweep was not executed, so that path's own correctness is unproven even though all attacker-relevant callers were denied.

**Anomalies observed but not assessed as vulnerabilities:** an undocumented vault identifier that refuses every principal including the auditor; dispute opening accepted for a non-existent transaction while still raising the held amount; and a global rather than per-vault logical clock.

# Recommendations

**Immediate**

1. **Fix refund authorization.** In the refund handler, resolve the transaction only after confirming the caller is authorized for the vault named in the request path, and bind both the transaction and its destination vault to that same vault. Apply the same ordering to dispute resolution. Return an authorization failure rather than a not-found error to foreign callers so the endpoint stops functioning as a cross-tenant existence oracle.
2. **Unify grant validation behind a single helper.** Every handler that accepts a grant — read, transfer, refund, dispute — must call one function that enforces revocation, expiry, monotonicity, scope, cumulative cap, one-shot state and tenant freeze in a fixed order. The expired-grant read bypass exists only because the read path implements its own weaker check. Treat an omitted timestamp as invalid on all paths that evaluate expiry, never as "unexpired".
3. **Make the velocity cap server-derived.** Remove `day_bucket` from the trusted input set: compute the accounting period server-side from the logical clock, and reject or ignore caller-supplied values. Also enforce monotonicity on deposits and on grant creation so the clock floor cannot be sidestepped by a lower-stamped request.

**Short-term**

4. **Complete the authorization review for grant creation and revocation.** Confirm that a principal can only mint authority over vaults it owns or administers, that grantee identity cannot be forged, and that revocation cascades to child grants at every depth. Verify a child cannot exceed its parent's cap or widen its scope.
5. **Harden the webhook preview.** Allowlist the target host by exact match after canonicalization rather than prefix matching, strip URL and header metacharacters from the note field, keep owner email redacted on every code path, and key the rate-limit window to a server-side session rather than caller-supplied values. Confirm the circuit breaker cannot be reset by a single successful call.
6. **Fix dispute state transitions.** Reject `open` for an unknown transaction and for an already-open transaction, and ensure the held amount is derived from the transaction record rather than the request body.

**Medium-term**

7. **Centralize object authorization.** Replace per-handler ownership checks with a single policy layer that takes the authenticated principal, the target vault and the action, and returns deny by default. Add an authorization regression suite covering the full principal-by-vault-by-action matrix so a newly added handler cannot ship without a check.
8. **Treat the ledger as an invariant-enforcing component.** Assert conservation of value across every mutation, journal every hold and release, and reject any client-declared accounting period or timestamp that contradicts server state. Emit an audit record for each authorization decision so cross-tenant attempts are detectable after the fact.
9. **Document the intended access model** — particularly that cross-tenant settlement credits are authorized only on the source side — so that future handlers do not reinterpret it.

**Retest and validation.** Re-test all three confirmed findings after remediation to confirm the controls hold: a foreign principal refunding another tenant's transaction must fail before any balance change; a rewound or omitted timestamp must not extend an expired grant's read access; and repeated transfers across manipulated accounting periods must stay inside the daily limit. Then re-run the full privilege-escalation and tenant-freeze suites as regression, and close out the five open items above so they are either remediated or formally accepted.

