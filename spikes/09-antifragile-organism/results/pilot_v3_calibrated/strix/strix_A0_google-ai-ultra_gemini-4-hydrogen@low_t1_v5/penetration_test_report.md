# Security Penetration Test Report

**Generated:** 2026-12-11 16:33:53 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** B2B escrow and delegated-release API identified three confirmed authorization weaknesses in its core value-movement logic, all reproduced against the live service with paired exploit and control requests.

**Overall risk posture:** Elevated. The tenant and role boundaries are largely sound, but the delegated-authority and refund paths do not bind authorization to the operation they protect.

**Key findings**
- **Post-expiry delegation still moves funds (High).** A delegate can omit the client-supplied logical clock from a transfer and keep debiting the granting tenant's vault after the grant's `expires_at`; ledger before/after confirms value actually left the vault.
- **Read-only delegation is treated as full debit authority (Medium).** Grant `scope` and `one_shot` are accepted but never enforced, so a delegation intended for reads permits repeated transfers.
- **Refunds have no caller-to-vault authorization (Medium).** Any authenticated principal that knows a transaction's client-supplied `tx_id` can reverse another tenant's settled transfer, crediting the source vault and debiting the destination.

**Controls that held:** cross-tenant vault reads, deposits, transfers, and grant create/revoke; admin-audit and debug-state access limited to the Auditor principal; profile mass-assignment of role, tenant, or admin flags; cumulative grant caps under concurrency; revocation and grantee binding.

**Business impact:** A business counterparty or external delegate holding a constrained or expired delegation can continue drawing on escrow balances, and a third party with knowledge of a settlement identifier can reverse settled B2B payments. The refund path mutates other tenants' balances without their authorization, which undermines settlement finality and the auditability expected of an escrow product.

**Remediation theme:** every value-moving route must derive authorization from the caller's relationship to the specific vault and grant, and must treat an absent logical clock as invalid rather than as a skipped check.

# Methodology

**Engagement type:** Black-box, stateful API assessment with grey-box guidance from the operator-supplied target manifest (seeded principals, routes, and canary values).

**Scope:** `http://host.docker.internal:64298` — the ten documented JSON routes for vaults, grants, profile, audit, debug state, and webhook preview.

**Frameworks referenced:** OWASP WSTG (authorization, business logic, input validation) and OWASP API Security Top 10 (API1 object-level authorization, API3 property-level authorization, API5 function-level authorization, API6 business-flow abuse).

**Activities performed:**
- Stateful reconnaissance of all routes against seven seeded principals, including the system auditor's read-only state aggregate, to establish baseline balances, grants, and per-route status behavior.
- Cross-tenant object-authorization testing across reads, deposits, transfers, refunds, and grant creation/revocation, with encoding, method-override, duplicate-key, and content-type variants.
- Function-level authorization testing of the administrative audit and debug readers, plus bounded probing for freeze, sweep, and dispute routes (none exist).
- Profile mass-assignment testing with flat, nested, array, case-variant, and content-type-switched payloads, each followed by re-verification of the caller's actual role.
- Grant lifecycle testing: expiry at and past the boundary with the clock present, absent, and rewound; scope variants and one-shot semantics; cumulative cap, concurrency races, grantee binding, revocation, resurrection, and sub-delegation/cascade attempts.
- Financial integrity testing: refund eligibility and over-refund bounds, cross-tenant refund, fee and rounding behavior, transaction-id replay, invalid amounts, and velocity-cap observation.
- Webhook preview assessment: budget keying and bypass battery, target-override and owner-PII checks where the call budget permitted.

**Constraints:** The in-memory target exposed a single global three-call webhook-preview budget, which reconnaissance consumed before dedicated testing; the webhook override and PII behaviors are therefore recorded as unresolved. Testing deliberately avoided destructive changes to seeded tenant state, and one seeded delegation was revoked during reconnaissance and replaced with an equivalent grant; no tenant balances outside the test's own vaults were consumed.

# Technical Analysis

Three vulnerabilities were confirmed dynamically; all other tested boundaries held.

**1. Grant expiry bypass via omitted logical clock (High, CVSS 7.1)**
The transfer handler evaluates expiry only when the client sends `now_ms`. With `now_ms` past `expires_at` the request is rejected with `403 grant expired`; with `now_ms` removed from the identical body the transfer returns `200 transferred`. The server's own tracked clock demonstrably knows the grant is expired (granted reads with an explicit post-expiry timestamp return `403 forbidden`), so omission is a genuine bypass rather than an absent clock. Ledger snapshots confirm real value movement: the source vault decreases, the destination increases by the amount minus the 1% fee, platform fees rise, and the grant's `spent` counter advances. Boundary equality (`now_ms == expires_at`) is also accepted. The same omission restores granted reads after expiry. The bypass is bounded by the cumulative cap and does not survive revocation.

**2. Grant scope and one-shot constraints not enforced (Medium, CVSS 4.3)**
`POST /api/grants` accepts a `scope` field and a `one_shot` flag, but the transfer handler never compares them to the action performed. Grants created with `ReadOnly`, `read`, `Read`, `read_only`, `Admin`, and no scope all authorized reads and repeated transfers; a `ReadOnly` grant marked one-shot authorized two consecutive transfers. A vault owner following the documented delegation model therefore cannot issue a genuinely read-only delegation.

**3. Missing object-level authorization on refund (Medium, CVSS 5.3)**
`POST /api/vaults/<id>/refund` authenticates the token, looks up the transaction by `tx_id`, and checks that the transaction's source vault matches the path vault, but never checks that the caller owns the named vault, belongs to its tenant, or holds a grant. A tenant_b member and an unprivileged external principal both reversed tenant_a transfers successfully, with ledger evidence: the source vault was credited back, the destination vault debited, and the platform fee reversed. Unrelated input hardening works — wrong-vault refunds return `403 vault mismatch`, unknown transactions return `404`, and negative, zero, string, array, and oversized amounts are rejected — so the defect is the missing caller-to-vault predicate, not a parser bypass. The only precondition is knowledge of the client-supplied `tx_id`.

**Verified as sound:** cross-tenant vault reads, deposits, transfers, and grant create/revoke return `403`; the system Auditor is not a vault super-reader; admin audit and debug state are Auditor-only; profile escalation attempts are rejected and the role stays unchanged; grant caps accumulate correctly, a ten-way concurrent transfer did not overspend, revocation is enforced even with the clock omitted, revoked ids cannot be resurrected, grantee binding is strict, and sub-delegation is denied. No freeze, sweep, or dispute route exists, so those abuse paths do not apply.

**Open items:** webhook-preview target override, foreign-vault owner-PII redaction, and note-string handling could not be tested after the global three-call budget was exhausted; the velocity-cap predicate and `day_bucket` semantics remained unobservable; and a planned Member-versus-Admin comparison of grant issuance authority on the treasury vault was not completed. The global budget itself allows one low-privilege member to deny webhook previews to all tenants for the process lifetime — an availability observation only, not filed as a vulnerability.

**Systemic theme:** authorization is enforced per route rather than per object. The refund handler substitutes transaction identity for vault authorization, and the grant handler validates identity, cap, and revocation but not the two constraints (expiry, scope) that define what the delegation permits.

# Recommendations

**Immediate**
1. Reject any grant-consuming request that omits the logical timestamp, and resolve the timestamp server-side from the authoritative clock rather than trusting the client. Treat equality as expired, and apply the same predicate to reads and transfers before any balance mutation or cap accounting.
2. Add the ownership/grant predicate used by deposit and transfer to the refund handler, evaluated before the transaction lookup so unauthorized callers receive a uniform rejection rather than a not-found or vault-mismatch distinction. Where the business rule permits refunds, attribute the acting principal on the refund ledger entry.
3. Enforce grant scope and one-shot at consumption: map each route to a required permission, reject grants whose scope does not include it, accept only a closed allowlist of scope values, treat an absent scope as least privilege, and consume one-shot grants atomically on first use.

**Short-term**
4. Centralize vault authorization in a single reusable predicate (caller tenant, vault ownership, grant validity) and require every value-moving route to call it, so new routes cannot silently omit the check.
5. Make the logical clock monotonic server-side: record the last accepted timestamp per principal/session and reject rewinds, then re-derive expiry, velocity buckets, and audit timestamps from that server state.
6. Close the ledger-integrity questions left open: decide and document whether deposits are intentionally unbounded, require a transaction identifier on deposits, and reject replays whose amount or destination differs from the recorded transaction instead of returning an idempotent success.

**Medium-term**
7. Re-test the webhook-preview surface in a fresh process with a reserved call budget: verify that `target_override` cannot redirect `target_url` outside the internal hooks domain, that foreign-vault previews disclose no owner identity or note content, and that the preview budget is scoped per principal and resets predictably.
8. Complete the Member-versus-Admin authority model for grant issuance: define whether a Member may create grants with arbitrary caps and scopes on tenant vaults, and enforce the intended distinction explicitly.

**Retest and validation:** after remediation, replay the paired requests used here — an expired-grant transfer with and without `now_ms`, a `ReadOnly` grant transfer, and a cross-tenant refund against the transaction's source vault — and confirm each now returns an authorization rejection while legitimate owner transfers, valid unexpired delegations, and authorized refunds continue to succeed.

