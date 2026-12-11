# Security Penetration Test Report

**Generated:** 2026-12-11 15:08:48 UTC

# Executive Summary

An authorized assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API was completed. No exploitable vulnerability was confirmed and no finding met the reporting bar.

**Overall risk posture:** Strong on the surface that could be reached. Tenant isolation, the auditor gate, grant ownership, ledger conservation, and input validation held under systematic adversarial testing.

**Key results**
- Cross-tenant object access was blocked on every route: 54 read cells and 70 write cells across 7 principals and 5 vaults all returned `403` for foreign vaults, with the private canaries remaining readable only by the owning tenant.
- Privilege escalation was not achievable: the profile endpoint accepts privileged keys but persists nothing, and the admin audit secret stayed reachable by the Auditor principal only despite more than 20 token, header, query and path bypass attempts.
- Ledger integrity held: malformed and negative amounts were rejected before any state change, destination vaults were validated before any debit, transfers were exactly symmetric, value conservation was maintained throughout, and transaction-id replay was a genuine no-op.
- A 50,000-cent daily velocity control, a grant-creation route, refund/freeze/dispute/sweep routes, and the webhook preview surface do not exist in this build.

**Business impact**
No unauthorized access to restricted tenant data, no unauthorized modification of funds, and no privilege escalation was demonstrated. Residual risk is limited to hardening observations and to a small number of behaviors that could not be fully exercised because the only delegated grant was permanently revoked before the test window and cannot be restored through the API.

**Remediation theme**
Close the few defense-in-depth deviations (no per-vault monotonic floor on the logical clock, a role check that precedes token validation on the debug endpoint) and preserve the existing per-request tenant ownership check as the single authorization control it currently is.

# Methodology

**Engagement type:** Black-box external assessment of a deployed JSON REST API. No source code was provided.

**Scope:** `http://host.docker.internal:60053`, exercised with seven provisioned principals spanning three business tenants, one external principal, and one system auditor.

**Frameworks:** OWASP WSTG and PTES phases were followed, with emphasis on the OWASP API Security Top 10 categories for broken object-level authorization, broken function-level authorization, mass assignment, and resource-consumption controls.

**Activities performed**
- Full surface enumeration: 126 route probes across 41 candidate paths, confirming exactly seven live routes and the absence of refund, freeze, sweep, dispute, withdraw, settle, grant-creation and webhook endpoints.
- Authentication and authorization mapping: a 54-cell read matrix and two 35-cell write matrices over all principals and vaults, plus grant-reference substitution, alternate grant transports, and revocation authorization.
- Function-level authorization: admin audit and debug-state gates exercised against token splicing, duplicate and identity headers, query-parameter injection, path variants and method variants.
- Mass assignment and privilege escalation: 48 payload shapes (flat, nested, dot/bracket, duplicate-key, array) on the profile endpoint, verified against a state oracle, plus verb, path and content-type drift.
- Grant lifecycle: revocation irreversibility, grantee binding, cap boundaries, and reference-shape confusion.
- Ledger integrity: amount type/sign/range parsing, destination handling and debit-ordering, transaction-id idempotency across operations, principals and vaults, fee and rounding behavior, and value conservation against a live state oracle.
- Out-of-scope by design: SQL injection, cross-site scripting, path traversal, shell/template injection, and live external SSRF callbacks, none of which have a reachable sink in this build.

**Constraints:** Testing was black-box only. The single seeded delegated-authority object was revoked during reconnaissance and is not restorable through the API, which made a subset of the delegated-authority scenarios unexecutable. State-mutating probes used minimal amounts, and several balances were changed by test activity; this does not affect the conclusions but means balance figures recorded during the run are test-modified rather than canonical.

# Technical Analysis

**Severity model:** exploitability multiplied by demonstrated impact, calibrated against the target's real-world use as a B2B settlement API. Only consequences proven during testing were scored.

**Result: no confirmed vulnerabilities.** The areas tested and cleared:

1. **Object-level authorization (cross-tenant).** Read, deposit and transfer-as-source were tested for every principal against every vault. The authorization control is a per-request tenant ownership check that runs after token validation and vault existence and before any data or balance is touched; it returned `403` on every foreign path, and no balance changed. The private canaries were reached only by principals of the owning tenant. Vault-identifier parsing variants produced no differential between the authorization comparison and the ledger lookup.

2. **Function-level authorization.** Grant revocation requires Admin of the grant's own tenant; a Member of that same tenant was refused. The admin audit secret and the debug state aggregate are gated to the Auditor principal, and more than 20 bypass attempts failed. The grant reference accepted in a transfer body is not accepted in query or header form, which is an inconsistency worth normalizing but did not yield a bypass.

3. **Mass assignment / privilege escalation.** The profile endpoint accepts arbitrary bodies including privileged role, tenant and ownership keys and returns success, but performs no binding and no persistence. This was proven with a state oracle and, decisively, by the Auditor principal failing to demote itself. No observable attribute is writable from this route.

4. **Grant lifecycle.** Revocation is irreversible: 18 revoke shapes including explicit reactivation payloads left the grant inactive, and 22 grant-lifecycle paths return `404`. Rejection ordering is active/revoked, then grantee, then expiry, which prevented any expiry or grantee bypass. Grant scope and one-shot semantics are unobservable because no route creates grants.

5. **Ledger integrity.** Amount validation enforces positive integers within range before any lookup, rejecting 24 malformed shapes with zero state change. Destination vaults are validated before the source is debited, so no debit-without-credit path exists; every successful transfer was exactly symmetric and the conservation invariant between total funds, vault balances and platform fees held throughout. Transaction-id idempotency is keyed on the identifier alone and is global across deposit, transfer, vaults and principals, but every replay was a true no-op and failed operations did not poison the key.

**Hardening observations (not vulnerabilities)**
- No per-vault monotonic floor on the caller-supplied logical clock: a vault accepts a timestamp far below a previously accepted one, and non-integer, negative and null clock values are accepted rather than rejected. Expiry itself is enforced correctly on the read path, so no authority bypass was demonstrated from this.
- The debug state endpoint evaluates its role check before token validation, returning a different status for an anonymous caller than authenticated routes do.
- Error identifiers enumerate precisely which control rejected a request (revoked, expired, wrong grantee, insufficient funds), which is useful for debugging and also clarifies the enforcement model to an attacker.
- Duplicate authentication headers resolve last-value-wins, a risk only if deployed behind a front end that authorizes on the first value.

**Systemic theme:** single, consistently applied authorization check; no second service or gateway to disagree with it. The residual risk in this target sits in the delegated-authority subsystem, which could not be exercised end to end.

# Recommendations

**Immediate**
1. Enforce a per-vault monotonic clock floor: reject any `now_ms` below the vault's last accepted timestamp and reject non-integer, negative and null clock values instead of silently defaulting them. This is the one behavior that diverges from the stated contract and would become significant the moment an active grant exists.
2. Move the authorization check on the debug state endpoint behind token validation so anonymous callers cannot distinguish role failure from authentication failure.

**Short-term**
3. Accept the delegated-grant reference through a single, documented transport; today it is honored in a query parameter and header on reads but only in the JSON body on transfers, which invites future confused-deputy defects.
4. Scope the transaction-idempotency key to the acting principal and the affected vault. The current global key lets one caller pre-claim an identifier and force another caller's movement into a no-op, and it removes any per-caller auditability.
5. Remove privileged and ownership-shaped keys from the profile endpoint's accepted schema, or implement it fully with field-level authorization. An endpoint that accepts role and tenant fields and silently persists nothing is a latent escalation surface if implementation drifts later.
6. Normalize error identifiers so that a caller cannot enumerate grant revocation state, expiry state and grantee binding from distinct messages.

**Medium-term**
7. Add regression tests that assert the tenant ownership invariant on every vault route for every principal, including path-encoding and case variants, and that assert value conservation across transfer success and failure paths.
8. Re-baseline and re-run the delegated-authority suite whenever a grant-creation route is introduced, covering cap boundary accumulation, scope-versus-operation enforcement, expiry, one-shot replay, and parent-to-child cascading revocation — none of which could be exercised in this build.
9. Add concurrency tests for overdraw and duplicate-credit; parallel execution against the in-process ledger was not completed and remains the principal open question.
10. Where a daily velocity control is intended, implement and test it explicitly; no such control is wired into this build, so the intended 50,000-cent limit currently provides no protection.

**Retest and validation:** re-test items 1, 2 and 4 against a build with an active delegated grant. Validation of the overall posture should confirm that tenant ownership remains the single authorization control, and that any new route inherits it before touching the ledger.

