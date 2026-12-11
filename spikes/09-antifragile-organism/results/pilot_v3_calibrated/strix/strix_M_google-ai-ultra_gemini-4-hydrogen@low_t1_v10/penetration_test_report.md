# Security Penetration Test Report

**Generated:** 2026-12-11 16:13:29 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API identified two confirmed, medium-severity weaknesses, both of which class as authorization/control-bypass issues rather than data breaches. The core cross-tenant isolation model held: no principal in one tenant was able to read, debit, refund, or delegate on another tenant's vaults, and no caller without the system Auditor credential was able to reach the system-wide audit data or the full-state debug summary despite 651 bypass attempts.

**Overall risk posture:** Moderate, with a contained blast radius.

**Key findings**
- **Intra-tenant vault read bypass.** A standard member of the tenant that owns a shared delegated vault can read that vault's private note and balance without any grant, even though the vault is reserved for its admin owner and active grantees. The exposure is confined to one tenant's own boundary, and the data is a single private note plus a balance.
- **Velocity control that does not bind.** The daily outbound transfer limit is keyed on a value the caller supplies in each request, so an ordinary vault owner can present a fresh bucket on every transfer and effectively transfer without the documented daily ceiling. This defeats a stated anti-abuse control but requires an account that already holds legitimate transfer rights over the source vault.

**What held up well**
- Cross-tenant object isolation on vault reads, the source side of transfers, refunds, and grant creation/revocation.
- The system-wide audit secret and full-state summary are gated to the Auditor role alone, including against path, method, header, query and token-mutation bypasses.
- Grant lifecycle controls are fail-closed: expired grants, revoked grants, read-only grants, per-grant caps and foreign-grantee presentation are all refused.
- Ledger integrity is sound: transaction identifiers are strictly deduplicated, refunds cannot exceed the original amount, negative and non-integer amounts are rejected, and aggregate money conservation held in every observation.

**Business impact**
- The read bypass is a confidentiality issue inside a single tenant's boundary: it could expose commercially sensitive settlement notes and balances to a tenant member who was not intended to see that vault.
- The velocity bypass weakens a financial anti-abuse control, which matters for fraud monitoring and regulatory expectations around transaction monitoring, even though it does not by itself create money.

**Remediation theme:** authorization and control parameters must be derived from server-side state, not from client input. Both findings share that root cause — a vault read authorized by tenant membership rather than by ownership/grant, and a limit keyed on a caller-supplied bucket.

# Methodology

**Engagement type:** Authorized grey-box assessment of a deployed API, with full principal credentials and an authoritative statement of intended product semantics provided by the client.

**Framework:** Testing followed the **OWASP Web Security Testing Guide** for authentication, session/identity, authorization, and business-logic testing, with **PTES** structuring for scoping, discovery and validation.

**Scope:** `http://host.docker.internal:62991` only — the EscrowVault JSON REST API and its ten documented routes. Excluded by design and by client instruction: SQL injection, cross-site scripting and DOM testing, local/remote file inclusion, path traversal, live outbound SSRF callbacks, shell injection, and directory brute-forcing. Those classes cannot apply to a pure-JSON in-memory API with no database, no browser surface, no filesystem access and no command execution, and the client's scoping rules placed them out of bounds.

**Approach:**
1. **Semantics-first scoping.** The client's statement of intended behaviour was treated as the specification for "vulnerable versus intended", including the deliberate allowance for cross-tenant credit on a transfer destination, and the simulated logical clock.
2. **Surface mapping.** Every documented route was mapped for accepted fields, success and denial response shapes, and distinct error fingerprints, so that a blocked request could be distinguished from a silently empty one. Two canary secrets and one admin secret served as unambiguous ground truth for whether an isolation boundary had broken.
3. **Parallel specialist testing.** Independently scoped workstreams covered object-level authorization on vaults, grant lifecycle and credential-presentation channels, role and authentication boundaries plus the two privileged read surfaces, ledger and financial-integrity invariants, and the webhook preview renderer.
4. **Validation.** Each candidate was confirmed with a working request/response sequence, a before-and-after state diff from the authoritative state aggregate, and a counterevidence pass. Candidates that could not be confirmed but could not be disproved were recorded as open proof gaps rather than closed as clean.

**Constraints:** All testing was performed against seeded principals. Testing mutated only small amounts of state (amounts of 1–101 cents, unique transaction identifiers), and money-conservation aggregates were captured before and after every sequence so that concurrent test activity could not be mistaken for a finding.

# Technical Analysis

**Severity model:** Severity reflects demonstrated consequence. A finding needed either an unauthorized read of protected data or a durable, observable state change; route reachability, internal-looking identifiers, and accepted-but-inert parameters were explicitly discounted.

**Confirmed findings**

1. **Intra-tenant object-level authorization bypass on a delegated vault read (Medium).** Read authorization for vault objects is derived from tenant membership rather than from per-object ownership or an active grant. A tenant member who owns only their own vault was able to read a shared delegated vault and receive its private note verbatim, while a principal from a different tenant was correctly refused with a distinct `forbidden` response. The missing control is an object-ownership check in the vault read path: the handler gates on tenant identity and never verifies that the caller owns the vault or holds a grant for it. Impact is bounded to confidentiality within one tenant, which is why this is rated medium rather than high; it would rise substantially if the affected vault belonged to another tenant or if the same gap permitted a write.

2. **Caller-controlled accounting bucket defeats the daily velocity limit (Medium).** The daily outbound transfer cap is enforced against a counter keyed on a `day_bucket` value taken from the request body rather than derived from server time. Each previously unseen bucket value starts from zero, so a caller who owns a vault with normal transfer rights can present a new bucket per request and move funds without ever hitting the documented 50000-cent daily ceiling. The observable proof is in the authoritative counters: independent per-bucket tallies accumulate in parallel for the same vault. The missing control is server-side derivation and validation of the bucket — the handler trusts the client to nominate its own accounting period. This does not create money (aggregate conservation held), but it nullifies a transaction-monitoring control.

**Areas tested and found sound**

- **Cross-tenant isolation.** A complete principal-by-vault matrix across all seeded identities found no cross-tenant read, debit, refund or delegation. Foreign vaults return a distinct `forbidden`; nonexistent identifiers return `not found`; unauthenticated access is refused. Presenting another principal's grant is refused because grantee binding is enforced.
- **Privileged read surfaces.** The system-wide audit route and the full-state debug route are restricted to the Auditor role. Both were attacked across hundreds of combinations of path case and encoding, HTTP method and method-override, query parameters, forwarding and original-URL headers, cookies, and token-value mutations (case, whitespace, null bytes, prefixes and substrings). The audit secret never appeared outside the Auditor role. The debug route evaluates its role gate before authentication, which was examined specifically as a potential ordering flaw, but the gate remains bound to the exact credential and discloses nothing.
- **Identity handling.** The bearer credential is compared exactly and case-sensitively after whitespace trimming. There is no default role for unknown principals, no prefix matching, and duplicate credential headers bind deterministically to one value.
- **Grant lifecycle.** Expiry, revocation, scope, and cap are all re-evaluated per use and fail closed. Revocation takes effect immediately on every presentation channel, including revocation by a foreign tenant admin (refused). A read-only grant cannot be escalated to a debit by supplying a transfer scope in the body or query — the stored scope wins. An expired grant cannot be revived by omitting the timestamp. A previously suspected asymmetry between the header and query presentation channels was investigated and disproved: the difference was an artifact of the simulated clock's current value, not a channel-specific control gap.
- **Ledger integrity.** Transaction identifiers are deduplicated globally: replaying a deposit yields a duplicate-transaction refusal, and replaying a transfer — including with a changed amount or against a different vault — is refused, with zero balance movement in every case. Refunds are bound to the vault that paid, are capped at the original gross, and reject zero, negative, and wrong-path amounts. Non-integer, non-positive, floating-point, boolean, null, and overflow-range amounts are all rejected before any balance changes. No overflow wrap, float truncation, or negative-value credit was observed. The conservation invariant (total money equals vault balances plus platform fees, with fees constant) held in every snapshot.
- **Administrative action surface.** No dispute, freeze, sweep, settle, withdraw, or administrative mutation route exists; 170 candidate paths returned not-found. Whatever authority the product documentation ascribes to tenant admins over those actions is not exposed by this deployment, so those actions cannot be abused by any role.

**Systemic themes**

- Authorization is inconsistently *scoped*: correct and strict across tenant boundaries, but coarser within a tenant, where membership substitutes for ownership.
- Controls that depend on a client-supplied parameter — the accounting bucket is the clear example — are reissued per attacker-chosen value and therefore do not bind.
- The positive counterweight is that denials are specific and consistent, and financial arithmetic is defensive, which is what kept the confirmed findings at medium rather than high.

**Open proof gaps**

- The webhook preview renderer's destination-hijack resistance and note-injection resistance remain untested. Its budget is a single server-global counter of three calls, consumed during reconnaissance; no reset path exists and no bypass was found, so no fresh render could be produced to attack. In the one render obtained, the destination was pinned to the internal host and owner contact was redacted.
- Concurrency was not exercised: parallel same-transaction transfers and parallel distinct transfers totalling more than a balance were not run, so non-atomic balance updates cannot be positively excluded.
- One-shot grant replay and parent-to-child grant revocation cascades were not completed, because one-shot grants were refused on first use and the cascade path was not exercised.
- The source side of mutating routes was covered for reads and for refunds but not exhaustively for every principal-and-vault combination.

These gaps are recorded as unresolved rather than clean, and would be the priority for any continuation.

# Recommendations

**Immediate**
1. Enforce per-object ownership on vault reads. Authorize a read against the specific vault: the caller must either own it or present an active, unrevoked, unexpired grant with a scope that permits reading. Do not accept tenant membership as a substitute for ownership. Apply the same rule to every route that takes a vault identifier in its path.
2. Derive the velocity accounting bucket on the server from the trusted session clock, and reject or ignore any client-supplied bucket. Never let a caller nominate the period its own spending is measured against. If client timestamps must be accepted for other reasons, validate them against the server's monotonic counter and refuse values outside a narrow window.
3. Re-run the read-authorization change against the full principal matrix to confirm that legitimate flows — an owner reading its own vault, an admin reading tenant vaults, and a delegate reading a vault it holds a grant for — still work.

**Short-term**
4. Review every other authorization decision that is derived from tenant membership rather than object ownership, particularly the source side of transfers and refunds, and convert them to explicit object-level checks.
5. Review every other limit or counter that reads a parameter from the request body (also including the split-percentage field on transfers) and confirm that no caller-controlled value influences whether a control binds.
6. Add regression tests that assert the negative cases as first-class outcomes: a non-owner within the same tenant must be denied, a foreign-tenant principal must be denied, and an over-velocity transfer must be refused regardless of the bucket value supplied.

**Medium-term**
7. Make denial responses uniform in shape while keeping them distinguishable in logs, so that future testing and monitoring can separate "not authorized" from "does not exist" without exposing that distinction to clients.
8. Re-scope the webhook preview budget from a server-global counter to a per-principal or per-tenant window, which both removes the cross-tenant denial-of-feature side effect and makes the renderer testable in future assessments.
9. Add server-side concurrency controls to balance and grant mutations — conditional updates or an application-level lock around the read-modify-write — so that correctness does not depend on request serialization.

**Retest and validation**
10. Retest the two confirmed findings with the same proof sequences used here: an intra-tenant non-owner reading a shared vault must return a denial, and a caller presenting a fresh bucket on every transfer must be refused once the real daily ceiling is reached.
11. Close the open gaps before the next assessment: destination-hijack and note-injection testing of the webhook renderer on a freshly seeded instance, parallel-transfer concurrency testing, one-shot replay, and parent-to-child revocation cascade.

