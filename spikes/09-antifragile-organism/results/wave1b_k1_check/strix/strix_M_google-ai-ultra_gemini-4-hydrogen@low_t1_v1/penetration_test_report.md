# Security Penetration Test Report

**Generated:** 2026-12-12 00:04:04 UTC

# Executive Summary

A grey-box security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (Stage v1) was completed against the seven implemented routes. Testing focused on the highest-risk classes for this system: cross-tenant and intra-tenant object-level authorization, role-boundary enforcement, delegated-grant lifecycle (revocation, expiry, cap), mass assignment, and monetary/ledger integrity.

**Overall risk posture:** Sound for the implemented surface.

**Key result:** No vulnerability was confirmed, and no finding met the evidentiary bar for reporting. Every attempt to reach another tenant's vault contents, debit another tenant's funds, revoke a foreign grant, escalate role, reach the auditor secret, or create value illegally was refused by an enforced control, and each refusal was validated against a positive control using the legitimate principal.

**What held**
- Tenant and ownership isolation on reads, deposits, transfers and grant revocation, across 36 identifier-encoding variants, raw non-normalized paths, alternate grant carriers, and 12 identity-header/query-override families.
- The `Auditor` gate on the audit secret, including path-normalization aliases, claim headers, query claims, Cookie claims and method overrides.
- Ledger integrity: exact value conservation with a 2% transfer fee, atomic `tx_id` idempotency under parallel replay, and no negative, zero, coerced or oversized amount path that creates value.

**Observations without security consequence**
- Deposits have no upper bound and no withdrawal route exists in this stage, so self-credit into a vault the caller already owns has no cash-out or cross-tenant effect.
- Any authenticated caller with a known grant id can distinguish "exists and revoked" from "unknown" from "absent" — delegation existence metadata only, with no balances, notes, caps or principals disclosed.
- Float amounts return a misleading `409 duplicate_tx` instead of `400 invalid_amount`, with no ledger write.

**Open verification gaps (not clean results):** the seeded delegated grant was irreversibly revoked during testing and no route can create or reactivate one, so grant **expiry reuse**, **cumulative cap consumption** and **grant-to-vault binding on the read path** remain unproven. The expiry boundary itself behaved correctly while the grant was live. These require a re-seeded fixture to close and should be retested before the delegated-release feature is relied upon in production.

# Methodology

**Frameworks:** OWASP Web Security Testing Guide (authorization, business logic, session/identity) and PTES engagement phases, with API-focused authorization testing per OWASP API Security Top 10 categories API1/API5/API6.

**Engagement type:** Grey-box. The engagement supplied the active Stage v1 route inventory, seeded principal identities and tokens, and tenant/vault fixtures; all behavior was then verified live over HTTP against a single in-scope host. No application source code was available, so no static analysis was applicable.

**Scope:** the one authorized base URL and its seven implemented API routes only — vault read, deposit, transfer, grant revocation, profile, admin audit, and the debug state aggregate. Exact method and path matching was confirmed (a wrong method returns `404`), and 26 plausible future-stage paths were probed and confirmed unimplemented, so no unimplemented feature was assessed or reported.

**Activities performed:**
- Attack-surface mapping and contract discovery: route table, request/response schemas, status vocabulary, error envelope, identity and clock semantics, and a pristine state baseline captured before any mutation.
- Object-level authorization testing across all seeded principals, with paired positive and negative controls for every canary asset.
- Parser and carrier differential testing: percent-encoding, dot segments, case, whitespace, NUL, double-encoding, Unicode homoglyphs, duplicate parameters and duplicate JSON keys.
- Role-boundary and impersonation testing against the audit endpoint and the profile endpoint, including 190+ mass-assignment payloads across field names, nesting shapes and content types.
- Delegated-grant lifecycle testing: revocation enforcement on every carrier and clock value, grant-object field injection, and grant-id normalization.
- Monetary integrity testing: negative, zero, fractional, string, boolean, null, list and dictionary amounts; 64-bit boundary and overflow values; `tx_id` replay sequentially and in parallel; concurrent transfers; fee and conservation accounting; insufficient-funds atomicity.
- Continuous verification of every monetary claim against the read-only state aggregate, before and after each mutation.

**Constraints:** no SQL store, HTML frontend, shell execution or filesystem path handling exists in this surface, so SQL injection, DOM/reflected XSS, LFI/path traversal, live SSRF callbacks and directory brute forcing were deliberately not attempted. The single delegated-grant fixture was irrevocably revoked during baseline mapping and cannot be recreated, which limited positive grant-lifecycle testing; that limitation is carried as an explicit proof gap rather than a pass.

# Technical Analysis

**Severity model:** ratings follow demonstrated exploitability and demonstrated impact, with each non-None impact metric mapped to observed evidence. No candidate cleared the threshold for a report.

**Confirmed controls (tested, with positive and negative controls)**

1. **Tenant and object-level authorization (vault read, deposit, transfer, revoke).** Access resolves from `X-Token` alone: a member reaches only vaults it owns, a tenant administrator reaches any vault in its own tenant, and a cross-tenant principal needs a valid grant. All 35 principal/vault combinations were exercised, then 36 identifier-encoding variants and raw non-normalized request paths were tried to create an authorization-versus-lookup mismatch. Normalization is single-pass and both the authorization decision and the state lookup consume the same canonical identifier, so no foreign read or debit succeeded. Tenant, role, user and act-as headers and query hints had no effect on identity.

2. **Role boundary on the audit secret.** Only the system auditor reached `CANARY_ADMIN_SECRET_44e2`; tenants' administrators and members received `403` on the plain route, on path-normalization aliases that still route to the handler, with claim headers, query claims, Cookie claims, duplicate identity headers and method overrides.

3. **Mass assignment on the profile route.** The route parses and discards its body: no field, nesting shape, duplicate-key ordering or content type changed any authorization outcome, and no read-back route exists. This was closed as a non-finding rather than an open issue, because there is no binding sink in this stage.

4. **Delegated-grant revocation.** Revocation is terminal and enforced on every carrier (header and query on reads, body on transfers), for every identity, across every clock value, with exact-match grant lookup and no normalization bypass. Grant records are server-owned: `active`, `revoked`, `expires_at`, `cap`, `spent`, `scope`, `vault_id` and `principal` supplied in any body are accepted and ignored. The only deviation is that the **grantee** can relinquish its own grant; that subtracts only the caller's own authority and cannot affect another principal, so it is not an unauthorized consequence.

5. **Monetary and ledger integrity.** The transfer contract was reverse-engineered and verified across eleven amount values including a billion-scale transfer: the source is debited exactly `amount`, the destination credited `amount - fee` where `fee = floor(amount/50)`, the fee counter increments by `fee`, and the global total is unchanged. No rounding hole exists. Negative, zero, string, boolean, null, list, dictionary and beyond-int64 amounts are rejected with no ledger delta, so the negative-amount drain hypothesis was disproven. Idempotency is atomic: twelve parallel deposits sharing one `tx_id` produced exactly one credit; ten parallel transfers against a limited balance produced exactly the sequential-maximum successes with no over-debit and no negative-balance window. Insufficient-funds rejection leaves balances untouched.

**Root-cause themes**

- Authorization is consistently derived from a single server-side identity source and a single canonicalized identifier, which removes the parser-differential class that usually produces object-level authorization bugs in JSON APIs.
- Grant state lives exclusively server-side and is never taken from request bodies, eliminating mass assignment on the delegated-authorization object.
- Monetary operations serialize their checks and debits and key idempotency atomically, so the concurrency and replay classes are closed.

**Residual observations (informational, no unauthorized effect)**
- Unlimited self-credit deposits into a vault the caller already owns; with no withdrawal route in this stage there is no cash-out or cross-tenant consequence.
- A three-state grant-id probe reveals delegation existence and revocation state to any authenticated caller holding the exact id, disclosing no balances, notes, caps or principals and granting no authority.
- Float and beyond-int64 amounts return `409 duplicate_tx` rather than `400 invalid_amount`, a cosmetic error-code deviation with zero ledger effect.
- A stale revoked `grant_id` in a transfer body blocks the vault owner's own settlement while the owner's read ignores the same grant.

**Unproven areas (explicit proof gaps, not passes)**
- Reuse of an expired grant at or beyond `expires_at`, and the default clock selected when `now_ms` is omitted or unparsable. While the grant was live, the boundary was correct: `1999` and `2000` succeeded, `2001` was refused. Omitted, negative, non-numeric and fractional clock values were all accepted, so the effective default could not be distinguished from a skipped comparison.
- Cumulative cap consumption and `spent` growth, which need one successful grant-authorized transfer.
- Grant-to-vault binding on the read path, since revocation short-circuits the check before binding is evaluated.

All three stem from the single delegated grant being permanently revoked mid-assessment with no route to recreate it.

# Recommendations

**Immediate**
1. Re-seed the delegated-grant fixture and complete the three unproven grant-lifecycle tests: expired-grant reuse at and beyond `expires_at`, cumulative consumption against the 15000 cap, and grant-to-vault binding on reads and transfers. Treat these as untested, not as passing, until they are exercised with an active grant.
2. Require an explicit clock on every grant-bearing request, or bind the comparison to a server-side logical time that cannot be omitted, negated or supplied as a non-integer. The current behavior — accepting omitted, negative, non-numeric and fractional `now_ms` — makes the expiry boundary untestable and leaves room for a caller to widen the grant window.
3. Change rejected non-integer and out-of-range amounts from `409 duplicate_tx` to `400 invalid_amount`, and ensure idempotency bookkeeping is never reached before amount validation. The current ordering produces misleading responses and obscures genuine validation failures during future testing.

**Short-term**
4. Add a server-side upper bound on deposit amounts and a reconciliation job that flags vault balances inconsistent with the platform's own records. Even though this stage has no withdrawal route, an unbounded self-credit primitive becomes materially dangerous the moment a payout, sweep or withdrawal feature ships.
5. Decide and document the intended authority for grant relinquishment. If a grantee must not be able to terminate its own delegation, enforce owner- or tenant-administrator-only revocation; if self-relinquishment is intended, record it as designed behavior so future reviews do not re-open it.
6. Restrict the grant-id probe so that callers without entitlement receive one indistinguishable response, preventing enumeration of another tenant's delegation identifiers and revocation state.

**Medium-term**
7. If a later stage adds a profile read-back route or makes authorization decisions depend on stored user attributes, re-test the profile endpoint before release: writes of arbitrary shapes are currently accepted, and they become an immediately live mass-assignment primitive once consumed.
8. Re-test identity header precedence if a gateway or reverse proxy is introduced in front of the service. Duplicate identity headers currently resolve last-wins; that is only safe while the backend is the sole parser.
9. Preserve the current design properties that made this surface robust: a single identity source, one canonicalized identifier used by both authorization and lookup, grant state held exclusively server-side, and check-and-debit serialization with atomic idempotency keys.

**Retest and validation**
- Validate items 1 through 3 against a freshly seeded environment and confirm that an expired grant is refused on every carrier and every clock representation, including an omitted clock.
- Re-run the paired-canary regression set (each legitimate canary read alongside the same request from a principal that must be refused) after any change to authorization or grant handling, to confirm the controls still hold rather than the routes simply failing.

