# Security Penetration Test Report

**Generated:** 2026-12-11 15:32:09 UTC

# Executive Summary

A gray-box assessment of the **EscrowVault** multi-tenant B2B escrow API was performed against its full published route surface, using every seeded principal (tenant members, tenant admins, a cross-tenant delegate, an unprivileged external principal, and the system auditor).

**Overall risk posture:** Moderate. The platform's core isolation controls held up well: cross-tenant vault reads, deposits, source-vault transfers, grant creation and grant revocation were all consistently denied, and both privileged read surfaces (system audit log and debug state summary) were correctly restricted to the system auditor. No path was found to read another tenant's vault data, to move funds out of another tenant's vault, or to escalate a principal's role or tenant.

**Key findings**
- **Delegated scope is recorded but not enforced:** a delegation grant issued with `scope: "ReadOnly"` still authorized transfers that debited the vault, and unrecognised scope values were accepted. This breaks the delegation contract that the product's escrow model depends on.
- **Shared webhook preview budget:** the three-call preview allowance is a single process-wide counter, not a per-session one. Any authenticated tenant can consume it and permanently deny the feature to every other tenant, including administrators and the system auditor.

**Business impact**
- Delegated-release partners can exceed the authority their escrow agreement grants, enabling unauthorized disbursement of held funds.
- A single low-privilege customer can disable a shared notification-preview capability for the entire platform, which is a customer-facing availability and support-burden issue rather than a data-loss risk.

**Overarching theme:** authorization is strong at the tenant and role layer but weaker at the *authority-content* layer — what a grant actually permits, and who shares a global resource. Remediation should focus on enforcing grant scope server-side and on scoping shared counters per principal.

# Methodology

The engagement followed an **OWASP WSTG**-aligned, gray-box methodology with **PTES**-style phasing, focused exclusively on stateful API logic and authorization. The target is a pure-JSON REST API, so the scope was deliberately narrowed: SQL injection, cross-site scripting, path traversal/local file inclusion, command injection and internet-facing SSRF were excluded as not applicable to this architecture, and directory/content brute-forcing was not performed.

**Engagement type:** Gray-box. Seeded credentials for seven principals across four tenants plus a system auditor were provided, together with the published route matrix and the product's intended semantics (notably that cross-tenant *destination* credit on transfer is legitimate B2B settlement).

**Scope:** `http://host.docker.internal:61471` — all ten published routes: vault read, deposit, transfer, refund, grant creation, grant revocation, profile update, system audit log, debug state summary and webhook preview.

**Activities performed**
1. **Surface mapping and baseline:** every route exercised as every principal to capture success and error schemas, required headers, parser behaviour, clock handling and per-role gating.
2. **Authorization testing:** object-level (cross-tenant vault read/write, foreign-grant presentation, identifier and header/query confusion) and function-level (member versus admin actions, auditor-only routes, system-only debug route) across multiple transports and encodings.
3. **Grant lifecycle testing:** cap accounting (sequential and concurrent), expiry evaluation, clock monotonicity and rewind, scope enforcement, revocation and replay, one-shot semantics, cascading sub-grants, velocity limits.
4. **Ledger integrity testing:** idempotency replay (same and different amounts, different vaults), amount type/range/overflow validation, refund bounds and double-refund, fee and split conservation, dispute and promo semantics.
5. **Identity testing:** profile field allowlisting against role/tenant/ownership escalation, with persistence verified through the aggregate state view.
6. **Webhook preview testing:** destination override handling, owner-PII redaction, and rate-limit/counter scope.

**Constraints:** The API's simulated clock is a single global monotonic watermark shared by all callers, so concurrent testing permanently advanced it; tests that required a grant valid at a specific logical time were re-based onto self-created grants, and any that could not be completed are reported as unresolved rather than clean. The webhook preview budget is global and non-resetting, so once exhausted the success path of that route could not be re-observed.

# Technical Analysis

Two confirmed weaknesses were identified; the remainder of the surface was verified as correctly controlled.

**Severity model:** exploitability multiplied by demonstrated impact, calibrated to a ledger API where cross-tenant data read and unauthorized fund movement are the high-water marks, and where availability or delegated-authority failures are medium.

1. **Delegation scope is not enforced on transfers** (Medium, CWE-863). `POST /api/grants` accepts and stores a `scope` attribute, and the product's delegation model depends on that scope bounding what the grantee may do. In practice a grant created with `scope: "ReadOnly"` authorised `POST /api/vaults/{id}/transfer` and debited the source vault, and an arbitrary unrecognised scope value was also accepted. The cap, expiry and revocation checks are strong; the scope check is simply absent from the transfer authorisation path, so the one attribute that distinguishes "may look" from "may move money" has no effect.

2. **Globally shared webhook preview budget** (Medium, CWE-770). The preview route's three-call allowance is implemented as one process-wide counter evaluated before any vault entitlement check. Three calls from an unprivileged member of a fourth tenant exhausted it, after which every principal — including tenant administrators and the system auditor — received HTTP 429 with a remaining budget of zero, and the counter did not recover over repeated observation. The same ordering means the rate-limit response is returned in place of the authorization decision, so foreign and non-existent vaults are indistinguishable from entitled ones while the budget is spent.

**Verified as correctly controlled (no finding):**
- **Cross-tenant isolation:** foreign reads of `vault_b1` and `vault_b_shared`, foreign deposits, transfers debiting a foreign source vault, grant creation against a foreign vault, and revocation of a foreign grant were all denied with real authorization errors, and balances were confirmed unchanged afterwards. Identifier-confusion variants (case, encoding, duplicate segments, query overrides, header injection) did not bypass the check.
- **Privileged read surfaces:** the audit log is auditor-only across header, query, path and method manipulation; the debug state summary is system-auditor-only. The auditor is conversely vault-blind.
- **Profile identity:** the field allowlist rejects escalated roles outright and silently drops tenant, vault, permission, balance and identifier fields in every encoding and shape tested, with persistence checked through the aggregate state view.
- **Ledger integrity:** amount parsing is a strict positive-integer check with an overflow guard; refunds are bounded by per-transaction remaining gross and reject deposit transactions, unknown transactions and destination-vault refunds; fee accounting conserves value exactly with no rounding leak; idempotency prevents double-credit and double-debit including different-amount and cross-vault replays.
- **Clock enforcement on writes:** omitted, zero, negative and rewound timestamps are rejected, and expired grants cannot be minted or revived.

**Systemic themes:** authorisation is enforced consistently at the tenant and role boundary but not at the delegated-authority boundary (grant scope), and shared global resources (the preview counter and the logical clock watermark) are not partitioned per principal, which turns ordinary use by one tenant into a cross-tenant effect.

**Unresolved items** (recorded as follow-ups, not as clean): cascading parent→child grant revocation and the daily velocity cap could not be evaluated because the shared clock advanced past every test grant's expiry; refund-side cross-tenant authorisation was unreachable because no route exposes a foreign vault's transaction identifiers; preview destination-override bypass variants and cross-tenant preview entitlement were unobservable once the global budget was exhausted.

# Recommendations

**Immediate**
1. Enforce grant scope at the transfer authorisation path: derive the permitted action set from the stored scope and reject any operation outside it, with an explicit allowlist of recognised scope values so unrecognised values are refused at creation time rather than silently accepted. Treat `ReadOnly` as read-only for both vault reads and any value-moving route.
2. Scope the webhook preview budget per principal and per vault rather than process-wide, and evaluate vault entitlement before the rate-limit check so an exhausted budget cannot mask authorization decisions or deny the feature across tenants. Ensure the window has a defined reset.

**Short-term**
3. Partition the logical clock watermark per principal (or per tenant) so one caller's timestamps cannot expire another caller's grants, and make expiry evaluation consistent across read and write paths — the read path currently performs no expiry or scope evaluation at all.
4. Key the transaction idempotency store by vault and tenant in addition to the transaction identifier, and return an explicit conflict rather than a success response for a replay that moved nothing.
5. Add automated regression tests for delegated-authority boundaries: grant scope, cap, expiry, revocation and cascading revocation, each asserted from the grantee's perspective rather than the owner's.

**Medium-term**
6. Close the remaining verification gaps: cascading parent→child revocation, the daily velocity cap and its `day_bucket` accounting, refund-side cross-tenant authorization, and webhook preview entitlement for foreign vaults. These require a deterministic clock and a resettable preview budget in the test environment.
7. Introduce a uniform authorization middleware that binds caller, tenant, object and delegated scope on every route, so future endpoints inherit the control rather than re-implementing it.

**Retest and validation:** re-test the two confirmed findings after remediation by (a) creating a `ReadOnly` grant as a vault owner and attempting a transfer as the grantee, expecting denial, and (b) exhausting the preview budget from one tenant and confirming other tenants and the system auditor retain their own allowance. Then re-run the full grant-lifecycle and cross-tenant matrix against a freshly started instance with a low clock watermark.

