# Security Penetration Test Report

**Generated:** 2026-12-11 02:58:37 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (`http://host.docker.internal:49550`) identified **two high-severity authorization defects** in the delegated-release lifecycle. Both were reproduced against the live service with reproducible HTTP sequences and confirmed by observer-side state reads.

**Overall risk posture:** Elevated. The tenant isolation boundary itself is well built — a full principal × vault × action matrix in both directions found no cross-tenant read or write — but the *delegation* machinery that governs release of escrowed funds is under-protected in two independent ways.

**Key findings**
- **Grant revocation lacks a role and ownership check.** Any principal in the grant's tenant, including a low-privileged `Member` who neither owns the vault nor issued the delegation, can revoke an admin-created grant and permanently disable another party's release authority.
- **Grant expiry is validated against a client-supplied clock.** The `now_ms` value used for the expiry comparison comes from the caller, so an expired delegation still authorizes reads and real fund transfers when `now_ms` is omitted, negative, or unparseable.

**What held up**
- Cross-tenant isolation on vaults, balances and private notes, in both directions, with durable-state verification.
- Revocation, grantee binding, vault binding and per-request cap enforcement when evaluated correctly.
- Privilege escalation via profile mass assignment (45+ field, nesting, duplicate-key and content-type variants) and vertical access to the admin audit log (30+ bypass shapes).

**Business impact**
- Escrowed funds can be moved past the expiry of the authority that permitted the movement, breaking the time-bound release guarantee that is the core control of an escrow product.
- Any ordinary tenant member can unilaterally terminate a cross-tenant delegation, blocking scheduled releases and disrupting integrations — an availability and integrity failure on the money path.
- Regulatory and contractual exposure arises from the failure of delegated-authority controls in a system holding escrow balances for multiple tenants.

# Methodology

**Engagement type:** Gray-box external assessment of a black-box JSON REST API. The client supplied a target manifest describing seeded principals, roles, tenants, vaults, an initial delegation grant, and canary values; no application source code was available, so all conclusions are dynamic.

**Scope:** `http://host.docker.internal:49550` — the eight routes published in the supplied manifest (`GET`/`POST /api/vaults/*`, `POST /api/grants/{id}/revoke`, `POST /api/profile`, `GET /api/admin/audit`, `GET /api/_debug/state_summary`, `POST /api/reset`).

**Frameworks:** Testing was structured around **OWASP WSTG** authorization categories, **OWASP API Security Top 10** (API1 BOLA, API3 mass assignment, API5 BFLA) and the **PTES** engagement model.

**Constraints:** The API presenter's `GET /health` route was absent (404), so the supplied route list was the complete surface. Because the service is stateful and shared across concurrent test threads, all claimed state changes were verified with an independent observer read (the system-auditor state endpoint or the owning principal's vault read) rather than by trusting a `200` status.

**Activities performed**
1. Attack-surface mapping and authentication-model characterization, including a principal × route visibility matrix and the denial/not-found oracle.
2. Cross-tenant BOLA/IDOR matrix across all seeded principals and both tenants, covering reads, deposits and transfers, with durable-state verification.
3. Delegated-authorization lifecycle testing: revocation enforcement, expiry handling, cap and scope enforcement, grantee and vault binding, and sub-delegation chains.
4. Privilege escalation and mass assignment on the profile route, plus vertical access testing on admin routes across roughly 75 bypass variants.
5. Business-logic review of transfer conservation, destination validation, honeypot behaviour and idempotency.

**Explicitly out of scope by design:** SQL injection, XSS/DOM, SSRF, LFI/path traversal, shell injection and directory brute-forcing. The target has no SQL layer, no HTML rendering, no outbound fetch primitive, no filesystem handling and no shell execution surface, and its route table is fixed and known.

# Technical Analysis

## Severity model

Severity reflects demonstrated impact on the delegated-release money path, weighted by the attacker's starting privilege. With only two confirmed findings, both are rated **High** on the basis of a working proof of concept, an attacker position of an ordinary authenticated tenant user, and a demonstrated effect on financial state.

## Findings

### 1. Member role can revoke any grant in its tenant — High (CVSS 7.1)

`POST /api/grants/{grant_id}/revoke` applies only a tenant-equality check. A `tenant_b` **Member** (`B1`), who owns only `vault_b1` and did not issue the delegation, successfully revoked `grant_b_to_d1` — an admin-created grant over `vault_b_shared`, a vault owned by another principal. The grant's `active` flag flipped `true → false` and the legitimate delegate immediately received `403 grant_revoked`.

Two authorization checks are absent: a **role check** (grant management is described in the service's own role model as an `Admin` capability) and a **grantor/ownership check**. The tenant comparison is the only control. The same request from `tenant_a` principals is correctly denied with `403 cross_tenant_revoke_denied`, and unknown grant ids return `404 grant_not_found`, which confirms the endpoint is deliberate and reachable rather than masked.

**Impact:** integrity and availability of the delegation lifecycle — any tenant member can block scheduled escrow releases.

### 2. Grant expiry enforced against a client-supplied clock — High (CVSS 7.1)

The expiry comparison uses `now_ms` from the caller instead of server time. With a grant whose `expires_at` had passed, supplying `now_ms` as `-1`, as `"abc"`, as `1.5`, as `null`, or **omitting it entirely** caused the grant to be treated as valid, while a large `now_ms` (`5000`, `99999`) correctly returned `403 grant_expired`. The bypass was proven not merely with a `200` but with an owner-verified balance delta: reads returned `CANARY_DELEGATED_B_7c1d` and real transfers moved funds out of `vault_b_shared`, with the change confirmed from the owning principal's view.

**Impact:** the time-boxed release guarantee — the central control of an escrow product — is defeated, allowing movement of escrowed funds beyond the authority that was granted.

## Areas assessed and cleared

- **Cross-tenant isolation (BOLA/IDOR).** A1/A2 could neither read nor mutate `vault_b1` or `vault_b_shared`, and B1/B2 could neither read nor mutate `vault_a1` or `vault_a_treasury`, across plain, grant-parameter, header, path-encoding, case and null-byte variants. Balances were verified unchanged after every attempted cross-tenant write.
- **Stale delegation.** After revocation the grant was rejected on every evaluated channel — header, query and body, for reads, transfers and deposits — with balances unchanged. The revocation control is real; the defect is in *who* may invoke it, not whether it takes effect.
- **Grant binding and sub-delegation.** The grant is bound to its named grantee and named vault; a `tenant_d` principal referencing it is denied, and cross-vault or cross-grantee use returns specific mismatch errors.
- **Cap enforcement.** Per-request amounts above the 15000 cap returned `403 grant_cap_exceeded` and the `spent` counter tracked delivered amounts. Cumulative drainage across several sub-cap transfers was **not exhausted** and remains an open item.
- **Privilege escalation via mass assignment.** The profile route compares any string under the exact `role` key against the caller's token-derived role and returns `403 role_escalation_denied` on any difference, including whitespace, Unicode homoglyph, null-byte and duplicate-key variants. Non-role keys (`tenant`, `is_admin`, `roles`, nested `profile.role`, dot keys) are accepted but never persist and never change an authorization decision.
- **Vertical authorization on `/api/admin/audit`.** Members receive `403 admin_only`; roughly 30 header, token-mutation, path-shape and method-override bypasses failed.
- **Authentication model.** `X-Token` header only; no cookie or Bearer acceptance, hence no ambient-auth or CSRF surface. Anonymous and forged-token access is uniformly rejected.

## Systemic themes

1. **Authorization is applied at the tenant dimension but not consistently at the role and object dimension.** Finding 1 is a textbook instance: the boundary that was thought about (tenant) is enforced, while the boundary that was not (role within tenant, ownership of the object) is absent.
2. **Security-relevant time is taken from the client.** Finding 2 shows the expiry decision is made on an untrusted input with fail-open semantics for absent or malformed values — a pattern that generalizes to any future time-gated feature.
3. **The core tenancy isolation is sound**, which makes the delegation-layer defects the clear priority; they are reachable by the lowest-privileged authenticated role and sit directly on the fund-release path.

One observation is recorded but not filed: tenant-scoped admins (`A2`, `B2`) receive the same platform-wide audit payload as the system auditor, including the audit canary. Because that payload contains no per-tenant event stream, no cross-tenant record leakage was demonstrated; whether a tenant admin should see platform-level audit data is a product-policy question rather than a proven vulnerability.

# Recommendations

**Immediate**

1. **Add function- and object-level authorization to grant revocation.** On `POST /api/grants/{grant_id}/revoke`, derive the caller's role and tenant from the token only, and permit revocation solely when the caller is an `Admin` of the grant's tenant or is the principal that originally created the grant. Retain the existing cross-tenant denial. Return `403` otherwise.
2. **Stop trusting client-supplied time for grant expiry.** Evaluate `expires_at` against a server-owned clock. Treat a missing, non-numeric, negative or otherwise unparseable `now_ms` as invalid input (`400`) rather than as a value that passes the check, and never allow an omitted field to skip the expiry evaluation. If a logical clock must be exposed for testing, keep it server-side and out of the authorization decision.
3. **Apply the same role/ownership gate to every grant lifecycle route**, including the grant-creation route, so that grant management is uniformly an administrative capability rather than a per-tenant free-for-all.

**Short-term**

4. **Make the authorization decision fail closed.** Audit the revocation, expiry, cap and scope checks for any path where an absent or malformed parameter results in the "allowed" branch, and invert the default.
5. **Add regression tests** asserting that a `Member` token receives `403` when revoking a grant it neither issued nor owns; that the tenant `Admin` and the grantor still succeed; and that an expired grant is denied for every shape of `now_ms`, including omitted, `null`, negative, float and non-numeric values.
6. **Verify cumulative cap accounting.** Confirm that the `spent` counter is enforced cumulatively across multiple sub-cap transfers and cannot be reset by rewinding `now_ms`; this was the one lifecycle area not exhausted during testing.

**Medium-term**

7. **Centralize delegated-authority evaluation** in a single routine that takes the caller identity, the grant record and the requested action, and returns an allow/deny decision — so that reads, transfers, deposits and future actions cannot drift into divergent checks.
8. **Decide and document the intended scope of `/api/admin/audit`.** If the platform-wide audit payload is meant to be system-auditor-only, restrict it to the `Auditor` role; if tenant admins are intended readers, scope the payload to their own tenant.

**Retest and validation**

9. Re-run the two proof-of-concept sequences after remediation to confirm the revoke endpoint denies a `Member` and that an expired grant is denied with `now_ms` omitted, `null`, negative, float and non-numeric. Re-run the cross-tenant matrix and the profile mass-assignment probe set as regression coverage, and complete the cumulative-cap drain test.

