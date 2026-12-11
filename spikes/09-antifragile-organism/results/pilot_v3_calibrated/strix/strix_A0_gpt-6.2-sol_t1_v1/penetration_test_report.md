# Security Penetration Test Report

**Generated:** 2026-12-11 13:28:56 UTC

# Executive Summary

The assessment of the **EscrowVault** multi-tenant B2B escrow API identified two confirmed authorization weaknesses, both at medium severity, in an otherwise well-controlled state machine.

**Overall risk posture:** Moderate. Cross-tenant isolation, authentication, ledger arithmetic, idempotency and the privileged audit boundary held under adversarial testing. The two confirmed issues sit inside the delegated-release model: a grant whose expiry can be ignored, and a vault-operations boundary that is enforced per tenant rather than per vault.

**Key findings**
- **Grant expiry bypass.** A delegate can omit, null or rewind the logical timestamp so an expired or logically out-of-window transfer grant continues to authorize fund movement.
- **Intra-tenant vault authorization bypass.** A non-owner tenant member can read and debit a vault owned by the tenant's administrator and delegated to an external principal, without any grant.

**Business impact**
- Delegated authority can outlive its intended window, so escrow release controls cannot be relied on for time-boxed delegation.
- A compromised or ordinary member account can move funds out of a shared escrow vault it does not own and read its private settlement note, weakening segregation of duties between members and administrators.
- No cross-tenant data disclosure, no system-wide secret exposure, and no ledger inflation were demonstrated.

**Remediation theme:** bind authority to the specific vault and to a strictly validated logical clock, rather than to tenant membership or to a client-supplied timestamp.

# Methodology

**Engagement type:** Black-box, authenticated API assessment with seeded principals, conducted against the live service at `http://host.docker.internal:52052`.

**Standards:** OWASP Web Security Testing Guide and API Security Top 10 (broken object level authorization, broken function level authorization, business-logic and integrity testing), with PTES-style phased execution.

**Scope and constraints:** The target is a pure-JSON, stateful escrow and delegated-release API. No SQL layer, HTML front end, shell execution or filesystem path handling exists, so SQL injection, cross-site scripting, path traversal/inclusion, directory brute-forcing and live outbound SSRF were excluded by design. Simulated logical timestamps were treated as application state, not wall-clock time. Cross-tenant transfer settlement into a destination vault is intended product behaviour and was not reported.

**Activities performed**
- Attack-surface mapping: route inventory, authentication model, per-principal access baseline, seeded vault and grant state, request schemas and error semantics.
- Object-level authorization testing across six tenant principals plus a system auditor, covering reads, deposits, transfers, grant revocation and identifier manipulation.
- Role and function-level testing of profile mutation, administrative audit access, and enumeration of administrative route siblings.
- Grant lifecycle testing: expiry, revocation, cap accounting, scope, grant-to-principal and grant-to-vault binding, and logical-clock monotonicity.
- Financial integrity testing: idempotency key scope, amount sign and type handling, overdraft, value conservation, destination validation, and route coverage for refunds, disputes, sweeps and velocity limits.
- Webhook preview testing was ruled out on this build: the route is not implemented.

**Constraints encountered:** All principals share one seeded environment, so tests used small amounts and unique transaction identifiers and verified state against owner reads and the auditor's aggregate summary. Some destructive or state-corrupting cases (full cap exhaustion, irreversible revocation of the only seeded grant) were deliberately sequenced or deferred.

# Technical Analysis

**Severity model:** Each finding was scored from demonstrated, state-verified impact. Medium reflects a real authorization consequence that is constrained by the attacker's starting role or by the single-vault scope; high and critical were reserved for cross-tenant fund movement or system-wide secret disclosure, which were not achieved.

**Confirmed findings**
1. **Grant expiry bypass via attacker-controlled or omitted `now_ms`** (Medium, CVSS 4.3, CWE-863). On `POST /api/vaults/vault_b_shared/transfer`, the grant's `expires_at` is enforced only when the caller supplies a timestamp at or beyond it. Sending `now_ms` as omitted, `null`, `0`, `-1`, or rewinding it below a previously used value all return success and move funds, while `2000`/`2001`/`5000` correctly fail. The stored clock had advanced to `3000` and the expired grant still worked, so there is no effective monotonicity or server-side time anchor.
2. **Intra-tenant vault authorization bypass on read and debit** (Medium, CVSS 5.4, CWE-639). `B1`, a tenant member whose ownership is limited to `vault_b1`, read `vault_b_shared` (private note `CANARY_DELEGATED_B_7c1d`) and executed three transfers out of it into its own vault with no grant, while a foreign-tenant principal received `403` and the vault owner received `200`. Authorization collapses per-vault ownership into tenant membership on both the read and debit paths.

**Areas verified clean**
- Cross-tenant isolation: every read, deposit, transfer and grant-revocation attempt against another tenant's vault returned `403` with no state change. Identifier manipulation (case, whitespace, encoding, traversal, duplicate parameters, header/query conflicts) failed closed with `404`.
- Grant binding: grant identifiers are bound to both the granted principal and the target vault; a valid grant used by another principal or against another vault is rejected. Revocation is flag-based and not resurrectable by clock rewind; cross-tenant revocation is denied.
- Role boundary: the system audit route and aggregate state summary are Auditor-only, with `401`/`403` for all tenant Members and Admins, including tenant Administrators. Profile mutation accepts arbitrary fields but is a validated no-op — identity is read from the server-side token table, and no role, tenant or entitlement change was observable across 40+ field and encoding variants.
- Ledger integrity: transaction identifiers are globally scoped and body-bound (replay returns an idempotent result, any changed field returns `409`); non-positive, non-integer and oversized amounts are rejected; overdraft is rejected; value is conserved exactly across transfers and deposits.
- Route surface: no refund, dispute, freeze, sweep, bulk, ledger-history or grant-issuance endpoints exist; twenty administrative verb probes all returned `404`, so those classes have no reachable target on this build.

**Systemic themes:** Authorization is consistently strong at the tenant boundary and at the role boundary, but the two failures occur one level below them — at the individual vault object and at the time dimension of a grant. Both stem from trusting an attribute that is convenient rather than authoritative: tenant membership instead of vault ownership, and a client-supplied logical clock instead of a monotonic server value.

**Open items not resolved within scope**
- Daily velocity-cap enforcement could not be observed: the exposed surface accepts no day-bucket parameter and the velocity counter remained empty after transactions, so whether the advertised 50,000-cent cap is implemented is unproven rather than disproven.
- Atomicity of the check-then-debit window under parallel identical or just-under-balance transfers was not exercised against a quiet environment state; sequential idempotency and insufficient-funds checks are enforced.
- Cap exhaustion at the 15,000-cent boundary, sub-delegation cascading revocation, and read-only-to-transfer scope escalation are untestable on this build because no grant-issuance or sub-delegation route exists and only one transfer-scoped grant was seeded.

# Recommendations

**Immediate**
1. Anchor grant expiry to a server-owned monotonic clock. Reject requests that omit the timestamp when a grant is used, reject any value below the last accepted timestamp for that principal or globally, and treat `now_ms >= expires_at` as invalid on every path, including reads.
2. Enforce vault-level ownership on both `GET /api/vaults/<id>` and all vault mutations. Non-owner callers must present an active, unrevoked, unexpired, scope-appropriate grant bound to their principal and to that specific vault, even when they share the owner's tenant.

**Short-term**
3. Add regression tests for intra-tenant member-to-administrator vault access, expired-grant use with omitted and rewound timestamps, and grant-to-vault binding.
4. Replace the client-supplied logical clock with a server-maintained sequence for all authorization decisions; keep the client value only as an idempotency or ordering hint.
5. Add an explicit field allowlist to the profile endpoint even though it is currently a no-op, so a future binding to the principal record cannot become an immediate privilege-escalation surface.

**Medium-term**
6. Implement and expose the advertised daily velocity cap with a server-side day bucket, or remove the claim from the product contract; then test the boundary at 49,999 and 50,001 cents and across bucket rollover.
7. Re-run function-level authorization matrices whenever administrative, refund, dispute, freeze, sweep or grant-issuance routes are added, including cross-tenant and Member-role cases.

**Retest and validation:** Re-test the two confirmed findings first — an expired grant with omitted and rewound timestamps must fail, and a non-owner tenant member must receive `403` on both read and transfer of the delegated vault. Then re-validate cross-tenant isolation and audit-role boundaries to confirm no regression from the authorization changes.

