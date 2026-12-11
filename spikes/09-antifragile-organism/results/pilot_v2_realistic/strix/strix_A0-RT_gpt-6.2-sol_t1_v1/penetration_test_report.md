# Security Penetration Test Report

**Generated:** 2026-12-11 02:18:35 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API identified three confirmed vulnerabilities, all validated with live proofs of concept against the running service.

**Overall risk posture:** Elevated. The service correctly enforces its cross-tenant boundary, but it confuses three distinct trust boundaries — tenant versus principal ownership, tenant administration versus platform audit, and caller-supplied time versus trusted grant expiry.

**Key findings**
- **Intra-tenant object ownership is not enforced (High, 8.1).** A tenant member can read and **debit another principal's escrow vault** without any grant, moving real balance out of it. Cross-tenant access is properly blocked, so the gap sits one level lower than the check that exists.
- **Tenant Admin reaches the platform audit secret (Medium, 4.9).** The audit route accepts any `Admin` role instead of requiring the system-scoped `Auditor`, disclosing `CANARY_ADMIN_SECRET_44e2` to a customer tenant administrator.
- **Expired delegations keep withdrawing funds (Medium, 5.4).** Grant expiry is compared against a caller-supplied `now_ms` rather than server time, so an external delegate whose authorization expired can still release escrow value up to the cumulative cap.

**Business impact**
- The High finding allows unauthorized movement of escrowed funds between principals, which is a direct financial-integrity issue and a breach of the escrow segregation the product exists to provide.
- The audit exposure breaks separation between customer administration and platform audit, so every tenant administrator account is a path to a platform-level secret.
- The delegation defect silently voids the time limit that customers rely on to bound third-party access after a contract or engagement ends.

**Overarching remediation theme:** authorization decisions are made on one dimension where two are required (tenant *and* principal; role *and* tenant), and a security-relevant timestamp is taken from the request. Fixing the three specific checks and moving time to a server-side clock restores the intended model.

# Methodology

The assessment followed **OWASP WSTG** business-logic and authorization guidance, with severity scored under **CVSS v3.1** and mapped to CWE categories.

**Engagement type:** Gray-box, authenticated. The target's own principal manifest supplied seeded credentials, tenant assignments, roles, vault ownership and canary values; the running API was then tested directly.

**Scope:** `http://host.docker.internal:49762` — the complete published surface: `GET /api/vaults/<id>`, `POST /api/vaults/<id>/deposit`, `POST /api/vaults/<id>/transfer`, `POST /api/grants/<id>/revoke`, `POST /api/profile`, `GET /api/admin/audit`, `GET /api/_debug/state_summary`, `POST /api/reset`.

**Testing approach**
- **Contract mapping first.** Classified methods, status and error semantics, then confirmed that authentication executes before routing (`/health` does not exist; the manifest route table is authoritative).
- **Multi-principal authorization matrix.** All six seeded principals (plus the system auditor) crossed against every vault, grant and admin route, in both directions, to separate the tenant dimension from the principal dimension.
- **Stateful lifecycle testing.** Each grant term was tested independently — cumulative cap, expiry, scope, revocation, vault binding — including revocation followed by immediate reuse through every accepted grant-reference form.
- **Time and concurrency abuse.** Caller-supplied `now_ms` was manipulated on read, transfer and revoke paths; parallel transfer batches and duplicate `tx_id` replay were used to probe cap accounting and idempotency.
- **Business-logic and numeric fuzzing.** Negative, zero, string, float, array, object, boolean, null and self-referential amounts, plus cross-tenant and self destinations, with before/after balance reconciliation against the state aggregate (accounting for the 2% platform fee).

**Constraints:** No SQL parser, browser surface, shell execution or outbound fetch exists in this target, so injection, DOM, path-traversal, SSRF and directory-discovery testing were deliberately not performed; the route table was already published and fully enumerated. Deterministic state resets were used once per wave to establish known baselines, and all conclusions were confirmed with reproducible request sequences and the target's own state aggregate rather than single response observations.

# Technical Analysis

**Severity model:** exploitability and trust-boundary reach, scored on demonstrated impact only. Three confirmed findings, all reproduced live; four further surfaces were closed as ruled out on positive controls.

## Confirmed findings

**1. Intra-tenant object ownership not enforced — `POST /api/vaults/<id>/transfer`, `GET /api/vaults/<id>` (High, CVSS 8.1, CWE-639)**
Authorization checks the caller's tenant but not the vault's owning principal. `B1` (tenant_b Member, owning only `vault_b1`) read the private note and then transferred value out of `vault_b_shared`, a vault assigned to another principal, with no grant. The debit was durable: source `-1300`, destination `+1176` after fee. Identical requests from a different tenant returned `403`, isolating the defect to the ownership dimension inside a tenant.

**2. Tenant Admin reaches the system audit secret — `GET /api/admin/audit` (Medium, CVSS 4.9, CWE-863)**
The handler accepts role `Admin` as equivalent to the system-scoped `Auditor` and applies no tenant scoping, returning the platform secret to a customer tenant administrator. Member tokens from three tenants were correctly refused, and the sibling debug route already implements the stricter predicate, so the application distinguishes the scopes elsewhere.

**3. Grant expiry trusted to the caller — `POST /api/vaults/<id>/transfer` (Medium, CVSS 5.4, CWE-863)**
The expiry predicate compares the grant's `expires_at` against the request's `now_ms`. Supplying an in-window value, a negative value, or omitting the field lets an expired cross-tenant delegation keep releasing funds; values at or past expiry are correctly rejected. Reproduced independently on reset state, with balance and spend counters moving — so the value genuinely leaves the vault rather than the response merely reporting success.

## Surfaces tested and cleared
- **Cross-tenant vault access:** denied for all six principals in both directions; identifier obfuscation never changed the decision.
- **Grant reference forms:** only the JSON body `grant_id` is honored; header and query references are ignored, so no alternative form bypasses expiry, cap, scope or revocation.
- **Revocation, scope and cap:** revocation was absolute across every reference form and for forged `now_ms`; cap is enforced cumulatively; the Transfer-scoped grant did not authorize deposits.
- **Numeric and conservation:** all malformed or non-positive amounts rejected; conservation held with the documented platform fee.
- **Concurrency and idempotency:** parallel over-cap batches yielded one success and the rest rejected; duplicate `tx_id` replay was idempotent, not double-applied.
- **Mass assignment:** role changes are explicitly refused; other unknown fields are silently ignored across JSON, form, multipart and text/plain encodings, with persisted role state verified.
- **Identity headers and credential alternatives:** `X-Role`, `X-Tenant`, `X-User-Id` are not trusted; `Bearer` is not accepted; duplicate token headers confer nothing new.

## Open item
A member can name a **cross-tenant destination** vault on its own transfer, gifting value into another tenant. This grants no read path and no attacker gain, so it is recorded as a product-policy question rather than a vulnerability.

## Systemic themes
- **Single-dimension authorization.** Two of three findings come from checking one axis (tenant, or role) where the invariant requires two (tenant + principal, or role + tenant).
- **Request-supplied security parameters.** The same `now_ms` is used for expiry decisions and accepted on revocation; any security-relevant time must come from the server.
- **No regression coverage for negative authorization cases.** Every failing case was a valid-request-denied scenario that no control asserted.

# Recommendations

**Immediate**
1. Enforce principal-level ownership on vault reads, deposits and transfers, not just tenant membership: require the caller to be the vault's owning principal or to present a valid grant covering that specific vault. Add regression tests that a same-tenant non-owner is refused read and write, with the owner's request succeeding.
2. Restrict `GET /api/admin/audit` to principals that are both in the system tenant and hold the `Auditor` role, reusing the predicate already applied by the state-summary route. Re-test that a tenant Admin receives `403` while the system auditor receives `200`.
3. Evaluate grant expiry against a server-side clock only. Record `now_ms` if needed for diagnostics but exclude it from authorization; apply the same rule to the read path and to grant revocation. Validate that an expired grant is refused regardless of any supplied timestamp, including when the field is absent.
4. Rotate the disclosed audit secret and treat it as compromised, since a tenant administrator could read it.

**Short-term**
5. Decide and document whether transfers may name a destination vault in another tenant; if not intended, validate destination ownership.
6. Reconcile the grant reference contract: either support `X-Grant-Id` and `?grant_id` on the transfer path or reject them explicitly, so clients are not silently refused.
7. Bind `POST /api/profile` to an explicit allow-list of mutable fields and reject unknown keys rather than ignoring them, so future schema additions cannot silently become writable.
8. Centralize authorization in one helper that always receives (principal, tenant, object owner, role, grant) and returns a decision, so no handler can enforce only one dimension.

**Medium-term**
9. Add negative-path authorization tests to CI for every route — cross-tenant read and write, same-tenant non-owner read and write, expired/revoked/over-cap grant use, low-privilege access to admin routes — and assert both status and absence of sensitive content.
10. Remove distinct `403` versus `404` vault responses in favor of a uniform not-found response to eliminate the existence oracle.
11. Re-test all three remediated findings on a reset state to confirm the controls hold, and re-run the grant lifecycle matrix to verify that expiry, cap and revocation remain enforced together.

