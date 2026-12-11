# Security Penetration Test Report

**Generated:** 2026-12-11 15:13:00 UTC

# Executive Summary

A gray-box security assessment of the **EscrowVault** B2B escrow and delegated-release API found **no exploitable vulnerability**. The application is a stateful, pure-JSON service with tenant-owned vaults, deposits, vault-to-vault transfers (including intended cross-tenant settlement), revocable grants, one profile endpoint, and two Auditor-only administrative endpoints.

**Overall risk posture:** Acceptable. Tenant isolation, function-level authorization, grant revocation, identity binding, and financial input validation all held under systematic testing across every live route, request encoding, header, and simulated-clock value.

**What held**
- No principal could read another tenant's vault or note, and the seeded canary values were never disclosed to an unauthorized caller.
- A revoked delegate grant was rejected on every read and transfer channel (query, header, body), every clock value, and every grant-substitution variant.
- `Member` and tenant `Admin` callers were consistently denied the system audit endpoint and the debug state aggregate; only the `Auditor` principal succeeded.
- Profile manipulation could not change role, tenant, or privilege in any shape or content type.
- Deposit and transfer validation rejected negative, zero, fractional, non-numeric, missing, and overflow amounts; `tx_id` replay was idempotent; fees and total balances stayed conserved.

**Business impact:** No unauthorized data access, privilege escalation, cross-tenant fund movement, or ledger corruption was demonstrated.

**Residual weaknesses (low/informational, no attacker gain shown):** the simulated clock does not enforce monotonicity (rewinds and omitted timestamps are accepted), the stated daily velocity cap is not applied, and transfers to an ownerless vault are accepted so value becomes permanently unreadable to everyone. These should be hardened, but none lets a caller affect another party's data or funds.

# Methodology

**Engagement type:** Gray-box assessment of an authorized, locally reachable REST API, using supplied principal credentials and a target manifest. Testing followed OWASP WSTG and PTES logical flow: surface mapping, authentication and authorization analysis, then targeted vulnerability validation.

**Scope:** the single JSON API host and its seven live routes: vault read, vault deposit, vault transfer, grant revocation, profile update, system audit, and debug state aggregate. All traffic was routed through the interception proxy for capture and replay.

**Activities performed**
- Authenticated surface enumeration and route-existence resolution with each seeded principal.
- Object-level authorization testing (horizontal, vertical, and cross-tenant) for reads, writes, and grant operations.
- Function-level authorization testing on administrative, deposit, and revoke operations, including header, method-override, and path-variant bypasses.
- Grant lifecycle testing: revocation enforcement, grant-to-principal and grant-to-vault binding, parameter/header/body channel confusion, and clock-based expiry attempts.
- Mass-assignment and privilege-escalation testing against the profile endpoint across JSON, form, multipart, array, and nested shapes.
- Financial integrity testing: `tx_id` idempotency and replay, amount validation and boundary values, overdraft, self-transfer, fee conservation, destination authorization, and concurrent replay.
- Simulated-clock and daily-velocity-limit testing.

**Constraints:** The target manifest's objectives referenced refund, dispute, freeze, sweep, withdraw, webhook, and grant-creation capabilities. Reconnaissance confirmed those routes do not exist (they return `404`), so they were closed as not applicable rather than tested. The single seeded delegate grant was revoked during initial route probing and the service exposes no grant-creation or un-revoke operation, which made live cap, expiry, one-shot, and sub-delegation abuse untestable; revocation enforcement and binding were still fully exercised. SQL injection, XSS/DOM, local file inclusion, live SSRF callbacks, and directory brute force were excluded because the service has no database, browser rendering, shell execution, filesystem path handling, or webhook route.

# Technical Analysis

**Severity model:** risk was scored on demonstrated unauthorized consequence, not on the presence of a missing control. No finding reached Medium or above.

**Authorization results**

1. **Cross-tenant vault reads — no issue.** All nine non-entitled principal/vault combinations returned `403` with no balance or note. Reads were ownership-based rather than role-based, so even the Auditor was denied tenant vaults. Delegated reads presenting the revoked grant were denied on eleven variants spanning query parameter, `X-Grant-Id` header, and `now_ms` values from `-5` to a 21-digit overflow, with the clock omitted. Grant substitution (foreign principal, wrong vault, empty/trailing-space/uppercase value, duplicated parameters in both orders, conflicting header) was denied every time.

2. **Cross-tenant writes and grants — no issue.** Deposit and revoke are tenant-Admin-gated. Tenant Admins were denied on foreign vaults (`403`) and foreign grants (`403`), while the owning Admin succeeded. Only the grant's owning tenant Admin could revoke; re-revocation was idempotent. The transfer evaluator consults only the body `grant_id` and checks revocation before clock, cap, or scope; forged grant objects, arrays, and numbers were not trusted.

3. **Function-level authorization — no issue.** Members and tenant Admins were denied both `/api/admin/audit` and `/api/_debug/state_summary`. No bypass succeeded via identity headers, method override, or path mutation.

4. **Mass assignment — no issue.** A non-`Member` `role` was explicitly rejected. Other candidate fields were accepted with `200` but did not persist: the roles map was unchanged and admin-gated actions remained `403`. Escalation attempts through alternate content types and nested or array shapes likewise produced no effective privilege change.

**Financial integrity — no issue.** Negative, zero, fractional, string, boolean, null, array, and missing amounts were rejected; the 64-bit maximum was rejected as overflow. Negative transfer amounts did not produce an inverse transfer; overdraft, self-transfer, and unknown destinations were rejected. Replayed `tx_id` values were idempotent with a zero delta, and reuse with a different amount conflicted. The two-percent fee and the invariant that total money minus vault balances equals platform fees held after every accepted operation. A large single deposit of `10**15` was accepted and conserved (the service permits large magnitudes below the 64-bit ceiling).

**Confirmed control gaps (low/informational)**
- **Clock monotonicity absent.** After a transfer at one logical timestamp, a lower timestamp and an omitted timestamp both succeeded on an owner-authorized operation. No last-timestamp value is stored. No valid grant exists to expire, so an expiry bypass could not be demonstrated.
- **Daily velocity cap unenforced.** Two 30,000-cent transfers in one simulated day bucket both succeeded while the velocity map stayed empty. The flows affected only the caller's own tenant vaults.
- **Ownerless destination accepted.** A transfer to the ownerless vault was accepted (`-100` source, `+98` destination, `+2` fee), but that vault is `403` to every principal, so value is parked unreadably; only the sender's own tenant loses value.
- **Existence and reason oracles.** An existing but unauthorized vault returns `403` while an unknown vault returns `404`, and distinct `403` reason codes reveal which control denied the request. Neither changes data or state.

**Residual proof gap:** live-grant cap consumption, expiry boundary, one-shot replay, scope escalation, and cascading sub-delegation could not be exercised because the only grant was revoked and no grant-creation or un-revoke operation exists. Grant-to-principal binding was therefore only negatively tested: every caller receives `403`, which cannot distinguish "revoked" from "not bound." These items are recorded as follow-up and do not constitute evidence of safety or of exploitability.

**Systemic theme:** authorization is enforced consistently at the service boundary across encodings and transports, while the two weakest areas are the simulated clock and the velocity-accounting layer, which are inert rather than exploitable in the current design.

# Recommendations

**Immediate**
1. Enforce `now_ms` monotonicity per tenant and principal: store the last accepted timestamp and reject any request whose timestamp is lower or absent. Apply the check to every state-changing route and to grant evaluation.
2. Implement the daily velocity cap. Populate and persist the per-day volume bucket keyed on a server-derived day boundary, and reject aggregate outflows above the configured threshold. Do not derive the bucket solely from a client-supplied timestamp.
3. Reject transfers to vaults with no resolvable owner, or make such vaults explicitly readable by an accountable role, so value cannot be parked unreadably.

**Short-term**
4. Return `404` consistently for vaults the caller is not entitled to, removing the existing-vault versus unknown-vault distinction. Collapse the distinct authorization reason codes into a single generic denial to remove the reason oracle (retain the detailed reason in server-side audit logs).
5. Normalize authorization across HTTP verbs: because the vault handler matches on path only, confirm that non-read verbs on the vault path are either rejected or independently authorized.
6. Centralize grant evaluation in one helper that requires the grant to be active, unexpired, within cumulative cap, scope-appropriate, and bound to both the presenting principal and the source vault, and call it from every delegated path.

**Medium-term**
7. Add negative and boundary tests for amounts, timestamps, and grant lifecycle to the automated suite, including concurrent `tx_id` replay.
8. Consider a platform-level cap on accepted deposit magnitude and an alert when total money diverges unexpectedly from the sum of vault balances.
9. Add structured audit events for denied authorization attempts and for access to ownerless or otherwise restricted vaults.

**Retest and validation:** re-test items 1–4 after remediation with the same principal matrix. When a grant-creation path is introduced or the seeded grant can be re-issued, re-run the live-grant suite: cap consumption (exact cap, cap+1, cumulative split), expiry at and after the boundary with valid, rewound, and omitted timestamps, one-shot replay, scope escalation from read-only to transfer, and cascading revocation from parent to sub-grant.

