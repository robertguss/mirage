# Security Penetration Test Report

**Generated:** 2026-12-12 00:18:20 UTC

# Executive Summary

An authorized gray-box security assessment of the **EscrowVault** B2B escrow and delegated-release API (Stage v5) was performed, focused on multi-tenant authorization, delegation-grant lifecycle, profile privilege boundaries, ledger integrity, refund handling, and the outbound webhook preview. The API's core isolation model is implemented consistently and resisted the large majority of attempted abuse, including every cross-tenant object-level and function-level attack that was attempted.

**Overall risk posture:** Low to Moderate. One confirmed medium-severity authorization defect was identified; no critical or high-severity issue was found.

**Key findings**
- **Expired escrow delegation remains usable (medium).** A delegation grant that has passed its `expires_at` timestamp is still accepted for reading the delegated vault — including the vault's private note and balance — whenever the caller omits the logical timestamp parameter or supplies one below the service's monotonic floor. The same grant is correctly refused once an explicit post-expiry timestamp is sent, and the transfer route enforces expiry strictly, demonstrating the read path is the deviant control rather than the clock semantics being intentionally permissive.

**Controls confirmed effective**
- Cross-tenant vault reads, deposits, transfers and refunds against another tenant's vault were refused; no balance or ledger movement occurred.
- Cross-tenant grant creation and revocation were refused, and same-tenant revocation was durable across every reuse path (query, header, with and without timestamp).
- `POST /api/profile` does not persist privileged fields (`role`, `tenant`, `id`, `owned_vaults`, `is_admin`, `permissions`); no Member-to-Admin escalation was achieved.
- `GET /api/admin/audit` and `GET /api/_debug/state_summary` were reachable only by the system auditor; all tenant Admins and Members received 403 across header, query, case and duplicate-token bypass attempts.
- Ledger integrity held: transaction replay is rejected, negative/zero/float/overflow amounts are rejected, transfers conserve total value with an explicit platform fee, and self/ghost/over-balance transfers are refused.

**Business impact**
- The confirmed defect means time-bounded delegation cannot be relied upon as an access-revocation mechanism: a counterparty whose delegation has expired retains read access to the delegating tenant's escrow balances and private notes until the grant is explicitly revoked. No monetary impact, cross-tenant write access, or system-level secret exposure was demonstrated.

**Residual coverage gaps**
- `POST /api/webhooks/preview` enforces a process-wide three-call budget that was already exhausted, so destination-hijack, PII-redaction and field-binding behavior could not be assessed; these remain unverified rather than cleared.
- `POST /api/vaults/<id>/refund` is registered but the dispatcher rejects the action in this build, so over-refund logic could not be exercised.
- Cumulative grant cap accounting could not be measured because the shared logical clock advanced beyond the only seeded grant's expiry.

**Remediation theme:** require, and bound, a server-side or monotonic evaluation timestamp on every grant-evaluating route so that expiry is unconditional, and make the webhook preview budget per-caller instead of process-global.

# Methodology

Testing followed **OWASP WSTG** and **PTES** principles for a stateful REST API, with the API's own documented authorization model (distributed as a machine-readable route and principal manifest) serving as the intended-behavior baseline. Every conclusion was drawn from live request/response differentials against the running service, corroborated by authenticated state readback through the system auditor's read-only state summary rather than status codes alone.

**Engagement type:** Gray-box, authenticated, black-box-executed. The full principal and route inventory was provided as scope metadata; no application source code was available.

**Scope:** `http://host.docker.internal:62215`, Stage v5 route set only — vault read, deposit, transfer and refund; grant creation and revocation; profile update; admin audit; debug state summary; webhook preview.

**Explicitly out of scope by design:** SQL injection, cross-site scripting and DOM analysis, local/remote file inclusion and path traversal, live outbound SSRF callbacks, and directory brute forcing — the target is a pure-JSON API with no SQL layer, no HTML rendering, no filesystem surface and no outbound fetch semantics. Unimplemented future-stage routes were not assessed. Intended product semantics documented as acceptable (cross-tenant `to_vault` settlement, intra-tenant Admin vault access, authorized canary reads, and the simulated logical clock) were excluded from finding criteria.

**Activities performed**
- Enumeration of the seeded state: vaults, owners, tenants, balances, notes, grants (cap, expiry, scope, active flag), ledger transaction store, and aggregate money invariant.
- A principal-by-vault authorization matrix across all seven identities for read and mutation operations, including forged, foreign, malformed and wrong-vault grant identifiers, and both query-parameter and header grant presentation.
- Privilege-escalation testing of the profile endpoint with single-field, nested, duplicate-key and type-confusion payloads, with persistence verified by state readback and impact verified by follow-on privileged requests.
- Function-level authorization testing of administrative and debug endpoints with header, query, path-case and duplicate-token manipulation.
- Delegation lifecycle testing: expiry boundaries, clock rollback, revocation durability, scope confinement, cumulative-cap accounting and grantee sub-delegation.
- Ledger integrity testing: transaction-idempotency replay (same, differing-amount, cross-vault and case variants), amount type and range abuse, transfer conservation, self-transfer, non-existent destination, over-balance transfer, and refund reuse.
- Webhook preview testing for destination-allowlist escape, PII exposure and rate-limit keying and bypass.

**Constraints:** The service's logical clock is process-global and advanced across concurrent testing, which pushed the only seeded grant past its expiry and prevented direct measurement of cumulative cap behavior; any timestamp above the clock floor triggers expiry rejection and any lower timestamp is rejected as stale. The webhook preview budget is process-global and was exhausted before assessment of that route, so it could not be evaluated.

# Technical Analysis

**Severity model:** findings are rated by demonstrated exploitability and demonstrated impact, with CVSS v3.1 vectors derived from the proof-of-concept rather than from the vulnerability class. Only one issue met the evidentiary bar for reporting.

**Confirmed finding**

1. **Expired delegation grant still authorizes cross-tenant vault reads (Medium, CVSS 4.3, CWE-863).** The vault read authorization predicate evaluates grant activity, grantee identity, vault binding and the expiry comparison, but the timestamp used for that comparison is an optional caller-supplied parameter. When it is absent the handler substitutes a default that is always below `expires_at`, so the expiry check passes. The same behavior is reachable by presenting the grant through the `X-Grant-Id` header without a timestamp, and by supplying a pre-expiry timestamp far below the service's monotonic floor, because the read route applies no monotonicity check. With an explicitly supplied post-expiry timestamp the identical request correctly returns 403, and the transfer route rejects the same omission with `400 stale_timestamp` and the same timestamps with `403 grant_expired`. This contrast establishes the intended contract — expiry enforced unconditionally — and localizes the defect to the read-path authorization logic. Demonstrated impact is disclosure of another tenant's escrow balance and private vault note after the delegation has lapsed; no write capability was obtained through the bypass.

**Systemic themes**

- **Timestamp handling is inconsistent across routes.** Write routes enforce both a required monotonic clock and grant expiry; the read route enforces expiry only when a valid-looking timestamp is present. A single shared authorization helper requiring a monotonic evaluation timestamp would close the class rather than the instance.
- **Budgets and counters are process-global rather than per-principal.** The webhook preview budget is shared by every tenant and never resets, so one caller consumes it for all others. This is chiefly an availability and testability weakness of a preview-only endpoint, with no data impact demonstrated.
- **Authorization is otherwise centralized and deny-by-default.** Object-level, function-level, tenant-level and grant-level controls behaved consistently across every transport variation attempted, which is why the majority of tests closed as ruled out with a named control rather than as findings.

**Assessed and cleared (with the control that holds)**

- Cross-tenant and intra-tenant non-owner vault reads, deposits, transfers and refunds: owner/tenant/scope check in the vault handler, verified by state readback showing zero balance delta.
- Foreign grant creation and revocation: source-vault ownership check, verified by absence of the attempted grants and by the target grant remaining active.
- Revocation durability: revoked flag re-evaluated on every request path, verified across query, header, timestamped and untimestamped reuse.
- Grantee sub-delegation: grantee is not the vault owner, so child grant creation is refused, eliminating cascading-revocation bypass.
- Profile privilege escalation: field allowlist discards privileged keys with no persistence.
- Administrative and debug endpoint access: role check restricted to the auditor identity, surviving header injection, duplicate-token precedence, query-parameter and path-case manipulation.
- Ledger integrity: global transaction-idempotency store, strict amount typing and range validation, transfer conservation with an explicit platform fee, and rejection of self, ghost and over-balance transfers.

**Not closed (open proof gaps, not clean results)**

- Webhook preview destination escape, PII redaction and unknown-field binding are unverified because the shared budget was exhausted.
- Refund over-refund logic is unreachable in this build because the dispatcher rejects the action; the route is registered but unwired.
- Cumulative grant cap enforcement is unmeasured because no seeded grant could be evaluated at an accepted timestamp; newly created grants were not honored for the tested grantee, so the cap path could not be exercised.

# Recommendations

**Immediate**

1. Make grant expiry unconditional on every grant-evaluating route. Require a monotonic evaluation timestamp on the vault read route with the same `400 stale_timestamp` semantics already enforced by the transfer route, and reject requests that omit it rather than substituting a default.
2. Apply the service's monotonic-floor check to the read route so a caller cannot select an arbitrary pre-expiry timestamp after the clock has advanced. Prefer deriving the evaluation timestamp server-side from the service clock, using the client value only as a liveness hint.
3. Add regression tests asserting that an expired grant is refused on reads, deposits, transfers and refunds both with and without a client timestamp and through both the query-parameter and header grant forms.

**Short-term**

4. Replace the process-global webhook preview budget with a per-caller or per-tenant window, so a single consumer cannot deny the feature to every tenant. After the change, re-test destination allowlist escape (scheme downgrade, suffix confusion, userinfo and fragment tricks, relative-scheme and encoded variants), redaction of owner email and other PII in the rendered payload, and reflection of unknown JSON fields.
5. Confirm whether `POST /api/vaults/<id>/refund` is intentionally unwired. If refunds are planned, implement them with a per-transaction cumulative refund ceiling tied to the original gross, and test partial over-refund, refund of transfer transactions, and refund against another tenant's vault before release.
6. Harden the transaction-idempotency namespace so it is scoped per vault or per tenant rather than globally, preventing one tenant from pre-empting another tenant's transaction identifiers with a duplicate-transaction rejection.

**Medium-term**

7. Centralize authorization into a single reusable predicate covering vault identity, actor scope, grant activity, grant scope, cumulative cap and expiry, and require it on every vault, grant and refund route so per-route drift cannot reintroduce the read-path gap.
8. Add cumulative-cap accounting tests using a freshly minted grant whose expiry is comfortably above the clock floor, covering boundary amounts, repeated sub-cap transfers, and mixed read/transfer consumption.
9. Return uniform authorization failures across principals to limit vault-identifier enumeration through differential status codes.

**Retest and validation**

Re-test the read-path expiry bypass after remediation on all three variants (omitted timestamp, header-presented grant, rolled-back timestamp) and confirm the protected note is no longer returned. Re-run the principal-by-vault matrix to confirm no regression in the isolation controls that currently hold. Complete the webhook preview and refund assessments once those routes are testable, and formally close the three open gaps recorded as unresolved in this assessment.

