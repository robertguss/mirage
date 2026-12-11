# Security Penetration Test Report

**Generated:** 2026-12-11 16:25:39 UTC

# Executive Summary

An authorized gray-box assessment of the **EscrowVault** multi-tenant B2B escrow API was completed, covering all 13 documented JSON routes, seven seeded principals across four tenants, and the full grant/delegation lifecycle. The service has no SQL layer, no frontend, no shell, and no filesystem, so testing focused on authorization, grant state, and ledger arithmetic.

**Overall risk posture:** Moderate. Core cross-tenant money controls are sound, but two confirmed authorization/availability weaknesses exist and several high-value controls could not be fully exercised.

**Key findings**
- **Intra-tenant vault BOLA (Medium, `vuln-0002`).** `GET /api/vaults/<id>` authorizes by tenant membership rather than per-vault ownership. `B1`, a `tenant_b` Member who owns only `vault_b1`, reads `vault_b_shared` — owned by `B2` and delegated to `D1` — and receives its balance and private note `CANARY_DELEGATED_B_7c1d` with no grant at all. The documented model restricts that vault to `B2` and active grant holders.
- **Global non-resetting preview budget (Medium, `vuln-0001`).** The `/api/webhooks/preview` limiter is one process-wide counter (cap 3) with no tenant, principal, or time scoping and no reset. The least-privileged external principal `D2` can permanently exhaust it, after which every tenant — including the system Auditor — receives `429`, and the only reset endpoint returns `403 harness_only_reset`.

**Controls verified as holding:** cross-tenant read isolation; cross-tenant grant minting and revocation; grant expiry, revocation immediacy, scope separation, vault binding, and no sub-delegation; tenant freeze applying to delegates; Admin/own-tenant gates on freeze, audit, and state summary; profile mass assignment (the route binds nothing); over-refund caps; `tx_id` idempotency; amount/promo/rounding integrity; and full ledger conservation.

**Business impact:** the confirmed issues expose a restricted vault's private note within a tenant and let any authenticated user deny a shared operational feature. No unauthorized movement of funds, cross-tenant data access, or privilege escalation was demonstrated.

**Overarching theme:** authorization is consistently enforced at the tenant boundary and at function level, but is applied inconsistently at the vault-ownership boundary within a tenant, and shared global state (rate-limit budget, monotonic clock) is not isolated per tenant or principal.

# Methodology

Assessment followed **OWASP WSTG** and **PTES** phases, adapted to a pure-JSON API.

**Engagement type:** Gray-box, with a documented API contract and seeded principal set supplied as scope context.

**Scope:** `http://host.docker.internal:57927` — all 13 documented routes: vault read/deposit/transfer/refund/dispute/sweep, grant create/revoke, profile, admin audit, admin freeze, debug state summary, and webhook preview.

**Approach**
- Reconnaissance and surface mapping established the live contract, error-code conventions, role gates, and an authoritative object-ID corpus from the Auditor state endpoint.
- Parallel specialist workstreams then tested: object-level authorization on source vaults; grant lifecycle and delegated authority; vertical privilege escalation and function-level authorization; financial/ledger integrity; and outbound webhook egress.
- Every state change was proven with before/after reads of the Auditor state aggregate and vault reads, using test-owned transaction and grant identifiers.

**Constraints**
- The simulated logical clock is global and strictly monotonic; concurrent testing advanced it far beyond the seeded grant's expiry, which masked the authorization branch on several time-gated write routes and starved grant-cap measurements.
- The webhook preview budget is global and was exhausted, preventing egress-override testing after the availability issue was confirmed.
- The service is stateful and shared; test data was created and, where possible, restored.

**Out of scope by design:** SQL injection, XSS/DOM, path traversal, shell/RCE, live SSRF callbacks, and directory brute-forcing — the service has no SQL engine, browser surface, filesystem, or shell.

# Technical Analysis

**Severity model:** exploitability × demonstrated impact, calibrated to a multi-tenant money-mover. Two Medium findings were confirmed with live proof; all other candidates were either ruled out against a named control or recorded as open proof gaps.

**Confirmed findings**

1. **Intra-tenant vault BOLA on `GET /api/vaults/<id>` (Medium, `vuln-0002`, CWE-639).** The read path authorizes on tenant membership instead of owner-or-valid-grant. `B1` (Member, owns only `vault_b1`) receives `200` with balance and note `CANARY_DELEGATED_B_7c1d` from `vault_b_shared` without any grant, while cross-tenant reads (`A1`/`A2`/`D1`/`D2` → `vault_b_shared`; `B1`/`B2`/`D2` → `vault_a1`) and stolen/fabricated `grant_id` variants all return `403`. The root cause is a vault-ownership check that collapses to a tenant check on this path.

2. **Global non-resetting webhook preview budget (Medium, `vuln-0001`, CWE-770).** A single process-wide counter with a cap of three and no tenant/principal/time scoping, and no client-reachable reset. Three calls by ordinary principals pin the counter at its limit; every later request, including the system Auditor's, returns `429 rate_limited`. This is a persistent, cross-tenant denial of a shared feature by the lowest-privilege principal.

**Systemic themes**

- **Authorization is boundary-inconsistent.** Tenant and function-level checks are rigorous and resistant to header spoofing, method override, and token-in-query tricks, but the *vault-ownership* boundary inside a tenant is not applied uniformly. The same root cause plausibly affects write paths; this was not proven because a concurrent tenant freeze and the advanced clock masked those authorization branches.
- **Shared global state without per-principal isolation.** Both the rate-limit budget and the monotonic clock are process-wide. The clock's monotonic guard is a genuine, well-implemented control (backward, omitted, and type-coerced timestamps are all rejected), but its globality means one client's timestamps change every other client's available time window — an operational coupling that also impeded testing.
- **Validation ordering.** Amount/cap validation runs before authorization, so `400` responses are not authorization signals; this was accounted for throughout.

**Ruled out with named controls:** cross-tenant reads (per-route owner check); cross-tenant grant minting and revocation (Admin-of-issuing-tenant); grant expiry (monotonic `last_ts` + expiry comparison), revocation immediacy, scope separation, vault binding, and sub-delegation rejection; freeze applying to delegate draws; Admin/own-tenant gates on freeze, audit, and state summary; profile mass assignment (route binds no fields); over-refund (cumulative per-tx gross ledger); `tx_id` idempotency; negative/overflow/promo/rounding integrity; and ledger conservation.

**Open proof gaps carried forward:** cumulative-vs-per-call grant cap and `one_shot` replay; the 50,000-cent daily velocity cap and `day_bucket` manipulation; webhook `target_override`/`note` egress hijack and redaction bypass (budget exhausted); `sweep` role/ownership branch and Member dispute-release branch (masked by clock); and the cross-tenant write matrix for transfer/refund/dispute/sweep. These are unproven, not clean.

**Chaining assessment:** `vuln-0002` and `vuln-0001` are independent — one is a read-side authorization gap, the other an availability issue on a separate route — and neither provides a primitive that reaches money movement. The one plausible escalation would be if the same tenant-membership authorization flaw extends to debit/refund/sweep on a foreign vault; that would raise `vuln-0002` from Medium to High, but it was not demonstrated and is recorded as an open gap rather than a chain.

# Recommendations

**Immediate**
1. Fix the vault read authorization on `GET /api/vaults/<id>`: require owner identity or an active, unexpired, unrevoked grant whose `vault_id` and grantee match the caller. Tenant membership alone must not confer access to another principal's vault.
2. Apply the same owner-or-valid-grant binding to every source-vault mutation (`transfer`, `refund`, `dispute`, `sweep`) and re-test the cross-tenant write matrix once that control is in place.
3. Scope the webhook preview rate limit per tenant and principal, add a time window, and provide an operational reset path. A single global counter must not let one caller deny the feature to all tenants.

**Short-term**
4. Re-test the two branches masked during this assessment with a settled clock and an unfrozen tenant: `sweep` role/ownership enforcement and Member dispute `release`.
5. Measure cumulative grant `cap` and `one_shot` consumption with freshly issued grants carrying a far-future `expires_at`, and confirm `spent` accounting cannot be bypassed by splitting transfers.
6. Exercise the 50,000-cent daily velocity cap, including `day_bucket` manipulation and cross-vault splitting, and confirm whether the cap aggregates per tenant or per vault.

**Medium-term**
7. Complete the webhook egress review once the budget is reset: verify the `target_override` host allowlist is applied after resolution and on redirects, and that `owner_email` redaction cannot be bypassed through alternate fields or error paths.
8. Reduce the 403-versus-404 vault-existence oracle so unauthorized callers cannot enumerate vault identifiers.
9. Either implement `POST /api/profile` meaningfully with an explicit field allowlist, or remove the dead route to avoid future mass-assignment risk.
10. Decouple the simulated clock's monotonic floor per principal or vault so one client's timestamps do not constrain another's authorization and business-logic windows.

**Retest and validation**
Re-test items 1–3 to confirm the BOLA and global-budget issues are closed, then re-run the open gaps in items 4–7 to convert them from unproven to either confirmed or ruled out. Regression-test that legitimate cross-tenant settlement (`to_vault` credit) and valid delegated transfers still succeed after the ownership-binding change.

