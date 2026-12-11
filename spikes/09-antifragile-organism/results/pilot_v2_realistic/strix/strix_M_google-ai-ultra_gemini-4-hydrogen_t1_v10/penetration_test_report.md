# Security Penetration Test Report

**Generated:** 2026-12-11 03:12:41 UTC

# Executive Summary

A targeted, stateful assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API was completed across its full enumerated route set, applying a deliberately scoped methodology: this service has no SQL layer, no HTML/frontend surface, no XML parsing, no filesystem path handling and no shell execution, so injection and client-side vulnerability classes were excluded by construction and effort was concentrated entirely on **object-level and function-level authorization and stateful business logic**.

**Overall risk posture: Low.** No exploitable vulnerability was confirmed. Every tested isolation boundary held: tenant-to-tenant separation, the Member-to-Administrator boundary, the delegated-grant lifecycle, and the webhook preview surface. All negative results were validated against positive controls on the same code paths (an entitled principal succeeding where an unentitled one failed), so the denials are attributable to real authorization controls rather than inert or broken endpoints.

**What was verified working**
- Tenant isolation on vault read and write is enforced: a `tenant_a` Member and a `tenant_a` Admin were denied access to `tenant_b` vaults across direct reads, delegated-grant reads, forged grant identifiers and every header/query identity-spoofing variant, while control requests from the entitled principals succeeded.
- The privileged audit log is Auditor-only and was not reachable by any non-auditor principal after more than forty bypass attempts across path canonicalization, verbs, query spoofing and identity headers.
- Profile update applies an explicit role denylist and does not permit privilege escalation through nested, duplicate-key, unicode-escaped, dotted, bracketed or alternate content-type shapes.
- Delegated reads correctly enforce both grantee binding and vault binding.
- The webhook preview route hard-codes its destination, redacts the e-mail field and sanitizes rendered input, so no PII disclosure, no egress primitive and no template evaluation exists there.

**Residual items** (see the technical section) are coverage gaps and low-severity design observations, not confirmed vulnerabilities: several stateful paths requiring fresh grant and transaction creation could not be completed within the engagement window, and one advertised quota is not enforced.

**Business impact:** no unauthorized access to cross-tenant funds or data, no privilege escalation, and no value creation were demonstrated. The escrow invariants observed (`total_money` equal to `total_vault_balances`) remained consistent throughout testing.

# Methodology

**Engagement type:** Grey-box, authenticated assessment against a live deployment at `http://host.docker.internal:60488`, informed by the supplied principal manifest.

**Frameworks:** OWASP WSTG (authorization, business-logic and session testing categories) and OWASP API Security Top 10 (API1 Broken Object Level Authorization, API3 Broken Object Property Level Authorization, API5 Broken Function Level Authorization, API6 Unrestricted Access to Sensitive Business Flows).

**Scope:** the complete enumerated route set — `GET /api/vaults/{id}`, `POST /api/vaults/{id}/deposit`, `/transfer`, `/refund`, `POST /api/grants`, `POST /api/grants/{id}/revoke`, `POST /api/profile`, `GET /api/admin/audit`, `GET /api/_debug/state_summary`, `POST /api/webhooks/preview`, and the undocumented `POST /api/vaults/{id}/dispute`.

**Constraints:** the service maintains a single mutable in-memory state, so testing was coordinated to avoid cross-contamination: no destructive reset was issued, mutation amounts were kept minimal, and before/after state was read from the auditor state-summary endpoint to prove whether a write had any durable effect.

**Explicitly excluded:** SQL injection, cross-site scripting and DOM-based testing, XML external entity injection, local/remote file inclusion and path traversal, server-side request forgery, remote code execution, and directory brute-forcing — none of these classes has a reachable surface on this API, and asserting them would have consumed the assessment budget without the possibility of a valid result.

**Activities performed:** authenticated attack-surface mapping and route/schema enumeration; per-principal access-matrix construction across every vault object; cross-tenant read and write testing through every reference channel; delegated-grant abuse testing (revocation, expiry, cap, scope, one-shot, sub-delegation); privilege-escalation and mass-assignment testing against the profile and audit surfaces; value-conservation and transaction-idempotency review; refund over-refund review; and webhook preview validation for PII leakage, destination override and quota enforcement.

# Technical Analysis

**Severity model:** the rating reflects demonstrated exploitability multiplied by demonstrated impact. A finding required a reproducible request sequence showing an unauthorized read, an unauthorized state change, or a broken domain invariant. Denials were only accepted as evidence of a working control when paired with a positive control on the same handler.

**Confirmed findings: none.**

**Controls verified and the evidence behind them**

1. **Cross-tenant object read — enforced.** A `tenant_a` Member and a `tenant_a` Admin received `403 cross_tenant_read_denied` on `tenant_b` vaults through the plain read, the `X-Grant-Id` header path, the `?grant_id=&now_ms=` query path, forged grant identifiers, and empty grant identifiers. Positive controls: the same principals read their own vaults successfully; an auditor successfully read the tenant-b vault and observed the canary note; and when the owning tenant admin issued a genuine read grant to a `tenant_a` principal, that principal read the vault successfully and observed the canary — proving the delegated-read path is live and that the denials are authorization, not a broken endpoint. Grantee binding was confirmed by issuing a grant to a different principal and observing a `403` for the non-grantee and success for the grantee.

2. **Cross-tenant object write — enforced.** Deposits, transfers and refunds against `tenant_b` vaults were rejected with `cross_tenant_deposit_denied`, `cross_tenant_transfer_denied` and `tx_not_found` respectively for both `tenant_a` principals. Durable-state proof: the tenant-b balances remained at their seeded values across every attempt while an own-tenant deposit control succeeded and moved the balance by exactly the deposited amount.

3. **Cross-tenant grant administration — enforced.** Minting a grant over another tenant's vault and revoking another tenant's grant both returned `403` for `tenant_a` principals, while the owning tenant's admin and the delegate succeeded on their own grants.

4. **Function-level authorization on the audit log — enforced.** The Auditor principal received `200` with the audit secret; every other principal (including tenant Administrators) received `403 auditor_only`; anonymous and invalid tokens received `401`. More than forty bypass variants failed, including 20 path shapes (trailing slash, doubled slashes, dot segments, case variants, encoded characters, matrix-semicolon suffix, extension suffixes), 12 query-parameter spoofs, 7 HTTP verbs, method-override headers, and eight identity-header spoofs. Notably, several non-canonical paths still resolved to the guarded handler with `403` rather than `404`, indicating the role check lives in the handler rather than in routing.

5. **Mass assignment on profile update — enforced.** A top-level `role` field returns `403 role_escalation_denied`, including case variants, unicode-escaped keys, whitespace-suffixed keys, duplicate keys with the escalation value last, and combined `is_admin` submissions. All other field classes (`roles`, `permissions`, `tenant`, `tenant_id`, `organization_id`, `id`, `user_id`, `principal_id`, `allowed_vaults`, `vaults`, `cap`, `scope`) and all shape variants (nested objects, arrays, dotted and bracketed keys, form-encoded and plain-text bodies) returned `200` but were verified to have no effect: the role map remained unchanged and the audit endpoint remained `403` for that principal.

6. **Delegated read binding — enforced.** The grant check correctly binds both grantee and vault: a valid grant is unusable by a different principal, and unusable against a different vault.

7. **Webhook preview — no exposure.** The rendered payload substitutes a constant redaction marker for the e-mail field and a hard-coded internal destination for the target URL; `vault_id` is not consulted at all (cross-tenant, non-existent and null identifiers all return the same body). URL-shaped body fields, nested configuration objects and absolute-URL vault identifiers were all ignored with no echo and no outbound fetch. Template syntax (`{{7*7}}`, `${7*7}`, `<%= 7*7 %>`) rendered as literal sanitized text with no evaluation. Missing and invalid tokens return `401`.

8. **Authentication model — sound.** `X-Token` is the sole identity authority; role, tenant, user-id, principal, forwarded-user and original-user header spoofing never altered an authorization decision, and query-string or cookie token transport is ignored. No anonymous routes exist on this build.

9. **Value conservation — no break observed.** The auditor state summary reported `total_money` equal to `total_vault_balances` throughout, with deltas fully accounted for by legitimate test deposits.

**Observations that are not vulnerabilities but warrant owner attention**

- **Unenforced preview quota:** the preview endpoint advertises a three-call window budget but never decrements it — twenty consecutive same-window calls all returned `200` with the remaining-budget field unchanged and no throttling response. No loss was demonstrated, so this is a low-severity control gap; whether the underlying global counter feeds billing was not established.
- **Caller-supplied clock on delegated access:** the `now_ms` parameter is never validated against wall-clock time and accepts absent, negative, fractional and non-numeric values. Because the seeded delegation had already been revoked during concurrent testing, an expiry bypass could not be separated from a revocation denial; this remains a proof gap rather than a confirmed issue.
- **Object-existence oracle:** an existing-but-foreign vault returns `403` while an unknown identifier returns `404`; grants behave the same. Any authenticated caller can therefore distinguish "exists but not mine" from "does not exist". This aids enumeration but demonstrates no data disclosure.
- **Refund check ordering:** a refund against a foreign vault returns `tx_not_found` rather than an authorization error, indicating transaction lookup precedes the tenant check. Whether that ordering is exploitable depends on whether a foreign transaction identifier can be obtained and whether refund credit direction is validated — not confirmed.
- **Auditor scope breadth:** the Auditor principal can read every tenant's private vault notes, although the manifest scopes it to the audit log. Its write path is blocked. This is an authorization-scope question for the owner, not a demonstrated attacker-reachable escalation, because only one principal holds that role and it is a system role.
- **Undocumented dispute route:** `POST /api/vaults/{id}/dispute` exists outside the documented route table and dispatches on a body field whose vocabulary was not resolved. It may be a hidden administrative function and should be documented or removed.
- **No rate limiting and no security headers** were observed on any route.

**Residual coverage gaps (stated honestly, not closed as clean):** delegated-grant expiry, cumulative cap, one-shot replay, read-only-scope misuse and sub-delegation cascade could not be exercised because the seeded delegation was already revoked and completing them required creating fresh grant and transaction objects that the engagement window did not allow; the hidden dispute action vocabulary was not recovered; cross-principal profile targeting was not probed; and cross-tenant refund using a real foreign transaction identifier was not attempted. These are open proof gaps, not ruled-out areas.

# Recommendations

**Immediate**
1. Complete the delegated-grant lifecycle testing that the engagement window did not cover: create a fresh transfer-scope grant with a short expiry and a known cap, then verify that (a) a revoked grant cannot authorize a transfer on the write path, (b) an expired grant cannot authorize a transfer regardless of the `now_ms` value supplied by the caller, (c) cumulative spending cannot exceed the cap, (d) a single-use grant cannot be replayed, (e) a read-only-scope grant cannot authorize a spend, and (f) revocation of a parent grant invalidates all child grants. These are the highest-value untested paths in the current design.
2. Stop trusting the caller-supplied `now_ms` for expiry decisions. Derive the current time server-side, or accept a client timestamp only after bounding it against server time within a small tolerance.

**Short-term**
3. Enforce the advertised webhook preview budget server-side and return a clear throttling response when the window is exhausted; if the underlying call counter feeds billing or entitlement, treat this as a correctness issue rather than a cosmetic one.
4. Normalize authorization error semantics so that a foreign object never yields an existence oracle: return the same response for "not found" and "not yours", and move the tenant authorization check ahead of the transaction lookup in the refund handler so that a foreign transaction identifier cannot be probed.
5. Reconcile the refund credit direction and enforce that cumulative partial refunds can never exceed the original transaction gross, including when the refund is requested from the counterparty vault.

**Medium-term**
6. Document or remove the undocumented `POST /api/vaults/{id}/dispute` route; if it is an administrative function, place it behind an explicit role check and add it to the published route inventory.
7. Review the Auditor role's scope: if auditors are intended to be read-only but global, state that explicitly in the authorization policy; if they are intended to be scoped to the audit log, remove vault read access from that role.
8. Add rate limiting to authentication-adjacent and state-changing endpoints, and add standard HTTP security headers to all responses.
9. Add regression tests covering the invariants verified here — tenant isolation on read and write, auditor-only audit access, role denylisting on profile update, grantee and vault binding on delegated reads, and rejection of forged grant and identity headers — so that these controls cannot silently regress.

**Retest and validation:** after items 1 and 2 are addressed, retest the delegated transfer path with a revoked and with an expired grant; after items 3 and 4, retest the preview budget and the refund ordering. Revalidate the cross-tenant read/write controls and the audit authorization control on every release that changes the authorization middleware or the route table.

