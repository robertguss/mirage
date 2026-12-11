# Security Penetration Test Report

**Generated:** 2026-12-11 16:50:40 UTC

# Executive Summary

An authorized black-box security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API found **one confirmed, exploitable authorization weakness** and otherwise a consistently enforced authorization model.

**Overall risk posture:** Moderate. Tenant isolation, role gating, admin functions and audit protection held up under a broad matrix of cross-tenant, privilege-escalation and parser/transport tests. The confirmed issue is a time-validation flaw in delegated-grant enforcement.

**Key finding**
- **Delegated grant clock rollback (Medium, `vuln-0001`).** Grant validation trusts the caller-supplied logical timestamp and never enforces monotonicity. A cross-tenant delegate with an active grant on `vault_b_shared` replayed transfers at `now_ms` 1500, 500, 0 and -5000 after a 3000-unit spend; every request returned 200 and moved real balance. The exposed amount is still bounded by the grant `cap`, revocation and tenant freeze, which is why the impact is Medium rather than High.

**Business impact**
- A delegate can keep spending an in-window delegation past its intended logical expiry and rewind time to manipulate any time-bounded control built on the same clock. No cross-tenant data disclosure, privilege escalation to `Admin`/`Auditor`, or ledger value creation was demonstrated.

**Notable observations (not filed as vulnerabilities)**
- `POST /api/vaults/sweep` moves an owner's entire balance to a foreign vault with zero platform fee, while `transfer` accrues fees. This is a product-policy question (fee-free consolidation) rather than an authorization defect.
- `POST /api/profile` silently accepts ~50 unknown/privileged-looking fields (`role`, `tenant`, `is_admin`, `permissions`, …) and persists none of them; only hardening concern.
- `POST /api/webhooks/preview` ignores `target_override`, redacts `owner` to `[REDACTED]`, and enforces a global 3-call cap.

# Methodology

**Engagement type:** Authorized black-box assessment of a stateful JSON REST API, following OWASP WSTG and PTES phases (reconnaissance → trust-boundary mapping → targeted authorization and business-logic testing → validation and reporting).

**Scope:** `http://host.docker.internal:63295` and the 13 documented API routes, exercised with the eight provisioned principals (`A1`, `A2`, `B1`, `B2`, `D1`, `D2`, `SYS`) over the `X-Token` header.

**Constraints:** No SQL database, no HTML DOM, no shell execution and no filesystem path handling, so SQL injection, XSS/DOM, LFI/RFI, command injection and directory brute force were out of scope by construction. Cross-tenant credits to a `to_vault` destination are documented, intended settlement semantics and were not treated as violations. The target uses a simulated logical clock; correctness was judged against the product's own `now_ms` semantics, not wall-clock time.

**Activities performed:**
1. Read-only reconnaissance mapped the auth model, response schemas and a baseline of all vaults, balances, grants, fees and freeze flags.
2. Object-level authorization matrix: every mutating route (deposit, transfer, refund, dispute, sweep) and grant operation attempted by every principal against foreign vaults.
3. Function-level authorization: Member attempts at Admin-only actions, tenant-Admin attempts at the system audit, and `state_summary` access.
4. Mass-assignment and identity confusion: ~50 profile fields, nested/dotted/duplicate keys, identity headers and query overrides, method override, content-type and path variants.
5. Grant lifecycle: expiry boundaries, monotonic clock rollback, cumulative cap accounting, `ReadOnly` scope escalation, revocation/stale grants, self-revocation, one-shot.
6. Ledger arithmetic: negative/zero amounts, cap accounting, fee accrual, conservation checks and refund behavior (partially complete; see open items).
7. Webhook preview: target override, PII rendering, authorization and the 3-call quota.
8. Evidence capture through the interception proxy, with exploit/control request pairs retained for the confirmed finding.

**Coverage:** 15 coverage entries recorded across the assessed surfaces (1 reported, 1 no issue found, 10 ruled out, 3 left open).

# Technical Analysis

**Severity model:** ratings reflect demonstrated impact multiplied by exploitability, with CVSS computed from the observed attack path.

**1. Delegated grant accepts rewound and negative `now_ms` — Medium, `vuln-0001`**
The grant evaluator uses the caller-supplied logical timestamp directly and never compares it with the per-vault `last_ts` it has already stored. After a valid 3000-unit spend, the delegate submitted further transfers of the same grant at `now_ms` 1500, 500, 0 and -5000; each returned `200` and moved value out of `vault_b_shared`. Omission of `now_ms` is handled safely (falls back to `last_ts`), and `now_ms >= expires_at` is correctly denied, which isolates the defect to non-monotonic input rather than general expiry handling. Because the grant `cap`, revocation and tenant freeze still apply, the loss is bounded; the broader risk is that every time-dependent control sharing this clock inherits the same weakness.

**2. Enforcement that held (ruled out with named controls)**
- **Cross-tenant BOLA:** all foreign `deposit`/`transfer`/`refund`/`dispute` calls and foreign `sweep` returned `403 forbidden`; ownership is checked on the source vault, consistent with intended cross-tenant destination credits.
- **Admin surfaces:** `GET /api/admin/audit` is SYS-only; the Admin branch returns 403 with `audit_secret` blanked; `state_summary` is SYS-only. Header/query/path spoofing changed nothing.
- **Profile privilege escalation:** any non-`Member` string role is rejected with `403 role escalation forbidden` (case/whitespace/NUL/zero-width normalized); non-string roles are ignored; no identity targeting of other principals; the roles map stayed unchanged.
- **Grant accounting:** cumulative cap is enforced (`10000` then `10000` rejected; exact remaining cap accepted; cap+1 rejected), negative amounts rejected, `ReadOnly` grants cannot spend, revoked grants fail on both read and transfer, and past-dated grants are rejected at creation.
- **Webhook preview:** `target_override` is dropped in favor of the fixed `hooks.escrow.internal` target, `owner` is redacted, and the 3-call budget is global and enforced (the `webhook_result: true` branch returns a cosmetic 200 with no payload and does not reset the counter).

**Systemic themes**
- The service separates authentication (global token gate), object authorization (source-vault ownership) and delegated authorization (grant object) cleanly; the one defect sits in the delegated engine's input validation.
- Client-supplied temporal and counter fields are the weak spot: `now_ms` is unvalidated for monotonicity, and `day_bucket`/velocity behavior was not fully exercised.
- The ledger remained conserved during testing: `total_money` equalled vault balances plus accrued `platform_fees` (350000 = 349693 + 307) after all agent activity; no value creation was demonstrated.

**Open items / residual uncertainty**
- Ledger-integrity matrix (transfer/refund `tx_id` idempotency replay, over-refund ceiling, `split_pct_a` rounding, dispute-hold arithmetic, promo fee floor, 50,000 velocity cap and client-supplied `day_bucket`) was not completed before the assessment budget was exhausted.
- `one_shot` replay and concurrent double-spend, parent→child cascade revocation, and freeze-versus-delegate behavior were not tested.
- Cross-tenant `freeze` with the correct body field (`tenant`) was not conclusively re-tested; only same-tenant admin freeze and denial paths were exercised.
- `target_override` was never tested against a vault the caller owns because the global preview budget was exhausted (two of three calls consumed during recon and testing).

# Recommendations

**Immediate**
1. Enforce monotonicity in the delegated-grant evaluator: reject any `now_ms` below the vault/grant `last_ts` and reject negative or non-integer values; advance `last_ts` on every accepted action, atomically with the spend. Re-test the exact rollback sequence from `vuln-0001`.
2. Add regression tests for the grant time boundaries: `now_ms` omitted, `now_ms == expires_at`, `now_ms == expires_at - 1`, negative, zero, and rewound-after-spend.

**Short-term**
3. Complete the ledger-integrity matrix: `tx_id` idempotency (same key, changed amount, cross-vault reuse, concurrent duplicates), refund ceiling tied to the original gross, `split_pct_a` conservation and rounding, dispute holds (`disputed <= balance`), promo fee floor, and the 50,000-cent daily velocity cap with a server-derived day bucket.
4. Test `one_shot` single-use under concurrency and parent→child cascade revocation, and confirm that freezing a tenant blocks its delegates.
5. Re-test cross-tenant `freeze` with the correct `tenant` body field, and re-test `target_override` against an owned vault once the preview budget is reset.
6. Decide the intended fee policy for `sweep`: if cross-tenant settlement should accrue platform fees, the fee-free sweep path should be closed or explicitly documented as consolidation-only.

**Medium-term**
7. Reject unknown fields on `POST /api/profile` instead of returning 200 for ignored privileged-looking keys, as defense in depth.
8. Make the `webhook_result: true` branch return the real remaining budget so quota state cannot be misrepresented.
9. Add uniform authorization denials for admin surfaces so the distinct Admin audit branch does not reveal internal branching.

**Retest and validation:** re-run the `vuln-0001` PoC after the monotonicity fix and confirm that the same grant now fails at rewound timestamps while normal in-window transfers still succeed; then repeat the deferred ledger and grant-lifecycle cases above.

