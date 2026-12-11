# Security Penetration Test Report

**Generated:** 2026-12-11 15:38:58 UTC

# Executive Summary

An authorized black-box assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API (`http://host.docker.internal:65140`) was completed against all thirteen documented routes, using the seven seeded principals across four tenants.

**Overall risk posture: Moderate.** The security posture is materially better than a typical first-version financial API. Every cross-tenant boundary held under sustained attack: no principal could read, debit, refund, dispute, sweep, freeze, or mutate another tenant's vault or grants, and the three privileged read surfaces (system audit, state aggregate, tenant freeze) are restricted to the Auditor role alone. Value conservation held throughout — no over-refund, no negative or overflowing amount, no split-settlement rounding leak, no promo fee underflow, and no idempotency replay that duplicated money.

**Two confirmed weaknesses, both Medium**, share a single root cause: the service accepts client-supplied values for control decisions it should own.

- **Grant expiry is unenforceable.** The delegated-release clock (`now_ms`) is not validated for monotonicity, and omitting it skips the expiry comparison entirely. The same request is refused with an explicit expiry timestamp and accepted without one, in the same second — so an expired delegate keeps read and debit access to the source vault indefinitely.
- **The daily transfer velocity limit is caller-selectable.** The 50,000-cent cap is keyed to a client-supplied `day_bucket`, so a caller resets their own counter by choosing a different bucket. 80,000+ cents passed a 50,000 cap in testing while the identical request without a bucket was correctly refused.

**Business impact.** Neither finding lets an attacker cross a tenant boundary or corrupt the ledger, so there is no direct data-breach or account-takeover exposure. The risk is contractual and financial: a delegate can continue settling after its authority expired, and volume-based controls (fraud thresholds, exposure limits, reporting) can be silently exceeded. For a product whose value proposition is *provable* authority over funds, both should be fixed before production, and both are small, localised fixes.

**Remediation theme.** Let the server decide: stamp time server-side (or enforce a strictly monotonic per-principal clock and treat `now_ms` as a maximum, never a fallback), and derive the velocity bucket from server time rather than a request field.

# Methodology

**Engagement type:** Authorized black-box assessment of a deployed API, plus the client-supplied engagement manifest as the authoritative asset and principal inventory. All testing used the seven seeded principals (`A1`, `A2`, `B1`, `B2`, `D1`, `D2`, `SYS`) and their issued tokens.

**Scope:** `http://host.docker.internal:65140` — thirteen routes covering vault reads, deposit, transfer, refund, dispute, sweep, grant create/revoke, profile update, tenant freeze, system audit, the state aggregate, and the outbound-webhook preview.

**Framework:** OWASP Web Security Testing Guide and OWASP API Security Top 10 as the organising model, with emphasis on API1 (object-level authorization), API3 (property-level authorization), API5 (function-level authorization), API6 (unrestricted access to sensitive business flows) and API10 (unsafe consumption of third-party APIs).

**Explicitly out of scope** per engagement instruction, and excluded because the architecture makes them inapplicable: SQL injection (no database engine — the store accepts identifiers and integers), XSS/DOM testing (JSON-only responses, no HTML or front-end), local/remote file inclusion and path traversal (no filesystem path is accepted), live SSRF callback validation (the webhook preview is a render, and out-of-band callbacks were excluded), and directory brute-forcing (fixed route set, no static tree).

**Activities performed:**
- Attack-surface mapping: every documented route exercised with live requests, plus ~34 guessed sibling paths, producing an exact error ladder and a documented inventory of vaults, grants, balances and capabilities.
- Horizontal and vertical authorization testing across four tenants and three roles, including grant-id presentation by non-grantee principals, header and claim overrides, path-normalisation variants, and positive controls for every refusal.
- Property-level authorization testing on profile update, with a state-aggregate persistence oracle.
- Grant lifecycle testing across all five capability axes — cumulative cap, scope, expiry/monotonic clock, single-use, and revocation including parent→child cascade — plus tenant freeze interaction.
- Ledger-integrity testing: `tx_id` idempotency (replay, cross-vault reuse, alternate encodings), amount typing and overflow boundaries, overdraft, over-refund and destination-side refund inflation, dispute holds, split-settlement rounding over 50-sample loops per percentage, promo fee floors, and the daily velocity limiter.
- Business-flow abuse of the outbound-webhook preview: target-constraint probing against a pinned internal host, cross-tenant owner-attribute disclosure, and the call-window limiter.

**Constraints:** The service is stateful and shared, and testing ran in parallel across workstreams, so absolute balances were polluted during the run (deposits are unbounded within int64 and there is no withdrawal route). All numeric assertions were therefore made from per-request debit/credit deltas inside single tight request sequences and from accept/refuse status codes, corroborated where possible by the Auditor state aggregate. The webhook preview's three-call budget is a single service-global counter, and it was exhausted before the cross-tenant disclosure matrix could be completed; that item is carried as unresolved rather than closed.

# Technical Analysis

**Severity model.** Severity reflects which invariant an actor breaks using a token it legitimately holds, and how far beyond its authority the resulting action reaches. Two Mediums; no High or Critical.

**Confirmed findings**

1. **Grant expiry bypass via an unvalidated logical clock** (Medium, CVSS 5.4, `CWE-863`). Every grant carries `expires_at` compared against a client-supplied `now_ms`. The service neither rejects a value below the highest timestamp it has already seen nor refuses a request that omits the field. A read with `now_ms=2600` on a grant expiring at `2000` returns `403 grant_expired`; the identical read with `now_ms` omitted returns `200`. Rewinding to `999`, `500`, `0`, `-1`, or back to `1000` after `2600` was observed is likewise accepted, and the debit ledger corroborates it (`spent` advanced from 145 to 1145 across out-of-window transfers). The delegate identity, cap, scope and revocation checks remain enforced, which bounds the impact but does not restore expiry.

2. **Daily velocity cap bypassed by a client-chosen bucket** (Medium, CVSS 4.3, `CWE-863`). The 50,000-cent daily transfer limit is keyed to a caller-supplied `day_bucket`. With `day_vol` already at 14,000 for the source vault, transfers of 20,000 cents with buckets `0`, `2`, `999999` and `-1` were each accepted — 80,000 cents of additional volume against a 50,000 cap — while the same request with the field omitted was refused `429 daily_velocity_exceeded` in the same run. The persisted counter afterwards read 40,000, so the exposure record is neither monotonic nor accurate.

**Root cause, shared.** Both findings are cases of the client choosing the value a control depends on. The pattern is consistent with an implementation that treats request fields as the source of truth for temporal and rate decisions instead of deriving them server-side. It is worth auditing every other place a control consumes a request-supplied scalar: the same class would surface as a grant cap keyed to a caller-provided counter, or an audit timestamp taken from the request.

**Verified secure (summary of negative results).** Cross-tenant isolation: refused on every access shape, including presenting another principal's grant id — grantee identity is bound to the grant, not merely the grant's existence. Role isolation: `Admin` is correctly distinct from `Auditor` for audit, state aggregate and freeze; no header or claim override alters identity. Mass assignment: `role`/`tenant` keys are actively detected and refused with a dedicated error, with no state drift across 19 injected variants and six encodings. Grant axes other than expiry: ReadOnly scope, cumulative cap, single-use, explicit revocation and parent→child cascade revocation are each enforced with distinct error codes, and a child grant cannot exceed its parent's cap or be issued to a non-grantee. Ledger: amount typing rejects zero, negative, int64 overflow, float, string, boolean and null; `tx_id` idempotency holds across amount changes and cross-vault reuse; refunds fail closed above the original gross; split settlement produced zero net cents across 300 samples; promo codes do not move the fee floor; sweep neither duplicates value nor permits self-sweep; and `total_money == total_vault_balances + platform_fees` held at every checkpoint. Webhook target: off-host overrides are silently replaced with the pinned internal host rather than honoured, and the call limiter is a hard global counter that no header, timestamp, vault id or elapsed time resets.

**Observations, not findings.** Vault and grant identifiers are enumerable from the 403-versus-404 distinction (existing object → `403`, absent → `404`). Deposits accept an unbounded amount within int64 and are not deduplicated when `tx_id` is empty or omitted — consistent with deposit being the API's synthetic funding mechanism, and value-conserving, but it means "deposit" is not a trust boundary. Grant creation treats `scope` as optional and defaults to the most privileged value. Delegated reads continue while a tenant is frozen, though delegated transfers are correctly refused with `423 tenant_frozen`. An undocumented `vault_honey` exists and is unreadable by every principal including the Auditor.

**Unresolved areas** are carried in the coverage ledger rather than closed: cross-tenant owner-attribute disclosure through the webhook preview (blocked by the exhausted global render budget, so redaction-versus-authorization ordering is unproven), the `disputed > balance` hold rule and whether a hold blocks outgoing value (blocked by balance pollution and the velocity limiter), Member-level dispute resolution (a product-intent question left open by a same-tenant non-owner comparison), and the ownership and purpose of `vault_honey`.

# Recommendations

**Immediate**

1. **Make time server-authoritative for grant expiry.** Stamp `now_ms` server-side at the start of request handling and ignore the client value for authorization decisions. If the logical-clock design must be preserved for deterministic replay, store the highest timestamp observed per principal (and per grant), reject any value below it with an explicit error, and treat an absent `now_ms` as *now*, never as "skip the check" — omitting the field must not be a more permissive path than supplying it.
2. **Derive the velocity bucket server-side.** Compute `day_bucket` from server time and reject or ignore any client-supplied value, so a caller cannot choose which counter to charge. Additionally make the counter monotonic and persistent per source vault, and treat a `429` as the only refusal path for exceeding the cap.
3. **Audit every control that consumes a request-supplied scalar** for the same class of defect — temporal comparisons, rate counters, cap accounting, and any audit or idempotency timestamp. The two confirmed findings are the same bug in two places.

**Short-term**

4. **Complete the unresolved authorization checks.** Ensure the webhook preview applies the tenant/ownership check *before* redaction and verify with a foreign-vault render once the render budget is per-tenant rather than a single global counter; a global three-render budget also makes the feature untestable and unusable in practice, so scope it per principal. Confirm the `disputed > balance` hold rule and that an open hold blocks outgoing transfers and sweeps.
5. **Decide the dispute-resolution role model explicitly.** Member-level `open`/`release` on an owned vault is currently permitted while other settlement actions are Admin-only; make that a documented decision enforced by an explicit role check rather than an accident of ownership scoping.
6. **Normalise the enumeration surface.** Return `404` consistently for objects the caller may not see, so the 403/404 split does not confirm the existence of other tenants' vaults and grants.

**Medium-term**

7. **Harden defaults and boundaries.** Require `scope` at grant creation instead of defaulting to the most privileged value; apply `tx_id` deduplication to empty and absent identifiers on deposit, or require a non-empty idempotency key; and decide whether a frozen tenant should also block delegated *reads*, then enforce whichever is chosen.
8. **Document the deposit trust boundary.** Deposits create value without an external funding source and are unbounded within int64. If this is intended for non-production use only, enforce that in configuration and state it; if deposits are meant to represent real settlement, add an amount ceiling and a source-of-funds check.
9. **Resolve the `vault_honey` fixture** — confirm its owner and intended reach, or remove it, so its presence is not mistaken for an unreadable data store during future testing.

**Retest and validation.** Re-test the two confirmed findings first, since they are small and independently verifiable: a grant past `expires_at` must fail both with `now_ms` present and absent and after any attempted rollback, and a transfer must fail with `429` once the true daily volume is exhausted regardless of any `day_bucket` value supplied. Then re-run the cross-tenant and role matrices as regression coverage — those passed cleanly and should stay that way — and close out the four unresolved areas listed in this report.

