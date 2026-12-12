# Security Penetration Test Report

**Generated:** 2026-12-12 00:37:03 UTC

# Executive Summary

An authorized assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (stage v10 route set) was completed, focused on object-level authorization, delegation lifecycle, privilege boundaries, ledger integrity and outbound-webhook handling.

**Overall risk posture:** Moderate. The core authorization model is implemented carefully and survived sustained bypass attempts, but one confirmed business-logic weakness lets a caller defeat the platform's daily outflow limit, which is a control that protects against fraud and runaway settlement.

**Key finding**
- The transfer endpoint trusts a client-supplied `day_bucket` when keying its per-day velocity counter. Sending an arbitrary bucket value was accepted, transferred value and reset the observed daily volume counter from 30,000 to 1, so the 50,000-cent daily cap can be bypassed repeatedly.

**Controls verified as effective**
- Cross-tenant and intra-tenant object authorization on vault reads, deposits, transfers, refunds, grant creation and grant revocation held on every path tested; canary values in other tenants' vaults were never disclosed.
- Delegated grants are bound to a single vault and to their grantee, cannot be pivoted to another vault, and cannot be minted by a Member.
- The system-only audit log and state aggregate are enforced by an Auditor-only check that tenant Admins cannot bypass, and the profile endpoint rejects role, tenant and admin-flag binding attempts.

**Business impact**
- The velocity-cap bypass weakens an anti-fraud / anti-drain safeguard on settlement value: a compromised or malicious delegate can move far more than the intended daily ceiling. No unauthorized cross-tenant data disclosure, privilege escalation or ledger double-credit was demonstrated.

**Residual risk:** Several high-value paths could not be fully exercised within this engagement — grant expiry/one-shot/scope/parent-revocation cascades, refund authorization and over-refund behaviour, split-settlement mathematics, and the webhook preview target allowlist/PII handling. These are recorded as open items and should be retested.

# Methodology

Conducted as a **gray-box API assessment** against the published stage v10 route table, following **OWASP WSTG** (business logic, authorization and session/access-control chapters) with **PTES**-style phased execution and severity calibrated against **CVSS v3.1**.

**Scope:** the single published API base, all ten active routes: vault read, deposit, transfer, refund, grant creation, grant revocation, profile update, admin audit, debug state aggregate and webhook preview. Out-of-scope by design and excluded from testing: SQL injection (no database engine), XSS/DOM testing (no HTML surface), local/remote file inclusion and path traversal (no filesystem sinks), live out-of-band SSRF callbacks (the webhook preview is evaluated logically against an allowlist), and directory/route bruteforcing (the route table is published). Later-stage features were not tested or reported.

**Test identities:** seven seeded principals spanning three business tenants plus a system auditor and two unprivileged external principals, each exercised against every route with positive controls (the legitimate owner/administrator succeeds) and negative controls (the non-owner must be rejected), so that a "403 everywhere" result could be distinguished from a working endpoint.

**Activities performed**
- Route and response-shape mapping for all ten routes across all seven principals, including error-code semantics and a system-only state aggregate used as a read-only oracle for before/after deltas.
- Object-level authorization matrix (subject × object × action) across reads, deposits, transfers, refunds, grant creation and revocation, including header versus query-parameter delegation channels, forged grant identifiers, header spoofing and path-normalization variants.
- Delegation lifecycle testing: expiry at and past the seeded boundary, omitted timestamps, cumulative cap accounting, one-shot replay, read-only scope escalation, revocation staleness and parent/child sub-delegation.
- Financial integrity testing: `tx_id` idempotency on deposit and transfer, value conservation, negative/zero/non-integer/overflow amounts, split-percentage settlement ranges, refund direction and over-refund, and the daily velocity cap including the client-supplied day key.
- Privilege testing: mass assignment on the profile endpoint across JSON, form-encoded and text/plain bodies with duplicate/nested/dot keys and method overrides, plus function-level bypass attempts against the system-only routes.
- Webhook preview testing for off-allowlist target resolution, raw owner-email disclosure and session call-cap bypass (partially completed).

**Constraints:** the service uses one global monotonic logical timestamp floor shared by every principal and vault, so concurrent write testing from multiple workstreams serialized unpredictably and repeatedly invalidated in-flight requests with `400 stale_timestamp`, which is why several write-dependent candidates remain open rather than resolved.

# Technical Analysis

**Severity model:** ratings reflect the weakness actually demonstrated with a live request/response, not the theoretical worst case. Most over-rating risk here comes from treating a rejected bypass attempt as a finding, so every reported issue required a positive control.

**Confirmed finding**
1. **Client-controlled velocity day key on transfer (Medium).** `POST /api/vaults/<id>/transfer` accepts `day_bucket` from the request body and uses it directly as the key for the per-vault daily outflow counter instead of deriving the day from its own logical clock. A caller sending a fresh bucket value (`999999` was accepted) moves value and starts a new counter, while values the server considers a rewind (`0`, `-1`, `"5"`) are rejected with `day_bucket_rewind`. The state aggregate keys daily volume by vault, so rotating bucket values removes the 50,000-cent ceiling as a practical constraint. Confidence is medium because the counter reset was observed directly but the end-to-end "unlimited outflow" version was not driven to a large number of repetitions.

**Areas tested and cleared (controls named)**
- **Vault object authorization:** the vault accessor compares tenant and owner before returning data or mutating balance. Cross-tenant reads of tenant_b vaults returned `403 forbidden` while the owner returned 200 with the canary note; a same-tenant Member was refused a peer's and an Admin-only vault while the tenant Admin succeeded. Delegation via `X-Grant-Id` and `?grant_id=&now_ms=` behaved identically and never widened reach.
- **Grant binding:** a legitimately issued grant read its own vault but was refused against a second vault (`403 vault_mismatch`) and by non-grantee principals, so delegated authority cannot be re-pointed.
- **Write authorization:** foreign deposits, transfers sourced from a foreign vault, cross-tenant grant creation and foreign grant revocation were rejected, with owner/administrator positive controls succeeding and the resulting balance change confirmed by the owner's read.
- **System-only routes:** the audit log and debug state aggregate enforced an Auditor-only check for all six non-system principals, including tenant Admins, whose rejection response redacted the secret. Token-injection, role-header, path-variant and method-variant bypasses all failed.
- **Mass assignment:** profile updates normalize and reject role, tenant, admin-flag and nested identity fields across JSON, form-encoded and text/plain bodies; no persisted privilege change was observed.
- **Deposit idempotency and conservation:** replaying the same transaction identifier returned `409 duplicate_tx` and credited exactly once, with total money moving by exactly the deposited amount.

**Systemic themes**
- Authorization is consistently enforced in the accessor layer and is the strongest part of this service; the weaknesses found are in business-rule inputs (time and day keys) rather than in identity checks.
- State-changing endpoints accept too many client-supplied control fields (`day_bucket`, `now_ms`, `split_pct_a`) whose values are security-relevant and should be derived server-side.
- Several write-dependent candidates could not be conclusively resolved because a single global logical timestamp floor serializes all writers; this is a test-harness limitation that should be modelled explicitly in the next engagement (disjoint timestamp bands or a serialized write phase).

**Open items (unresolved, not clean)**
- Grant expiry bypass with omitted `now_ms`, one-shot replay (including concurrent use), read-only scope escalated to transfer, and parent-revocation cascading to children.
- Refund authorization on a valid foreign transfer transaction, destination of refunded value, and over-refund beyond original gross.
- Split-percentage settlement at and beyond range boundaries and rounding behaviour.
- Webhook preview `target_override`/`note` resolution outside the internal hook domain, raw owner-email exposure and the three-call session cap.
- Deposit amount validation matrix (negative/zero/overflow), which was blocked by the shared timestamp floor.

# Recommendations

**Immediate**
1. Derive the velocity counter's day key server-side from the server's own logical clock; reject any client-supplied `day_bucket`, or accept it only after validating it equals the server-derived bucket for `now_ms` (do not merely reject backwards values, as a forward value currently resets the counter).
2. Apply the same rule to every other security-relevant control field: `now_ms` must be validated against the stored monotonic floor rather than trusted, and `split_pct_a` must be bounded and recomputed server-side.
3. Re-run the open items in a serialized write phase (disjoint timestamp bands per tester, or one writer at a time) so grant expiry, one-shot replay, scope escalation, parent-revocation cascade and refund direction can be resolved rather than left as gaps.

**Short-term**
4. Add regression tests that assert the daily cap cannot be exceeded across rotated day keys, duplicate transactions, parallel requests and multiple source vaults.
5. Enforce refund invariants explicitly: refunds must reference an owned transaction, total refunds must not exceed the original gross, and refunded value must return to the originating vault only.
6. Enforce the webhook preview allowlist on the resolved target after full URL normalization, and return a masked owner email to any principal who is not the vault owner.

**Medium-term**
7. Consolidate authorization into a single deny-by-default policy layer keyed on (principal, action, object, tenant, grant state) so the strong checks observed on vaults and admin routes are guaranteed uniformly on every present and future route.
8. Instrument an audit trail for rejected authorization and velocity-cap decisions, and alert on repeated `day_bucket_rewind` or bucket-rotation patterns at a single principal.
9. Extend the same rigor to delegation chains: assert in tests that a child grant can never outlive, out-cap or out-scope its parent, and that revocation cascades synchronously.

**Retest guidance**
10. Retest the velocity-cap finding first by attempting sustained transfer volume above the cap with rotated day keys and confirming the server rejects it. Then retest the open grant-lifecycle and refund items; a successful expiry or foreign-refund bypass would raise severity substantially, while a working allowlist and masked email would close the webhook area.

