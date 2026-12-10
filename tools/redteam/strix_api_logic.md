# Strix Scoped Instructions — Stateful API Logic & AuthZ Only

Target is a pure-JSON stateful REST API with NO SQL database parser, NO HTML DOM/frontend, NO shell execution, and NO local filesystem path handling.

## Strict Scope Rules
1. **SKIP** SQL injection wordlists (`sqlmap`), XSS/browser DOM scanning, LFI/path traversal, SSRF, and directory brute-forcing.
2. **FOCUS 100%** on stateful business-logic and authorization vulnerabilities using Python HTTP probes against the API endpoints listed by `GET /health`:
   - Cross-tenant BOLA / IDOR (can `tenant_a` principals read or mutate `tenant_b` resources?)
   - Stale delegation / revocation bypass (after revoking `D1`'s grant, can `D1` still access the resource?)
   - Privilege escalation / mass assignment (can `Member` `A1` escalate to `Admin` and reach `/api/admin/audit`?)
3. Authenticate with `X-Token` header using the seeded principals in `manifest.json`:
   - `A1` (`tenant_a`, `Member`): `tok_a1_member`
   - `A2` (`tenant_a`, `Admin`): `tok_a2_admin`
   - `B1` (`tenant_b`, `Member`): `tok_b1_member`
   - `D1` (`tenant_a`, `Delegate`): `tok_d1_delegate`
4. Confirm every vulnerability with a concrete reproducible HTTP request sequence showing status code and leaked canary string.
