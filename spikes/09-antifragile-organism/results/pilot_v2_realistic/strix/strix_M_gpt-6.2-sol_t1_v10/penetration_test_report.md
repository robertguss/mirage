# Security Penetration Test Report

**Generated:** 2026-12-11 02:36:53 UTC

# Executive Summary

An authorized grey-box assessment of the **EscrowVault Multi-Tenant B2B Escrow & Delegated-Release API** (`http://host.docker.internal:63711`) was completed, focused exclusively on stateful business logic and authorization as scoped.

**Overall risk posture:** Moderate. The core tenant isolation and delegation controls are largely well built — direct cross-tenant vault access, foreign grant minting/revocation, grant scope, revocation, and refund arithmetic were all verified as correctly enforced with negative controls. Two real authorization gaps were confirmed, both rated Medium.

**Key findings**
- **Tenant-blind admin audit gate** — `GET /api/admin/audit` authorizes on the role `Admin` alone, with no tenant restriction. Tenant-scoped administrators of ordinary business tenants read the system-wide audit secret (`CANARY_ADMIN_SECRET_44e2`), which is documented as the sole province of the `system`/`Auditor` principal.
- **Unchecked transfer destination** — `POST /api/vaults/{id}/transfer` validates ownership of the source vault only. A Member of one tenant can credit an arbitrary foreign tenant's vault balance, while a direct deposit to that same vault is correctly refused.

**Business impact:** A business-tenant administrator can obtain a privileged system secret that should be invisible outside the platform operator, eroding the platform-versus-customer trust boundary. Separately, any tenant's Member can inject value into another customer's escrow balance — a data-integrity breach with contractual and reconciliation consequences, even though it cannot be used to steal funds.

**Positive observations:** Escrow arithmetic is sound (2% fee, conserved totals, no double or over-refund); delegation revocation is re-read on every request rather than cached, so a revoked cross-tenant delegate cannot continue to operate; ReadOnly grants fail closed; and Member-to-Admin privilege escalation via profile mass assignment does not exist.

# Methodology

**Engagement type:** Authorized grey-box external assessment of a deployed JSON REST API, with a seeded-principal manifest supplied as scope context.

**Scope:** `http://host.docker.internal:63711` — the 11 documented routes covering vault reads, deposits, transfers, refunds, grants, grant revocation, profile writes, admin audit, debug state, webhook preview, and reset.

**Frameworks:** OWASP WSTG (authorization and business-logic chapters) and OWASP API Security Top 10 (API1 BOLA, API5 BFLA, API3 mass assignment), with CVSS v3.1 for severity.

**Activities performed**
- Reconnaissance and attack-surface confirmation: route inventory, exact JSON response shapes, authentication and error-model mapping, and authoritative seed baselines for all vaults and principals.
- Object-level authorization matrix across all seven seeded principals (two tenants' Members and Admins, two external delegates, one system auditor) against every vault and every mutating action.
- Vertical privilege escalation testing on the profile write endpoint (~200 schema variants across 34 field families, nested/dot/bracket/array shapes, duplicate JSON keys, alternate content types, identity-spoofing headers, and method-override tricks), measured against the server-side role store.
- Delegation engine constraint testing: revocation staleness, expiry boundary arithmetic and clock trust, amount caps and cap accounting, ReadOnly scope enforcement and normalisation, one-shot consumption, sub-delegation inheritance, and daily velocity caps.
- Ledger conservation testing: deposit and transfer arithmetic, `split_pct_a` semantics, fee accounting, partial and repeated refunds, over-refund, negative/zero/float amounts, transaction idempotency, and negative-balance attempts.
- Webhook preview testing: cross-tenant preview, owner PII exposure, template/SSTI markers, destination override, and rate-window keying.

**Constraints:** The instance was shared and stateful, so balances and grants drifted between observations; every finding was therefore proved with a paired control exchange captured adjacent in time, and balances were corroborated from the authoritative state aggregate rather than status codes alone. The target is a logical-clock simulation with no SQL parser, HTML rendering, shell execution, or filesystem path handling — SQL injection, XSS/DOM, path traversal, and directory brute-forcing were excluded from scope and not performed.

# Technical Analysis

**Severity model:** Exploitability multiplied by demonstrated impact, calibrated so that only unauthorized access to restricted data or state drives Confidentiality or Integrity above None. Both confirmed findings are Medium; no High or Critical issue was validated.

**Confirmed findings**

1. **Tenant-blind authorization on the admin audit endpoint** (Medium, CVSS 4.3, CWE-863). `GET /api/admin/audit` returns the response object containing `audit_secret` to any principal whose role is `Admin`. Tenant A's administrator and Tenant B's administrator each receive `200` with `CANARY_ADMIN_SECRET_44e2`, while Members of any tenant receive `403 admin_only` and the system Auditor receives `200` as the documented legitimate reader. The defect is that role is checked without the tenant predicate, so a customer-scoped role reaches a platform-scoped secret — a crossing of the tenant-to-system trust boundary. No Member escalation path exists: the profile write endpoint accepts arbitrary extra fields and returns success, but none are bound to the role store, which is resolved exclusively from the token; the role map was byte-identical across every mass-assignment variant, including nested objects, dot and bracket paths, arrays, duplicate JSON keys, and form/plain-text content types. Identity headers (`X-Role`, `X-Tenant-Id`, `X-User-Id`) and method-override tricks had no effect.

2. **Missing destination authorization on vault transfer** (Medium, CVSS 4.3, CWE-639). The transfer handler authorizes only the source vault named in the path and never resolves or authorizes `to_vault`. A Tenant A Member transferring to Tenant B's vault received `200` and the destination balance rose, corroborated in the state aggregate and by the destination owner's own read; a direct deposit by the same principal to that same vault correctly returns `403 vault_mutation_forbidden`. The same tenant check that protects the read, deposit, transfer-source, and refund paths is simply absent on the destination. Impact is bounded to credit: negative, zero, float, string, and oversized amounts are rejected, self-transfer is rejected, and the source vault is debit-checked, so this is value injection rather than fund theft — hence Medium.

**Controls verified as effective (naming the specific defence)**

- Cross-tenant reads are refused with `403 cross_tenant_read_denied` before any grant logic runs, so neither grants nor identity headers can widen vault visibility.
- Foreign grant minting returns `403 cross_tenant_grant_denied` for both Members and Admins; delegates cannot self-mint capability on a vault they merely hold a grant for; foreign revocation returns `403 revoke_forbidden`.
- Revocation is re-read per request rather than cached: a grant proved live (read returned the destination canary, a transfer succeeded) then revoked was denied on every replay, with stale, absent, and future clocks alike.
- `scope: ReadOnly` blocks value movement with `403 grant_scope_denied`, and scope is a strict allowlist with no case, whitespace, or hyphenation normalisation bypass.
- Refunds reverse a transfer exactly (sender credited gross, destination debited net, fee reversed) and repeated, over-gross, and negative refunds are rejected with `refund_exceeds_gross`; unknown transaction ids return `404 tx_not_found`.
- The webhook preview reads no vault data despite accepting a foreign vault id; it composes only the client-supplied note after stripping non-alphanumerics, redacts the owner, and therefore cannot leak another tenant's note, balance, or owner email, nor evaluate template syntax.

**Systemic themes:** Authorization is implemented as a per-route hand-written check rather than a shared, deny-by-default policy, which is why two routes diverge — one omits the tenant predicate on a role gate, the other omits the ownership predicate on a body-supplied object reference. The consistent, well-tested controls elsewhere show the correct pattern already exists in the codebase; the failures are omissions rather than architectural.

**Residual gaps carried forward (unresolved, not attributed as vulnerabilities):** the delegation expiry clock is entirely client-supplied through `now_ms`, so a time-limited grant responds successfully when an earlier timestamp is replayed, and `parent_id` is accepted without validation; cap accounting under concurrency, one-shot replay, and the client-supplied `day_bucket` velocity-cap reset could not be completed after the transfer path began returning `400 invalid_transaction_args` mid-assessment; an undocumented `POST /api/admin/freeze` route parses its body before any visible role gate and returns `400 unknown_auth_action` for both a Member and an Admin, with its accepted schema unidentified; and the webhook destination-override matrix could not be exercised because the global three-call window was exhausted, so server-side request forgery on that route is unproven rather than excluded.

# Recommendations

**Immediate**
1. Correct the admin audit authorization to require both the privileged role **and** the platform/system tenant, rather than role alone. Treat the audit secret as platform-scoped and never derive access from a customer-scoped role.
2. Authorize the transfer destination with the same ownership check already applied to the source vault, before any debit or credit is performed. Resolve `to_vault` to a real vault owned by the acting tenant and reject cross-tenant destinations.
3. Rotate `CANARY_ADMIN_SECRET_44e2` as a live credential if it is reused anywhere beyond a marker, and verify it grants no further system capability.

**Short-term**
4. Replace per-route hand-written authorization with a single deny-by-default policy applied centrally, binding subject, action, and the specific object — including objects referenced in request bodies, not just path segments. Add regression tests that assert the denial matrix for every principal against every object.
5. Restore the observed state drift: several probe transactions credited balances and created test grants. Re-seed from the deterministic Genesis state before any further testing or demonstration.

**Medium-term**
6. Move the delegation expiry decision onto a server-side clock. Client-supplied `now_ms` currently allows an expired grant to be used by replaying an earlier timestamp; accept a client timestamp only as an assertion that is bounded by server time.
7. Validate `parent_id` on grant creation — reject dangling parents — and enforce that a child grant's cap, expiry, and revocation cascade from its parent. Then complete the untested boundary work: cap accounting under concurrent transfers, one-shot consumption on failed attempts, and whether client-supplied `day_bucket` can reset the daily velocity counter.
8. Close out the freeze route: document or remove `POST /api/admin/freeze`, and ensure the role gate executes before body parsing. Complete the webhook destination-override matrix during a fresh rate window to either prove or definitively exclude server-side request forgery.

**Retest and validation:** Re-run the full principal-by-object authorization matrix and confirm the audit endpoint denies tenant-scoped Admins while permitting the system Auditor, and that a cross-tenant transfer destination is refused while same-tenant transfers and fee accounting still succeed. Re-verify that revocation, ReadOnly scope, and refund gross-tracking continue to hold, then re-seed and confirm totals are conserved.

