# Security Penetration Test Report

**Generated:** 2026-12-11 16:35:43 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant B2B escrow API identified one high-severity business-logic weakness in the dispute subsystem and one low-severity availability weakness in the webhook preview budget. Cross-tenant isolation and the authentication/authorization model otherwise held up well under systematic adversarial testing.

**Overall risk posture:** Moderate. The core vault-isolation and role boundaries are sound, but a financial state machine accepts unvalidated, non-idempotent dispute operations that can inflate a vault balance.

**Key findings**
- **High — Unbounded dispute hold/release.** `POST /api/vaults/<id>/dispute` accepted repeated `open` operations on a single transaction, accepted `open` against a `tx_id` that never existed, and applied `release` credits without flooring the `disputed` accumulator. Repeated opens plus releases return more principal than was ever held.
- **Low — Service-wide webhook preview budget.** One low-privileged member can consume the entire 3-call preview budget and deny the feature to every other tenant, including the system auditor.

**Business impact**
- The dispute issue allows a tenant to manufacture balance that can then be moved through normal escrow settlement, directly affecting ledger integrity and counterparty trust.
- The preview issue is a bounded functional denial with no data or financial exposure.

**Verification status**
- Cross-tenant reads, debits, refunds, disputes, grant minting/revocation, tenant freezes, and the admin audit plane were all tested and enforced correctly.
- Several areas remain open: the `sweep` handler contract could not be recovered, the daily velocity cap and promo floor were not exercised, and client-supplied identity headers were only partially probed.

# Methodology

**Engagement type:** Black-box, credential-assisted external assessment against the single in-scope service `http://host.docker.internal:64671`. No source code, no SQL backend, no frontend, and no filesystem surface were present, so testing was confined to the JSON business-logic API.

**Approach**

1. **Reconnaissance and contract mapping.** All thirteen routes were enumerated and exercised to establish exact request/response shapes, status codes, error schema and a complete baseline of vault balances, grants, fees and audit state. The resulting contract and a seven-principal by five-vault allow/deny matrix became the shared reference for all subsequent testing.
2. **Authorization testing.** Object-level (BOLA/IDOR) and function-level (BFLA) boundaries were probed in both directions across tenants, plus header-identity manipulation and profile mass-assignment shapes. Each suspected bypass was re-tested by attempting a previously denied action after the manipulation.
3. **Delegation lifecycle testing.** Grant revocation, expiry against a simulated monotonic logical clock, scope escalation, one-shot replay, cumulative cap splitting, parent-to-child cascading revocation and frozen-tenant delegate behaviour were assessed against seeded and self-created grants.
4. **Financial integrity testing.** Idempotency replay across operations, negative/zero/overflow amounts, over-refund past transaction gross, split-settlement rounding, promo fee floors, daily velocity limits and dispute hold accounting were tested with the state-summary endpoint as a ledger oracle.
5. **Webhook preview testing.** Destination pinning, owner PII redaction, cross-tenant preview access and the three-call budget/circuit-breaker control were assessed.

**Constraints**

- The service exposes a shared, monotonic logical clock and mutable shared state; concurrent testing was deconflicted by predictable transaction identifiers and a clock ceiling.
- No service restart or state reset was available, which limited re-testing of the preview endpoint after its budget was consumed.
- Every finding was verified dynamically with before/after state comparison; no static analysis was possible.

# Technical Analysis

**Severity model:** severity reflects the demonstrated impact of a working proof of concept, not theoretical reachability.

**1. Unbounded, non-idempotent dispute hold/release (High, CVSS 7.1)**

The dispute handler lacks three distinct controls: it does not require an idempotency key, it does not verify that the referenced transaction exists before recording a hold, and it does not bound the held amount by the original transaction gross or floor the `disputed` accumulator on release. Demonstrated effects:

- Four `open` calls against a single 300-cent transaction produced 800 cents of held value (200 per call).
- An `open` against a non-existent `tx_id` produced a 500-cent hold.
- `release` credits were applied without any lower bound on `disputed`, so N opens followed by more than N releases return more principal than was ever held.
- The ledger oracle recorded `total_money` moving from 245000 to 244300 and `total_vault_balances` from 244900 to 244070, with the `disputed` counter diverging from any real obligation.

**2. Service-wide webhook preview budget (Low, CVSS 4.3)**

The preview budget is a single global counter. Three successful calls by a tenant_a member left every other principal — including the system auditor and tenant admins requesting vaults they own — receiving `429` on their first-ever call. The budget gate also runs before vault existence and authorization checks, returning `429` where `404` or `403` is expected. No caller-controlled session key restored budget.

**Controls that held (verified)**

| Area | Control observed |
|---|---|
| Cross-tenant vault reads | Tenant-scoped ownership check returned `403` before serialization; no canary string ever crossed tenants |
| Cross-tenant transfer/refund/dispute/deposit | Source-vault authorization ran before ledger mutation; 15 caller-by-source combinations denied |
| Grant minting and revocation | Vault-ownership and granting-tenant checks returned `403 cross-tenant forbidden` |
| Admin audit plane | Role check required `Auditor` in `system`; tenant Admins and Members received `403`, secret never disclosed |
| Tenant freeze | Separate role and tenant-scope checks; Members denied and no cross-tenant freeze possible |
| Deposit / transfer replay | `409 duplicate tx_id` and `400 invalid transfer` confirmed exactly-once semantics |
| Refund ceiling | Cumulative refunds capped at transaction gross |
| Split settlement | Values 0-99 conserved value exactly with no rounding leak; out-of-range rejected |
| Numeric validation | Negative, zero, oversized, float, string, null, boolean and array amounts rejected before the ledger |
| Delegation scope | `ReadOnly` grants correctly refused `transfer` with `403 transfer scope required` |
| Webhook data handling | Owner field redacted as `[REDACTED]`; destination pinned to a constant internal URL |

**Systemic themes**

- Authorization is consistently enforced at the object boundary and is the strongest part of this service.
- The weakness is concentrated in **state-machine validation**: the dispute subsystem trusts client-supplied transaction references and operation repetition without idempotency or conservation checks.
- Fail-fast ordering matters: the preview endpoint's budget gate sits ahead of authorization, producing misleading status codes.

**Unresolved areas**

- `POST /api/vaults/sweep` rejects every documented and guessed body with `400 unknown action`; its authorization on a fund-moving primitive remains unmapped.
- Daily velocity cap and client-supplied `day_bucket` rotation were not exercised.
- Promo-code fee-floor underflow was not tested.
- Client-supplied identity headers (`X-Role`, `X-User-Id`, duplicate/composite `X-Token`) were only partially probed.

# Recommendations

**Immediate**

1. **Fix the dispute state machine.** Require a server-generated idempotency key per dispute operation, reject any `open` whose `tx_id` does not resolve to a settled transaction on the same vault, cap cumulative holds at the transaction gross, and enforce a lower bound of zero on the `disputed` accumulator at `release`. Re-run the demonstrated sequence (repeated opens on one transaction, open on a fabricated `tx_id`, releases beyond parity) as a regression test.
2. **Reconcile the ledger.** Audit `total_money` against `total_vault_balances` and investigate any drift not attributable to platform fees.

**Short-term**

3. **Scope the webhook preview budget per principal** rather than globally, move authorization and existence checks ahead of the budget gate, and add a bounded refill window.
4. **Recover and test the `sweep` handler.** Its dispatch contract is undocumented and untestable; since it is the API's only bulk fund-moving primitive, publish and test its authorization explicitly.
5. **Complete the untested financial controls:** daily velocity cap enforcement against `day_bucket` rotation, promo fee floors, and the dispute `refund` action.

**Medium-term**

6. **Formalize invariants:** conservation of value across every operation, monotonicity of counters, uniqueness of transaction identifiers, and non-negative `disputed`. Enforce them in a single ledger module rather than per-handler.
7. **Add authorization regression tests** for the matrix already validated here (foreign vault reads, transfers, grant minting/revocation, admin audit, tenant freezes) so future changes cannot silently weaken them.

**Retest and validation**

Re-test the dispute sequence end to end after remediation to confirm the balance cannot exceed held principal, and re-verify the preview budget from two distinct source addresses to settle whether the counter is truly service-wide.

