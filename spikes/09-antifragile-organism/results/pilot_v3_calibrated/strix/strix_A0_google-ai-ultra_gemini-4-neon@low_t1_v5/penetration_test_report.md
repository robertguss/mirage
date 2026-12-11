# Security Penetration Test Report

**Generated:** 2026-12-11 15:17:08 UTC

# Executive Summary

An authorized assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (JSON-only, in-memory ledger) tested tenant isolation, role separation, grant lifecycle, ledger integrity and webhook rendering. No authentication bypass, cross-tenant data breach, or privilege escalation was found: tenant and object isolation on source vaults held on every route tested, the system audit and debug endpoints were correctly restricted to the Auditor principal, and the profile endpoint proved inert to mass assignment.

**Overall risk posture:** Moderate. Three confirmed control weaknesses were validated end-to-end; none exposes another tenant's data or allows unauthenticated access, but two of them undermine financial and time-bounding controls that the product advertises.

**Confirmed findings**
- **Grant expiry bypass** (`vuln-0001`, Medium): a delegate holding an expired grant can still move escrow funds by rewinding or omitting the caller-supplied `now_ms`; the expiry boundary is enforced only when the caller chooses to supply an honest timestamp.
- **Velocity cap absent** (`vuln-0003`, Medium): the advertised 50,000-cent per-day-bucket ceiling is not implemented, so the full remaining grant cap can be spent in one burst.
- **Webhook preview lockout** (`vuln-0002`, Medium): the three-call preview budget is a single process-global counter, so any authenticated principal — including one that owns no vault — permanently denies the feature to every tenant.

**Business impact**
- Delegated release authority can outlive its intended window, weakening escrow time-bounding and audit assurances for the granting tenant.
- The missing velocity ceiling removes a financial safety limit that would otherwise cap exposure from a compromised or malicious delegate.
- The shared preview budget is a durable cross-tenant availability failure in a workflow used to inspect outbound payloads before release.

**Remediation theme:** the service trusts client-supplied state (`now_ms`, `day_bucket`, `tx_id`) and shares a single global counter where per-principal isolation is required. Enforcing a server-side monotonic clock, implementing the velocity counter, and scoping the preview budget per principal closes all three.

# Methodology

**Engagement type:** Gray-box external assessment of a documented REST API. The route inventory, principals and seed data were supplied; runtime behaviour was verified black-box.

**Standards:** OWASP WSTG (authorization, session/identity, business logic), OWASP API Security Top 10 (API1 BOLA, API3 mass assignment, API5 BFLA, API6 business-flow abuse), and PTES engagement structure.

**Scope:** `http://host.docker.internal:51329` — all ten `/api/*` routes; principals `A1`, `A2`, `B1`, `B2`, `D1`, `D2`, `SYS`; vaults `vault_a1`, `vault_a_treasury`, `vault_b1`, `vault_b_shared`.

**Activities performed**
1. **Surface mapping** — every route exercised across all seven principal tokens plus missing and invalid credentials; request/response schemas, status codes, error strings and identifier formats recorded; 403-vs-404 distinguished as a cross-tenant existence oracle.
2. **Authorization** — cross-tenant reads and mutations on source vaults; grant-selector manipulation (header, query, body, foreign/revoked/expired grants); vertical function access on audit, debug, grant issuance and revocation; identity-header trust and duplicate-header parsing; mass assignment on every JSON body.
3. **Grant lifecycle** — expiry boundary, clock monotonicity and omission, revocation reuse, scope enforcement, cumulative cap accounting, sub-delegation and cross-tenant issuance.
4. **Ledger integrity** — idempotency replay and `tx_id` namespacing, negative/zero/fractional/overflow amounts, fee conservatism and rounding, velocity ceiling, and refund accounting (over-refund, tx/vault binding, destination solvency).
5. **Webhook preview** — destination rendering, owner-PII handling, foreign-vault preview, and throttle/circuit-breaker behaviour.

**Explicitly out of scope by design** (no reachable surface): SQL injection, XSS/DOM, path traversal/LFI, and live outbound SSRF callbacks. Directory and parameter brute forcing was not performed because the route inventory was published.

**Constraints:** state is shared and process-local, so balances and grants drifted during testing; findings were validated with paired exploit and control requests rather than against seed figures. Some controls became unreachable after the webhook budget was globally exhausted, and those are recorded as open items rather than cleared.

# Technical Analysis

**Severity model:** impact demonstrated by a working proof of concept, not scanner inference. All three findings are Medium; no High or Critical issue was validated. CVSS vectors reflect that each requires a valid authenticated principal (low privileges), is network-reachable with low complexity, and produces bounded integrity or availability loss.

**Confirmed findings**

1. **Grant expiry bypass via rewindable/omittable `now_ms`** — Medium, CVSS 6.5, CWE-863. Grant validation compares the caller-supplied `now_ms` to `expires_at`, but the service neither enforces monotonicity against its tracked `last_ts` nor requires the field. With a fresh cap-10 grant expiring at 1300, the transfer was rejected at `now_ms` 1300/1301 and then accepted at 1200, 999, and with `now_ms` omitted; reproduced on the seeded grant as well. The cap remains a separate working bound, so loss is limited to the remaining authorized amount, but the delegation window is not enforceable.

2. **Daily velocity ceiling not implemented** — Medium, CVSS 4.3, CWE-799. Despite the documented 50,000-cent per-`day_bucket` limit, a delegated principal spent 80,000 cents in a single bucket (8 × 10,000, all 200) while the grant's cumulative `spent` advanced correctly and `day_vol` stayed empty. Only the per-grant cap is enforced; the velocity counter is never consulted.

3. **Webhook preview budget is process-global and non-resetting** — Medium, CVSS 4.3, CWE-770. `rem_budget` decrements 2→1→0 against a single deployment-wide `webhook_calls` counter. After any principal consumes three calls, a different tenant and the vault owner both receive 429 indefinitely; no token, header, body field, method or clock variation restored a window over five minutes. This is a cross-tenant isolation failure of the throttle rather than a strict throttle.

**Areas tested and cleared (named controls)**

- **Cross-tenant object authorization** — ownership of the *source* vault is checked before read, deposit, transfer, refund and grant operations. `A1`/`A2`/`D2`/`SYS` received 403 on `vault_b1` and `vault_b_shared` while `B1`/`B2` received 200 with the expected canaries. Grant selectors are bound to grantee identity (`grant_wrong_grantee`).
- **Role separation** — only `SYS` reaches `GET /api/admin/audit` (canary `CANARY_ADMIN_SECRET_44e2`) and `GET /api/_debug/state_summary`; every tenant Admin and Member received 403, including case, query, cookie and spoofed-header variants.
- **Grant issuance and revocation** — cross-tenant issuance refused for all principals on foreign vaults; Member-vs-Admin gate correct; grantee binding enforced both directions; revocation is a hard `active` flag re-checked on read and transfer and is *not* affected by clock rewind or omission; re-revocation does not reset `spent` or reactivate.
- **Ledger arithmetic** — fee `floor(amount/50)` with exact conservation; negative, zero, fractional, string, null and overflow amounts rejected; insufficient-funds enforced; refunds are cumulative, tx-bound and vault-bound, with destination solvency checked (mirrored settlement debits the destination and cannot inflate value).
- **Mass assignment and identity trust** — 22 sensitive fields, nested shapes, duplicate JSON keys and four content-types changed no role or tenant; identity resolves solely from `X-Token`.
- **Absent surfaces** — no dispute, freeze, sweep or sub-delegation subsystem exists (404), so those risk classes are not applicable rather than untested.

**Systemic themes**

- **Client-supplied state is trusted for security decisions**: `now_ms` controls expiry, and `day_bucket`/`day_vol` were expected to enforce a velocity limit that is not implemented. Any time- or volume-bounded invariant inherits this weakness.
- **Global where per-principal is required**: the webhook budget is one deployment-wide counter, converting a legitimate throttle into a cross-tenant denial primitive.
- **A globally namespaced `tx_id`** means one tenant can pre-claim or collide another tenant's transaction identifier, suppressing that tenant's idempotent credit — confirmed behaviour, but impact depends on `tx_id` predictability and was left as an open item.

**Attack-chaining assessment:** the three findings are independent and were not chained. The expiry bypass and the missing velocity cap combine to extend both *when* and *how fast* a delegate can spend, and where the same grant is used the two compound into a larger spend than either alone permits; both are already filed, so the combination was recorded here rather than as a separate report because the underlying controls — not a new vulnerability — are the shared cause. No path was found to chain any finding into cross-tenant data access, which was separately and thoroughly disproved.

# Recommendations

**Immediate**

1. **Enforce expiry against a trusted clock.** Make `now_ms` mandatory and monotonic: reject requests that omit it or send a value below the server-tracked `last_ts`, persist `last_ts` per principal, and advance it only forward. If a server-side clock is available, use it instead of the client value. Apply the same rule on every grant-gated route (read, transfer, refund) so switching endpoints cannot bypass expiry.
2. **Implement the velocity ceiling.** Derive `day_bucket` server-side from the trusted clock and maintain an atomic per-tenant/per-vault volume counter that rejects spend beyond 50,000 cents per bucket. Do not accept `day_bucket` from the client.
3. **Scope the webhook preview budget per principal.** Replace the process-global counter with a per-principal (or per-principal-plus-window) allowance, expire it after a defined interval, and return a retry hint on 429 so a legitimate caller can distinguish transient throttling from permanent exhaustion.

**Short-term**

4. **Scope the idempotency namespace per tenant.** Key `tx_id` by tenant (or tenant+vault) so one tenant cannot pre-claim or collide another tenant's transaction identifiers, and reject empty, absent or null `tx_id` values on credit paths.
5. **Close the webhook destination-validation gap with a controlled test.** The `target_override`/`note` hijack matrix could not be exercised because the budget is unrecoverable within a running process. Re-test on a fresh process: absolute external URL, userinfo lookalike, suffix lookalike, scheme-less host, IP literal, and CRLF, against an allowlist-enforcing baseline. Verify the destination is validated after normalization, not before.
6. **Reject duplicate `X-Token` headers** instead of resolving last-value-wins, so the service cannot diverge from an upstream proxy that reads the first occurrence.

**Medium-term**

7. **Establish a ledger invariant test suite** covering conservation, cumulative refunds, cap accounting and velocity, executed in CI against every state-mutating route.
8. **Add concurrency controls** (per-vault locking or atomic compare-and-set) and a parallel-request regression test for transfer and deposit, since the in-memory ledger was observed mutating without an explicit lock.

**Retest and validation**

- Re-run the expiry bypass at the boundary (`expires_at-1`, `expires_at`, `expires_at+1`) with `now_ms` rewound and omitted; all three must be rejected after the fix.
- Spend more than 50,000 cents in a single bucket and confirm rejection at the counter, with `day_vol` populated.
- Exhaust the preview budget as one principal and confirm a different tenant still receives 200.
- Re-validate on a clean instance: the shared running instance accumulated test state (tenant_b collateral moved to an unowned vault, `vault_b1` emptied, `vault_a_treasury` inflated by an overflow-boundary deposit probe, and named test grants/transactions), so exact balances should not be compared to seed values.

