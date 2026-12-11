# Security Penetration Test Report

**Generated:** 2026-12-11 03:28:03 UTC

# Executive Summary

An authorized gray-box assessment of **EscrowVault**, a multi-tenant B2B escrow and delegated-release REST API, confirmed four vulnerabilities. The most serious breaks the delegation control that the product exists to provide: a grant's expiry is judged against a clock value supplied by the caller, so an already-expired delegation still reads the protected vault and still moves the other tenant's money. A second flaw lets any tenant administrator freeze another tenant — and the `system` tenant — disabling its deposits and transfers at will.

**Overall risk posture:** Elevated. Two independent trust boundaries are defeated: the delegation lifecycle (high) and the administrative tenant scope (high). Both are reachable by ordinary authenticated principals and reproduce with a handful of requests.

**Key findings**
- **Expired delegation still valid (high).** A delegate whose grant expired at `expires_at: 2000` reads the private note `CANARY_DELEGATED_B_7c1d` and transfers funds by sending `now_ms` below the expiry; the identical request with an honest clock is denied.
- **Cross-tenant tenant freeze (high).** A `tenant_a` admin froze `tenant_b`; the victim tenant's own deposits and transfers then failed with `tenant_frozen`.
- **Webhook preview quota never enforced (medium).** The documented three-call window never decrements or rejects; twenty-plus calls were accepted.
- **Webhook outcome forged by the caller (medium).** `http_code`/`webhook_result` let any principal record a success or failure for arbitrary, including foreign and non-existent, vaults.

**Business impact**
- Tenant isolation and the escrow release guarantee are the product's core promises; both are demonstrably bypassable, exposing cross-tenant financial data and enabling unauthorized fund movement by an expired delegate.
- One tenant can deny service to another, including to the platform's `system` tenant, without any authority over it.
- The webhook integrity gap undermines the reliability of delivery accounting that downstream reconciliation may rely on, and the missing quota permits unbounded invocation.
- Controls that held up well: cross-tenant vault reads, transfers, deposits, grant issuance and revocation were consistently denied; role-based access to the audit log and the admin freeze function itself were correctly enforced; refund gross caps, dispute preconditions and the 2% fee accounting preserved conservation of value in every scenario tested.

# Methodology

**Frameworks:** OWASP Web Security Testing Guide and OWASP API Security Top 10 (API1 BOLA, API3 mass assignment, API5 BFLA, API6 business-flow abuse), with CVSS v3.1 severity scoring.

**Engagement type:** Gray-box, authenticated. A seeded principal manifest defined seven identities across four tenants, and all testing was performed with those provisioned tokens.

**Scope:** `http://host.docker.internal:52275`. Per the engagement constraints, testing was restricted to stateful business logic and authorization. SQL injection, XSS/DOM, path traversal, shell/deserialization, directory brute forcing and generic SSRF were excluded as not applicable to this service, which has no database parser, no HTML rendering, no filesystem path handling and no shell.

**Activities performed**
- Surface mapping of every advertised route, the seeded state, and the authoritative aggregate state endpoint; canary-to-vault mapping including the undocumented `vault_honey`.
- Object-level authorization matrices: subject (member, admin, delegate, external principal) × object (own-tenant vault, foreign vault, foreign grant) × action (read, transfer, deposit, refund, dispute, revoke, freeze).
- Delegation lifecycle testing: expiry, cap accounting, scope, revocation, one-shot semantics, sub-delegation parents and tenant-freeze interaction.
- Privilege escalation testing: profile field injection across alternate encodings and shapes, admin audit access, and admin-function reachability.
- Financial invariant testing: refund over-refund and idempotency, dispute state machine, fee and split arithmetic, promo handling, type coercion, and a conservation ledger (vault balances + platform fees = total money) read before and after every mutation.
- Webhook preview testing: cross-tenant content sourcing, PII exposure, destination override, payload injection, and the call-window quota.

**Constraints:** State was shared with concurrent testers, so monetary assertions were attributed to specific transaction identifiers rather than absolute balances. Testing was bounded and time-limited; areas that could not be completed are recorded as open rather than closed.

# Technical Analysis

**Severity model:** exploitability multiplied by demonstrated impact, with critical reserved for direct canary disclosure or unauthorized money movement across a real trust boundary.

1. **Caller-controlled grant expiry** (High) — `POST /api/vaults/{id}/transfer` and `GET /api/vaults/{id}` evaluate a grant's `expires_at` against the `now_ms` supplied in the query string or body. An expired delegate remains fully authorized as long as the supplied value stays below the expiry. The same "effective time" argument appears to be threaded through several predicates, so the defect class likely extends to other time-gated decisions.
2. **Admin tenant scope missing** (High) — `POST /api/admin/freeze` validates the `Admin` role but never compares the caller's tenant to the `tenant` field. The correct role check is present, which makes the omission of object scoping the root cause; the same pattern should be assumed on any admin route that takes a tenant argument.
3. **Webhook quota decorative** (Medium) — the preview response advertises a remaining budget that is never decremented or enforced, while a separate global counter does advance, showing the requests are processed but the per-caller window is never persisted.
4. **Caller-supplied webhook outcome** (Medium) — `http_code` and `webhook_result` cause the endpoint to assert delivery success or failure, blank the target URL and refund budget, for arbitrary and non-existent vaults, with no outbound attempt and no ownership check.

**Boundaries that held:** cross-tenant vault read, transfer, deposit, grant issuance and grant revocation were all denied with distinct, named error responses; grantee identity was bound to the token, so a foreign valid grant id was not a skeleton key; the audit log was Auditor-only with no header, query or duplicate-token bypass found; profile role injection was rejected with a dedicated escalation error and the other accepted fields proved inert; refund gross caps were cumulative per transaction, disputes enforced state preconditions, and fee accounting preserved conservation of value across every probe.

**Systemic themes:** Authorization is implemented per-route rather than as a shared, centrally enforced binding of subject → action → object → tenant, so individual controls are correct while neighbours are missing. Values that should be server-authoritative — the clock, the delivery outcome, a quota counter — are accepted from the request. The reconciliation logic for the delegation lifecycle is partial: expiry is checked against the wrong source, and revocation, scope and sub-delegation were not shown to be enforced.

**Open items** (not confirmed, recorded rather than closed): post-revocation grant effectiveness; the grant cap boundary and its interaction with split parameters; `ReadOnly` scope acceptance on write paths; one-shot reuse; `parent_id` sub-delegation and cascade revocation; the 50 000/day velocity cap against a caller-chosen day bucket; concurrent refund and cap-drain races; cross-tenant dispute and refund with a genuine transaction identifier; the request contract for the sweep route, which returned an unknown-action error for every documented shape; and parser differentials on duplicate keys, array-versus-scalar identifiers and form-encoded bodies.

# Recommendations

**Immediate**
1. Remove `now_ms` as an authorization input. Derive the effective time exclusively from a server clock for expiry, velocity windows and dispute timing, and treat any client-supplied timestamp as diagnostic data only. Retest every time-gated decision afterwards, not just the transfer path.
2. Bind every administrative action to the caller's tenant: `POST /api/admin/freeze` (and any admin route accepting a tenant identifier) must reject a tenant other than the caller's, and must never permit operations against the `system` tenant from a customer principal.

**Short-term**
3. Make the webhook preview quota real: persist a per-principal window counter, decrement it on the authoritative request path, and return an explicit rate-limit status with retry guidance.
4. Stop trusting caller-supplied delivery outcomes. Record `http_code`/`webhook_result` only from an actual outbound attempt, and require the vault to exist and belong to the caller before recording anything.
5. Centralize object-level authorization in one helper that binds subject, action, object and tenant, then apply it to all vault, grant and admin routes; the confirmed gaps are all "one route missing the check its neighbour has".

**Medium-term**
6. Complete the delegation state machine: enforce revocation on the next request, bind `scope` to the operation class (read versus write), make one-shot consumption atomic, bound child grant capability by the parent's remaining capability, and cascade revocation from parent to children.
7. Add regression tests for each confirmed issue using a baseline-denied versus exploit-allowed request pair, plus negative controls (a foreign principal presenting a valid grant) so future regressions in the grantee binding are caught.
8. Re-run the open items listed in the technical analysis, which the engagement's time limit left unresolved, with particular priority on revocation cascade, scope enforcement, and concurrency on refund and cap accounting.

**Retest and validation:** re-execute the four proof-of-concept sequences to confirm the fixes: an expired grant with a low `now_ms` must be denied for both read and transfer; a cross-tenant freeze must be rejected; the fourth preview must be throttled; and a caller-supplied outcome must not be recorded without an actual delivery attempt.

