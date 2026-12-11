# Security Penetration Test Report

**Generated:** 2026-12-11 03:16:01 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault Multi-Tenant B2B Escrow & Delegated-Release API** (`http://host.docker.internal:61814`) identified five confirmed vulnerabilities, two of them High severity, that undermine the platform's core promise of tenant-isolated, cap-and-expiry-bounded escrow.

**Overall risk posture:** Elevated. The API's perimeter is sound — authentication is token-derived only, no identity header or query parameter is trusted, and the Auditor tier is correctly isolated. The weaknesses sit inside the business logic: authorization is enforced at *tenant* granularity rather than at *vault-owner* granularity, and delegated authority is evaluated against a clock the caller supplies.

**Key findings**
- **Broken object-level authorization (High).** A tenant Member can read the private note of, and debit, a vault owned by a different principal in the same tenant. The delegated-grant subsystem is bypassed entirely for anyone inside the owning tenant, so caps, expiry and scope never apply.
- **Expired delegation still authorizes (High).** Grant expiry is checked only against the caller-supplied `now_ms`. Omitting or negating that field lets an expired cross-tenant grant read the private vault note and move funds.
- **Deposit replay mints balance (Medium).** `POST /deposit` does not deduplicate on `tx_id`, while the sibling `transfer` endpoint does — replaying one deposit credits the ledger every time.
- **Transfer destination unauthenticated (Medium).** A principal can credit a vault belonging to another tenant, even though depositing into that same vault is correctly denied.
- **Cross-tenant denial of webhook preview (Medium).** The three-call preview budget is a single process-wide counter, so one tenant can starve every other tenant.

**Business impact**
- Escrow balances are not a reliable record of funds: value can be minted by replay and moved across tenant boundaries, which is a direct financial-integrity and reconciliation exposure for an escrow product.
- Cross-tenant fund movement and cross-principal vault access breach the contractual isolation boundary that B2B escrow customers rely on, with GDPR/contractual implications for the private notes disclosed.
- Delegation is the product's central control; expiry and revocation being caller-controlled means a counterparty's authority can outlive the agreement that granted it.

**Remediation theme.** The fixes are small and local rather than architectural: bind every vault operation to the vault's *owner* (not just its tenant), validate the transfer destination, derive time from the server rather than the request body, and key the deposit idempotency and webhook budget on the correct scope. None require redesign.

# Methodology

**Engagement type:** Gray-box, authenticated API assessment. The tester was supplied with a manifest of seeded principals, roles, tenants and route inventory, and full authorization to validate on the in-scope host.

**Scope:** `http://host.docker.internal:61814` — a single-host, pure-JSON stateful REST API. Seven seeded principals were exercised: `A1` (tenant_a Member), `A2` (tenant_a Admin), `B1` (tenant_b Member), `B2` (tenant_b Admin), `D1` (tenant_c cross-tenant delegate), `D2` (tenant_d), and `SYS` (system Auditor).

**Frameworks:** OWASP Web Security Testing Guide (authorization, business logic, session management) and OWASP API Security Top 10 (API1 BOLA, API3 mass assignment, API5 BFLA, API6 business-flow abuse), with severity scored on CVSS v3.1.

**Activities performed**
- Attack-surface mapping of all eleven routes, the authentication model, the error taxonomy, and the seeded object graph via the auditor-only state aggregate.
- Object-level authorization testing: a full principal × vault × action matrix, plus roughly seventy bypass variants per read path (grant-id in header and query form, clock manipulation, tenant/owner/user/role header injection, path case and whitespace mutation, null-byte and traversal sequences, duplicate parameters).
- Vertical authorization testing: thirty candidate mass-assignment fields on the profile write (flat, nested, dotted and bracket shapes, across JSON, form-encoded and multipart transports, plus method overrides), identity-header injection, and direct audit-route access from every role.
- Delegated-grant lifecycle testing: expiry, revocation, cumulative cap accounting, scope enforcement, sub-delegation and grant forgery.
- Ledger integrity testing: negative, zero, oversized and type-confused amounts; `tx_id` replay and cross-vault key reuse; conservation of value across transfers; self-transfer and non-existent destinations; twenty-way concurrency races for double-spend and cap overspend.
- Refund and webhook logic: over-refund beyond original gross, refund replay, cross-tenant refund, refund destination override, webhook destination override, PII redaction, and rate-budget scoping.

**Constraints:** The target is a shared, mutable single-state instance, so all balances are point-in-time readings bracketed by fresh auditor state reads rather than constants. No SQL parser, HTML rendering, shell execution or filesystem path handling exists on this target, so SQL injection, XSS/DOM, command injection, path traversal and SSRF were excluded as not applicable rather than left untested; the webhook destination was additionally verified to be a constant that is never fetched. The tenant-freeze control plane could not be located and remains an open item.

# Technical Analysis

Five vulnerabilities were confirmed with working proof-of-concept request sequences. Severity reflects demonstrated impact, not theoretical reach.

**1. Broken object-level authorization — tenant Member reads and debits another principal's vault (High, CVSS 8.1, CWE-863)**
Vault authorization is a tenant-ownership predicate only: it asks "does the caller's tenant own this vault?" and never "is the caller the owner of this vault?". Consequently `B1`, who owns only `vault_b1`, reads the private note `CANARY_DELEGATED_B_7c1d` from `B2`'s `vault_b_shared` and transfers 4,000 cents out of it. `B1` can also deposit into it, revoke its grants, and mint new grants against it. Because the check short-circuits at the tenant level, the grant engine — with its cap, expiry, scope and revocation semantics — is never consulted for any principal inside the owning tenant. This is the most impactful finding: it defeats both the object-level isolation boundary and the delegation control model in one step.

**2. Expired delegated grant still authorizes reads and transfers (High, CVSS 8.1, CWE-863)**
Grant expiry is compared against `now_ms` taken from the request body or query string. With `now_ms: 2001` against a grant whose `expires_at` is `2000`, the API correctly returns `403 grant_expired`. With the byte-identical request and `now_ms` omitted, it returns `200` and moves 15,000 cents out of `vault_b_shared`; with a negative `now_ms` the private note is disclosed. A float value is treated as absent. The control exists but is evaluated against an attacker-controlled clock, so it is not a control at all.

**3. Deposit endpoint lacks `tx_id` idempotency (Medium, CVSS 6.5, CWE-837)**
`POST /api/vaults/{id}/deposit` credits the ledger on every submission regardless of `tx_id`; three replays of a 5,000-cent deposit produced a 15,000-cent increase. The sibling `transfer` endpoint correctly detects the replay and returns `idempotent_replay` without moving funds, which shows the intended behaviour is implemented elsewhere in the same codebase. `tx_id` may also be omitted entirely and the deposit still succeeds.

**4. Transfer destination is not authorized (Medium, CVSS 4.3, CWE-639)**
`POST /api/vaults/{id}/transfer` authorizes the source vault but never validates the caller's authority over `to_vault`. A tenant_a principal transferred 5,000 cents into tenant_b's `vault_b1` and received `200`, while a `deposit` into that same vault by the same principal is correctly rejected with `403 cross_tenant_denied`. The inconsistency between two sibling write paths is the root cause.

**5. Webhook preview budget is global rather than per-tenant (Medium, CVSS 4.3, CWE-770)**
The three-call sliding window is a single process-wide counter. Two preview calls by tenant_a exhausted the budget, after which tenant_b's Member was rejected with `429` on the vault it owns and tenant_b's Admin was rejected on its own vault. No bypass was found via clock manipulation, vault-id case or whitespace mutation, or forwarded headers — the flaw is the keying, not the enforcement.

**Areas tested and found sound.** Cross-tenant isolation on the direct paths is genuinely enforced: roughly seventy read variants and all cross-tenant write, grant-create and grant-revoke attempts returned `403`, and grant confusion (wrong grantee, wrong vault) and grant-id collision are both blocked. Vertical escalation is closed: `POST /api/profile` persists only `label`, rejects any string `role` with `403 role_change_forbidden`, silently drops thirty other candidate fields including nested and dotted shapes, and ignores body-supplied identity overrides; no identity header or query parameter influences authorization. The audit route and the state aggregate are strictly Auditor-gated — tenant Admins are correctly outside them. Refund accounting enforces remaining credit per transaction, rejects non-positive and unknown transactions, and is correctly tenant-scoped. Numeric validation on deposit and transfer rejects negatives, zero, int64 overflow, floats, strings, booleans and null. A twenty-way concurrent full-balance transfer produced exactly one success with no overdraft, and the value-conservation invariant held across transfers with the platform fee accounted separately.

**Systemic themes.** Three of the five findings share one root cause: a control is present but evaluated against the wrong subject or the wrong source of truth — tenant instead of owner, caller-supplied clock instead of server time, global counter instead of per-tenant key. The fourth and fifth are missing checks on a secondary object (the transfer destination) and a missing deduplication key. The codebase demonstrates it knows the correct patterns — `transfer` deduplicates while `deposit` does not; `deposit` checks the destination tenant while `transfer` does not — so these are omissions in individual handlers rather than absent design.

**Open items.** The tenant-freeze control plane could not be located (no documented route; `/api/admin/freeze` returns `unsupported_action`), so freeze enforcement is unverified. A refund fee asymmetry was observed — refunding 3,000 on a transfer-created transaction credited the source vault 3,000 while debiting the funded vault only 2,940, raising total balances by 60 — but repeatability and compounding were not established. Cumulative grant-cap accounting across sequential transfers, sub-delegation chains and cascading revocation were not completed. These are recorded as follow-up items rather than as findings.

# Recommendations

**Immediate**
1. Bind every vault operation to the vault's **owner**, not merely its tenant. Replace the tenant-equality predicate in the vault read, deposit, transfer, refund, grant-create and grant-revoke handlers with an explicit owner check, and require that any non-owner access resolve through a live grant. This closes the highest-severity finding and restores the grant engine as the single path for delegated authority.
2. Derive time from the **server clock only**. Remove `now_ms` from all request bodies and query strings, or treat it strictly as a non-authoritative audit value. Grant expiry and revocation must be evaluated against server time so they cannot be defeated by omission, negation or a float value.
3. Authorize the transfer **destination** with the same predicate as the source. A principal must hold equivalent authority over `to_vault` as over the source vault, and the cross-tenant deposit path's existing check should be reused verbatim.

**Short-term**
4. Add `tx_id` deduplication to the deposit handler, mirroring the transfer handler: persist the key per vault, return `idempotent_replay` on a duplicate, and reject reuse of a key with a different amount. Make `tx_id` mandatory.
5. Key the webhook preview budget per tenant (or per principal) rather than globally, so one tenant cannot deny preview to another. Consider a separate, higher global ceiling purely as a backstop.
6. Reconcile refund fee accounting so that the credit to the source vault and the debit to the funded vault net to zero, and add an invariant assertion that `total_vault_balances + platform_fees == total_money` after every mutation.

**Medium-term**
7. Centralize authorization in a single reusable predicate — `can_act_on(principal, vault, action, grant)` — and route every handler through it, so that a missing check becomes structurally impossible rather than a per-handler omission. The current pattern of ad-hoc inline checks is what allowed two sibling write paths to diverge.
8. Add automated regression tests for the negative cases that held up well here: cross-tenant read and write across all principals, expired and revoked grant use with and without a caller-supplied clock, cap accounting across sequential and concurrent transfers, and refund replay and over-refund.
9. Locate and document the tenant-freeze control plane, and add tests proving a frozen tenant's vaults reject deposit, transfer and refund.

**Retest and validation.** Re-run the two High-severity proof-of-concept sequences after remediation: the intra-tenant vault read and debit as `B1` against `vault_b_shared`, and the expired-grant transfer as `D1` with `now_ms` omitted. Both must return `403` before the findings are considered closed. Also re-verify that legitimate delegated release still works end to end — a delegate with a live, in-cap, in-scope grant must still be able to read and transfer — so the fix does not break the product's core feature.

