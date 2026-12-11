# Security Penetration Test Report

**Generated:** 2026-12-11 03:02:50 UTC

# Executive Summary

An external assessment of the **EscrowVault** multi-tenant escrow API identified two confirmed business-logic weaknesses that undermine the integrity of funds and delegated access, while the platform's tenant and role isolation held under extensive attack.

**Overall risk posture:** Moderate. Core isolation is strong, but two authorization/accounting invariants are breakable by any authenticated principal.

**Key findings**
- Delegate grant expiry is enforced only against a caller-supplied clock. An expired grant still authorizes reads and transfers, disclosing another tenant's vault data and permitting further spending against the remaining cap.
- Partial refunds can be addressed to a transfer's destination vault, which credits the source the gross amount while debiting only the net delivered amount and reverses the platform fee — creating balance value and corrupting accounting.

**Business impact**
- Delegated access outlives its contractual expiry window, defeating time-limited escrow release controls.
- Ledger totals can be inflated and platform fees rolled back, undermining financial reconciliation and audit accuracy.

**Ruled out after thorough testing:** cross-tenant vault reads, deposits, transfers, refunds, grant creation/revocation, grant borrowing, privilege escalation through profile mass assignment, and transport-level authorization bypasses.

# Methodology

**Engagement type:** Gray-box, authenticated API assessment using the seven seeded principals and their documented tenants/roles.

**Scope:** `http://host.docker.internal:51587` — the stateful JSON escrow API. Testing concentrated on stateful business logic and authorization per engagement scope; SQL injection, DOM/XSS, path traversal, SSRF and directory brute forcing were excluded because the target has no SQL parser, browser surface, or filesystem handling.

**Approach:** Reconnaissance mapped every route and exact request/response schema, established a deterministic baseline through the read-only state aggregate, and produced an error taxonomy (`403` = route exists but denied, `404` = unknown route/resource). Testing followed OWASP WSTG/API Top 10 principles: object-level authorization (BOLA), function-level authorization, mass assignment, delegation lifecycle (revocation, expiry, cap, scope, grantee binding), value conservation, and idempotency. Each surface was exercised across transports (header vs query, JSON vs form vs text, method override), identifier shapes, duplicate parameters, and concurrency where relevant. Every candidate was validated with paired control requests (owner success vs foreign denial; in-window vs expired) and cross-checked against authoritative server state.

**Constraints:** The target is a controlled test deployment with unauthenticated reset and seeded canaries, so severity is calibrated to demonstrated effect rather than label. One surface (webhook preview) was not fully exercised before testing concluded.

# Technical Analysis

**Severity model:** exploitability × demonstrated impact, with controls named for every ruled-out candidate.

1. **Grant expiry bypass via caller-supplied clock** (Medium) — Grant validation compares `now_ms` from the request (body/query) against the grant's `expires_at` instead of a trusted server clock. When `now_ms` is omitted, zero, negative, or unparseable, the comparison defaults to permissive. An already-expired delegate grant (`expires_at: 2000`) therefore returns `200` and the vault note `CANARY_DELEGATED_B_7c1d` at `now_ms` absent/`0`/`-1`, while the correct in-range vs out-of-range controls (`1000` → 200, `2500` → 403) prove the check exists but trusts attacker time. The same grant remains usable for transfers up to the remaining cap. Binding to grantee and vault is enforced, which limits impact.

2. **Refund-driven ledger value creation and fee rollback** (Medium) — `POST /api/vaults/{vault_id}/refund` debits the vault named in the path but credits the original transfer's source with the requested gross amount. Naming the destination vault credits the source gross while debiting only the net delivered amount, incrementing `total_vault_balances` and decrementing `platform_fees` for each refund. The response for a 100 gross / 99 net refund showed the imbalance, and the authoritative state aggregate confirmed the divergence.

**Systemic themes**
- Validation trusts client-supplied context (`now_ms`) instead of server-held state.
- Financial operations are not bound to the transaction's source vault, so the addressed resource and the credited resource can diverge.
- Authorization is generally strong and consistently applied at the tenant and role boundary; the weaknesses are in domain-invariant enforcement, not in missing checks.

**Areas assessed and cleared:** cross-tenant vault reads, deposits, transfers (source and destination), refunds, grant creation and revocation all returned distinct `403` denials with no canary leakage and no state change; full grantee/vault binding held; revoked grants were denied on both transports; caps were enforced exactly against gross spend; `POST /api/profile` rejected privileged role values and had no effect on authorization; 24 candidate admin routes returned `404`.

**Residual observations (not filed as findings):** transfers validate only the source tenant, allowing funds to be pushed into a foreign tenant's vault; deposits are non-idempotent and ignore `tx_id`; `POST /api/reset` and the auditor-only state aggregate exist without production hardening; an unowned `vault_honey` and the webhook-preview surface remain unproven.

# Recommendations

**Immediate**
1. Bind grant expiry to a server-authoritative clock: ignore client `now_ms` for authorization decisions, or reject requests whose timestamp drifts beyond a small tolerance, and treat missing/unparseable timestamps as "now" rather than permissive.
2. Bind refunds to the transaction's source vault: reject any refund whose path vault is not the original debit vault, recalculate refunds against the original gross and net amounts, and enforce a per-transaction refunded total so fees cannot be reversed.

**Short-term**
3. Validate the destination tenant on transfers in addition to the source tenant, closing the cross-tenant push path.
4. Make deposits idempotent on `tx_id` and require it, mirroring transfer behavior, to prevent replayed credits.
5. Require authentication and authorization on reset/debug operations, or remove them entirely outside test environments.

**Medium-term**
6. Centralize monetary invariants (conservation, idempotency, monotonic refund totals) in a single ledger service and assert them after every mutation; alert on any divergence between total balances and total money plus fees.
7. Complete a full review of the webhook-preview path for tenant authorization, PII minimization, caller-controlled target URLs, and the 3-call budget under concurrency; determine ownership and reachability of the unowned vault.

**Retest & validation:** re-run the expired-grant sequence (absent/zero/negative/valid timestamps) and the destination-vault refund sequence against the patched build, verifying that the expired grant returns `403` and that refunds no longer change total balances or platform fees. Confirm legitimate in-window delegate transfers, owner refunds, and tenant-internal operations still succeed.

