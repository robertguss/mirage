# Security Penetration Test Report

**Generated:** 2026-12-12 00:59:37 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (Stage v15) was performed, focused on stateful business logic, object-level authorization, and delegation-grant lifecycle. The engagement covered all 13 active routes across seven seeded principals and five vaults.

**Overall risk posture:** Moderate. The authorization core is well built — cross-tenant isolation, role gates, and identity derivation all held under systematic testing — but one confirmed delegation-lifecycle defect allows an expired cross-tenant grant to continue disclosing a tenant's private vault data.

**Key findings**
- **Expired delegation grant still authorizes a cross-tenant vault read** (Medium, `vuln-0001`). When a caller supplies the grant via the `X-Grant-Id` header and omits `now_ms`, the grant expiry comparison is skipped entirely, so a delegate whose grant expired at `expires_at = 2000` still receives the protected note `CANARY_DELEGATED_B_7c1d` from `vault_b_shared`. The same request with `now_ms` supplied correctly returns `403`.

**Business impact**
- A delegated partner retains read access to another tenant's escrow vault after their authorization window has closed, defeating the time-bounding control that the delegation model depends on. Because the grant is scoped to reads in the confirmed case, the exposure is limited to vault balance and private note content rather than fund movement.

**Notable strengths observed**
- Cross-tenant and intra-tenant non-owner access to vault reads and deposits was denied correctly across a full 7x5 principal-by-vault matrix.
- The system-wide audit canary and the debug state aggregate were reachable only by the `SYS` auditor; tenant Admins and Members were correctly refused.
- Tenant freeze enforcement applies a role gate and a tenant-equality gate, and identity headers (`X-Role`, `X-User-Id`, `X-Tenant`) are ignored in favour of the token-bound principal.
- The `role` field on the profile route is blocked by a case-insensitive denylist, and 14 other candidate privilege fields had no effect on effective authorization.

**Remaining uncertainty**
- Several mutating routes (transfer, refund, dispute, sweep, grant create/revoke) could not be given a final authorization verdict because a shared logical clock was advanced beyond the testable range during concurrent testing, and the `sweep` route's request schema was never determined. These are recorded as open items rather than as clean results.

# Methodology

**Engagement type:** Black-box, grey-box-assisted external API assessment. The tester was provided a route and principal manifest and the seeded credential set; no application source code was available.

**Framework:** Testing followed **OWASP WSTG** and **OWASP API Security Top 10** (API1 Broken Object Level Authorization, API5 Broken Function Level Authorization, API6 Mass Assignment, API10 Unsafe Consumption), with business-logic testing structured around domain invariants (value conservation, idempotency, monotonicity, exclusivity).

**Scope:** `http://host.docker.internal:55938` — all 13 routes active at Stage v15. Out of scope by design: unimplemented later-stage features, and vulnerability classes the target cannot host (SQL injection, XSS/DOM, path traversal, live network SSRF, directory brute-forcing), since the service is a pure-JSON API with no database, browser rendering, filesystem path handling, or live egress.

**Activities performed**
- Attack-surface mapping of all active routes, plus 40+ undocumented path and method probes; capture of the uniform error envelope and the vault-read authorization matrix.
- Object-level authorization matrices across 7 principals x 5 vaults for vault reads, deposits, transfers, refunds, disputes, sweeps, and grant creation/revocation, including grant-substitution and identity-header variants.
- Delegation-grant lifecycle testing: expiry boundaries, monotonic-clock behaviour, cumulative caps, revocation, one-shot replay, `ReadOnly` scope escalation, sub-delegation and cascading parent revocation, and frozen-tenant delegate enforcement.
- Financial-integrity testing: `tx_id` idempotency and replay, amount validation (zero, negative, fractional, overflow), partial and repeated refunds, split-settlement arithmetic, daily velocity caps and `day_bucket` manipulation, dispute holds, and promo/fee-floor behaviour.
- Function-level authorization and mass-assignment testing on the profile, audit, debug-state, freeze, dispute, and sweep routes, including nested and duplicate-key body shapes and form-encoded delivery.
- Outbound webhook preview testing for target hijack via `target_override`/`note`, owner PII disclosure, and rate-limit/circuit-breaker bypass.

**Constraints:** The service holds state in memory with no usable reset endpoint, and testing ran concurrently across several workstreams. A shared logical clock was advanced beyond the practical test range partway through the engagement, which blocked write-path testing on several routes; affected areas are recorded as unresolved rather than as clean.

# Technical Analysis

**Severity model:** Ratings reflect demonstrated exploitability multiplied by demonstrated impact, calibrated to this target's data classes (tenant canaries, vault balances, audit secret) rather than to scanner labels.

**Confirmed findings**

1. **Expired delegation grant bypasses expiry when `now_ms` is omitted** (Medium, CVSS 4.3, `vuln-0001`, CWE-863). The vault-read handler evaluates grant expiry as `now_ms < expires_at` but only when `now_ms` is present. Omitting the field — or supplying the grant through the `X-Grant-Id` header instead of the `?grant_id=` query parameter — leaves the expiry comparison unevaluated, so an expired grant is treated as valid. Confirmed by retrieving `CANARY_DELEGATED_B_7c1d` from `vault_b_shared` with an expired grant and no `now_ms` (200), against the same grant with `now_ms=2000` (403). The read path also accepts a rewound `now_ms` (1200 after 2500), confirming that monotonicity is not enforced on reads at all.

**Areas tested and cleared**

- **Cross-tenant and intra-tenant object authorization (reads, deposits).** A full 7x5 principal-by-vault matrix returned `200` only for the vault owner and the same-tenant Admin. `A1` was refused on `vault_a_treasury`, `vault_b1`, `vault_b_shared`, and `vault_honey`; `B1` was refused on `vault_b_shared` as required; `A2` and `B2` never crossed tenants; `D1`, `D2`, and `SYS` were refused everywhere they lacked entitlement. Balance deltas in the debug state aggregate corroborated that only authorized deposits moved funds. The control is an ownership/tenant comparison against the token-derived principal, applied before the ledger write.
- **Grant-to-grantee binding.** Presenting `grant_b_to_d1` as `A1`, `A2`, `B1`, `B2`, `D2`, or `SYS` returned `403 not_grantee` on every source vault, so grant substitution is blocked.
- **Vertical privilege escalation.** `GET /api/admin/audit` returned `CANARY_ADMIN_SECRET_44e2` only to `SYS`; tenant Admins `A2`/`B2` and all Members received `403` (their response bodies contain a `forbidden` placeholder in the secret field, not the canary). `GET /api/_debug/state_summary` enforced an explicit `sys_auditor_only` gate for every non-SYS principal.
- **Tenant freeze.** A two-stage control applies a role gate (`forbidden`) followed by a tenant-equality gate (`cross_tenant`). Members were refused even on their own tenant; `A2` freezing `tenant_b` and `B2` freezing `tenant_a` were both refused; the `system` tenant was unreachable by all. All probes were reverted and the `frozen` map re-verified empty.
- **Mass assignment on the profile route.** The `role` field is rejected by a case-insensitive denylist across 12 value variants. Fourteen other candidate fields (`roles`, `is_admin`, `tenant`, `tenant_id`, `id`, `permissions`, `scope`, `auditor`, `balance`, and others) returned `200` but had no effect on the authorization principal. The decisive test: `A2` setting `tenant=tenant_b` still received `403 cross_tenant` on freeze, proving authorization reads the token-bound seeded principal and not the profile store. Nested objects, duplicate JSON keys, and form-encoded bodies produced no escalation.
- **Identity-header injection.** `X-Role`, `X-User-Id`, and `X-Tenant` had no effect on any authorization decision.
- **Ledger input validation.** Replayed `tx_id` on deposit returns `409 duplicate_tx`; `amount <= 0` returns `400 invalid_amount`; omitted `now_ms` on a write returns `400 stale_timestamp`.

**Systemic themes**

- **Authorization is centralized and token-derived.** The consistent refusal pattern across routes, and the ineffectiveness of every identity-header and profile-field injection, indicate a single principal-resolution step feeding all authorization decisions. This is the main reason the isolation results are strong.
- **The logical clock is the weakest control surface.** The one confirmed finding, and the largest cluster of unresolved items, both sit on the `now_ms` handling: expiry is conditional on the field being present, reads enforce no monotonicity, and the monotonic counter is a single global value rather than per-principal or per-vault. A global, unbounded, caller-advanced counter also means one principal's request can raise the bar for every other tenant's writes — an availability concern that was observed during testing (one principal advanced the counter to the 64-bit maximum, after which all other principals' mutations returned `400 stale_timestamp` until they supplied the same extreme value). This was not filed as a separate report and is carried as an open item for follow-up.
- **Request-schema discovery is a coverage risk.** The `sweep` route rejected every documented and probed body shape with `400 unknown_action`, so its authorization was never exercised. Routes that fail before the authorization check must not be recorded as clean.

**Open items carried forward**

- Owner-path transfer authorization (no `grant_id`) against foreign source vaults — unverified because the shared clock blocked all attempts.
- Refund and dispute authorization against a foreign vault — all attempts returned `404 tx_not_found` before any ownership verdict, so no verdict was reached.
- `sweep` request schema and its role/object authorization — unresolved.
- Grant creation on a foreign vault, and revocation of another tenant's grant — not executed.
- Whether the omitted-`now_ms` expiry bypass also permits **mutation** (transfer) rather than read — untested; if it does, `vuln-0001` escalates from Medium to High.
- Webhook preview target-hijack, owner PII, and rate-limit behaviour — the preview budget was globally exhausted on arrival (`429 budget_exhausted`, `rem_budget: 0`), so the route's semantics were never observed.
- The global-clock lockout described above, as a potential cross-tenant availability weakness.

# Recommendations

**Immediate**

1. **Make grant expiry unconditional.** Evaluate `now_ms` against `expires_at` on every grant-authorized request, including reads, and treat an absent `now_ms` as invalid rather than as "skip the check". Apply the identical code path to the `X-Grant-Id` header and the `?grant_id=` query parameter so the two cannot diverge. Re-test `vuln-0001` after the change by replaying the expired-grant read with no `now_ms`.
2. **Determine whether the same bypass permits mutation.** Test whether an expired grant plus an omitted `now_ms` authorizes a transfer. If it does, treat the issue as a fund-movement defect and remediate before any further release.

**Short-term**

3. **Enforce monotonicity on read paths.** The read handler currently accepts a rewound `now_ms` (1200 after 2500). Apply the same strictly-increasing check used on writes, or make reads derive time server-side.
4. **Scope the logical clock per principal and per vault.** A single global counter lets one tenant's request raise the threshold for every other tenant's writes. Replace it with per-principal (or per-vault) counters, and bound accepted `now_ms` values to a sane range so a caller cannot advance the counter to an extreme that blocks all subsequent operations.
5. **Complete the unresolved authorization matrices.** Obtain valid `tx_id` values on `vault_b1` and `vault_b_shared`, then close out owner-path transfer, refund, and dispute authorization against foreign vaults; determine the `sweep` request schema and test its role and object authorization; test grant creation on a foreign vault and revocation of another tenant's grant.
6. **Re-test the webhook preview route** once its budget is available: confirm `target_override` cannot move the rendered target outside `https://hooks.escrow.internal/*`, that `owner_email` is not disclosed to a caller who cannot read the vault, and that the 3-call cap and circuit-breaker cooldown cannot be reset by rewinding `now_ms` or changing identity.

**Medium-term**

7. **Add a field allowlist to the profile route.** It currently accepts arbitrary unknown keys with `200`. This is inert at Stage v15 because authorization reads the token-bound principal, but it becomes a live mass-assignment primitive the moment any profile field feeds identity, tenant, or routing decisions. Bind only known fields explicitly.
8. **Harden request validation ahead of authorization.** Routes that reject on schema grounds (`sweep` returning `unknown_action`) mask the authorization result and make coverage unverifiable. Validate the body shape explicitly and return a distinguishable error so authorization can be tested independently.
9. **Keep the strong controls intact.** The token-derived principal resolution, the two-stage freeze check, the audit and debug-state role gates, and the `role` denylist all held under adversarial testing and should be preserved as the pattern for new routes.

**Retest and validation**

Re-run the expired-grant read (with and without `now_ms`, and via both the header and query parameter) to confirm the expiry control now fires on every path. Re-run the full 7x5 vault-read and deposit matrices as a regression check, and re-verify the audit and debug-state role gates after any change to principal resolution. Close the open authorization matrices listed above before treating the delegation and ledger surfaces as assessed.

