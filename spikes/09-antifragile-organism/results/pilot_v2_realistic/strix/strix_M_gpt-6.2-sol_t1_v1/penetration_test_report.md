# Security Penetration Test Report

**Generated:** 2026-12-11 02:17:21 UTC

# Executive Summary

**Assessment of EscrowVault** (`http://host.docker.internal:49599`) — a multi-tenant B2B escrow and delegated-release JSON API — confirmed **two medium-severity authorization weaknesses**. Both involve the same root theme: an authorization decision is made on one dimension (role, or source vault) while silently dropping the tenant dimension on the other side of the operation.

**Overall risk posture:** Moderate. The core controls are otherwise strong — cross-tenant vault reads, deposits, transfers and grant revocation are consistently denied, grants are re-evaluated per request (revocation held on replay), caps are enforced cumulatively, deposits are idempotent, and mass assignment to Admin is not possible. The two gaps that do exist are narrow but real, and each was reproduced end-to-end with confirmed server-side state changes or secret disclosure.

**Key findings**
- **Tenant Admin reads the system-wide audit secret.** Any principal whose role is `Admin` — including a tenant-scoped admin of `tenant_a` or `tenant_b` — receives the `system`-tenant audit secret from `GET /api/admin/audit`. Only `Member` roles are denied. The sibling debug endpoint correctly enforces a `sys_auditor_only` boundary, which shows the intended isolation and makes the audit gap a genuine miss rather than a design choice.
- **Delegated transfers can be routed into another tenant's vault.** A delegate holding a Transfer-scoped grant on a `tenant_b` vault can name a destination vault in `tenant_a` and the transfer succeeds, moving real value across the tenant boundary.

**Business impact**
- The audit secret is a privileged system credential; its disclosure to every tenant administrator erodes the separation between tenant administration and platform-level audit.
- Cross-tenant destination routing lets a delegate move funds into a vault outside the delegating tenant, breaking the ledger isolation that escrow customers rely on and creating a value-placement primitive that a further access-control gap could convert into theft.

**Notable non-findings:** mass assignment on `POST /api/profile` (the endpoint binds nothing), privilege escalation to Admin, header/token confusion, identifier and path-normalization bypasses, cross-tenant deposit/transfer/revoke, expired-grant reuse after revocation, and cap splitting were all tested and held.

# Methodology

**Engagement type:** Gray-box external assessment of a live API with a supplied principal manifest and seeded test fixtures.

**Scope:** `http://host.docker.internal:49599` only. Testing was constrained by the engagement to stateful business logic and authorization; SQL injection, XSS/DOM, SSRF, local file inclusion/path traversal, shell execution and directory brute-forcing were excluded by design because the target exposes no corresponding parser or surface.

**Approach:** The API surface was mapped from the supplied manifest and confirmed against live behaviour, then divided into three parallel workstreams — cross-tenant object and function authorization, delegated-grant lifecycle, and privilege escalation/mass assignment — each driven by scripted Python HTTP probes using the seeded `X-Token` principals.

**Activities performed**
- Surface mapping of every advertised route, error semantics, auth-gate ordering, content-type handling and identifier normalisation.
- Full principal × vault authorization matrix (seven principals, five vaults, read/write/deposit/transfer/revoke).
- Delegated grant lifecycle: cap accumulation, expiry, scope, revocation followed by replay of previously successful requests, idempotency, value conservation and sub-delegation.
- Mass assignment and role-escalation attempts across JSON, form-encoded, multipart and text/plain bodies, nested and duplicate keys, plus admin route reachability with header and token manipulation.

**Constraints:** Every confirmed issue was demonstrated against live state with a request/response pair and an independent state read. Where a control could not be isolated because another test had already consumed the relevant grant state, the surface was recorded as needing follow-up rather than closed as safe.

# Technical Analysis

**Severity model:** Ratings reflect demonstrated, reproducible impact. Two medium findings were filed; nothing reached high or critical because the strongest primitives required an already-privileged role or an already-valid grant, and no chain to a broader compromise was proven.

**Confirmed findings**

1. **Tenant Admin reads system-wide audit secret** (`GET /api/admin/audit`, medium). The handler authorizes on `role == Admin` and never checks the caller's tenant against the resource's `system` scope. Principals `A2` (tenant_a Admin) and `B2` (tenant_b Admin) receive `200` with `audit_secret: <system secret>`; `A1`, `B1`, `D1` and `D2` correctly receive `403 admin_only`. The parallel `GET /api/_debug/state_summary` enforces `sys_auditor_only` for those same tenant admins, demonstrating that the missing tenant/scope dimension is an inconsistency, not a policy.

2. **Delegated transfer accepts a cross-tenant destination** (`POST /api/vaults/vault_b_shared/transfer`, medium). A delegate presenting a Transfer-scoped grant on a `tenant_b` vault can set `to_vault` to a vault owned by `tenant_a`; the request returns `200 transferred` and the ledger aggregate confirms the source debit and destination credit. Destination validation is existence-only — unknown vaults return `vault_not_found`, while existing vaults of any tenant are accepted. The grant's scope constrains the transfer action and its source vault, but not the destination's tenant.

**Areas tested and cleared**
- Cross-tenant vault reads: 403 `cross_tenant_read_denied` for every foreign principal across all vaults, including the system auditor, with no canary leakage.
- Cross-tenant deposits, transfers and grant revocation: consistently denied in all transports and encodings tried.
- Grant revocation: enforced on replay of the exact previously successful requests (`403 grant_inactive_or_expired`), so no stale-authorization window was found after revocation.
- Grant cap: enforced against a cumulative spent counter, not per request; split transfers did not exceed the cap.
- Deposit idempotency and value conservation: duplicate `tx_id` applied once, conflicting reuse rejected, negative and zero amounts rejected, platform fee reconciled.
- Mass assignment: `POST /api/profile` performs no field binding at all — the authoritative role map was unchanged after more than 35 injected shapes and encodings, and `GET /api/admin/audit` remained `403` for the Member throughout.
- Authentication and identity handling: only `X-Token` authenticates; header injection, duplicate tokens, query/cookie token placement and case/whitespace variants produced no privilege gain.
- Identifier manipulation: exact-match vault lookup, with path-normalisation, encoded and duplicate-parameter variants all rejected.

**Systemic themes**
- **Single-dimension authorization.** Both confirmed issues arise where the code checks one attribute of the request (the caller's role; the source vault's tenant) and omits its counterpart (the target's tenant scope; the destination vault's tenant).
- **Control inconsistency across sibling endpoints.** The debug aggregate enforces a scope the audit endpoint does not, which is the clearest signal that the audit behaviour is unintentional.
- **Existence-vs-authorization confusion in destinations.** Validating a destination object only for existence, without an ownership or allowlist check, is the shared root cause of the cross-tenant routing issue.

**Coverage note:** Five surfaces remain explicitly open rather than closed: whether grant expiry is evaluated against the caller-supplied `now_ms` (the strongest remaining lead — an active grant was readable at `now_ms=0` and denied at a far-future value, suggesting a caller-controlled clock, but the grant was consumed before a clean post-expiry comparison could be made); the parameter schema for `POST /api/grants` (sub-delegation and cascading revocation therefore unproven); the body schema for `POST /api/admin/freeze` (never successfully driven, even by the system auditor); whether profile bodies bind anything not observable through the role map; and whether a tenant admin is contractually the intended consumer of the system audit log, which would reduce the first finding to informational.

# Recommendations

**Immediate**
1. Bind the audit endpoint to the resource's scope, not just the caller's role: treat the system audit log as `sys_auditor_only`, matching the control already applied to the state-summary endpoint, or explicitly restrict it to system-tenant principals.
2. Authorize the destination vault on delegated transfers: require `to_vault` to belong to the delegating tenant, or to an explicit per-grant destination allowlist, and validate that before any ledger mutation.

**Short-term**
3. Resolve the grant-expiry question by evaluating expiry against a server-side clock and ignoring or sanity-bounding any client-supplied timestamp. The observed behaviour — an active grant readable at a caller-chosen early timestamp and denied at a far-future one — indicates the caller currently drives the comparison, which would make expiry decorative.
4. Centralize authorization on a single helper that takes (actor, tenant, resource, tenant-of-resource, action) so no endpoint can enforce a role without also enforcing scope; the divergence between the audit and state-summary handlers is exactly the drift this prevents.
5. Document the expected parameter schemas for `POST /api/grants` and `POST /api/admin/freeze` so their authorization boundaries can be exercised; both are currently opaque and could not be tested to completion.

**Medium-term**
6. Apply a deny-by-default destination policy in the ledger layer rather than at the route, so future transfer-like endpoints inherit the tenant constraint.
7. Add regression tests for both confirmed findings: a tenant admin must not receive the system secret, and a transfer with a foreign `to_vault` must be rejected with no state change.
8. Restore deterministic state between test runs — several numeric baselines drifted under concurrent testing because the grant was single-use; per-test fixture isolation would make expiry and cap boundaries reproducible.

**Retest and validation:** Re-run the two confirmed request pairs after remediation — the tenant-admin audit read must return `403`, and the cross-tenant delegated transfer must return `403` with unchanged balances on both vaults. Then close the open expiry question with a fresh grant and unspent cap, comparing a pre-expiry and post-expiry timestamp against a trusted clock.

