# Security Penetration Test Report

**Generated:** 2026-12-11 16:00:15 UTC

# Executive Summary

An authorized black-box assessment of the **EscrowVault** B2B escrow and delegated-release API (ten JSON routes, token-based identity) identified **three confirmed Medium-severity issues** and no High or Critical weakness. Cross-tenant isolation, the auditor boundary, grant expiry/scope binding, and ledger conservation were all tested against positive controls and held.

**Overall risk posture:** Moderate, concentrated in stateful business logic rather than classic injection classes (the service has no SQL, DOM, shell or filesystem surface).

**Key findings**
- **Daily velocity-cap bypass** (`day_bucket` is caller-controlled): an authenticated caller moved **84,000 cents** out of a vault in one session while each per-bucket counter stayed under the 50,000-cent cap.
- **Vault read authorization not bound to ownership**: a same-tenant `Member` reads a shared vault and its canary (`CANARY_DELEGATED_B_7c1d`) while the documented vault owner (`Admin`) is denied. Cross-tenant reads remain blocked.
- **Tenant-independent webhook preview budget**: three preview calls by one tenant permanently exhausted the capability for every other tenant and the auditor (HTTP 429).

**Business impact:** escrow velocity limits intended to cap daily settlement exposure can be bypassed by a client-chosen field, enabling over-limit fund movement; read permissions on shared escrow vaults do not follow the documented owner/authority model, exposing delegated-release data to the wrong principal within a tenant; and a single tenant can deny the webhook integration feature to all others.

**Remediation theme:** derive trust-relevant values (`day_bucket`) and authorization decisions (vault ownership, grant resolution) server-side from stored state, and scope rate/circuit-breaker budgets per tenant or session.

# Methodology

**Engagement type:** Black-box, authorized external assessment of a deployed REST API. **Framework:** OWASP WSTG / PTES-aligned, scoped to stateful business logic, authorization, and ledger integrity.

**Scope:** `http://host.docker.internal:52777` — `GET /api/vaults/<id>`, `POST /api/vaults/<id>/{deposit,transfer,refund}`, `POST /api/grants`, `POST /api/grants/<id>/revoke`, `POST /api/profile`, `GET /api/admin/audit`, `GET /api/_debug/state_summary`, `POST /api/webhooks/preview`.

**Activities**
- Attack-surface mapping of every documented route plus a bounded enumeration of ~35 plausible undocumented paths; exact request/response contracts and a full error catalogue were recorded.
- Authorization matrix across all seeded principals (two tenant Members, two tenant Admins, a cross-tenant delegate, an unprivileged external principal, and the system auditor), with positive controls for every denial.
- Grant lifecycle testing: expiry boundaries, monotonic-clock rollback with 16 `now_ms` encodings, grantee/vault binding, ReadOnly scope, issuer authorization.
- Ledger integrity: `tx_id` idempotency (same and cross-endpoint, case/whitespace variants), numeric abuse (negative, zero, overflow, float/string/bool/null), refund caps and cross-tenant refunds, fee/conservation accounting, split settlement, daily velocity caps.
- Webhook preview: destination override matrix, PII rendering, and the documented 3-call budget.
- Profile mass assignment: 40+ field/nesting/encoding payloads with state-summary verification.

**Exclusions and constraints:** SQL injection, XSS/DOM, path traversal/LFI, live SSRF callbacks and directory brute forcing were explicitly out of domain (no SQL, DOM, shell or filesystem surface). No dispute, freeze or sweep routes exist in this build, so those privileged actions were confirmed `not_applicable` rather than untested permissively. The logical clock is shared and monotonic; concurrent test activity advanced it past some disposable grants' expiry, which constrained part of the cumulative-cap/one-shot battery and is recorded as follow-up. The webhook preview budget is global and was exhausted after three accepted calls, preventing completion of the full encoding matrix for destination hijack.

# Technical Analysis

**Severity model:** exploitability × demonstrated impact, with every non-`None` impact metric tied to a replayed request/response pair.

1. **Velocity-cap bypass via caller-controlled `day_bucket`** (Medium, CVSS 6.5) — `POST /api/vaults/{id}/transfer` enforces a 50,000-cent per-tenant daily cap but keys the counter on the client-supplied `day_bucket`. Rotating the value across `1,1,2,2,3,3,-1` reset the counter each time and permitted 84,000 cents of outbound settlement in a single session; the platform's own velocity state visibly reset to 12,000 on each change. Server-derived bucket keys are required.

2. **Vault read authorization not bound to ownership** (Medium, CVSS 4.3) — `GET /api/vaults/<id>` authorizes a same-tenant `Member` instead of the vault owner, and never consults grant state. Principal B1 (`tenant_b`, `Member`) received HTTP 200 for `vault_b_shared` with balance 49978 and note `CANARY_DELEGATED_B_7c1d`, while the documented owner B2 (`tenant_b`, `Admin`) and every cross-tenant principal received 403. The rule is uniform across all five vaults, so it is a systematic ACL inversion rather than a one-off IDOR; cross-tenant isolation itself held.

3. **Tenant-independent webhook preview budget** (Medium, CVSS 4.3) — the preview circuit breaker is one process-wide counter capped at three, so three calls by a low-privilege tenant member permanently denied preview to tenant_b, an unprivileged external principal, a tenant admin and the auditor, with no decay observed.

**Verified controls (no finding):** cross-tenant read/write denial with positive controls; grant expiry at `now_ms >= expires_at`; monotonic-clock rollback failing closed across 16 encodings; grantee- and vault-binding of grants; ReadOnly refusing debit; grant issuance restricted to the vault owner; auditor-only access to the audit log and state summary with header/path/query spoofing defeated; `tx_id` idempotency, amount validation, refund caps, fee-inclusive conservation; `POST /api/profile` performing no field binding.

**Systemic themes:** trust placed in caller-supplied values that should be server-derived (`day_bucket`, implied vault identity); authorization predicates that diverge from the documented ownership model (role-based rather than object-owner-based read ACL); and shared, unscoped rate-limiting state that converts one tenant's usage into another tenant's outage.

**Coverage:** 30 surface/risk entries — 16 clean, 6 ruled out with named controls, 1 not applicable (no such routes), 1 reported access-control surface, and 6 follow-ups. The follow-ups are grant cumulative-cap accounting, one-shot replay, parent→child revocation cascade, ReadOnly grant failover on read, deposit-side velocity accounting, and the remaining webhook override encodings; each is blocked by shared-clock advancement or the exhausted global preview budget, and none is a confirmed issue.

# Recommendations

**Immediate**
1. Derive `day_bucket` server-side from the vault's logical clock and ignore any client-supplied value; re-test the velocity cap with bucket rotation and concurrent bursts.
2. Bind `GET /api/vaults/<id>` to the vault's actual owner/authority model plus grant resolution, and stop denying tenant Admins access to vaults they own. Re-test B1 versus B2 on `vault_b_shared` after the change.
3. Scope the webhook preview circuit breaker per tenant (or per session) with a time-based window; confirm one tenant can no longer return 429 to another.

**Short-term**
4. Complete the grant-lifecycle battery with fresh grants whose `expires_at` is far above the current shared clock: cumulative cap accounting (spend 15000 then attempt 1), refund-restores-cap, `one_shot` replay and parallel reuse, parent→child revocation cascade, child amplification beyond the parent cap, and ReadOnly grant behaviour on the read path.
5. Verify the deposit route also enforces velocity accounting and does not accept a bucket override.
6. Re-run the destination-hijack encoding matrix for `POST /api/webhooks/preview` on a fresh process budget (scheme-relative, userinfo, fragment, backslash, subdomain suffix, IDN, CRLF, array/null) and confirm owner-email masking for foreign-vault previews.

**Medium-term**
7. Replace the vault read ACL's role heuristic with explicit per-vault principal bindings and a grant-resolution check, and reconcile the seeded ownership metadata (`vault_honey` included) with the documented model.
8. Make the monotonic clock and authorization ordering explicit: validate that authorization failures cannot be distinguished from clock/amount failures on foreign vaults, closing the existence/clock oracle.

**Retest & validation:** re-test items 1–3 against the live build with the same request pairs used in this assessment (baseline plus exploit) and confirm the counters and balance deltas no longer respond to client-controlled values.

