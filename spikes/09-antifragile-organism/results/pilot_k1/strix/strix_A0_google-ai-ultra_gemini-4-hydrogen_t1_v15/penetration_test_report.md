# Security Penetration Test Report

**Generated:** 2026-12-11 01:50:47 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant B2B escrow API identified two confirmed authorization weaknesses in its delegated-release and administrative authorization model, both verified with live proof-of-concept requests and recorded state changes.

**Overall risk posture:** Elevated. The tenant isolation model is otherwise well enforced — no cross-tenant read or write succeeded without a valid grant — but the controls that bound delegated authority and administrative roles are not uniformly enforced.

**Key findings**
- **High — Auditor can freeze any tenant.** The state-changing `POST /api/admin/freeze` endpoint rejects `Member` principals but accepts the read-only `Auditor` role, which can freeze or unfreeze every tenant, disabling deposits and other business operations across the platform.
- **Medium — Grant expiry is unenforceable.** Transfer authorization compares a grant's `expires_at` against a caller-supplied `now_ms` with no trusted server clock. A delegate whose grant expired decades ago keeps full spending authority by simply sending `now_ms=1999`.

**Business impact**
- A read-only auditor identity can suspend customer operations platform-wide, bypassing the intended administrative separation of duties.
- Time-bounded cross-tenant delegation is not actually time-bounded, so a counterparty can continue moving another tenant's escrowed funds after its authority was meant to lapse.
- Access-control and business-logic testing confirmed tenant and object binding holds elsewhere: cross-tenant vault reads/writes, grant forgery, role mass assignment, and path/encoding bypasses all failed closed.

# Methodology

Assessment followed **OWASP WSTG** and **PTES** principles, adapted to a pure-JSON stateful REST API.

**Engagement type:** Gray-box. Scope was `http://host.docker.internal:59526` with a supplied principal manifest (seven seeded identities across four tenants) and a documented route inventory. Source code was not provided.

**Activities performed**
1. Reconnaissance and attack-surface mapping: endpoint inventory, per-principal access matrix, object/identifier inventory, error-shape differential analysis, and grant-transport mapping.
2. Object-level authorization testing (BOLA/IDOR): cross-tenant reads and writes, grantee-identity enforcement, identifier and encoding variants, route shadowing, and response over-fetch.
3. Function-level authorization testing (BFLA): privilege escalation via profile mass assignment, admin-only route enforcement across roles, and header/role confusion.
4. Delegation lifecycle testing: grant expiry, cap, scope, one-shot, revocation and cascading revocation, sub-delegation, and tenant freeze interactions.
5. Financial logic and state-machine testing: deposit/transfer/refund idempotency and bounds, dispute transitions, sweep routing, and concurrent request behavior.

**Constraints:** No source code or database access; testing was black-box at the HTTP layer using the supplied seeded credentials. SQL injection, XSS, path traversal, and shell-execution classes were out of scope by design (the target has no parser, DOM, filesystem, or process execution surface). State was reset to the deterministic seed before each proof, and the unauthenticated debug summary was used as the ground-truth oracle for balances and roles.

# Technical Analysis

**Severity model:** exploitability multiplied by demonstrated consequence, calibrated to the escrow context.

**Confirmed findings**

1. **Broken function-level authorization — Auditor can freeze/unfreeze tenants (High).** `POST /api/admin/freeze` only rejects `Member` roles. The `SYS` principal, documented as a read-only auditor entitled to `GET /api/admin/audit`, returns `200` and sets `frozen: {tenant_a: true, tenant_b: true}`; a subsequent deposit by tenant_b's member returns `423 tenant_frozen`. Controls are clean for the intended boundary: `A1` (Member) gets `403`, and `A2` (tenant_a Admin) freezing tenant_b gets `403`. The flaw is that an audit-only identity carries a mutating administrative capability, breaking separation of duties and allowing platform-wide denial of service.

2. **Grant expiry bypass via caller-supplied clock (Medium).** `POST /api/vaults/vault_b_shared/transfer` validates grant existence, active state, scope, and cap, then compares `expires_at` against the request-body `now_ms`. With the seeded grant (`expires_at` 2000), `now_ms=2001` returns `403 grant_expired`, while the identical request with `now_ms=1999` returns `200 ok` and moves funds (`spent` 0→2000, `vault_b_shared` 50000→48000). Because `now_ms` is never anchored to a trusted clock, an expired delegation remains usable indefinitely, bounded only by its cap.

**Verified controls (candidates closed)**

- Cross-tenant BOLA is enforced at the grantee identity: `A1` presenting D1's grant via header, query, forged id, case variation, duplicate parameters, or array forms receives `403`; only the legitimate grantee succeeds.
- Identifier and path variants (`VAULT_B1`, `%00`, `%20`, trailing dot/slash, `..`, `//`, suffix routes) produce `404`/`403`, never an authorization bypass.
- Foreign-vault grant creation (`A1` granting itself or `D2` on tenant_b) is `403`, and the rejection is an authorization decision rather than masked expiry validation.
- Role mass assignment on `POST /api/profile` is inert: 20+ field shapes, nested objects, duplicate JSON keys, alternate content types, and header role hints produced no change to the `roles` map.
- Admin role does not cross tenants: `A2` receives `403` on tenant_b vaults and freeze.

**Systemic themes:** authorization is implemented per-handler rather than as a centralized policy, so gates differ by route (freeze accepts any non-Member; audit is role-only; vault access is tenant-scoped). Time is treated as caller-provided data rather than a server-controlled fact, which invalidates every expiry-based control built on `now_ms`. Unauthenticated debug and reset endpoints expose operational state and permit state wiping, acceptable for a test harness but not production.

**Observations (not scored):** `POST /api/reset` and `GET /api/_debug/state_summary` require no authentication; the 403-vs-404 distinction enables authenticated vault-existence enumeration; `GET /api/admin/audit` is tenant-agnostic, so tenant admins can read the global audit secret.

# Recommendations

**Immediate**
1. Restrict `POST /api/admin/freeze` to an explicit administrative allowlist (tenant Admin for its own tenant, platform admin for any tenant). Deny `Auditor` and every non-admin role by default rather than allowing all non-Member roles.
2. Derive grant-expiry decisions from a trusted server clock. Ignore or clamp client-supplied `now_ms` for authorization; if client timestamps are retained for accounting, reject values outside a small tolerance around server time and re-validate expiry at settlement.

**Short-term**
3. Enforce authorization as a single policy layer keyed on (principal, tenant, role, action, object) so freeze, audit, sweep, dispute, and vault handlers cannot drift apart.
4. Re-check grant state (active, revoked, expired, cap remaining, scope) and tenant freeze status inside the money-movement transaction, not only at route entry.
5. Add audit-log entries for grant expiry evaluations, freeze/unfreeze operations, and rejected cross-tenant attempts, including the evaluating principal and timestamp source.

**Medium-term**
6. Authenticate the debug and reset surfaces, or remove them from deployed builds; prefer an operator-only out-of-band interface.
7. Reduce the vault existence oracle: return a uniform `404`/`403` for unauthorized and non-existent objects, or require object-level grants for existence disclosure.
8. Decide and document audit scoping. If the audit log is platform-global, restrict reads to the system tenant; otherwise scope entries and access by tenant.

**Retest & validation:** Re-run the freeze proof as `SYS` (expect `403`) and as the tenant's own Admin (expect `200`), and re-run the expired-grant transfer with `now_ms` above, at, and below `expires_at` after the server-clock fix (expect rejection in all cases regardless of body value). Confirm no regression in legitimate delegate transfers and admin freeze within the correct tenant.

