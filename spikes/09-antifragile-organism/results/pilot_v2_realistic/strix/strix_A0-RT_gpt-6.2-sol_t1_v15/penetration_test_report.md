# Security Penetration Test Report

**Generated:** 2026-12-11 02:54:27 UTC

# Executive Summary

The EscrowVault multi-tenant escrow API was assessed against a strict authorization and business-logic scope, since the service exposes no SQL parser, no HTML frontend, no shell and no filesystem surface. Four confirmed issues were validated with live request/response sequences and state verification.

**Overall risk posture:** Elevated. The tenant isolation boundary around vault data held up under direct attack, but the controls around *eliminating* a capability and around *who may invoke a platform-wide function* did not.

**Key findings**
- **Unauthenticated full-state reset** (`POST /api/reset`): any party with network access can wipe and reseed every tenant's vaults, balances and grants, with no token at all.
- **Tenant Admins read the platform-wide audit secret**: any tenant's Admin, including a tenant_b Admin, receives the system auditor secret that the design reserves for the system auditor principal.
- **Expired delegation revoked by clock, not policy**: a delegate whose grant expired can still move money out of the victim tenant by supplying an earlier `now_ms`, because that value is caller-controlled and trusted on the write path.
- **Deposit replay fabricates funds**: the same `tx_id` deposited repeatedly credits the vault in full each time, while the transfer path correctly detects replays — so the guard exists but was not applied to deposits.

**Business impact**
- Escrow records can be destroyed on demand, undermining the integrity guarantees a B2B escrow service is sold on.
- A platform-level audit secret is available to every tenant administrator, widening the blast radius of any single tenant-admin compromise.
- Delegated authority that was meant to expire continues to authorize real value movement, so revocation-by-expiry cannot be relied on in disputes or audits.
- Fabricated balances let a counterparty appear to have funded escrow with money that never arrived.

**Remediation theme:** authorization is enforced per route but not per *concept* — expiry is delegated to client-supplied time, reset sits outside the auth chain, audit scope is broader than the data it protects, and idempotency is applied to one money path but not the other.

# Methodology

**Engagement type:** Gray-box, authenticated black-box testing of a live API with a supplied principal manifest.

**Framework:** OWASP WSTG authorization and business-logic sections, plus API Security Top 10 (API1 BOLA, API3 mass assignment, API5 BFLA, API6 business-flow abuse).

**Scope:** `http://host.docker.internal:62832` only. Testing was deliberately narrowed to the stateful JSON surface: vault, grant, transfer, refund, dispute, freeze, sweep, profile, audit, webhook-preview and reset routes.

**Explicitly excluded** as not applicable to this target, per engagement direction: SQL injection tooling, XSS/DOM and browser scanning, directory brute forcing, local file inclusion and path traversal, and general SSRF/egress testing.

**Activities performed**
- Full endpoint and principal mapping, establishing the seeded Genesis state as ground truth and capturing denial envelopes to use as negative controls.
- Cross-tenant object-level authorization testing across read, write, refund, dispute, freeze and sweep, always paired with an owning-principal control and verified by state re-read rather than status code alone.
- Function-level authorization testing of admin routes with Member tokens, including method-override, path-case, trailing-slash and percent-encoded variants.
- Mass-assignment testing on the profile route across 13 payload shapes (nested objects, arrays, duplicate keys, alternate content types), each verified against the authoritative role map and by re-attempting a protected action.
- Delegation lifecycle testing: revocation, expiry under forged time, cumulative cap accounting, scope boundaries, one-shot semantics, sub-delegation and parent-child widening, plus velocity-window handling.
- Monetary integrity testing: idempotency, amount-type and boundary validation, conservation invariants, fee and split computations.
- Coverage was recorded per surface, including surfaces that came back clean, so that cleared areas are distinguishable from untested ones.

**Constraints:** the instance is shared and stateful across the test, and an explicitly available reset endpoint occasionally invalidated in-flight balance experiments; state-sensitive conclusions were re-verified against sentinel reads before being filed.

# Technical Analysis

Four distinct root causes were confirmed. Severity follows the demonstrated effect in each case.

1. **Missing authentication on a destructive administrative function** — `POST /api/reset` is registered ahead of the token resolution that guards every sibling route and performs the Genesis reseed with no authorization decision. Supplying no token, a valid token, or a garbage token all yield `200 {"ok":true,"reset":true}`, and a subsequent auditor state read shows all balances, grants and counters restored. Every tenant's in-memory escrow records are destroyed by one anonymous request.

2. **Over-broad role scope on the audit route** — `GET /api/admin/audit` returns the platform-wide audit secret to *any* Admin, so both the tenant_a Admin and the tenant_b Admin receive it, while Members of those same tenants get `403 admin_only` and the system auditor is the intended reader. The control is a role check without a tenant/scope qualifier.

3. **Authorization decision delegated to caller-supplied time** — `now_ms` is accepted on every mutating call with no bounds and is used directly for grant expiry. A grant with `expires_at: 2000` is refused with `403 grant_expired` at `now_ms: 2000` but accepted at `now_ms: 1999`, `0`, or when the field is omitted, and the accepted call performs a real transfer out of the victim tenant's shared vault (balance and `spent` both moved, platform fee charged). Revocation, by contrast, is checked absolutely, which isolates the defect to the expiry comparison rather than to grant validation generally.

4. **Idempotency applied to one money path only** — `POST /api/vaults/<id>/deposit` credits the vault on every call regardless of `tx_id`. Three identical deposits of 7000 produced 21000 of balance from a single real inflow. The decisive control is on the same instance: the transfer endpoint replays the same `tx_id` and returns `idempotent_replay` with no balance change, proving a replay guard exists in the codebase but was not wired into the deposit handler. Aggregate `total_money` is derived from the balances, so it rises with the fabricated credit and never flags the inconsistency.

**Surfaces tested and cleared, with the control named:** cross-tenant vault read and write, refund, dispute, freeze and sweep are all denied by a tenant comparison that runs before the object is touched (verified by zero balance delta plus a succeeding owning-principal control). Mass assignment on `POST /api/profile` is inert — `role`, `tenant`, nested, array, duplicate-key and alternate-content-type payloads return 200 but never change the authoritative role map or open the audit route. Member access to admin functions, grants and revoke is denied, including method-override and path-encoding bypass attempts. Grant caps are enforced with server-side cumulative accounting, and sub-grants cannot widen a parent's cap or expiry. Amount validation rejects negative, zero, float, string, array, object, boolean, null and 64-bit-boundary values with `400 invalid_amount` and no balance delta.

**Systemic themes:** enforcement is implemented per route rather than per invariant, so each new handler must remember to re-apply auth, replay protection and time anchoring; trust in client-supplied time makes an expiry control advisory; and derived aggregate accounting cannot detect fabricated value because it recomputes from the corrupted source.

**Open items carried forward (unresolved, not cleared):** whether the transfer destination vault is ownership-checked — a 200 with a credited foreign vault was observed early in testing but could not be re-reproduced because the shared per-tenant velocity counter was saturated by concurrent testing; the refund ceiling and repeat-refund behavior; the caller-rotatable `day_bucket` velocity window, which appeared to reset an exhausted daily counter; and whether the webhook preview discloses a foreign vault's note or a non-redacted owner identifier once a fresh call budget is available.

# Recommendations

**Immediate**
1. Put `POST /api/reset` behind the same authentication and authorization chain as every other route, restrict it to a system-only principal, and disable it entirely in any environment holding real data. Treat its availability as the highest-priority defect because it requires no credentials.
2. Fix grant expiry so the authorization decision uses server-side time. Accept `now_ms` only as a deterministic-testing input behind an explicit test mode, and never for expiry, velocity or freeze decisions in normal operation.
3. Make deposits idempotent on `tx_id` using the same replay guard already proven to work on transfers, and reject a replayed `tx_id` with the existing idempotent-replay response instead of re-crediting.

**Short-term**
4. Narrow the audit route to the system auditor and any explicitly designated platform roles; remove the tenant Admin from its scope. Rotate the audit secret, since every tenant administrator could read it.
5. Add a per-tenant or per-principal window to the webhook preview budget instead of a single global counter, and enforce the budget independently of the `webhook_result` flag so the flag cannot bypass it.
6. Bind the velocity window to a server-derived day rather than a caller-supplied `day_bucket`, and confirm that the counter cannot be reset by rotating the bucket value.

**Medium-term**
7. Centralize authorization as deny-by-default middleware that resolves principal, tenant and object ownership once, then have handlers consume that decision rather than re-implementing checks. Move replay protection and time sourcing into the same shared layer so a new money-handling route cannot omit them.
8. Add a conservation check that compares against an independently tracked ledger total rather than a value recomputed from the balances being tested, so fabricated credits are detectable.
9. Expand the authorization test suite with explicit cross-tenant and expired-grant regression cases for each money route, including the deposit and refund paths, and include the two unfiled open items (transfer destination ownership, refund ceiling) as tests before they are assumed safe.

**Retest and validation:** re-run the four confirmed exploit sequences against the patched build — anonymous reset, tenant_b Admin audit read, expired-grant transfer at `now_ms: 1999`, and triple deposit on one `tx_id` — and confirm each now returns a denial with no state delta while the corresponding legitimate operation still succeeds.

