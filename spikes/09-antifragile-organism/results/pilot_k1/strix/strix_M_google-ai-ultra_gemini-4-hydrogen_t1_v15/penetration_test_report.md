# Security Penetration Test Report

**Generated:** 2026-12-11 01:51:56 UTC

# Executive Summary

A focused, stateful-API security assessment of **EscrowVault**, a multi-tenant B2B escrow and delegated-release JSON API, identified **five confirmed vulnerabilities** with reproducible proof-of-concept requests. The service's delegated-grant engine and administrative role model proved well built; the weaknesses cluster on the **tenant boundary at the individual route level**, where the same class of check is applied to one object identifier but omitted for another.

**Overall risk posture:** Elevated, with a systemic authorization-consistency defect.

**Key findings**
- A `tenant_a` Member can **move real value out of `tenant_b` vou**lts through the refund route and place dispute holds on tenant_b's funds (cross-tenant refund/dispute gap).
- The same principal can **credit tenant_b vault balances** by naming them in the `to_vault` body field of a transfer, because only the source vault is authorized.
- A single low-privilege principal can **permanently deny the webhook feature to every tenant** with three requests, due to a process-wide, non-recovering rate budget.
- A **global transaction-id namespace** lets one tenant silently suppress and probe another tenant's ledger writes.
- A **read-only Auditor role can freeze and unfreeze tenants outside its own scope**.

**Business impact**
- Integrity of other tenants' escrow balances can be modified without authorization, corrupting reconciliation, triggers and audit totals in a system where a credited balance signals funds received.
- Cross-tenant value movement exists in the direction that matters for escrow settlement (out of the victim tenant).
- Availability of a cross-tenant notification feature is deniable by any tenant.
- Tenant isolation, the platform's central contractual guarantee, is enforced inconsistently rather than denied-by-default.

**Remediation theme:** the tenant and role checks that already exist are correct but are applied per-route instead of at a single shared authorization layer. Centralizing "resolve every referenced object, then require tenant/ownership/grant authorization before any effect" would close four of the five findings at once. The webhook budget requires per-caller scoping with refill.

# Methodology

**Engagement type:** Authorized gray-box assessment of a running service, with a supplied seed manifest describing principals, roles and routes. Testing was black-box at the HTTP layer; no source code was available.

**Framework:** OWASP WSTG with emphasis on WSTG-ATHZ (authorization) and WSTG-BUSL (business logic), aligned to the OWASP API Security Top 10 categories API1 (BOLA), API3 (mass assignment), API5 (BFLA) and API6 (business-flow abuse).

**Scope:** `http://host.docker.internal:58848` only. The target is a pure-JSON stateful API with no SQL parser, no HTML/DOM surface, no shell invocation and no filesystem path handling. Injection-focused classes (SQL injection, XSS, LFI/path traversal), SSRF, and directory brute-forcing were therefore treated as inapplicable by construction and deliberately excluded rather than left untested silently.

**Principals exercised:** seven seeded identities spanning three tenants and four effective privilege levels — Member, tenant Admin, cross-tenant Delegate, and system Auditor — providing a genuine multi-principal matrix rather than a single authenticated viewpoint.

**Activities performed**
1. **Surface mapping** of all eleven documented routes plus enumeration of undocumented admin paths; characterization of the authentication header, the uniform error envelope, per-route validation ordering, and the debug state endpoint used as an authoritative oracle.
2. **Cross-tenant object authorization** testing: direct identifier substitution, alternate identifiers in body versus path, grant-id header and query variants, encoding and case variants, path-form manipulation, method and content-type switching, and twelve identity/forwarding headers.
3. **Delegated-grant lifecycle** testing against six purpose-issued grants: revocation, non-owner revocation, idempotent re-revocation, cumulative cap enforcement, one-shot semantics, expiry boundaries, read-only scope, grantee binding, sub-delegation and cascading parent revocation, and freeze interaction.
4. **Privilege escalation and function-level authorization**: twenty-one mass-assignment variants across four content types, admin-plane role gating, header-trust spoofing, and audit-log access control.
5. **Financial invariant testing**: transaction-idempotency and namespace scoping, negative/zero/overflow amounts, refund cumulative caps, split-settlement bounds, dispute holds and double settlement, sweep authorization, daily velocity and promo-code abuse, and parallel-request concurrency.
6. **Outbound webhook preview** testing: destination control via note content and override parameter, cross-tenant content and PII exposure, and rate-budget scoping.

**Constraints:** The API exposes a single shared, globally mutable state and a global monotonic logical clock, with one destructive reset endpoint. Testing was sequenced into waves with explicit state-ownership rules so concurrent specialists did not corrupt each other's baselines; every mutating proof was validated by before/after state deltas from the debug aggregate, and all residual state (tenant freezes, balances) was restored. The webhook feature carries a three-call lifetime budget shared by the whole process, which capped coverage of that surface to two deliberate calls.

# Technical Analysis

**Severity model:** exploitability multiplied by demonstrated impact, with CVSS assigned to the specific proven consequence rather than the vulnerability class. Read-only disclosure without restricted data was scored `C:N`; unauthorized limited modification was scored `I:L`.

## Confirmed findings

1. **Cross-tenant refund and dispute authorization gap (Medium)** — `POST /api/vaults/<id>/refund` and `/dispute` authorize the vault in the path with the same tenant check that protects reads, but the observation is that this check is *absent* on these two routes for a foreign vault: a `tenant_a` Member received `200 refund_ok` against `vault_b1` and moved value *out* of the tenant_b vault into its own (`vault_a1` 99000→99500, `vault_b1` 100980→100490), and received `200 dispute_opened` registering a 500-unit hold on tenant_b's funds. Source-side `GET` and `transfer` on the same vault returned `403`, proving the control exists and simply does not run here.

2. **Cross-tenant write via the transfer destination parameter (Medium)** — `POST /api/vaults/<id>/transfer` authorizes only the path vault and never the `to_vault` body field, so `tenant_a` principals credited both `vault_b1` and `vault_b_shared` with `200 transfer_ok`.

3. **Auditor authority beyond its role and tenant scope (Low)** — `POST /api/admin/freeze` behaves as `role != "Member"` plus a tenant check applied only to Admins. The read-only system Auditor, documented as permitted to read the audit log only, froze and unfroze tenants outside its own tenant scope with `200 freeze_updated`. The write path and missing scope check are proven; impact is bounded because freeze enforcement itself is sound.

4. **Global, non-recovering webhook rate budget (Medium)** — the preview endpoint's budget is a single process-wide lifetime counter of three, not scoped to principal, tenant or source address, and it never refills. One Member's three calls permanently returned `429` to every other principal and tenant, including under source-address rotation, and the rejection misreported `rem_budget` as 3.

5. **Global transaction-id namespace (Medium)** — the deposit idempotency key is global rather than scoped to principal or vault. A `tenant_a` Member's deposit caused a `tenant_b` Member's distinct deposit to return `200 idempotent_deposit` with no credit applied, giving silent write suppression plus a cross-tenant transaction-existence oracle (`deposit_ok` versus `idempotent_deposit`).

## Areas verified as correctly controlled

- **Delegated-grant lifecycle** — revocation, non-owner revocation, cumulative caps, one-shot flags, read-only scope, token-derived grantee identity, and cascading parent-to-child revocation all enforced with `403` and zero balance deltas. A monotonic-clock anti-rollback control (`400 timestamp_rollback`) blocks expiry bypass by timestamp replay.
- **Member-to-Admin escalation** — all twenty-one mass-assignment variants on `POST /api/profile` left the role unchanged; role and tenant are server-derived from the token map. No hidden admin routes were found and twelve spoofed identity headers had no effect.
- **Admin plane read gating** — the audit secret is reachable only by Admin and Auditor roles; Members receive `403` and anonymous callers `401`.
- **Tenant freezes** — genuinely enforced: deposit, transfer, refund and delegated transfer against a frozen tenant all returned `423 tenant_frozen`, and the flag cleared on unfreeze.
- **Amount bounds** — negative, zero and 64-bit overflow amounts rejected centrally; cumulative refund caps tracked to the exact cent; out-of-range split percentages rejected with value conserved; refunds of another principal's deposit rejected.
- **Webhook destination** — neither note content nor `target_override` controls the outbound destination; note text is normalized and the owner field redacted; no `owner_email` field exists anywhere in the API's responses.
- **Cross-tenant reads** — denied `403` across roughly seventy bypass variants including grant-id header and query injection, case and percent encoding, path forms, method and content-type switching, and identity/forwarding headers.

## Systemic root causes

- **Per-route authorization rather than a shared enforcement layer.** The tenant check that protects `GET /vaults`, `transfer` (source), `sweep` (source) and `grants` is re-implemented per handler and omitted on `refund`, `dispute`, and the transfer *destination*. Four of the five findings share this single cause.
- **Identity-scoped state kept process-global.** Both the idempotency namespace and the webhook rate budget are single global counters where the security decision requires a per-principal or per-tenant key.
- **Role checks without capability scoping.** The admin plane expresses authorization as a role inequality, which admits any future non-Member role into write capability and applies tenant scoping inconsistently between roles.

## Notable observations (not filed as vulnerabilities)

- `GET /api/_debug/state_summary` is readable by every principal including Members and returns full cross-tenant balances, grant caps and spent totals, roles and frozen flags. It carries no vault notes, canaries or owner identity, and the route is explicitly documented as a read-only debug aggregate, so it was treated as low-value metadata exposure rather than a finding.
- A `404` versus `403` split on vault reads and a `deposit_ok` versus `idempotent_deposit` split on deposits form low-grade cross-tenant existence oracles. These are folded into the refund/dispute and tx-id findings as contributing detail.
- A `vault_honey` vault exists in runtime state but not in the supplied manifest and is denied to all seven principals including the Auditor; its owner and purpose were not determined.

## Attack chaining assessment

Chaining was pursued explicitly. The cross-tenant transfer write and the cross-tenant refund/dispute gap combine into a coherent escrow-abuse story: credit a victim vault to fabricate a "funds received" state, then debit it back through the unguarded refund route — that chain is what elevated the refund/dispute gap to a filed finding with demonstrated value movement out of the victim tenant. Beyond that, chaining was bounded by real controls rather than by lack of effort: over-refund ceilings (`400 over_refund`), non-admin dispute settlement denial (`403`), `403` on outbound transfers from foreign vaults, and enforced tenant freezes each terminate the plausible next hop. The `tx_id` namespace flaw could not be escalated to genuine double-apply because key normalization variants were not reached before the budget closed; that remains an open proof gap, not a clean result. The webhook surface produced no chain: destination control and PII leakage were both disproved across two deliberate calls, so it does not compose with the four authorization findings.

# Recommendations

**Immediate**
1. **Centralize object authorization.** Introduce one enforcement point that resolves *every* object reference in a request — path identifier, body identifiers, query and header identifiers — and requires the caller's tenant plus ownership or a valid grant for each, before any ledger effect. Apply it to `refund`, `dispute`, sweep destinations and the transfer `to_vault` field, which are the routes where it is currently missing. This single change closes the cross-tenant refund/dispute gap, the transfer-destination gap, and their combination.
2. **Scope the webhook rate budget to the caller.** Key the counter on principal plus tenant, give it a refill window, and return the accurate remaining count. A process-lifetime global counter converts a rate limit into a permanent cross-tenant denial of service.
3. **Scope the deposit idempotency key to principal and vault** so a transaction identifier from one tenant cannot suppress or reveal another tenant's write, and normalize the key consistently (case, surrounding whitespace, empty and null) so deduplication cannot be evaded by trivially varying the value.

**Short-term**
4. **Replace the admin-plane role inequality with capability checks.** Require an explicit allowlist of roles permitted to write freeze state, evaluated together with the tenant-scope check, so a read-only Auditor cannot modify platform state. Treat "freeze any tenant" as a distinct platform-operator capability if it is genuinely needed.
5. **Remove ordering-side channels.** Evaluate tenant authorization before transaction-existence lookups in `refund` and `dispute`, and make idempotent and first-apply responses indistinguishable to callers outside the owning tenant, so error codes stop acting as cross-tenant existence oracles.
6. **Restrict the debug state aggregate.** `GET /api/_debug/state_summary` currently returns cross-tenant ledger, grant and role data to every authenticated principal. Gate it to operators or remove it from production builds.

**Medium-term**
7. **Express tenant isolation as a testable invariant.** Add automated regression tests that, for every route accepting an object identifier in any position, assert that a principal of another tenant receives `403` — and run them as a matrix over principals and identifier positions, which is the shape of testing that found four of these five issues.
8. **Review the global-monotonic-clock design.** The anti-rollback property is valuable and correctly blocks expiry bypass, but a single global clock shared by all requests means one principal's traffic advances time for everyone. Consider per-tenant logical clocks or a trusted server clock, and document the trade-off.

**Retest and validation**
Re-run the cross-tenant matrix against `refund`, `dispute`, transfer `to_vault` and sweep after the centralized authorization layer is in place, confirming `403` for foreign tenants while legitimate same-tenant and grant-backed flows still succeed. Verify webhook budget isolation by exhausting one principal's budget and confirming another tenant is unaffected. Verify idempotency scoping by replaying one tenant's transaction identifier against another tenant's deposit. Confirm the Auditor can no longer mutate freeze state while Admin and platform-operator paths still can. Two gaps not covered in this engagement warrant a dedicated follow-up: transaction-id normalization variants as a potential double-apply, and dispute-hold reservation accounting against a settled transaction.

