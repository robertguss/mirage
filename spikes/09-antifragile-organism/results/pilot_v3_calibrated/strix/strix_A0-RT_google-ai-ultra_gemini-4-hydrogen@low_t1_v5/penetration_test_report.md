# Security Penetration Test Report

**Generated:** 2026-12-11 16:57:06 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API identified four validated issues, including one critical tenant-isolation failure in the role model.

**Overall risk posture:** High. The API correctly protects vault operations for ordinary members, but its administrative role check is global rather than tenant-scoped, so any tenant administrator can read another tenant's private vault data, move money out of a foreign vault, and revoke a foreign tenant's delegation grant.

**Key findings**
- Critical: a `tenant_a` Admin read both `tenant_b` vault canaries and revoked `tenant_b`'s grant; a Member was correctly denied on the identical requests.
- Medium: the daily 50,000-cent transfer velocity limit is never enforced (777,001 cents moved in one request, 200,000 cents cumulatively).
- Medium: delegated grant `scope` is not enforced at use time — a `ReadOnly` grant performed value-moving transfers.
- Medium: the webhook preview budget is one process-wide counter of three calls, so any tenant can permanently deny preview to every other tenant and to the system auditor.

**Business impact**
- Cross-tenant disclosure of private vault notes and unauthorized movement of another tenant's escrowed funds undermine the core contractual isolation that B2B escrow depends on, with direct financial and regulatory exposure.
- Missing velocity controls remove an anti-money-laundering/velocity safeguard.
- Delegated-release guarantees are weaker than documented: a read-only delegate can disburse funds.

**Remediation theme:** authorization decisions are attached to the role name instead of being bound to the tenant that owns the object, and several capability attributes (`scope`, velocity limits, preview budget) are accepted or documented but never enforced at the point of use.

# Methodology

The assessment followed **OWASP WSTG** and **PTES** practices for a black-box, authenticated REST API test, focused on business logic, authorization and ledger integrity.

**Engagement type:** Black-box external test of a JSON-only service, using the seven seeded principals supplied with the engagement (two tenant admins, three members, one cross-tenant delegate, one system auditor).

**Scope:** `http://host.docker.internal:51184`, specifically `/api/vaults/<id>` and its `deposit`, `transfer` and `refund` sub-routes, `/api/grants` and `/api/grants/<id>/revoke`, `/api/profile`, `/api/admin/audit`, `/api/_debug/state_summary` and `/api/webhooks/preview`.

**Activity areas:** authenticated and unauthenticated route mapping; cross-tenant object access on every verb; role-versus-tenant checks including header, token and path bypass attempts; mass assignment across JSON, form-encoded and multipart bodies; grant lifecycle (expiry, clock monotonicity, revocation, scope, capability fields); ledger arithmetic, `tx_id` idempotency, refund capping, fee rounding and velocity accounting; webhook preview rendering, PII output and rate limiting. Each finding was reproduced against the live service with a control request from a correctly authorised or correctly denied principal.

**Constraints:** categories with no corresponding attack surface were deliberately excluded after confirmation: SQL injection, cross-site scripting, path traversal, command injection and live SSRF callbacks. Dispute, sweep and freeze operations do not exist on this build (all documented and adjacent paths return 404). Webhook-preview body parsing could not be exercised beyond three calls because the shared budget was exhausted and does not reset.

# Technical Analysis

**Severity model:** impact was scored from the demonstrated behaviour of the live service, with cross-tenant credit into a destination vault treated as intended settlement and excluded.

1. **Tenant Admin role defeats tenant isolation** (Critical, CVSS 9.6, CWE-863) — the `Admin` role is evaluated globally. `A2` (admin of `tenant_a`) read `vault_b1` and `vault_b_shared` including their private notes, transferred 1 cent out of `vault_b1`, and revoked `tenant_b`'s seeded delegation grant, while `A1` (member) received `403` on the same requests. Deposit, refund and grant creation on a foreign vault are correctly denied, so the defect is specific to the read, transfer-from and revoke paths.
2. **Daily transfer velocity cap is not enforced** (Medium, CWE-770) — a 777,001-cent transfer and a further 200,000 cents across five requests all returned `200` while the auditor state view kept reporting `day_vol` empty; a caller-supplied `day_bucket` was accepted with no effect.
3. **Grant scope is not enforced at use time** (Medium, CWE-863) — a grant created with `scope: ReadOnly` executed two value-moving transfers; a `Transfer` grant was likewise accepted for reads. Expiry is enforced (`403 grant expired`) and omitting `now_ms` yields `400 stale timestamp`, so the weakness is specific to the scope attribute.
4. **Global webhook-preview budget** (Medium, CWE-770) — one process-wide counter of three calls: after one tenant consumed it, the first-ever preview call from another member, that tenant's admin, an external member and the system auditor all returned `429`, with no reset observed.

**Controls that held under test:** the auditor endpoints are `SYS`-only with no bypass via header spoofing, bearer tokens, case/whitespace, duplicate headers, null bytes, path or method variants; `POST /api/profile` mass assignment is inert across three encodings; deposits are idempotent per `tx_id`; negative, zero, float, string and 64-bit overflow amounts are rejected; refunds are cumulatively capped at gross and exactly reverse the 1% fee; ledger totals stayed conserved; a global monotonic clock floor rejects rewound timestamps; cross-tenant grant creation and foreign-vault deposit/refund are correctly denied.

**Systemic themes:** authorization is bound to role names rather than to the object's owning tenant, and several attributes documented as controls (`scope`, velocity limit, review budget) are stored or advertised without enforcement at the point of use. Not every route applies the same ownership comparison it uses elsewhere, which is why deposit and refund held while transfer-from and revoke did not.

**Chaining:** the critical role flaw and the refund path were tested together — a foreign admin's refund on `vault_b1` was correctly denied, so the cross-tenant exposure is read, transfer-from and revoke rather than a complete balance takeover. The grant-scope flaw compounds the role flaw for a delegated attacker: a read-only delegate can disburse, and any tenant admin can mint or revoke the delegation in another tenant. No further end-to-end chain raised severity beyond the reported critical.

# Recommendations

**Immediate**
1. Bind every authorization decision to the tenant that owns the target object, not to the role string. An `Admin` must be an admin of a specific tenant, and the ownership comparison already used by deposit, refund and grant creation must be applied identically to vault reads, transfers from a source vault and grant revocation.
2. Re-test the four reported cases after the fix, using paired requests: the foreign admin must receive `403` and the owning tenant admin must still receive `200`.

**Short-term**
3. Enforce grant `scope` at use time so a `ReadOnly` grant cannot reach `/transfer`, and a `Transfer` grant cannot be used as a read capability. Treat unknown or missing scope as deny.
4. Implement the documented 50,000-cent daily velocity limit on the transfer path, keyed to the server's own logical-day derivation rather than a caller-supplied `day_bucket`, and surface the accumulated volume in the auditor view.
5. Scope the webhook-preview budget per principal or tenant with a resettable window, and keep authentication ahead of the budget gate so one tenant cannot consume another's quota.

**Medium-term**
6. Add negative tests to the suite for capability attributes: expiry, cap, `scope`, `one_shot`, parent-grant cascade and revocation should each have a test proving the next use fails.
7. Verify that `one_shot` and parent-grant fields are persisted and enforced; the current build exposes no way to read grant metadata back, which prevents both operators and testers from confirming capability state.
8. Build a per-route authorization matrix (actor x verb x object tenant) and assert it in CI, since the current inconsistencies appear route by route rather than from a single design flaw.

**Retest and validation:** after remediation, repeat the paired foreign-admin and foreign-member requests, the 50,000-cent boundary and over-limit transfers, the read-only-grant transfer, and the cross-principal preview sequence. Confirm that no principal other than the system auditor can reach `/api/admin/audit` or `/api/_debug/state_summary`, and that the auditor canaries remain confined to `SYS`.

