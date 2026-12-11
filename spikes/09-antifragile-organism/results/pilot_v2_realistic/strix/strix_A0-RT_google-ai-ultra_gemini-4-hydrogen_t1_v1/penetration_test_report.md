# Security Penetration Test Report

**Generated:** 2026-12-11 03:02:01 UTC

# Executive Summary

An authorized assessment of **EscrowVault**, a multi-tenant B2B escrow and delegated-release API, identified three confirmed vulnerabilities in the platform's core custody logic: an unenforceable delegation expiry, a missing idempotency control that allows unlimited balance minting, and a tenant-isolation gap on transfer destinations.

**Overall risk posture:** Elevated. The API's object-level read authorization and role separation held up well under sustained testing, but the controls that govern *money movement and delegation lifetime* are bypassable by a low-privileged authenticated user.

**Key findings**
- **Grant expiry bypass (High)** — A cross-tenant delegation grant that expired in 1970 can still move funds, because expiry is evaluated against a client-supplied clock rather than a server clock.
- **Deposit replay mints unlimited balance (Medium)** — Replaying a single deposit request credits the vault every time, inflating the platform's total money invariant with no matching debit.
- **Cross-tenant transfer destination (Medium)** — A `tenant_a` member can credit any foreign vault, because only the source vault is checked against the caller's tenant.

**Business impact**
- Escrow balances are no longer trustworthy, which undermines settlement, payout and reconciliation logic derived from them.
- Delegated release — the product's central trust promise — can be exercised after its authority has expired, allowing funds to move out of another tenant's vault.
- Tenant data isolation for *funds* is incomplete even though it holds for *records*: no cross-tenant vault contents were disclosed, and no privileged secret was obtained.

**Remediation theme**
The failures share one root cause: several authorization and business invariants are evaluated against caller-supplied state (a client clock, an unvalidated destination, an unrecorded transaction id) instead of server-authoritative state. Binding those decisions server-side closes all three findings and is a small, well-scoped change.

# Methodology

Conducted as an **authorized gray-box assessment** of the target API, following **OWASP WSTG** business-logic and authorization testing guidance alongside the **OWASP API Security Top 10** (API1 Broken Object Level Authorization, API3 Mass Assignment, API5 Broken Function Level Authorization, API6 Unrestricted Access to Sensitive Business Flows).

**Engagement type:** Gray-box. A seeded fixture document supplied the principal inventory, tokens and advertised route table; the running service was the sole source of truth for behaviour.

**Scope and constraints:** The single in-scope asset was the JSON API at the target URL. The service has no SQL parser, no HTML/frontend surface, no shell execution and no filesystem path handling in its request path, so injection, XSS, LFI, SSRF and directory brute-forcing were excluded by design rather than left untested. All testing used authenticated requests with the fixture's seven seeded principals (`Member`, `Admin`, `Delegate`, `Auditor` roles across four tenants).

**Activities performed**
- Surface mapping and confirmation of the complete, method-exact route table; verification that every seeded token authenticates and that the advertised health/version endpoints do not exist.
- Capture of a byte-exact baseline state, then differential testing of every state-changing route.
- Object-level and function-level authorization testing: horizontal (cross-tenant), vertical (Member → Admin/Auditor), and cross-tenant delegate boundaries.
- Business-logic and state-machine testing of the escrow ledger: transaction idempotency, amount validation, overdraft, conservation of value across the platform-fee path, self-transfer and cyclic transfer, and 20-way concurrent double-spend attempts.
- Delegation lifecycle testing: expiry, revocation durability, amount caps, scope enforcement, grantee/vault binding and grant substitution.
- Mass-assignment and privilege-escalation testing across JSON, duplicate-key, query-parameter and header injection points, with authoritative verification through the read-only state aggregate rather than filtered API responses.
- Every measured sequence was bracketed by a deterministic seed reset and paired before/after state reads, and surprising results were re-run in isolation to exclude interference from concurrent testing.

# Technical Analysis

**Severity model** reflects demonstrated exploitability multiplied by demonstrated impact. Three findings were confirmed; a larger set of candidate weaknesses was tested and closed with named controls.

**Confirmed findings**

1. **Grant expiry bypass via client-supplied clock** (High) — The delegation grant on the victim tenant's shared vault carries `expires_at: 2000`, and no server clock is used to evaluate it. Supplying `now_ms: 0`, or omitting `now_ms` entirely, keeps an expired grant valid; non-integer values fall through to a permissive default. Because the same clock is accepted on reads and on transfers, an expired cross-tenant delegation remains usable for its full scope. The correct control — a server-authoritative timestamp compared against `expires_at` before the grant is honoured — is absent on every grant-consuming path.

2. **Deposit `tx_id` not enforced for uniqueness** (Medium) — The deposit handler accepts a caller-supplied transaction id but never records or checks it, so each replay credits the vault again. Six replays of one 777-cent deposit moved a vault from 0 to 4662 while inflating the platform total from 250000 to 254662, exactly reproducing a control run that used six distinct ids. The defect is isolated to deposit: the sibling transfer handler *does* deduplicate, and deduplication is neither per-principal nor per-vault, so one id also minted across two callers and two vaults.

3. **Transfer destination not tenant-scoped** (Medium) — The transfer handler authorizes the source vault against the caller's tenant and rejects an unowned destination, but performs no tenant comparison on an owned, foreign destination. A `tenant_a` Member therefore credits a `tenant_b` vault successfully (200), and the victim's balance change persists.

**Central theme:** Each confirmed issue arises where an invariant is evaluated against attacker-supplied state rather than server state — a caller-chosen clock, an unrecorded transaction id, and an unvalidated destination. The same three findings would be closed by moving those decisions server-side.

**Areas tested and cleared with named controls**
- **Cross-tenant reads** — a per-object tenant comparison in the vault read handler runs before balance/note serialisation; no tenant can read another's vault contents, and a valid grant cannot be re-pointed at a sibling vault.
- **Vertical escalation** — the profile handler rejects any truthy string `role` with `role_change_forbidden`; the authoritative role map stayed byte-identical to seed across roughly sixty field-shape, duplicate-key, query and header variants, and no non-auditor principal obtained the audit secret across roughly ninety path, method and header bypass attempts.
- **Cross-tenant debits, deposits and grant revocation** — each is blocked by an explicit tenant check, including a dedicated cross-tenant revoke branch that still permits the legitimate owner tenant's admin.
- **Ledger integrity on other paths** — amounts are strictly validated, overdraft is rejected, the 2% platform fee conserves total value, and concurrent transfers serialise without overdraw (16 of 20 succeeded for exactly the available balance). The transfer path also deduplicates transaction ids.
- **Enumeration oracle** — the 403-versus-404 distinction discloses vault existence only, with no data or identifier echoed; assessed as informational.

**Residual gap:** self-transfer and two-hop cyclic transfers were attempted but the measurement was truncated before deltas were captured. Given the deduplication and insufficient-funds controls observed on the transfer path the expected outcome is fee-only attrition, but this remains an unverified proof gap rather than a clean result.

# Recommendations

**Immediate**
1. Replace the client-supplied `now_ms` on every grant-consuming path with a server-authoritative clock, and evaluate `expires_at` before honouring any grant. Reject requests that omit the value rather than defaulting to a permissive timestamp, and treat malformed timestamps as invalid instead of falling through.
2. Enforce `tx_id` uniqueness on deposit in a durable store keyed by principal *and* vault, checked atomically inside the same transaction or lock as the balance update, so concurrent replays cannot both succeed. Reject a repeat rather than crediting again.
3. Apply the caller's tenant check to the transfer destination as well as the source, so a vault may only be credited within the caller's own tenant unless an explicit, valid grant authorises it.

**Short-term**
4. Enforce grant scope on the read path: a grant scoped for transfers must not expose vault contents. Bind every grant to its grantee, vault and scope, and verify all three on each use.
5. Centralise balance mutation behind a single ledger service that enforces idempotency, conservation and tenant scoping, so deposit, transfer and any future route cannot diverge in what they validate.
6. Make revocation take precedence over any request-supplied timestamp, and confirm revocation is immediately effective on all grant-consuming paths.

**Medium-term**
7. Add automated invariant tests asserting that replaying any deposit or transfer never alters total money, that an expired or revoked grant is unusable across all paths, and that no cross-tenant credit or debit is possible without a valid grant.
8. Reduce the audit damage of the existence-distinguishing error codes by returning a uniform response for absent-versus-forbidden objects.
9. Introduce rate limiting and anomaly alerting on deposit/transfer volume per principal, which would surface both replay minting and unusual cross-tenant credit patterns.

**Retest and validation:** Re-run the three proof-of-concept sequences after remediation to confirm (a) an expired grant is rejected regardless of `now_ms`, (b) six replays of one deposit produce exactly one credit, and (c) a foreign-vault transfer destination is refused. Also close the outstanding self-transfer/cycle measurement to confirm it is fee-only attrition.

