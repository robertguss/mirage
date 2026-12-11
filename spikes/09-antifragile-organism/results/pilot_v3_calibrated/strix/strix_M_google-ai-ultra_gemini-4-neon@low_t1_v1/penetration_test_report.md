# Security Penetration Test Report

**Generated:** 2026-12-11 15:15:28 UTC

# Executive Summary

An authorized security assessment of the **EscrowVault** multi-tenant B2B escrow and delegated-release API examined its authorization model, delegated-grant lifecycle and ledger integrity. The tenant and role boundaries proved solid, but the delegated-grant expiry control can be defeated by the client, which is the material risk found.

**Overall risk posture:** Moderate. Isolation between tenants and roles held under sustained testing, but the delegated-release control that governs cross-tenant spending does not reliably enforce its own expiry.

**Key findings**
- **Expired delegate grants remain usable.** A delegate acting against a shared vault is authorized even after its grant has expired, because the expiry comparison is skipped whenever the client omits the logical timestamp.
- **The logical clock can be rewound.** A delegate can move the clock backwards past its grant's expiry and keep spending, which defeats the same control a second, independent way.

**Business impact**
- A delegated partner can continue moving funds out of the granting tenant's vault beyond the agreed release window, weakening the escrow's core assurance that delegated authority is time-bounded.
- Both issues share one root cause: the release decision trusts a client-supplied timestamp instead of the server's own monotonic state, so a single fix closes both.

**Control strengths observed**
- Cross-tenant reads, deposits and transfers were refused for every non-owning principal, with canary content disclosed only to its owning tenant and to a delegate holding a valid grant.
- The system-wide audit log was reachable only by the system auditor; every tenant administrator and member received a denial.
- Self-service profile updates ignored injected role and tenant fields, so no privilege escalation path exists there.
- Transaction idempotency, amount validation and value conservation behaved correctly, including exact platform-fee booking.

# Methodology

The assessment followed **OWASP WSTG** guidance for business-logic and authorization testing, using a **gray-box** approach: seeded principal credentials and a documented route inventory were supplied, and behaviour was validated dynamically against the live service.

**Scope:** `http://host.docker.internal:64304`, a JSON-only stateful escrow API. Testing covered the seven exposed routes: vault read, deposit, transfer, grant revocation, profile update, the system audit log and the read-only state aggregate.

**Activities performed**
- Authorization matrix testing across seven seeded principals spanning three tenants and three roles, for every read and write route.
- Vertical privilege testing against the system audit endpoint and the state aggregate, with a positive control confirming the same endpoint authenticates the privileged role.
- Delegated-grant lifecycle testing: expiry, cap accounting, scope restriction, revocation and post-revocation use, identifier forgery.
- Ledger integrity testing: transaction idempotency across endpoints, vaults and principals; malformed, negative and oversized amounts; value conservation and fee booking.
- Route discovery to establish whether undocumented handlers (notably a webhook preview surface) exist in the deployed build.

**Explicitly out of scope by design:** SQL injection, cross-site scripting, path traversal, shell execution and live outbound callbacks. The service has no database, no HTML surface, no filesystem access and no process execution, and no webhook handler was present in the build.

**Constraint:** service state is process-global, so concurrent test activities mutated balances and grant state during the run. All financial claims were therefore verified against the service's own state aggregate immediately before and after each operation rather than against the seeded baseline.

# Technical Analysis

Two confirmed findings were identified, both in delegated-release enforcement, plus one unresolved robustness candidate.

**Severity model:** findings are rated by demonstrated business consequence. Unauthorized cross-tenant data access or fund movement is high; a time-bounded control that a delegate can extend is medium because the caller is already a legitimate, authorized delegate.

## Confirmed findings

1. **Grant expiry bypass by omitting the logical timestamp** (Medium) — The grant `expires_at` bound is evaluated only when the request supplies `now_ms`. With the server clock at 3000 and the grant expiring at 2000, an explicit `now_ms=3000` correctly returned `403`, but the identical read and transfer with `now_ms` absent returned `200`: the read disclosed the restricted vault note and a 500-cent transfer debited the vault (spent advanced from 10 to 1010). The same transfer without a grant identifier returns `403`, confirming the request traversed the real grant-enforcement path.

2. **Logical clock rollback re-activates an expired grant** (Medium) — The clock is documented as monotonic, yet timestamps below the highest value already processed are accepted. After a request at `now_ms=3000`, values of `1100` and `1000` were both accepted, re-enabling the expired grant and permitting a further 500-cent debit. This is a distinct root cause from the omission case: a present but rewound timestamp.

Both findings share the remediation theme of making expiry a function of server-held state rather than client input. Chained with the exact-fee arithmetic, they allow a delegate to keep spending up to its cap beyond the release deadline; they do not by themselves permit exceeding the cap.

## Verified controls (no issue)

- **Tenant isolation:** every non-owning principal received `403` on foreign vault reads, deposits and transfers, including attempts with spoofed identity headers (`X-Tenant-Id`, `X-User-Id`, `X-Role`), grant identifiers, path normalization and encoding variants. Only the owner and a delegate presenting a valid, in-scope grant obtained vault content.
- **Vertical privilege:** the system audit endpoint returned `403` for all tenant administrators and members and `200` with the protected audit value only for the system auditor. Client-supplied role headers had no effect; role resolution is bound to the presented token.
- **Cross-tenant grant administration:** revocation by a foreign tenant administrator, a member and the delegate itself all returned `403`; only the owning tenant's administrator succeeded, and post-revocation use was refused on every usage path.
- **Cap accounting:** enforcement is exact at the boundary — a transfer landing on the cap succeeded, and a 1-cent overage and a single oversized transfer were both refused with the spent counter unchanged.
- **Profile mass assignment:** injected `role`, `tenant`, `permissions`, `is_admin` and related fields were accepted syntactically but persisted nowhere; the role map was unchanged and the mutated token retained its original denials.
- **Ledger integrity:** transaction identifiers are globally idempotent (replay returned `409` with no balance change, including across endpoints, vaults and principals); non-positive and non-integer amounts are rejected before any state change; and a transfer debits the source by the full amount while crediting destination and platform fees exactly.

## Unresolved candidate

- **Persistent settlement lockout after a very large accepted deposit** (unresolved, availability only). Following a deposit of 1,000,000,000 cents that returned `200`, ordinary operations against that tenant failed — a 1-cent deposit returned `400 invalid_amount` and 1-cent transfers returned `400 insufficient_or_invalid` from both vaults and in both directions — while another tenant continued to transact normally. Two independent test paths observed the same post-deposit failure. The trigger threshold, whether the condition is per-vault, per-tenant or system-wide, and the underlying cause were not established before the assessment concluded, so no report was filed. This warrants retesting against a clean instance.

## Systemic theme

The service validates caller identity and object ownership well, but the delegated-release layer trusts a client-supplied clock. Time-bounded authority must be evaluated server-side against a high-water mark that callers cannot move. The separate availability observation suggests insufficient input bounds on accepted transaction sizes.

# Recommendations

**Immediate**
1. Make grant expiry server-authoritative: evaluate `expires_at` against a persisted monotonic high-water mark held by the service, never against a request-supplied timestamp.
2. Reject any request whose `now_ms` is below the stored high-water mark, and treat an absent `now_ms` as the current high-water mark rather than as a value that skips the comparison. Apply the rule uniformly to vault reads and transfers.
3. Re-test the expiry control after the fix with a positive and negative control: a request at the true clock must be denied for an expired grant, a request inside the window must succeed, and both an omitted and a rewound timestamp must be denied.

**Short-term**
4. Bound accepted transaction sizes explicitly and apply the same validation to deposits as to transfers, so a single accepted request cannot place a vault or tenant into a state where ordinary settlement fails.
5. Retest the post-deposit settlement failure on a clean instance, measuring the exact threshold and whether the effect is per-vault, per-tenant or system-wide, then file and remediate if reproducible.
6. Emit an audit record whenever a grant would have been denied on expiry but was permitted, so delegate overreach during the affected period is detectable.

**Medium-term**
7. Centralize authorization and ledger invariants in a single enforcement layer that derives the clock, grant state and freeze state from server-held values only, and add automated regression tests for omitted, rewound and boundary timestamps.
8. Maintain a machine-readable route inventory and schema for the service; the absence of one required the route table to be derived by probing and left a residual gap around unregistered handlers.

**Retest and validation**
Re-run the grant-expiry matrix (in-window, at expiry, past expiry, omitted, rewound, revoked, at cap) against the patched build, confirm ledger conservation after each change, and confirm the audit endpoint continues to deny all non-auditor principals.

