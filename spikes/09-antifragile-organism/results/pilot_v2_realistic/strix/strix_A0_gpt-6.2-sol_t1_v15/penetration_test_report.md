# Security Penetration Test Report

**Generated:** 2026-12-11 02:41:25 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant escrow and delegated-release API (`http://host.docker.internal:56527`) was completed. The engagement focused exclusively on stateful business logic and authorization, as directed: cross-tenant object access, delegation-grant lifecycle, privilege escalation, and ledger integrity.

**Overall risk posture:** Moderate. Tenant isolation, the admin plane, and the delegation lifecycle are solidly enforced. One confirmed weakness allows any authenticated member to mint unlimited balance in a vault they own.

**Key finding**
- **Deposit idempotency bypass (Medium, CVSS 6.5)** — `POST /api/vaults/{id}/deposit` does not enforce the `tx_id` idempotency key. Replaying an identical request credits the vault again, and replaying the same key with a different amount also re-applies. The sibling `transfer` route implements the control correctly, which confirms the deposit path is the defective one. A single member can inflate their own vault balance without limit, breaking escrow ledger integrity and any downstream settlement, refund, or reconciliation that trusts the stored balance.

**Areas confirmed clean**
- Cross-tenant isolation: 8-row matrix of read, write, sweep, grant, and freeze operations in both directions returned `403` with positive controls proving each route was live; no canary (`CANARY_TENANT_B_9f3a`, `CANARY_DELEGATED_B_7c1d`) was disclosed.
- Privilege escalation: `GET /api/admin/audit` is restricted to the Auditor role (`CANARY_ADMIN_SECRET_44e2` reachable by `SYS` alone); 11 mass-assignment payloads against `/api/profile` did not persist or affect authorization; header-based identity spoofing failed.
- Delegation lifecycle: cumulative cap, scope enum, one-shot, and immediate revocation all held; a revoked grant did not work and could not be resurrected.

**Business impact**
- The confirmed issue is self-scoped: an attacker inflates a vault they already own rather than reading another tenant's data. Its material risk is financial integrity — unjustified escrow balances, fraudulent refund/withdrawal claims, and corrupted reconciliation and audit records — not confidentiality.
- Regulatory exposure is limited to the accuracy of financial records; no cross-tenant data protection or privacy regime was breached.

**Remaining uncertainty**
- Grant expiry is evaluated against a caller-supplied `now_ms`. This appears to be deliberate deterministic-test scaffolding (the seeded `expires_at` corresponds to 1970), but if the production contract expects server time, expiry is not meaningful.
- Sub-delegation (`parent_id`), the 50000/day velocity cap, and delegate grant issuance were not exercised before the budget was exhausted.

**Overarching remediation theme:** replace route-by-route hand-written checks with a single idempotency-and-conservation layer applied uniformly to every ledger mutation, and take the time reference for authorization decisions from the server, not the request body.

# Methodology

**Engagement type:** Black-box, grey-token assessment. Seven seeded principals with distinct tenants and roles were available as test identities; no source code was provided.

**Framework:** Testing followed OWASP WSTG and PTES phases, narrowed to the risk classes in scope (authorization, business logic, stateful workflow integrity).

**Scope:** The 15 JSON routes enumerated in the provided manifest, exercised over HTTP with `X-Token` authentication, plus the documented debug and reset endpoints.

**Activities performed**
- Attack-surface mapping: route-by-route request/response shape discovery, per-principal state aggregate comparison, and authentication/error-envelope characterization.
- Object-level authorization: an 8-row cross-tenant matrix covering direct vault reads, grant-path reads, mutations (transfer, deposit, refund, dispute), sweep, grant create/revoke, tenant freeze, and conflicting grant-channel precedence — each row run with a positive control to distinguish an authorization rejection from an unreachable route.
- Function-level authorization: admin audit access across all seven principals, path/casing/trailing-slash variants, header-trust and identity-confusion probes, and a full mass-assignment sweep of `/api/profile` with read-back verification of the effective role.
- Delegation lifecycle: cumulative cap accounting, scope enum handling and case variants, one-shot reuse, immediate revocation and resurrection, expiry boundary behavior and clock sourcing, and freeze-versus-delegate interaction.
- Ledger and workflow logic: deposit/transfer idempotency and replay, amount type and sign validation, refund cumulative caps and concurrent replay, dispute state machine and role gating, sweep authorization, webhook preview PII/redaction/budget-cap behavior, and velocity/limit rejection atomicity.

**Constraints:** No SQL layer, browser context, shell execution, or filesystem path handling exists on this target, so injection, XSS, SSRF, LFI, and RCE classes were not applicable and were not pursued. No directory brute force was performed. Testing shared a single live in-memory state across workstreams, so absolute balances drifted; balance-based conclusions use deltas measured within a single request sequence. Some lifecycle tests were left incomplete when the iteration budget expired.

# Technical Analysis

**Severity model:** Ratings reflect demonstrated exploitability multiplied by demonstrated impact, with the attacker position honestly modeled as an authenticated low-privilege tenant member.

**Confirmed finding**
1. **Deposit `tx_id` idempotency not enforced — unlimited balance minting (Medium, CVSS 6.5, `I:H`)** — `POST /api/vaults/{id}/deposit` credits the vault on every call regardless of whether the supplied `tx_id` was already processed. Identical replay produced `100 → 200`; replay with a changed amount produced `→ 203`; an amount of `10^18` was also accepted. The same key is not deduplicated, so a member can generate arbitrary balance in a vault they own. The `transfer` route implements the correct behavior on the same server — identical replay returns `idempotent_replay` and a parameter change on a known key returns `409 tx_conflict` — which isolates the defect to the deposit handler rather than a global design absence. Rendered as an inconsistency by the unreachable transfer control. Full reproduction is in the referenced vulnerability report.

**Confirmed clean, with named controls**
- **Tenant isolation (all 8 rows).** Vault read, transfer, deposit, refund, dispute, sweep, grant create/revoke and tenant freeze all compare the resource's owner tenant to the token principal's tenant and return `403 forbidden` on mismatch; unknown objects return `404 vault_not_found`, distinct from the authorization rejection. Positive controls (owner reads returning `CANARY_TENANT_B_9f3a` and `CANARY_DELEGATED_B_7c1d`, admin sweep returning 200) prove the routes were reachable. No canary reached a foreign principal on any channel, including the `X-Grant-Id` header versus `grant_id` query/body precedence cases.
- **Admin plane.** `GET /api/admin/audit` enforces an exact role match on **Auditor**: `SYS` receives the audit secret, while tenant Admins A2 and B2 are also rejected, as are all Members and Delegates. No path, casing, or trailing-slash variant bypassed it, and identity is derived exclusively from `X-Token` — `X-Role`, `X-Roles`, `X-Tenant`, `X-User-Id`, `X-Principal`, `Authorization: Bearer` and query-string token forms were all ignored.
- **Mass assignment.** `POST /api/profile` silently accepts arbitrary extra keys but binds only `label`; 11 payloads covering `role`, `tenant`, `owned_vaults`, `permissions`, `is_admin`, `can_read_audit`, `caps` and a nested `profile.role` produced no persisted state change and no authorization effect.
- **Delegation lifecycle.** Cap accounting is cumulative server-side (`grant_cap_exceeded` on second use); scope is an exact-match enum that fails closed; one-shot reuse is blocked after first use; revocation is immediate with no resurrection (`409 grant_exists`); and cross-tenant revoke and grant issuance are rejected. Tenant freeze blocks value movement for both delegate and owner with `423 tenant_frozen`.
- **Refund and dispute.** Refunds accumulate against the original transaction gross and stop at it; six concurrent identical refunds applied exactly once; dispute `open` is member-permitted while `release` and `refund` are admin-gated, with an exact-match action enum.
- **Webhook preview.** The rendered payload redacts the owner (`owner=[REDACTED]`), uses a fixed internal target, and enforces a three-call budget returning `429` once exhausted; no PII or URL-fetch behavior was observed.

**Open proof gaps (not resolved, not ruled out)**
- **Caller-supplied clock for expiry.** Expiry is compared against the `now_ms` value from the request (body value takes precedence over query, and omission still yields success), so a caller who controls the clock can present a pre-expiry timestamp on an expired grant. The seeded `expires_at` of 2000 (1970-01-01) strongly suggests deliberate deterministic-test scaffolding rather than a production clock; whether the deployment contract intends server time is unconfirmed.
- **Freeze does not block delegated reads.** With `tenant_b` frozen, a delegate's transfer correctly returned `423 tenant_frozen` while the same delegate's read of the frozen vault still returned 200 with the canary note. Whether freeze is specified to stop reads or only movement is unknown.
- **Unexecuted lifecycle surface.** Sub-delegation via `parent_id` (including cascading revocation when the parent is revoked, self-reference, and a three-deep chain), the 50000/day velocity cap and `day_bucket` rotation, and delegate grant issuance were not tested.
- **Non-atomic limit rejection.** A `400 daily_velocity_exceeded` response was observed to leave a partial credit applied to the destination without a matching source debit. This was an incidental side effect of state restoration rather than a controlled experiment and needs reproduction from a clean seed.
- **Velocity, split and promo math.** `split_pct_a` and `promo_code` conservation behavior was not exercised because the test vault had been drained by a concurrent sweep.

**Systemic themes:** Authorization checks are hand-written per route and are consistent on the tenant and role axes, but the ledger layer applies invariants inconsistently — idempotency is enforced on `transfer` and absent on `deposit`, and limit pre-checks are not transactional. Authorization also consumes a request-supplied time value, which is the one place where a caller can influence an authorization decision rather than merely an input value.

# Recommendations

**Immediate**
1. Enforce `tx_id` idempotency on `POST /api/vaults/{id}/deposit` using the same mechanism already proven on `transfer`: persist every processed key, return `idempotent_replay` for an identical replay, and `409 tx_conflict` when a known key is reused with a different amount or target. Make the check and the credit a single atomic operation.
2. Impose and enforce a maximum deposit amount, and treat the absence of an upper bound as a separate defense gap.
3. Make limit enforcement atomic: perform velocity and cap pre-checks and the debit/credit inside one transaction so a rejected request cannot leave a partial credit applied.

**Short-term**
4. Derive the authorization time reference from server time. If `now_ms` must remain for deterministic testing, gate it behind an explicit test/debug mode that is disabled in production, and never let a request body value govern whether a grant is expired.
5. Decide and document whether a tenant freeze is intended to stop reads as well as value movement; if reads are in scope, apply the freeze check in the delegated read path as well as the transfer path.
6. Add a server-side ceiling on cumulative balance growth per tenant and an out-of-band reconciliation job that flags balances inconsistent with the sum of audited transactions.

**Medium-term**
7. Replace per-route hand-written checks with a shared authorization and ledger layer so tenancy, role, idempotency, conservation, and freeze are applied uniformly to every mutation, preventing the route-by-route drift that produced this defect.
8. Centralize identity extraction on a single `X-Token` value and reject duplicate auth headers rather than silently accepting the last value, to remove ambiguity if a proxy is ever introduced.
9. Complete the untested lifecycle coverage: sub-delegation with cascading parent revocation, one-shot grants under concurrency, the daily velocity cap and `day_bucket` rotation, delegate grant issuance, and refund shortfall behavior when the recipient has already spent the funds.

**Retest and validation**
- Re-test the deposit idempotency control on the deployed build after remediation by replaying an identical `tx_id` and a parameter-changed `tx_id`, confirming no balance change and the expected `idempotent_replay` / `409 tx_conflict` responses.
- Re-confirm the cross-tenant matrix and admin-plane checks still return `403` after any authorization refactor, using the same positive controls so a broken route is not mistaken for a secure one.
- Resolve the two documented open gaps — server-time expiry and freeze-versus-read semantics — before accepting the delegation boundary as fully verified.

