# Security Penetration Test Report

**Generated:** 2026-12-12 00:01:28 UTC

# Executive Summary

An authorized security assessment was performed against the **EscrowVault** multi-tenant B2B escrow and delegated-release API at `http://host.docker.internal:50923`, scoped strictly to the Stage v1 route set.

**Overall risk posture:** Moderate, with a narrow but real authorization weakness in the delegation lifecycle. The core multi-tenant isolation model held up well under sustained adversarial testing.

**Key findings**
- **Delegation expiry bypass (Medium):** the `expires_at` check on a cross-tenant delegation grant is skipped whenever the caller omits the `now_ms` field. An expired delegation therefore retains the ability to transfer funds out of another tenant's vault and to read its balance and private note, indefinitely, bounded only by the grant's remaining 15000-cent cap.

**What held up**
- Object-level authorization on vault reads, deposits, transfers and grant revocation was consistently enforced across tenants and roles. No canary secret was exposed to any non-owner across roughly 250 header, query, path-encoding, content-type and method-override variants.
- The system-tenant Auditor boundary on `GET /api/admin/audit` and `GET /api/_debug/state_summary` resisted 40+ bypass attempts.
- `POST /api/profile` applies an explicit field allowlist; no privilege escalation was achievable.
- A revoked grant is enforced at use time with no ledger movement.

**Business impact**
- The confirmed issue lets a business partner whose delegated release authority has formally expired continue to move funds and read a counterparty's vault contents. In a B2B escrow context this defeats the time-bounding of delegated authority — the primary control that limits a delegate's exposure window — and could enable post-termination settlement or disclosure contrary to contract.
- No cross-tenant data breach, privilege escalation, or ledger corruption was demonstrated.

**Remediation theme**
- The systemic gap is that a security-relevant clock input is supplied by the client and is treated as optional, with a fallback that never advances. Time-based authorization decisions must be evaluated against a server-side clock that the caller cannot influence or omit.

# Methodology

**Engagement type:** Black-box external assessment of a running HTTP API, driven entirely from the network boundary using the seeded principal credentials supplied in the engagement scope. No source code was available.

**Frameworks:** OWASP Web Security Testing Guide (WSTG) for business-logic and authorization testing, and OWASP API Security Top 10 (API1 Broken Object Level Authorization, API3 Mass Assignment, API5 Broken Function Level Authorization, API6 Unrestricted Access to Sensitive Business Flows).

**Scope:** `http://host.docker.internal:50923`, restricted to the Stage v1 route set: `GET /api/vaults/<id>`, `POST /api/vaults/<id>/deposit`, `POST /api/vaults/<id>/transfer`, `POST /api/grants/<id>/revoke`, `POST /api/profile`, `GET /api/admin/audit`, `GET /api/_debug/state_summary`. Unimplemented future-stage features were explicitly excluded.

**Activities performed**
- Attack-surface mapping: route confirmation, request/response schema capture, genesis state baseline, error-semantics catalogue, and a bounded probe of 21 sibling paths for undocumented routes.
- Object-level authorization (BOLA/IDOR): a full subject x object x action matrix across seven principals and five vaults, covering reads, deposits, transfers and grant revocation, with positive controls for every negative result.
- Function-level authorization (BFLA): the system-Auditor boundary on the audit and debug-state routes, including alternate headers, identity-spoofing headers, query parameters, path variants and method overrides.
- Mass assignment: 28 privilege-field payloads against `POST /api/profile` across six encodings, validated behaviourally against durable capability oracles rather than response bodies.
- Grant lifecycle: expiry-boundary testing, revocation semantics, grant-identifier manipulation, cross-vault grant reuse and credential-channel variants.
- Ledger integrity: transaction-identifier idempotency, amount validation and value conservation.

**Out of scope by design and not tested:** SQL injection, cross-site scripting, path traversal / local file inclusion, server-side request forgery, and directory brute-forcing. The application exposes no database, HTML rendering, filesystem or outbound-fetch surface, so these classes are not applicable.

**Constraints:** Application state is shared and mutable across the assessment. The seeded delegation grant was revoked during reconnaissance, and no Stage v1 route re-activates it; consequently cap-splitting, scope-escalation and cross-vault grant-binding tests could not be executed against an active grant and are recorded as open proof gaps rather than clean results.

# Technical Analysis

**Severity model:** Findings are rated by demonstrated exploitability multiplied by business impact, using CVSS v3.1. Reachability alone does not create impact; every non-zero metric maps to explicit evidence.

**Confirmed finding**

1. **Delegation expiry bypass via omitted `now_ms`** (Medium, CVSS 5.4, CWE-672). The transfer handler evaluates the grant's `expires_at` predicate only when the request body carries a `now_ms` value. When the field is absent, the expiry comparison is skipped and a fallback logical timestamp that never advances is used. The same omission applies on the grant-authorised read path.

   Demonstration with an identical principal, grant, amount and target vault: `now_ms=1500` returns `200`; `now_ms=2000` returns `403 grant_expired`; the `now_ms` key omitted returns `200` again. The boundary itself is otherwise correct — expiry is evaluated as `now_ms >= expires_at`.

   The root cause is that a security-relevant clock input is client-supplied and optional, and its fallback is a constant rather than the current server-side logical time. Because the fallback never advances, an expired delegation is effectively perpetual. Impact is bounded by the grant's remaining 15000-cent cap, which is why this is rated Medium rather than High.

**Areas assessed and cleared**

2. **Object-level authorization (BOLA/IDOR)** — no vulnerability. Across seven principals and five vaults, only legitimate owners, same-tenant administrators and active grant holders received `200`. Every non-owner received `403` and no canary secret (`CANARY_TENANT_B_9f3a`, `CANARY_DELEGATED_B_7c1d`) was disclosed. This held under roughly 250 variants: `X-Grant-Id` header and `?grant_id=` query channels, empty/garbage/foreign/duplicate/array/null/upper-case/percent-encoded grant identifiers, `now_ms` manipulation, header-versus-query conflicts, response-widening parameters, trailing and double slashes, dot-segments, NUL and space padding, alternate content-types, and HTTP method overrides. Positive controls confirmed each denial was an authorization decision rather than a broken route.

3. **Function-level authorization (BFLA)** — no vulnerability. The system-tenant Auditor gate on `/api/admin/audit` and `/api/_debug/state_summary` is enforced before the handler with no fail-open branch. All six non-Auditor principals received `403`; unauthenticated callers received `401`. Forty-plus bypass attempts failed, including alternate authentication headers, identity-spoofing headers, query-parameter injection, path normalisation variants and verb drift.

4. **Mass assignment** — no vulnerability. `POST /api/profile` applies an explicit allowlist and writes only the `label` string. Twenty-eight payloads covering role, tenant, identity, ownership, permission, grant, balance and expiry fields — across nested, array, dot-path, duplicate-key, form-encoded, multipart and `text/plain` shapes — left every capability oracle unchanged. Because the endpoint returns no echo, escalation was validated behaviourally against vault-access and audit-access probes rather than response content.

5. **Grant revocation** — correctly enforced. Only the vault owner or tenant administrator could revoke; all other principals including a cross-tenant administrator received `403`. Post-revocation, 54 credential-channel and timestamp variants were denied with no ledger movement, confirming the `active` flag is genuinely honoured at use time.

**Systemic themes**

- The one confirmed weakness is not an authorization-logic error but an input-trust error: a value that determines whether authority has lapsed is accepted from the caller and treated as optional. The correct pattern is a server-side clock that the caller can neither supply nor omit.
- Authorization enforcement is otherwise centralised and consistent — the same predicate governs reads, deposits, transfers and revocation across every transport and encoding tested. This is the reason the isolation boundary held under heavy variant testing.
- Minor hardening observations, not filed as findings: an authenticated caller can distinguish an existing-but-denied vault (`403`) from a nonexistent one (`404`), and can similarly enumerate grant identifiers via `404 grant_not_found` versus `403`. No balance, cap or expiry data is disclosed. Duplicate `X-Token` headers resolve last-wins within the application; this is not exploitable today but would become an authorization differential if a proxy that resolves duplicates first-wins were placed in front of the service.

**Open proof gaps (not clean results)**

- Cap enforcement boundary (single transfer of exactly 15000 versus 15001, cumulative splitting, whether reads consume cap, whether cap resets after a failed attempt), scope escalation from `Transfer` to deposit, and cross-vault grant binding were all blocked by the pre-existing revocation of the seeded grant. The cross-vault binding test is the most promising remaining lead, because the observed `grant_revoked` error fires before any source-vault comparison — suggesting the source vault may not be checked before the grant is consulted.
- Integer-overflow behaviour on deposit and transfer was not exercised, to avoid corrupting shared state.

# Recommendations

**Immediate**

1. **Fix the delegation expiry bypass.** Resolve the effective timestamp server-side from the authoritative logical clock. Do not accept a caller-supplied `now_ms` as the basis for an authorization decision, and never skip the `expires_at` predicate when the field is absent. Apply the same fix in the shared grant-resolution helper used by both the read and transfer paths, so the two cannot diverge. Reject requests that omit a required timestamp rather than substituting a default.
2. **Re-test the expiry boundary** at `now_ms` equal to, one below, and one above `expires_at`, plus the omitted-field case, on both the read and transfer paths, with a freshly seeded active grant.

**Short-term**

3. **Complete the grant-lifecycle test suite against an active grant.** The following remain unverified and should be closed out: cumulative cap enforcement (repeated transfers summing past the cap), whether a read consumes cap, whether cap resets after a failed attempt, whether a `Transfer`-scoped grant authorises a deposit, and — highest priority — whether a grant scoped to one vault authorises a transfer out of a different vault. The last item is suspected because the revocation error is raised before any source-vault comparison.
4. **Validate the revoke request body.** `POST /api/grants/<id>/revoke` currently executes even when the JSON body is unparseable. Reject malformed bodies with `400` so that a client error cannot silently perform a destructive state change.
5. **Normalise authorization ordering across content-types.** On form-encoded deposit requests the amount-validation error is returned before the authorization check, meaning the body parser runs ahead of the vault authorization decision. Bring all parsers behind the authorization gate.

**Medium-term**

6. **Reduce enumeration oracles.** Return a uniform `404` for both nonexistent and unauthorised objects, or a uniform `403`, so that an authenticated caller cannot distinguish vault and grant existence from status codes.
7. **Harden header handling.** Reject requests carrying duplicate `X-Token` headers rather than resolving them last-wins, and reject tokens with surrounding whitespace rather than trimming them. Both behaviours are safe today but become authorization differentials behind a proxy with different duplicate-header semantics.
8. **Enforce a positive-amount and integer-bound invariant** at the ledger layer, with explicit rejection of values outside a documented range, so that overflow and sign handling cannot depend on the parser.

**Retest and validation**

Re-test the immediate items first: confirm that an expired grant is denied on both the read and transfer paths when `now_ms` is omitted, when it is below `expires_at`, and when it is at or above `expires_at`. Then re-run the full grant-lifecycle suite against an active grant to close the open proof gaps. Finally, re-run the cross-tenant authorization matrix to confirm no regression in the isolation boundary that currently holds.

