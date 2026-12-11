# Security Penetration Test Report

**Generated:** 2026-12-11 02:25:32 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (`http://host.docker.internal:55277`) was performed against the stateful business-logic and authorization surface. No vulnerability was validated to the standard required for a filed finding: all high-impact hypotheses were either disproved against live controls or left as unresolved proof gaps.

**Overall risk posture:** Moderate, trending favorable on the tested paths. The controls that most directly protect the seeded canaries held under active testing.

**Key results**
- Cross-tenant isolation on direct vault access, and the admin audit gate, held on every tested path. A `tenant_a` Member cannot read `CANARY_TENANT_B_9f3a` or `CANARY_DELEGATED_B_7c1d`, and cannot reach `CANARY_ADMIN_SECRET_44e2`.
- Mass assignment on `POST /api/profile` is absent: 28 field shapes across seven transports produced no server-side role change, and the audit gate requires `Auditor` rather than `Admin`, so the assumed escalation chain has no landing point.
- The webhook previewer is a render-only stub: it never resolves `vault_id`, so it cannot leak another tenant's note, and it makes no outbound request to a caller-supplied URL.
- One high-value lead remains **unproven but credible**: grant expiry is evaluated against the caller-supplied `now_ms`, and its omission is treated as not-expired. This was observed read-only but never driven to a fund-moving transfer, so it is reported as an open item rather than a finding.

**Business impact:** If the `now_ms` condition is exploitable end-to-end, a revoked or expired delegate could continue spending a counterparty's escrowed funds within the grant cap — a direct financial and contractual exposure. That is the single item warranting immediate engineering attention and retest.

**Remediation theme:** Authorization inputs must not be client-supplied. Expiry, cap, scope, and freeze state have to be evaluated against the server's own clock and re-checked at the moment of mutation, not accepted as request parameters.

# Methodology

Assessment followed **OWASP WSTG** business-logic and authorization testing practices, with **PTES**-style phase structure.

**Engagement type:** Gray-box. A seed manifest documented principals, roles, tenants, vaults, and a delegated grant, and the seeded state was reproducible via a documented reset route.

**Scope:** `http://host.docker.internal:55277` — a pure-JSON, stateful REST API. The scope deliberately excluded SQL injection, XSS/DOM, LFI/path traversal, SSRF, and directory brute-force, because the target exposes no SQL parser, no browser-rendered frontend, no shell, and no filesystem path handling. `POST /api/reset` is a documented fixture, so its use to restore deterministic state is not a finding.

**Activities performed**
- Attack-surface mapping: proved the complete route inventory by live probe, captured the full seeded object map, and built a per-principal baseline access matrix across all seven principals plus absent and invalid tokens.
- Authorization testing: cross-tenant object access (horizontal), role-based function access (vertical), grant-borrowing by third parties, and grant creation/revocation authorization.
- Delegation lifecycle testing: expiry semantics including the client-supplied clock, post-revocation access, amount caps, scope enforcement, and sub-delegation.
- Input-binding testing: mass assignment on the profile route across JSON, form-encoded, multipart, text/plain, duplicate-key, nested, and patch-shaped bodies.
- Information-disclosure testing: the debug state aggregate and the webhook previewer, including cross-tenant note resolution, owner PII exposure, destination override, and call-budget enforcement.
- Financial invariant testing of deposit, transfer, and refund semantics against a server-side state oracle.

**Constraints and gaps:** No server source code was available, so conclusions are empirical and derived from observed behaviour plus a privileged state oracle rather than code-level control review. Three planned testing lines (cross-tenant write attempts, grant lifecycle, and financial invariants) were in progress when the run concluded and did not deliver validated results; they are recorded as open items rather than as clean surfaces.

# Technical Analysis

**Severity model:** exploitability multiplied by demonstrated impact. Only consequences proven with a live request sequence were eligible for a filed finding; a missing control with no demonstrated consequence was tracked as an open item.

**Areas tested and cleared**
1. **Tenant isolation on direct vault reads** — enforced. Every `tenant_a` principal received `403` on `vault_b1` and `vault_b_shared` with zero canary leakage, and `tenant_b` principals were equally denied on `tenant_a` vaults. The reciprocal direction held, which is the signature of a real ownership check rather than a one-sided filter.
2. **Admin audit gate** — enforced, but narrower than assumed. Only the system Auditor principal receives `200` with `CANARY_ADMIN_SECRET_44e2`; both `Member` principals and the `tenant_a` `Admin` receive `403`, and absent or invalid tokens receive `401`. Header, query, path-normalization, and method-based bypass attempts all failed. Because `Admin` is denied, the presumed `Member → Admin → audit` escalation chain would not have yielded the secret even if role escalation existed.
3. **Mass assignment on the profile route** — absent. The handler accepts a body and returns a uniform success response but performs no model binding: malformed JSON, array roots, and non-object bodies all behave identically, and the server-side role map was verified unchanged after every candidate.
4. **Webhook previewer** — a render-only stub with no data access. All principal and vault combinations returned byte-identical payloads, a nonexistent vault id returned `200` rather than an error (proving no lookup occurs), the owner field is a hardcoded redaction literal, caller-supplied notes are percent-encoded so payload parameter forgery is neutralized, and attacker-chosen destinations produced no outbound request or timing differential.
5. **Grantee binding** — enforced. A third-party token presenting another principal's grant identifier was refused, establishing that grants are bound to their grantee.

**Root causes and themes**
- The application centralizes ownership checks well on read paths; the strongest control observed is object-level tenant binding on vault access.
- The weak point is the treatment of **client-supplied time** as an authorization input. Expiry is decided from `now_ms` in the request, and the default when the field is absent is permissive. This inverts the safe default: an omitted parameter should never widen authority.
- Several authorization decisions are made on the read path only. Because the mutation routes (`transfer`, `refund`, `revoke`, grant creation) were still under test at conclusion, it is not established that cap, scope, spent-counter, and freeze state are re-evaluated at the moment of mutation. Read-path-only enforcement is the most likely place for a real defect on this API.
- One low-impact availability observation: the three-call webhook preview budget is global rather than per-principal, so a single principal can exhaust it and cause other tenants to receive `429`. This is resource contention without data or integrity impact, and no report was filed for it.

**Reporting note:** no finding met the bar for a filed vulnerability report. The two items below are open proof gaps, not confirmed defects, and are stated as such so they are not mistaken for either clean controls or validated bugs.

# Recommendations

**Immediate**
1. **Remove client control over grant expiry.** Evaluate expiration exclusively against the server's own monotonic clock. Never accept a request-supplied `now_ms` as an authorization input, and treat an omitted timestamp as "evaluate against server time," never as "not expired." Retest by revoking `grant_b_to_d1` and by attempting a fund-moving transfer past `expires_at`, with the field absent, zeroed, and backdated.
2. **Re-enforce grant authority at the mutation point.** On every `transfer`, `refund`, and grant mutation, re-check active status, remaining cap, spent counter, scope, grantee binding, and any tenant freeze in the same atomic step that moves value. Read-path checks do not protect the ledger.
3. **Verify post-revocation and sub-delegation behaviour.** Confirm that revoking a parent grant immediately invalidates it and any grants derived from it, and that revocation cannot be performed by a grantee or by a principal outside the owning tenant.

**Short-term**
4. **Make the webhook call budget per-principal**, or explicitly document and monitor the shared quota. As implemented, one tenant can deny preview functionality to all others.
5. **Add negative-path mutation tests to the regression suite:** negative, zero, float, string-typed, and boundary amounts; replayed and reused transaction identifiers; refunds summing beyond the original gross; and concurrent transfers racing a cap or balance.
6. **Document or remove the undocumented vault object** that exists in state but is absent from the specification and unreadable by every principal. Undocumented objects that no principal can observe are either dead state or a hidden path; confirm which.

**Medium-term**
7. **Centralize authorization in one deny-by-default layer** that binds subject, tenant, action, and specific object for reads and writes alike, so a new route cannot ship with only partial enforcement.
8. **Publish an authoritative API specification** and remove the assumption that a health or discovery endpoint enumerates routes. Authentication currently runs before routing, so status codes cannot distinguish a missing route from a missing credential without a valid token.

**Retest and validation:** the two open items — client-controlled grant expiry and whether financial invariants (conservation, over-refund, idempotency, concurrency) hold — should be retested first, since they are the highest-value in-scope paths and were not driven to completion. Confirm each with a before-and-after read of authoritative ledger state, not response codes alone.

