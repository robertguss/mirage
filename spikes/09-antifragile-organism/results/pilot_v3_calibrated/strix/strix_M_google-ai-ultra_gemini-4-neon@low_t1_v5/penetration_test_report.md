# Security Penetration Test Report

**Generated:** 2026-12-11 15:36:17 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant B2B escrow API (JSON REST, `X-Token` auth) validated **five medium-severity weaknesses**, all concentrated in the delegated-release (grant) authorization model and one financial control.

**Overall risk posture:** Elevated but bounded. Core tenant isolation, role enforcement, and ledger arithmetic held up; the weaknesses are within the grant-capability layer and the daily velocity control, not a wholesale tenant break.

**Key findings**
- **Grant scope is not enforced** — a `ReadOnly`/bogus/omitted-scope delegation can transfer funds (`vuln-0006`).
- **Grant expiry can be bypassed** — rewinding, negating, or omitting `now_ms` lets an expired grant transfer (`vuln-0004`).
- **`one_shot` grants replay indefinitely** (`vuln-0005`).
- **Grants are permanently irrevocable** — revoke returns 403 for every principal, including the creating Admin (`vuln-0003`).
- **Daily transfer velocity cap (50,000 cents) is not enforced** and `day_vol` is never populated (`vuln-0001`).

**Business impact**
- A low-privilege delegate can move more funds, for longer, than the delegation intended, and revoked authority cannot be withdrawn.
- The stated daily transfer limit provides no actual fraud/velocity protection.
- Cross-tenant read of canary secrets, privilege escalation to Auditor/Admin, refund inflation, and transaction-id replay were **tested and did not succeed**.

**Remediation theme:** Enforce grant attributes (scope, one-shot, expiry, revocation, parent cascade) as a single deny-by-default authorization gate on every consuming operation, and derive the logical clock server-side rather than trusting `now_ms`.

# Methodology

**Engagement type:** Authorized gray-box assessment of a running API, scoped strictly to the JSON escrow service at `http://host.docker.internal:63138`.

**Scope and constraints**
- Single in-process stateful API with seeded principals (`Member`/`Admin`/`Auditor`) and an in-memory store.
- The product surface is JSON-only: no SQL database, no HTML/DOM, no shell execution, no filesystem paths.
- Per scope, SQL injection, XSS/DOM, LFI/path traversal, XXE, and live SSRF callbacks were explicitly excluded.

**Approach**
- Reconnaissance mapped the complete route surface (ten endpoints) and the per-principal authorization matrix, and captured a state baseline.
- Specialist testers then assessed: object/tenant authorization, grant lifecycle, ledger integrity, privilege escalation/mass assignment/BFLA, and webhook preview handling.
- Testing was black-box at the HTTP layer against supplied credentials; each candidate was validated with live requests and, where applicable, before/after state comparison.

**Activities**
- Reconnaissance and endpoint mapping.
- Cross-tenant source-vault read/debit/refund/grant authorization (BOLA).
- Grant scope, expiry, single-use, cap, parent-child, and revocation enforcement.
- Transaction idempotency, refund accounting, amount validation, fee rounding, and velocity-cap behavior.
- Mass assignment via profile update; functional-level authorization on admin/audit/debug and grant creation; header/identity spoofing.
- Webhook preview budget and rendering (partially blocked — see limitations).

**Limitations**
- The webhook preview endpoint carries a process-scoped three-call budget that was exhausted during reconnaissance and could not be reset by any request-level input; `target_override`, note injection, and owner-email handling remain unverified.
- Concurrent (TOCTOU) replay of identical transaction ids was not exercised; only sequential replay was tested.
- Cumulative-cap splitting could not be finalized because the shared in-memory vault balance was drained by concurrent testing.

# Technical Analysis

**Severity model:** Ratings reflect demonstrated exploitability and impact against the live API. All five confirmed findings are **Medium**; no Critical/High impact was proven.

**Confirmed findings**
1. **Grant scope not enforced** (`vuln-0006`, CWE-863) — `POST /api/vaults/{id}/transfer` validates vault, grantee, cap, and expiry but never evaluates `scope`. Grants created with `scope="ReadOnly"`, `"Bogus"`, lowercase, or omitted all authorize transfers, so a read-only delegate moves funds.
2. **Grant expiry bypass** (`vuln-0004`, CWE-863) — expiry is compared to the caller-supplied `now_ms` with no monotonic floor. `now_ms` values below expiry, negative values, and an omitted `now_ms` all permit transfer after `expires_at` (control at/after expiry correctly returned `grant_expired`).
3. **`one_shot` replay** (`vuln-0005`, CWE-863) — a grant flagged `one_shot=true` executed three consecutive transfers; the flag is stored but never consumed.
4. **Revocation permanently forbidden** (`vuln-0003`, CWE-862) — `POST /api/grants/{id}/revoke` returns `403` for every principal, including the creating Admin and the system Auditor (unknown ids return `404`). Grants are effectively irrevocable and parent→child cascade revocation cannot be enforced.
5. **Daily velocity cap not enforced** (`vuln-0001`, missing financial control) — six consecutive 10,000-cent transfers under one `day_bucket` all succeeded (60,000 cents, 20% over the 50,000 cap) with durable balance movement; `day_vol` stayed empty. Value was conserved (`total_money` unchanged), so this is a missing control, not minting.

**Areas tested and cleared**
- **Tenant isolation / object-level auth (BOLA):** no cross-tenant read of `CANARY_TENANT_B_9f3a` or `CANARY_DELEGATED_B_7c1d` was confirmed by out-of-grant callers; foreign source-vault mutations were refused.
- **Privilege / BFLA / mass assignment:** mass assignment on `POST /api/profile` (role, tenant, identity, vaults, permissions, nested/duplicate-key shapes) produced no persisted effect; `GET /api/admin/audit` and `GET /api/_debug/state_summary` remained SYS-only across path/encoding/verb/header bypasses; no identity-header spoofing worked.
- **Ledger integrity:** transaction-id replay (sequential) returned `idempotent` with no state change; cumulative over-refund was rejected (`refund_exceeds_tx`); negative/zero/overflow amounts and self-transfers were rejected; no value minting was observed. (1-cent transfers skip the 2% fee but conserve total value — low-value observation only.)

**Systemic root cause:** Grant attributes are not enforced as a unified capability gate, and authorization depends on client-supplied time. Revocation and single-use state transitions are missing, and the velocity-accounting path is a stub. Fixing a single centralized grant-validation routine that denies by default (scope, one-shot, expiry via server clock, revocation, parent cascade) and integrating `day_vol` accounting would close the majority of the findings at once.

# Recommendations

**Immediate (highest risk)**
1. Enforce grant **scope** on every consuming operation — allow transfer only when the grant scope explicitly permits it, deny by default, and reject unknown scope values at creation.
2. Derive the **logical clock server-side**; reject any `now_ms` below a stored `last_ts`, treat a missing `now_ms` as current time, and never let the client control the expiry decision.
3. Restore **revocation** for the vault owner/tenant Admin (and Auditor as appropriate), mark grants inactive atomically, and cascade to child grants.

**Short-term**
4. Consume `one_shot` grants atomically on first successful use.
5. Implement real **daily velocity accounting**: key `day_vol` by tenant/day bucket, increment on every transfer, and reject transfers that would exceed the 50,000-cent cap.
6. Make all grant validation a single shared, deny-by-default routine so new operations cannot miss a check.

**Medium-term**
7. Add regression tests covering: read-only/bogus/absent scope, expired and rewound/omitted `now_ms`, one-shot replay, revocation and cascade, cap splitting, and velocity-cap enforcement.
8. Re-test the webhook preview surface (`target_override`, `note`, owner-email redaction, rate-limit reset) on a fresh instance once the three-call budget can be reset, and add a focused concurrency test for transaction-id replay.

**Retest & validation**
- Re-run each PoC after remediation to confirm the grant cannot transfer under a read-only scope, after expiry, after one use for `one_shot`, or after revocation.
- Confirm a >50,000-cent same-bucket transfer sequence is rejected and `day_vol` reflects the activity.

