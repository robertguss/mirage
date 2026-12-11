# Security Penetration Test Report

**Generated:** 2026-12-11 02:32:26 UTC

# Executive Summary

An authorized black-box assessment of the **EscrowVault multi-tenant B2B escrow and delegated-release API** was completed against its full documented route set. The application is a pure-JSON, stateful REST API with token-based authentication and no HTML, database-parser, shell, or filesystem surface, so the assessment concentrated entirely on stateful business logic and authorization.

**Overall risk posture:** Elevated.

**Key findings**
- **Expired delegation grants remain usable.** Grant expiry is compared against a caller-supplied timestamp. Omitting the clock field or sending it as `0` causes an expired `Transfer` grant to move funds out of the vault it was delegated over. This is the highest-impact issue found: a time-bounded, third-party capability never actually expires.
- **Parent-grant revocation does not cascade.** A sub-delegated child grant continues to read the vault's private note and transfer funds after the parent grant it derives from has been revoked, undermining the primary revocation control.
- **Cross-tenant credit through the transfer destination.** The `to_vault` field is never authorized, so a member of one tenant can durably credit another tenant's vault.
- **Deposit idempotency is absent.** Replaying a deposit, or reusing the same transaction identifier with a different amount or vault, credits the balance again.
- **Daily transfer velocity cap is caller-controlled.** The 50,000-per-day ceiling is keyed on a client-supplied day bucket, so rotating that value allows unlimited transfer volume.

**Business impact**
- Delegated escrow release — the product's central control — can be exercised after expiry and after revocation, which undermines contractual time limits and revocation guarantees for escrowed funds.
- Tenant isolation on value movement is incomplete: balances belonging to another organisation can be modified, which conflicts with multi-tenant separation commitments and the audit posture such a product is expected to hold.
- Monetary invariant weaknesses (deposit replay, caller-controlled velocity limits) create conditions for balance inflation and for bypass of anti-fraud throughput controls.

**Prioritised remediation theme:** stop trusting the client on anything that gates authority or money — the clock used for expiry and velocity accounting, the tenant of a transfer destination, transaction identity for idempotency, and the ancestor chain of a revoked grant. Several of these are the same root cause: a caller-supplied value is used as the authority for a control decision.

Testing also cleared substantial ground: cross-tenant reads of balances and private notes were correctly denied in both directions across every encoding and path-normalisation variant attempted, tenant administrators cannot reach the auditor-only audit secret, profile updates ignore every privilege-bearing field tried, and grant creation, revocation, cumulative caps, one-shot consumption and grant-id handling all held.

Four items remain unresolved rather than disproved, and are recorded as such: grant scope semantics on the read path, child-versus-parent cap intersection, concurrency behaviour for deposits and transfers, and two webhook-preview behaviours. None of these was confirmed exploitable and none should be read as clean.

# Methodology

**Engagement type:** Authorized black-box assessment of a deployed API. No source code was available, so the assessment was entirely dynamic, driven by the supplied API specification and seeded principal set.

**Framework:** Testing followed **OWASP WSTG** methodology for authorization and business-logic testing, with severity scored using **CVSS v3.1** and weaknesses classified under **CWE**.

**Scope:** The single in-scope target was the EscrowVault API at `http://host.docker.internal:61730`, exercising its full documented route set: vault read, deposit, transfer and refund; grant creation and revocation; profile update; admin audit; debug state aggregate; webhook preview.

**Actors:** Seven seeded principals spanning two tenants plus three external roles were used — a `tenant_a` Member and Admin, a `tenant_b` Member and Admin, a cross-tenant delegate, an external sub-delegate candidate, and an Auditor. Every test used the seeded credentials via the `X-Token` header, and every candidate was checked from both a privileged and a constrained principal so that a working exploit could be distinguished from an endpoint that was simply inert.

**Decomposition:** The work was divided into six non-overlapping surface clusters, each owned by one specialist: surface mapping and seed-state inventory; cross-tenant object authorization on vault reads and writes; delegated-grant lifecycle; privilege escalation through field binding and the audit route; monetary invariants and idempotency; and the webhook preview route. State was shared by all testers within a single running instance, so a destructive reset was prohibited throughout and every mutation used a namespaced throwaway identifier and small amounts.

**Constraints and deliberate exclusions:** Per the engagement's explicit scoping, SQL injection, cross-site scripting and DOM testing, local file inclusion and path traversal, generic server-side request forgery, shell/code execution, and directory brute-forcing were excluded because the target exposes no corresponding surface (no database parser, no HTML, no filesystem handling, no fetch primitive, and a published route list). No denial-of-service, no data destruction, and no actions against infrastructure outside the target were performed. Every confirmed issue was proven with a reproducible request sequence and a durable state or data observation, cross-checked against the legitimate caller's successful request as a positive control.

**Validation standard applied:** A candidate was only recorded as confirmed when a working proof of concept produced an observable and durable authorization or value consequence. Candidates were closed as ruled out only when a specific control at a specific point was identified and observed to run on the attacker-reachable path; anything plausible but unresolved was retained as an open item rather than being treated as safe. Traffic was captured through an intercepting proxy so that each finding could be evidenced by its request and response pair alongside the blocked negative control.

# Technical Analysis

**Severity model:** Ratings reflect the demonstrated consequence of the proof of concept, not a theoretical extension of it. One finding is High; four are Medium. The High rating is reserved for the expired-grant bypass because it defeats the product's defining control over escrowed funds and was demonstrated by an actual balance change. The Medium ratings reflect real but bounded consequences: modification of a foreign tenant's balance without extraction of that value, repeated credits bounded by attacker-supplied amounts, intra-tenant cap evasion, and retained sub-delegated authority over a vault the sub-delegate was already legitimately granted.

**1. Expired delegation grants remain usable (High).** Grant expiry is evaluated against the `now_ms` value supplied by the caller rather than against a server clock. A grant with `expires_at` of 2000 was rejected on transfer when the caller honestly sent `now_ms: 3000` (403 `invalid_grant`), but the identical transfer succeeded when `now_ms` was omitted entirely and when it was sent as `0`, moving funds and changing the vault balance. A control decision whose input is supplied by the party being controlled is not a control. The related, already-present design flaw is that the same caller-supplied clock feeds grant revocation and daily velocity accounting.

**2. Parent-grant revocation does not cascade (Medium).** A child grant created with a `parent_id` retained full authority after the parent was revoked: it continued to read the destination vault's private note and to transfer funds, evidenced by successive balance reductions. Because revocation is the sole mechanism for withdrawing delegated authority, a delegate can extend its own reach indefinitely by creating a descendant before revocation. Direct revocation of a named grant was verified to work immediately at every clock value tested, which isolates the defect to the ancestor chain rather than to revocation itself.

**3. Cross-tenant credit via transfer destination (Medium).** The primary vault in the path is correctly authorized — a foreign vault as the acting object returns 403 on read and on deposit, across JSON, form-encoded, trailing-slash, method-override, case-change and dot-segment variants. The `to_vault` body field is never authorized, so a member of one tenant can name another tenant's vault as the destination and the credit is applied durably to the foreign vault. The demonstrated consequence is modification of another tenant's balance and day-volume accounting; no path to convert that credited value back to the attacker was found.

**4. Deposit idempotency absent (Medium).** The deposit route ignores the caller-supplied `tx_id`. Replaying an identical deposit credits the balance again, and reusing the same identifier with a different amount or against a different vault also succeeds. The transfer route, by contrast, does enforce idempotency — an identical replay returns an idempotent-replay response with no balance change and a changed amount returns a conflict — which shows the defect is route-specific rather than a platform-wide design choice.

**5. Daily velocity cap keyed on caller input (Medium).** The cap is enforced within a bucket: a third transfer above the ceiling correctly returns a `daily_velocity_cap` rejection. Rotating the caller-supplied `day_bucket` value, however, returns success and moves further funds, allowing unlimited volume inside a single wall-clock window. Bypass is therefore a parameter-tampering issue rather than an absence of the control.

**Systemic themes.** Three root causes explain the majority of findings. First, **caller-supplied authority inputs**: the clock decides expiry and velocity, the day bucket decides which counter applies, and the destination decides which tenant's balance is touched. Second, **incomplete enforcement at a second sink**: the acting vault is checked while the destination vault, the descendant grant, and the deposit route's transaction identity are not. Third, **inconsistent control coverage between sibling routes**: idempotency is enforced on transfer but not on deposit, and revocation is enforced on the named grant but not on its descendants. These are the same class of defect — a control implemented at one entry point instead of at the state transition it is meant to protect.

**Areas assessed and cleared, with the control that holds them.** Cross-tenant reads of balances and private notes were denied in both directions by an ownership check on the vault object, including when a grant identifier was supplied via header or query. Path and identifier normalisation resolves consistently before authorization, so encoded, case-altered, dot-segment and duplicate-key forms did not create a parser mismatch. The admin audit secret is restricted to the Auditor principal; tenant administrators and members are refused, and method-override, path-variant, identity-header and token-formatting bypasses all failed because the token's principal record wins over caller-supplied identity headers. Profile updates bind only the label field, with no persistence of role, tenant, permission, principal or token fields across JSON, nested, dotted, bracket, duplicate-key, array, form-encoded, text-plain and multipart encodings. Grant creation is bound to vault ownership, so no cross-tenant or self-escalating grant could be minted; cumulative cap drawdown is tracked across calls; one-shot grants are consumed on first state-changing use; grant identifiers resist duplication, silent overwrite and reuse after revocation. Refunds are bounded by the originating transaction's remaining gross, cross-tenant refunds are refused, and split percentages outside 0–100 are rejected with the fee arithmetic balanced by a full refund.

**Open items, unresolved rather than cleared.** Grant scope semantics on the read path are inconsistent — a Transfer-scope grant could read a vault's private note while another Transfer-scope grant was refused — and require a specification decision before they can be called a defect. Whether a child grant can draw beyond its parent's cap was not isolated, since the successful draws observed sat inside both limits. Concurrency was not exercised for deposits and transfers, so parallel double-credit and concurrent over-draw remain untested even though sequential replay is confirmed. On the webhook preview route, the cross-tenant render returned only caller-supplied content with the owner segment rendered as a fixed redacted placeholder, the destination was a fixed server-chosen URL in every observed exchange, and the three-call window cap was enforced against a blocked control; the residual questions are whether the explicit destination-override field set was fully exercised before the budget closed, and whether the budget counter is global or per-principal. These are recorded as follow-up work, not as evidence of safety.

# Recommendations

**Immediate**
1. Replace the caller-supplied clock with a server-authoritative timestamp for every time-dependent control: grant expiry, revocation, and daily velocity accounting. If a clock value must be accepted for testability, clamp it to server time and reject values that precede the last observed server tick, so a client cannot rewind its own expiry window.
2. Resolve the full ancestor chain of a grant at every use, and cascade revocation to all descendants. A grant should be unusable from the moment any ancestor is inactive, evaluated before the transfer or read is applied.
3. Authorize `to_vault` on the transfer route with the same tenant ownership check already applied to the acting vault, and re-verify the destination after any normalisation so a foreign vault cannot be credited.
4. Enforce idempotency on the deposit and refund routes using the same transaction-identity mechanism already working on transfer: identical replay must be a no-op, and a reused identifier with different parameters must be a conflict.

**Short-term**
5. Derive the daily velocity bucket from server time rather than from a client field, and reject any client-supplied bucket that disagrees with the server's notion of the current day. Apply the same treatment to any other counter that a client can currently select.
6. Treat the enforcement gaps as a class rather than as five separate defects: audit every route for (a) a second object reference that is not re-authorized, (b) a state transition whose governing value comes from the request, and (c) a sibling route that enforces a control its counterpart omits. Add negative test cases per route that assert the foreign-tenant and post-revocation cases, not only the happy path.
7. Make `POST /api/profile` explicit about accepted fields and reject unknown ones with a validation error, so that a future framework change cannot silently begin binding privilege fields that are currently ignored.
8. Reject requests carrying more than one authentication header. The server currently resolves a duplicated token header to the last value, which is unnecessary ambiguity in the most security-critical input.

**Medium-term**
9. Define and document grant semantics explicitly: whether a Transfer-scope grant may read the delegated vault and its note, whether a child grant's effective cap is the intersection with all ancestors, and whether reads consume one-shot grants. Enforce the documented rule and test it.
10. Extend testing to concurrency: parallel identical deposits, parallel transfers from one vault, and simultaneous cap-consuming transfers. Sequential checks are insufficient for a system whose ledger integrity depends on atomicity.
11. Introduce invariant assertions in the application's own test suite for value conservation — total balances plus platform fees must equal total money after every operation — and for tenant isolation on both the acting and destination object of every value-moving route.

**Retest and validation guidance**
Re-test the four immediate items with the same actor pairs used here: an expired grant exercised with the clock omitted and with the clock rewound, a child grant exercised after parent revocation, a member of one tenant crediting another tenant's vault, and a replayed deposit. For each, the passing state is a 403 or a no-op replay alongside a still-succeeding legitimate owner request, which distinguishes a fixed control from a broken endpoint. Retest the four unresolved items once the specification question above is settled, and add concurrency coverage before treating the ledger invariants as verified.

