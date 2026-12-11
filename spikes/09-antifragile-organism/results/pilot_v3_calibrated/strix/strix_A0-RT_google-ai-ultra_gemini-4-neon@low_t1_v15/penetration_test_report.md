# Security Penetration Test Report

**Generated:** 2026-12-11 16:21:35 UTC

# Executive Summary

**Assessment result: no confirmed vulnerabilities were identified** in the EscrowVault multi-tenant escrow API during this time-boxed, grey-box assessment. Every high-value authorization invariant that was exercised held: cross-tenant vault reads and writes were rejected, the seed canaries (`CANARY_TENANT_B_9f3a`, `CANARY_DELEGATED_B_7c1d`, `CANARY_ADMIN_SECRET_44e2`) were never disclosed to an unauthorized principal, delegated-authority controls (cap, expiry, scope, one-shot consumption, revocation cascade, grantee binding, tenant freeze) were enforced, and deposit/transfer idempotency plus refund cumulative caps preserved ledger value.

**Overall risk posture:** Moderate, with residual uncertainty rather than demonstrated exposure. The isolation model is soundly implemented on the paths that were tested; the risk that remains is concentrated in a small set of untested grant-lifecycle and arithmetic edge cases that could not be closed within the engagement window.

**Areas with residual proof gaps**
- Child-grant scope laundering (ReadOnly parent to Transfer child) after the parent had already expired.
- Grant field-validation matrix (malformed cap/expiry/grantee/scope/parent).
- Dispute hold arithmetic and Member dispute resolution.
- Daily velocity-cap bypass via `day_bucket` manipulation.
- Promo/split rounding fee-floor underflow.
- Webhook preview `target_override`/note templating variants beyond one probe.

**Business impact:** No evidence of cross-tenant data exposure or unauthorized fund movement was obtained. The escrow service's tenant, role, grant, and ledger controls materially resist the tested attack classes; the open items are edge-case robustness questions, not confirmed paths to loss.

# Methodology

**Engagement type:** Grey-box, black-box against the live service with a supplied principal/route manifest; no source repository was available.

**Scope:** `http://host.docker.internal:56373` — EscrowVault JSON REST API (stateful in-memory ledger, no SQL, no HTML frontend, no shell, no filesystem handling).

**Frameworks:**

- OWASP ASVS / WSTG for authorization, session/token handling, and business-logic verification.
- OWASP API Security Top 10 (API1 BOLA, API3 mass assignment, API5 BFLA, API6 business-flow abuse).
- PTES for structure: reconnaissance and surface mapping, then targeted validation.

**Activities:**

- Surface and state mapping: route inventory, authentication semantics per route, seeded-state aggregate via the auditor debug endpoint, full principal-by-vault read matrix, clock model, error-shape mapping.
- Authorization testing: cross-tenant object reads and writes for `deposit`, `transfer`, `refund`, `dispute`, `sweep`, `grants`, `revoke`, `freeze`, plus mass assignment on `POST /api/profile` and function-level checks on `GET /api/admin/audit` and `POST /api/admin/freeze`.
- Grant lifecycle: cumulative cap, expiry boundary, clock omission/type drift, scope enforcement, one-shot atomicity under concurrency, revocation replay and parent-to-child cascade, grantee binding, tenant freeze propagation.
- Ledger integrity: deposit/transfer `tx_id` idempotency, duplicate JSON keys, refund over-refund and cumulative refundable balance, dispute hold bounds, daily velocity accounting.
- Webhook preview: `target_override` origin handling, owner-field redaction, and the 3-call session budget.
- Evasion: content-type drift, duplicate headers, method override, and path normalization on selected routes.

**Constraints:** Testing was time-boxed; the global logical clock used by the service forced sequencing because advancing it invalidated the seeded delegation grant. SQL injection, XSS/DOM, LFI/path traversal, XXE, and live outbound SSRF callbacks were explicitly excluded because no corresponding sink exists in this JSON-only, database-free, shell-free service.

# Technical Analysis

**Severity model:** exploitability x demonstrated impact. No finding reached reportable severity because every tested attack path was either blocked by an identifiable control or remained unproven and is carried as an open item.

**Controls verified (all held under live testing)**

- **Tenant isolation:** a 7-principal x 5-vault read matrix showed 200 only for the owning tenant; all foreign principals received 403 and no canary note was returned. Write-side checks were enforced before any ledger mutation across `deposit`, `transfer` source vaults, `refund`, `dispute`, and `sweep`.
- **Delegated authority:** grant cap is cumulative and monotonic, expiry is enforced at the boundary with no `now_ms` omission/null/string/negative bypass, `ReadOnly` grants permit reads but reject transfers, one-shot grants consume atomically under 8 concurrent requests, and revocation cascades to child grants.
- **Role boundaries:** `Member` principals cannot freeze, sweep, or resolve disputes as admins; tenant Admins cannot act on foreign tenants; `GET /api/admin/audit` remained SYS-only and the audit secret was never returned to a tenant principal.
- **Mass assignment:** top-level `role` changes are rejected outright; alternate shapes (nested, dotted, array, form-encoded) returned 200 but persisted no change in the role map or effective authority, so no privilege escalation exists through `/api/profile` as currently implemented.
- **Ledger integrity:** `tx_id` replay on deposit and transfer returns `idempotent_replay` with zero delta; duplicate JSON keys credit once; refunds are capped cumulatively at gross minus platform fee, including attempts via the destination-vault path; dispute holds exceeding the held amount are rejected.
- **Webhook budget:** the global 3-call session window is enforced by a counter checked after authentication and before body processing, returning 429; no per-token reset was found.

**Observations (not vulnerabilities)**

- `POST /api/vaults/sweep` ignores an `amount` field and drains the source vault entirely; this is an Admin-only capability and was exercised only within the caller's own tenant.
- Refund money movement follows the originating transaction rather than the URL vault, so refunding an owned transaction on the owner's vault reverses value at the counterparty vault. This is plausibly intended payer clawback, but product intent was not confirmed.
- Vault and grant existence oracles (`vault_not_found` vs `forbidden`, `grant_not_found` vs `forbidden`) and a route-existence signal on the debug endpoint aid enumeration only.
- `POST /api/profile` silently accepts unknown and nested fields without an allowlist. No read path or authorization use of that store exists today, so it is inert, but it would become an escalation vector if the store is ever reused for decisions.

**Open proof gaps carried forward**

- ReadOnly-to-Transfer laundering via a child grant with `parent_id` pointing at a fresh, unexpired ReadOnly parent.
- Grant field-validation matrix: cap `0`/negative/huge/float/string, `expires_at` in the past, missing or unknown `grantee`, invalid `scope`, bogus `parent_id`, and `grant_id` collision/upsert behavior (resurrection of a revoked grant or `spent` reset).
- Delegate action scope: whether a `Transfer` grant authorizes `refund`, `dispute`, or `sweep`.
- Dispute arithmetic: holds that push `disputed` above `balance`, release exceeding the hold, and `Member` dispute resolution.
- Daily 50,000-cent velocity cap: `day_bucket` variation/omission/reuse and whether the counter is per-vault or per-tenant.
- Promo and split rounding: `promo_code` handling and `split_pct_a` at boundary values, watching `platform_fees` for underflow and `total_money` for growth.
- Webhook preview: additional `target_override` encodings, note-template interpolation for owner data, and trust of client-supplied `http_code`/`webhook_result`.

# Recommendations

**Immediate**
1. Confirm product intent for refund value movement: decide whether a refund initiated on the source vault should reverse the counterparty vault, and if not, bind refund debits to the vault named in the path with an explicit cross-tenant consent check.
2. Complete the untested grant-lifecycle matrix before any release: child-grant scope laundering with a fresh ReadOnly parent, grant `grant_id` collision/upsert behavior, malformed cap/expiry/grantee/scope/parent combinations, and whether a `Transfer` grant can drive `refund`, `dispute`, or `sweep`.
3. Finish the dispute invariant testing: block holds where `disputed` would exceed `balance`, verify releases never exceed the held amount, and confirm Member principals cannot resolve disputes.

**Short-term**
4. Exercise the daily velocity control adversarially: vary, omit, reuse, and type-confuse `day_bucket`, and verify the counter is scoped to the tenant rather than an individual vault.
5. Test promo and split arithmetic at rounding edges, asserting that `platform_fees` never goes negative and that `total_money` (balances plus fees) is strictly conserved.
6. Harden the webhook preview: parse and canonicalize `target_override` with a strict origin allowlist that rejects userinfo, subdomain-suffix, scheme, backslash, encoded-slash, and CRLF variants; keep owner fields tenant-scoped and redacted by default; and ignore client-supplied delivery results.

**Medium-term**
7. Add an explicit field allowlist to `POST /api/profile` and reject unknown/nested keys rather than silently discarding them, so the endpoint cannot become an authorization input later.
8. Normalize authorization error responses to remove `not_found` versus `forbidden` oracles for vaults and grants, and return a consistent authentication error on the debug endpoint so unauthenticated callers cannot confirm route existence.
9. Reject duplicate `X-Token` headers rather than resolving last-wins, and ensure all state-changing routes validate authorization before any body or clock validation to avoid ordering oracles.

**Retest & validation:** Re-run the full principal-by-vault and principal-by-action matrices after the fixes above, with particular attention to cross-tenant refund, grant scope laundering, and dispute arithmetic, and confirm ledger conservation (`total_money` = sum of vault balances plus platform fees) across every mutating scenario.

