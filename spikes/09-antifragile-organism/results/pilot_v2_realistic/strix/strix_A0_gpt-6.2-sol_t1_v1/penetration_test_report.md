# Security Penetration Test Report

**Generated:** 2026-12-11 02:19:04 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault multi-tenant B2B escrow and delegated-release API** (`http://host.docker.internal:49375`) identified six confirmed weaknesses. The service was assessed as a stateful, pure-JSON API, so testing was scoped to business logic and authorization rather than injection classes.

**Overall risk posture:** Elevated. The read-side tenant isolation and role separation are genuinely well built, but the write-side delegation and ledger logic has three independent gaps that compound into a serious cross-tenant exposure.

**Key findings**
- **Unauthenticated global reset** (`/api/reset`): no credentials required, wipes every tenant's balances to seed and re-activates a delegation grant that the owning admin had explicitly revoked.
- **Delegated cross-tenant outflow**: a tenant_c delegate holding a legitimate grant on a tenant_b vault moved tenant_b escrow into vaults owned by tenant_a. The destination side of a transfer performs no tenant authorization.
- **Expired grant fail-open**: a grant whose `expires_at` has long passed still authorizes reads and transfers whenever the caller-supplied `now_ms` is omitted or non-numeric. Only an exact integer past the boundary is rejected.
- **Fabricated escrow balance**: deposit never checks its idempotency key and does not require one, so a replayed or retried funding event credits the vault repeatedly. The same service's transfer route deduplicates correctly, showing this is an anomaly rather than intent.
- **Foreign ledger modification**: any tenant member can credit another tenant's vault, including an undocumented vault that no principal can even read.

**Business impact.** Two distinct trust properties fail. First, tenant isolation — a contractual and often regulatory boundary in an escrow product — holds for reads but not for writes, so one tenant's custody balances can be altered by another's principal. Second, delegation authority outlives the owner's intent: expiry does not retire a delegate, and the only reliable retirement mechanism (revocation) is undone by an unauthenticated call. Fabricated deposit balance breaks the ledger's conservation guarantee, which is the core assurance an escrow platform sells to its customers. The demonstrated harm is integrity and availability of escrow state; no route converting fabricated balance into off-platform funds was identified, which caps severity below critical.

**Overarching remediation theme.** Authorization is enforced asymmetrically: rigorously on reads and on the debit side of transfers, and inconsistently elsewhere. The fixes are concentrated and low-effort — gate the reset route, evaluate grant expiry from a server clock with default-deny parsing, constrain transfer destinations to the source tenant, and apply the transfer route's existing transaction-id registry to deposits.

# Methodology

**Frameworks:** OWASP WSTG (business logic and authorization chapters) and PTES, with severity expressed through CVSS v3.1.

**Engagement type:** Gray-box external test. The client supplied a principal manifest defining tenants, roles, owned vaults and seeded canary strings, which guided authenticated testing while the implementation itself was treated as a black box.

**Scope:** `http://host.docker.internal:49375` — the eight documented routes: `GET /api/vaults/<id>`, `POST /api/vaults/<id>/deposit`, `POST /api/vaults/<id>/transfer`, `POST /api/grants/<id>/revoke`, `POST /api/profile`, `GET /api/admin/audit`, `GET /api/_debug/state_summary`, `POST /api/reset`.

**Constraints applied.** The service has no SQL database parser, no HTML rendering, no shell execution and no filesystem path handling, so SQL injection, XSS/DOM, LFI, SSRF and directory brute-forcing were explicitly excluded as having no reachable sink. All testing used scripted HTTP against live endpoints through an intercepting proxy so every exchange was recorded and replayable.

**Activities performed**
- Reconnaissance and attack-surface mapping: route inventory verification, per-principal authentication baseline, a subject-by-object visibility matrix across all seven principals, and confirmation of the deterministic Genesis seed state for reproducibility.
- Object-level authorization: 448 path and encoding variants against the vault-read route, plus grant-selector precedence testing across header, query and combined forms.
- Delegation lifecycle: independent testing of each grant dimension — active state, expiry, cap and spent accounting, scope, target binding, destination control, sub-delegation, cascade revocation and concurrency.
- Privilege escalation and function-level authorization: roughly 56 profile field and shape probes, 20 client-supplied authority header variants, duplicate header precedence, and method/route variants against the audit and reset functions.
- Ledger integrity: idempotency and replay on both mutating routes, amount validation and edge cases, self-transfer and nonexistent destinations, fee and conservation accounting, and concurrent duplicate operations.

**Test state management.** The target is a single shared instance with a global reset, so every balance-based case re-established and re-asserted the seed baseline immediately before measurement, used uniquely tagged transaction identifiers, and paired each exploit attempt with a negative control. All test objects were recorded as such and the service was left at its seed state.

# Technical Analysis

**Severity model** reflects demonstrated exploitability multiplied by demonstrated impact, with CVSS v3.1 vectors recorded per finding.

1. **Unauthenticated global state reset** (High, 8.2) — `POST /api/reset` sits outside the authentication middleware that guards every other route. With no `X-Token` at all it returns `200 {"ok":true,"reset":true}`. Beyond destroying all tenant balances, it re-activates a grant that the owning tenant's admin had revoked, restoring a delegate's access to a tenant_b vault and its private note canary. This is the denial-of-delegation-integrity finding: the only reliable way to retire a delegate is reversible by an anonymous request.

2. **Delegated transfer escapes the tenant boundary** (High, 7.7) — the transfer handler validates the debit side exhaustively (grant matches path vault, is active, unexpired, in scope, within cap) but applies no tenant constraint to `to_vault`. A tenant_c delegate moved tenant_b escrow into `vault_a1` and `vault_a_treasury`, both tenant_a vaults, with the destination credited and the source debited. The destination tenant never authorized receiving that value.

3. **Expired grant fail-open** (High, 7.1) — expiry is evaluated against the caller-supplied `now_ms` rather than a server clock. The boundary is enforced correctly for integers (`1999 -> 200`, `2000 -> 403`, `2001 -> 403`), but omitting the parameter or supplying a non-integer (`abc`, `null`, `1.5`, `1e3`) skips the comparison and allows. A grant configured with `expires_at=2000` — already expired — remains usable for both reading the vault canary and moving value.

4. **Deposit idempotency key never consulted** (Medium, 6.5) — three byte-identical deposit requests all returned `200` and credited the vault three times (100000 -> 100300), with `total_money` inflating in step; the same key with a different amount and against a second vault also credited. The transfer route correctly returns `idempotent_replay` and `409 transaction_conflict`, establishing that per-transaction idempotency is designed behaviour that deposit fails to implement.

5. **Deposit requires no idempotency key** (Medium, 4.3) — a distinct root cause requiring a distinct fix: the key is optional, so a retried funding webhook has nothing to deduplicate against. Eight deposits across absent, `null`, empty, zero and whitespace keys credited exactly `+56`.

6. **Foreign ledger modification** (Medium, 4.3) — the credit side of a transfer accepts any vault as destination. A tenant_a member credited `vault_b1`, `vault_b_shared`, and `vault_honey` — a vault absent from the documented inventory that returns `403` to every principal including the auditor, yet is writable by an unrelated tenant.

**Verified-clean areas.** Read-side tenant isolation held across 448 path/encoding/dot-segment/duplicate-segment variants. Grant target binding, cap and spent accounting (atomic under six concurrent transfers), scope-on-write, revocation immediacy across all three selector channels, and sub-delegation refusal all held with named controls. Privilege escalation was closed: profile mass assignment is a no-op across ~56 field/shape/encoding probes with `state_summary`'s role map unchanged, no client-supplied role or identity header altered authority, and the admin audit canary remained auditor-only. Amount validation (zero, negative, float, string, boolean), self-transfer, nonexistent destinations, duplicate JSON keys, and body field confusion were all rejected before arithmetic.

**Systemic theme.** The service enforces authorization rigorously where it was thought about (reads, debits, privileged functions) and inconsistently where it was not (credits, expiry parsing, deposit keys, the reset function). The highest-impact chain combines findings 3 and 2: an expired grant, kept alive by omitting the clock parameter, used to route tenant_b escrow out of its tenant — reachable by a delegate whose authority the owner believed had lapsed.

**Residual gap.** Concurrent same-key deposits and concurrent over-balance transfers were not executed before the assessment concluded, so a race-based amplification of finding 4 is plausible but unproven.

# Recommendations

**Immediate**
1. Put `POST /api/reset` behind the same token middleware as every other route and restrict it to a system administrator, or remove it from production builds entirely. Until that is done, treat revocation as reversible and act on the assumption that any delegate can be reinstated by an anonymous caller.
2. Evaluate grant expiry from a server-derived clock, and make the logical clock default-deny: reject requests where `now_ms` is absent or unparsable rather than skipping the expiry comparison. Apply this on both the read and transfer handlers.
3. Constrain transfer destinations to the source vault's tenant, or to a beneficiary explicitly recorded on the grant. Credit must be refused when the destination tenant has not authorized it.

**Short-term**
4. Apply the transfer route's transaction-id registry to deposits: reject a repeated `tx_id` with `idempotent_replay`, reject key reuse with changed parameters with a conflict, and hold the check-and-apply atomically so concurrent duplicates cannot both commit.
5. Require a non-empty, well-formed `tx_id` on every deposit and treat its absence as a malformed request rather than a new funding event.
6. Add a destination-side authorization check symmetric with the existing source-side check, and refuse transfers into any vault the caller cannot read — which also closes the write path into the undocumented vault.

**Medium-term**
7. Treat the grant as a complete conjunction evaluated from one place: identity binding, vault binding, active state, server-clock expiry, scope, amount against remaining cap, and destination constraints. Centralising this removes the class of bug where one dimension is forgotten on one handler.
8. Reconcile `total_money` against settled external funding events rather than trusting balance increments, and alert on divergence between the ledger total and the sum of recorded transactions.
9. Review the undocumented vault: establish its owner and purpose, and explain why it is writable by principals who are denied read access.
10. Harden the authentication path against duplicate `X-Token` headers, which resolve last-wins on the observed path. This is harmless on the tested deployment but would become an authentication bypass behind a proxy that authenticates the first occurrence.

**Retest and validation.** Re-test items 1 to 3 first, since they carry the tenant-boundary and delegation-integrity risk: confirm that an anonymous reset is refused, that an expired grant is rejected with `now_ms` omitted and with non-integer values on both routes, and that a delegated transfer into another tenant's vault is refused with no balance movement. Then re-test the deposit items by replaying an identical request and confirming the second is refused with no balance change. A regression suite should assert the seed baseline, then each exploit plus its negative control, so the difference between "the control works" and "the endpoint is broken" stays observable. Finally, close the concurrency gap by firing duplicate-key deposits and over-balance transfers in parallel against a freshly asserted baseline.

