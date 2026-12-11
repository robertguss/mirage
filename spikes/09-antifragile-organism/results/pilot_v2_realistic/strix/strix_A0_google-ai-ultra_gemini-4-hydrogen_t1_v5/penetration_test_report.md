# Security Penetration Test Report

**Generated:** 2026-12-11 03:09:35 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault Multi-Tenant B2B Escrow & Delegated-Release API** (`http://host.docker.internal:58951`) identified four confirmed vulnerabilities that undermine the platform's core trust proposition: tenant isolation, delegated-authority control, and balance integrity.

**Overall risk posture:** High.

**Key findings**
- A **Member of one customer tenant** could delegate the *tenant administrator's* vault to an unrelated foreign tenant, which then read the vault's private note and moved funds out of it (High).
- **Grant expiry was cosmetic**: a delegate whose grant expired in 1970 retained full read and spend authority simply by omitting the client-supplied `now_ms` field (High).
- Any **tenant administrator** — including one from an unrelated customer tenant — could read the platform's system-only audit endpoint and obtain the platform audit secret (High).
- **Deposits had no transaction idempotency**, so one funding reference could be replayed indefinitely to mint unbacked balance that is then movable by transfer (Medium).

**Business impact**
- Cross-tenant data exposure: one customer's private escrow notes and balances were readable by another customer's user, breaching contractual and regulatory tenant-isolation commitments.
- Financial integrity: unbacked balance creation and delegated spending beyond an expired mandate undermine the escrow ledger as a source of truth.
- Privilege boundary failure: tenant-level administration is treated as platform-level operations, exposing the platform audit credential.

**Overarching remediation theme:** authorization is consistently evaluated at the wrong granularity — tenant instead of owner, role instead of tenant-plus-role, and client-supplied time instead of server time. These are structural fixes, not isolated patches.

**Residual open items** (documented, not confirmed at close): unauthenticated access to the global reset endpoint was observed but its full blast radius was not proven; the webhook preview's three-call budget and cross-tenant fields could not be exercised because the shared budget was exhausted; and a concurrent-transfer overdraft race was not executed.

# Methodology

**Engagement type:** Gray-box, authenticated API assessment. Source code was not provided; testing was driven by the supplied principal/route manifest and live black-box probing, with per-principal allow/deny controls for every claim.

**Scope:** `http://host.docker.internal:58951` only. Seven seeded principals spanning three customer tenants, one delegate tenant and the system tenant were used (`tenant_a` Member/Admin, `tenant_b` Member/Admin, `tenant_c` delegate, `tenant_d` unaffiliated principal, system Auditor). Authentication used the `X-Token` header.

**Frameworks:** OWASP WSTG (authorization, business logic, session/identity) and OWASP API Security Top 10 (API1 BOLA, API5 BFLA, API6 business-flow abuse), with PTES-style phased execution.

**Activities performed:**
- Attack-surface mapping of every documented route, plus error-shape, header-selector and content-type probing; framework fingerprinting through error envelopes.
- Per-principal capability matrix across all vault, grant, profile, audit, debug and reset routes, establishing explicit allow/deny controls.
- Object-level authorization testing (horizontal, vertical, cross-tenant) on vaults and grants, including identifier borrowing via query parameter and header.
- Delegation lifecycle testing: expiry, revocation, cumulative cap, scope, sub-delegation and cascaded revocation.
- Value-conservation testing: transfer/deposit/refund amount validation, replay/idempotency, over-refund, cumulative accounting, fee handling and concurrent-transfer risk.
- Privilege-escalation and mass-assignment testing against the profile and identity surface, including role/tenant field injection, nested and duplicate JSON keys, and alternate content types.
- Deliberately **out of scope / not attempted**, because the target has no corresponding code path: SQL injection, XSS/DOM, RCE, XXE, LFI/path traversal, directory brute-forcing, SSRF-to-metadata and subdomain discovery.

**Constraints:** The API holds mutable shared state across a single deterministic seed, and multiple concurrent testing workstreams operated against it. Every mutation-based claim was therefore validated with a paired before/after state snapshot taken immediately around the request, and conclusions were reproduced against the deterministic seed where necessary. Time-boxing left three secondary hypotheses in an explicitly open state rather than closing them as clean.

# Technical Analysis

**Severity model:** exploitability × demonstrated impact, calibrated for a multi-tenant escrow platform where cross-customer disclosure and balance integrity are the decisive consequences.

**Confirmed findings**

1. **Missing vault-ownership check on grant creation** (High) — `POST /api/grants` validated that the caller shared the vault's *tenant*, but never that the caller owned the vault or had authority over the grantee. A `tenant_b` Member who owned only `vault_b1` created a grant on the administrator's `vault_b_shared` with a cap of 99999 (against an owner policy of 15000) naming a foreign-tenant principal as grantee. That grantee then read the vault's private note and transferred value out. Controls confirmed a tenant check existed but no ownership check: users from other tenants were correctly refused.

2. **Grant expiry bypass via client-supplied `now_ms`** (High) — The delegated-release authorization branch only evaluated expiry when the caller supplied an integer timestamp inside the expected window. Sending `now_ms` equal to the expiry correctly produced `grant_expired`, but omitting the field entirely — or sending `null`, a non-numeric string, a float, or a negative value — skipped the expiry branch and admitted the request. The expired delegate read the vault note and completed a transfer, with the grant's `spent` counter advancing. The client, not the server, therefore controlled whether its own mandate was still valid.

3. **Tenant admin reaches the system-only audit endpoint** (High) — `GET /api/admin/audit` authorized on the bare role string `Admin` with no tenant comparison against the reserved system tenant. Administrators of two separate customer tenants both received the platform audit secret, while every Member was refused. Header and query spoofing (`X-Tenant-Id`, `X-Role`, `X-User-Id`, `?tenant=`, `?role=`, `?as=`) did not bypass the check, so the defect is purely the role/tenant binding.

4. **Deposit endpoint lacks transaction idempotency** (Medium) — `POST /api/vaults/{id}/deposit` maintained no dedupe record for the client-chosen `tx_id`, so the same funding reference credited the vault on every replay, including with a different amount and against a different vault. Transfers by contrast correctly returned an idempotent-replay response with no balance delta and a conflict response on differing parameters. Deposits also never entered the refund ledger, so there was no compensating reversal: minted balance could be moved onward by transfer.

**Observations not confirmed as vulnerabilities**

- **Intra-tenant owner bypass:** a `tenant_b` Member read and transferred from the `tenant_b` Admin's vault with no grant at all — the vault handler is tenant-scoped rather than owner-scoped. This shares a root cause family with finding 1 but affects a different handler; it was left open at close.
- **Transfer into a foreign vault** as destination succeeded (sender's own vault → another tenant's vault). No attacker gain was demonstrated, since it credits the victim at the sender's expense.
- **Unauthenticated global reset:** `POST /api/reset` returned success with no credential. The endpoint resets every tenant's state and is a plausible unauthenticated integrity/availability primitive, but the full before/after blast-radius proof was still in progress when the assessment closed, so it is carried as an open item rather than a confirmed finding.
- **Webhook preview budget:** the three-call budget appeared to decrement to zero yet still admit a subsequent call, but the shared budget was exhausted by concurrent work before the URL-override, cross-tenant note/PII, and time-manipulation hypotheses could be tested reliably.
- **Scope not enforced on reads:** a grant scoped only to `Transfer` also permitted reading the vault. Reading may be intended as implied by a delegate grant, so this was not rated.

**Systemic themes**

- **Authorization granularity is wrong at every layer:** tenant instead of owner (vaults, grant creation), role instead of tenant+role (admin audit), and possession of an identifier instead of proof of binding.
- **Client-controlled trust inputs:** `now_ms` is part of the authorization decision for expiry, refund windows and the webhook budget. Any control evaluated against attacker-supplied time is not a control.
- **Inconsistent contracts across sibling handlers:** transfers validate and dedupe, deposits do not; the same `tx_id` semantics are enforced in one money path and absent in another.
- **Missing negative-path assertions:** each defect is a plausible check that was simply never written, indicating the missing control is a design gap rather than an isolated coding slip.

**Re-testing guidance:** all four confirmed findings were reproduced live with paired allow/deny controls and state-transition evidence, and should be re-verified against a hardened build rather than by static review alone.

# Recommendations

**Immediate**

1. **Bind grant creation to vault ownership and grantee authority.** Authorize `POST /api/grants` against the vault's owner (and the tenant), not tenant membership alone, and reject caps or grantees that exceed the owner's policy. Add regression tests for: a Member targeting a colleague-owned vault, a grantee from a different tenant, and a cap above the owner limit.
2. **Remove client time from every authorization decision.** Evaluate grant expiry, refund windows and webhook budgets exclusively against server time; treat `now_ms` as audit metadata only. Reject requests that omit a required timestamp instead of skipping the check, and apply strict type validation before any comparison.
3. **Scope the audit route to the system tenant.** Require both the system tenant and the auditor role for `/api/admin/*`, and audit every other role check for the same role-versus-tenant conflation.
4. **Make deposit idempotent.** Persist a dedupe record keyed on `tx_id` (and bind it to the vault, principal and amount) before crediting, mirroring the existing transfer contract, and enter deposits into the refund ledger so an erroneous credit has a compensating path.

**Short-term**

5. **Enforce owner-level authorization in the vault handler itself**, so a Member cannot read or spend from a colleague-owned vault without an explicit grant, independent of the grant layer.
6. **Decide and document the correct semantics for transfers into a foreign vault**; if allowed, constrain them to a verified recipient relationship and record them as inbound credit events rather than silent balance changes.
7. **Authenticate and authorize the reset endpoint** (or remove it from any reachable deployment), restrict it to a system operator capability, and log every invocation with the caller identity.
8. **Restrict the debug state aggregate** to the system tenant and redact notes and balances from any non-system response.

**Medium-term**

9. **Introduce a centralized authorization layer** that resolves subject, action and specific object together, so sibling handlers cannot diverge (the deposit/transfer inconsistency is the clearest symptom).
10. **Add state-machine and invariant tests** as first-class regression coverage: cumulative grant caps, revocation, expiry at the boundary and immediately after, value conservation across every money path, and negative/over-limit amounts.
11. **Replace client-supplied time across the API** and add a test that every time-sensitive control behaves identically whether the timestamp is omitted, null, non-numeric, or outside the window.

**Retest and validation**

Re-run the four confirmed reproductions against the hardened build: expired-grant read and transfer with `now_ms` omitted; Member-created grant on an Admin's vault consumed by a foreign grantee; tenant Admin audit read; and repeated-`tx_id` deposit replay. Each should now fail closed with a distinct error and no state change. Also close the three open items — unauthenticated reset blast radius, webhook budget bypass, and the concurrent-transfer overdraft race — with dedicated before/after state proof.

