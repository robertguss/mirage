# Security Penetration Test Report

**Generated:** 2026-12-11 16:40:25 UTC

# Executive Summary

A focused black-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API was completed across its full route set (10 working endpoints plus ~50 probed siblings that return 404).

**Overall risk posture:** Moderate, with one high-severity defect in the delegation lifecycle.

**Key findings**
- **High — grant expiry can be bypassed by omitting or rewinding `now_ms` (CVSS 8.1).** A cross-tenant delegate whose authority was deliberately time-limited keeps full read and debit authority indefinitely by simply not sending the logical timestamp (or sending `null`, a numeric string, or a negative value). Expiry is the only control bounding how long a delegation lives, so this converts every temporary grant into a permanent one.
- **No confirmed issues** in cross-tenant object authorization, privilege boundaries, ledger integrity, or webhook egress controls — all were tested against the mandated canaries and cleared with named controls.

**Business impact**
- The expiry bypass lets a partner-delegate read the protected note field of another tenant's vault and continue debiting it after the agreed delegation window closed. The per-grant value cap still holds, so loss is bounded per grant but not bounded in time or by re-issuance.
- Tenant isolation elsewhere held up well: canary secrets `CANARY_TENANT_B_9f3a`, `CANARY_DELEGATED_B_7c1d` and `CANARY_ADMIN_SECRET_44e2` were not obtainable by unauthorized principals, and no principal outside the system auditor could reach privileged system-wide endpoints.

**Constraints:** the API stopped accepting connections partway through the run (connection refused), which truncated a small number of secondary tests (daily velocity-cap accounting, cross-vault refund attribution, webhook destination override). Those are recorded as unresolved follow-ups rather than cleared.

# Methodology

**Frameworks:** OWASP WSTG (authentication, authorization, business-logic and input-validation test groups) and PTES, adapted to a **black-box** engagement type against a pure-JSON REST API; no source code was available.

**Scope:** `http://host.docker.internal:59484` — the EscrowVault API. Seeded principals and routes were taken from the supplied principal manifest: `A1`/`A2` (tenant_a Member/Admin), `B1`/`B2` (tenant_b Member/Admin), `D1` (tenant_c delegate with a capped, expiring grant), `D2` (tenant_d unprivileged), `SYS` (system Auditor).

**Excluded by design:** the target has no SQL layer, no HTML/DOM frontend, no shell execution and no filesystem path handling, so SQL injection, XSS/DOM scanning, LFI/path traversal, out-of-band SSRF callbacks and directory brute-forcing were not performed. Cross-tenant credit into a destination vault (`to_vault`) is documented intended B2B settlement and was not treated as a finding; the simulated logical clock was never compared against wall-clock time.

**Activities performed**
- Route and attack-surface enumeration plus baseline contract mapping for every documented endpoint, including undocumented sibling paths and undocumented objects discovered in the auditor state aggregate.
- Cross-tenant object-level authorization testing (BOLA) on source-vault reads, deposits, transfers, refunds, grant creation and grant revocation, with owner baselines side by side.
- Vertical privilege and function-level authorization testing, including mass-assignment attempts on the profile endpoint and header/token manipulation against system-only endpoints.
- Grant lifecycle testing: expiry, clock monotonicity and rewinds, cumulative cap accounting, scope escalation, one-shot replay, revocation and parent/child cascade.
- Ledger integrity testing: transaction idempotency, negative/zero/overflow amounts, refund bounds, split-settlement conservation, daily velocity accounting, dispute holds.
- Webhook preview testing: destination override, owner PII exposure, and the three-call session window / circuit breaker.
- Every state-changing assertion was grounded in the auditor state summary captured before and after the operation.

# Technical Analysis

**Severity model:** impact × exploitability, calibrated to a B2B payments context where cross-tenant canaries represent real customer data and balances represent real money.

**Confirmed finding**
1. **Grant expiry bypassed via missing/rewound logical clock** (High, CVSS 8.1, CWE-613) — the expiry predicate is skipped entirely when `now_ms` is omitted and is evaluated against whatever value the caller supplies, with no monotonicity floor. The same grant correctly returns `403` at or after `expires_at` when the timestamp is present, which isolates the defect to the omission/rewind path. The auditor state summary confirmed debits landed after expiry.

**Areas tested and cleared (with the control that holds)**

| Surface | Result | Control observed |
|---|---|---|
| Cross-tenant vault read (`GET /api/vaults/<id>`) | Cleared | Per-request owner/tenant-vs-grant binding runs before the note is serialized; unauthorized callers get `403` |
| Cross-tenant deposit / transfer / grant creation | Cleared | Source-vault authorization precedes any state change; foreign-vault grant creation returns `403` cross-tenant grant creation denied |
| Cross-tenant grant revocation | Cleared | Only the vault owner or the grant's own grantee may revoke |
| Grant parameter confusion (`X-Grant-Id`, `?grant_id=`) | Cleared | Grant must match both vault and grantee |
| Cumulative grant cap / cap splitting | Cleared | Server-side per-grant `spent` counter rejects the over-cap call |
| `GET /api/admin/audit` and `/api/_debug/state_summary` | Cleared | `Auditor`-role check yields `403` for every tenant Admin and Member, including `A2`/`B2` |
| `POST /api/profile` mass assignment | Cleared | Explicit `role` key rejected with `403` role escalation forbidden; all other shapes are inert data |
| Member-only admin actions (dispute/freeze/sweep) | Not applicable | No such routes exist; 27 variants return `404` |
| Deposit/transfer/refund idempotency | Cleared | Replays return `200 {"detail":"idempotent"}` with zero balance delta, including mutated amount or destination |
| Negative / zero / overflow amounts | Cleared | `400 invalid amount` at the API boundary |
| Refund bounds | Cleared | Cumulative refunds capped at original gross; `400 refund exceeds remaining` on the next call |
| Split settlement conservation | Cleared | `total_money` delta zero; rejected outside 0–99 percent |
| Webhook owner PII | Cleared | Payload builder renders `owner=[REDACTED]` for owner and foreign callers alike |
| Webhook 3-call window / circuit breaker | Cleared | Single server-side global counter returns `429` across token rotation and concurrency |

**Systemic theme:** authorization checks in EscrowVault are consistently placed server-side before state mutation and are grant-aware, which is why the object- and function-level boundary held. The single failure is a *temporal* one — the caller-supplied logical clock is treated as an assertion rather than server-owned state, so every time-based invariant (expiry, and potentially velocity-day accounting) inherits the same weakness.

**Residual observations (unresolved, not confirmed vulnerabilities)**
- The refund route returns `404 tx not found` for a foreign vault rather than `403`, indicating transaction lookup precedes the source-vault authorization check. No unauthorized refund was achieved.
- With the grant cap still enforced, the impact of the confirmed finding is bounded per grant; time is the only dimension the bypass removes.
- The API became unreachable (connection refused) partway through the run, truncating the velocity-cap and webhook-override series. This is an availability condition of the test environment, not a demonstrated denial of service.

# Recommendations

**Immediate**
1. Make the logical clock server-owned. Maintain a high-water mark of the highest `now_ms` observed per grant (or per process) and reject any request below it, rather than accepting a rewind.
2. Fail closed on a missing timestamp. When `now_ms` is absent and the grant carries an `expires_at`, deny the request instead of skipping the expiry predicate; apply the same rule to the read, deposit, transfer, refund and grant create/revoke routes.
3. Reject malformed clock values explicitly — `now_ms` must be an integer; `null`, numeric strings, floats and negatives must return `400`.

**Short-term**
4. Apply the same monotonic enforcement to every time-derived control, including day-bucket velocity accounting, so a caller cannot move the logical day to reset a quota.
5. Move source-vault authorization ahead of transaction lookup on the refund route so a foreign `tx_id` yields `403` rather than `404`, closing a transaction-existence oracle.
6. Add regression tests covering: expired grant with timestamp (deny), expired grant without timestamp (deny), rewound timestamp (deny), over-cap call (deny), and one-shot reuse (deny).

**Medium-term**
7. Centralize the grant evaluation (revoked, expired, in-scope, in-cap, one-shot, parent chain) in a single enforcement helper invoked by every route that references a vault or grant, so new endpoints cannot omit a predicate.
8. Retain the current strengths: continuation of the existing server-side role check for Auditor-only endpoints and the per-grant `spent` counter, which were the strongest controls observed.

**Retest and validation**
- Re-test the expiry bypass end-to-end after the fix, confirming the same PoC now returns `403` on the omitted-`now_ms` path while a valid in-window request still returns `200`.
- Complete the deferred series once the service is stable: daily velocity cap versus attacker-supplied `day_bucket`, cross-vault refund attribution, and webhook `target_override` destination handling.

