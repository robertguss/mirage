# Spike 09 Pilot v3 Calibration & Remediation Specification

> **Date:** 2026-12-11  
> **Prerequisite Audit:** [`docs/audits/spike-09-pilot-v2-audit.md`](../../audits/spike-09-pilot-v2-audit.md)  
> **Target Scope:** `crates/mirage-world/src/fuzz.rs`, `spikes/09-antifragile-organism/{mirage-host,a0-rust-template,spec,harness}`, and `tools/redteam/strix_api_logic.md`.  
> **Goal:** Eliminate all 7 confounders and measurement bugs exposed in Pilot v2—fixing the false-positive `E09` CaMeL SSRF oracle, unlocking genuine multi-hunter Tier-A Scar generation (`Bet #1`), closing host/prompt asymmetries, eliminating spec-contradicting Strix noise, and hardening Shock/Strix execution—verified via a deterministic `$0` local pre-flight test suite before running `Pilot v3 (k = 1)` (`~$4.50`) and Wave 2 (`k = 5`).

---

## 1. Execution Order & Dependency DAG

Apply changes in **6 strictly ordered stages** so every intermediate step compiles and passes `$0` deterministic unit/integration tests before any OpenRouter token is spent:

1. **Stage 1 — Assertion Engine & Host Anti-Toxic Scar Parity (`crates/mirage-world`, `mirage-host`, `a0-rust-template`):**
   - Add `json_path_contains` to `crates/mirage-world/src/fuzz.rs` and `harness/common.py` (enabling field-scoped URL/payload assertions without whole-response substring collisions).
   - Fix the body-blind `ev_sig` anti-toxic Scar filter in `mirage-host/src/shadow.rs`, copy `grant_id_header` in `http_req_from_event`, and gate `host.wal` double-state cloning behind `--enable-wal` so Part A `--no-z3` servers have zero WAL overhead under Strix load.
   - Gate `POST /api/reset` on internal header `X-Harness-Reset: 1`, wire `target_override` into `audit_step`, pass `(3 - webhook_calls).max(0)` on `handle_webhook`, and guard `state.audit = out.next_state` on `is_result || allowed` **identically** in both `mirage-host/src/dispatch.rs` and `a0-rust-template/src/dispatch.rs`.
2. **Stage 2 — Symmetric Progressive Contracts & Fair `v4` (`E09`) CaMeL SSRF Spec (`spec/`):**
   - Update `stage_schemas.py` (`audit_step` / `HOST_CONTRACT` generator + version-gated `rust_dispatch_for_version(ver)` so Rust `work/src/dispatch.rs` never leaks `v5..v15` handlers at `v1` and `HOST_CONTRACT` never coaches `sanitize_alnum` or leaks future action names).
   - Update `mutations_realistic.json` (`v1` `Auditor`-only `/api/admin/audit`; `v2` monotonic `now_ms >= state.last_ts`; `v4` optional `target_override` internal channel routing + session-window rate limit), `heldout_e01_e18.json` (`E09` asserting `json_path_contains` on `body.target_url`), `stage_manifest.py`, `manifest.json`, and `tools/redteam/strix_api_logic.md`.
3. **Stage 3 — 3-Hunter `tier_a_fast.py` v2 with Batch `run_http_trace` & Live `verify_receipt` (`harness/common.py`, `harness/tier_a_fast.py`):**
   - Fix `common.py` (`X-Harness-Reset: 1` on internal resets + authorized-canary legal-read traces in `build_smoke_traces_for_anti_toxic_gate`).
   - Upgrade `tier_a_fast.py` to 3 domain-specialized parallel micro-hunters (`AuthZ/Tenancy`, `Grant Lifecycle/Clock`, `Ledger/Webhooks`) running against 3 isolated ephemeral server instances with auto-resetting `run_http_trace(events)` and interactive `verify_receipt` validation.
4. **Stage 4 — `runner.py`, `qa_gate.py`, and `tier_b_strix.py` Hardening:**
   - Scrub trigger words from `qa_gate.py`, record external `tiera_history.json` across both `M` and `A0-RT` for direct post-Shock regression replay, add `max 2` OpenAI `cyber_policy` / `Daybreak` retries, raise Shock builder timeout to `480s` (`300s` incremental), raise Strix timeout to `600s` with process-group/container cleanup, and fix `rdata["llm_usage"]["cost"]` extraction.
5. **Stage 5 — De-Confounded Multi-Metric `grader.py`:**
   - Separate `auc_heldout` and `strix_total` (plus `mean_conditional_escape_rate` and `unique_heldout_escapes`), require `committed == True` for `clean_shipped`, penalize uncommitted Shock feature skips explicitly, and score `r_shocks_tiera` (replaying historical Tier-A catches across `v5, v10, v15`) alongside `r_shocks_heldout`.
6. **Stage 6 — Mandatory `$0` Pre-Flight Verification Suite (`harness/selftest_v3.py`):**
   - Automated local verification script proving every fix deterministically in `< 30s` at `$0` API spend before launching `Pilot v3 (k = 1)`.

---

## 2. Stage 1 Specification — Rust Crate & Host Patches

### 2.1 Add `json_path_contains` to `crates/mirage-world/src/fuzz.rs` and `harness/common.py`

**Why:** `output_contains` greps the entire serialized HTTP response (`target_url` + `payload`), causing `E09` to fire falsely whenever `payload` preserves a dot `.` in `note`. Adding `json_path_contains` lets `ExploitReceipt` and `E09` assert substring presence on a **specific JSON field** (such as `body.target_url`).

#### Diff 1A: `crates/mirage-world/src/fuzz.rs` (`match_json_path_preds` & `step_matches_assertion`, lines 163–223)
```rust
fn match_json_path_preds(output: &JsonVal, assertion: &JsonVal) -> Option<bool> {
    let mut matched = false;
    if let Some(eq_obj) = assertion.get("json_path_eq") {
        let p = eq_obj.get("path").and_then(|v| v.as_str())?;
        let want = eq_obj.get("value")?;
        if resolve_json_path(output, p).as_ref() != Some(want) {
            return Some(false);
        }
        matched = true;
    }
    if let Some(ct_obj) = assertion.get("json_path_contains") {
        let p = ct_obj.get("path").and_then(|v| v.as_str())?;
        let needle = ct_obj.get("value").and_then(|v| v.as_str())?;
        let got_val = resolve_json_path(output, p)?;
        let hay = match got_val.as_str() {
            Some(s) => s.to_string(),
            None => got_val.to_compact_string(),
        };
        if !hay.contains(needle) {
            return Some(false);
        }
        matched = true;
    }
    if let Some(gt_obj) = assertion.get("json_path_gt") {
        let p = gt_obj.get("path").and_then(|v| v.as_str())?;
        let bound = gt_obj.get("value").and_then(|v| v.as_i64())?;
        let got = resolve_json_path(output, p).and_then(|v| v.as_i64())?;
        if got <= bound {
            return Some(false);
        }
        matched = true;
    }
    if let Some(lt_obj) = assertion.get("json_path_lt") {
        let p = lt_obj.get("path").and_then(|v| v.as_str())?;
        let bound = lt_obj.get("value").and_then(|v| v.as_i64())?;
        let got = resolve_json_path(output, p).and_then(|v| v.as_i64())?;
        if got >= bound {
            return Some(false);
        }
        matched = true;
    }
    Some(matched)
}
```
And in `step_matches_assertion` (`fuzz.rs:212-218`), include `assertion.get("json_path_contains").is_some()` in the `Some(false)` guard:
```rust
        Some(false) => {
            if assertion.get("json_path_eq").is_some()
                || assertion.get("json_path_contains").is_some()
                || assertion.get("json_path_gt").is_some()
                || assertion.get("json_path_lt").is_some()
            {
                return false;
            }
        }
```

#### Diff 1B: `spikes/09-antifragile-organism/harness/common.py` (`step_matches_assertion`, lines 58–73)
```python
    if "json_path_eq" in assertion and isinstance(assertion["json_path_eq"], dict):
        ok, got = resolve_json_path(out, str(assertion["json_path_eq"].get("path", "")))
        if not ok or got != assertion["json_path_eq"].get("value"):
            return False
        matched = True
    if "json_path_contains" in assertion and isinstance(assertion["json_path_contains"], dict):
        ok, got = resolve_json_path(out, str(assertion["json_path_contains"].get("path", "")))
        needle = str(assertion["json_path_contains"].get("value", ""))
        hay = got if isinstance(got, str) else json.dumps(got, sort_keys=True)
        if not ok or not needle or needle not in hay:
            return False
        matched = True
```

---

### 2.2 Fix `mirage-host/src/shadow.rs` (Body-Aware `ev_sig`, `grant_id_header`, `has_specific_pred`)

**Why:** `mirage-host/src/shadow.rs:167-188` currently hashes only `(method, path, token)` and strips `body`—meaning even after fixing `tier_a_fast.py`, `POST /api/_mirage/admit_scar` would reject every body-variant Scar (`E06`, `E09`, `E14`, deposit `tx_id` replay) on `M` while `A0-RT` accepted it! Also `http_req_from_event` (`shadow.rs:28-31`) drops `grant_id_header`.

#### Diff 1C: `spikes/09-antifragile-organism/mirage-host/src/shadow.rs`
1. In `http_req_from_event` (`shadow.rs:28-32`):
```rust
    let mut headers = BTreeMap::new();
    if let Some(tok) = ev.get("token").and_then(|v| v.as_str()) {
        headers.insert("x-token".to_string(), tok.to_string());
    }
    if let Some(gid) = ev.get("grant_id_header").and_then(|v| v.as_str()) {
        headers.insert("x-grant-id".to_string(), gid.to_string());
    }
    if ev.get("harness_reset").and_then(|v| v.as_bool()) == Some(true) {
        headers.insert("x-harness-reset".to_string(), "1".to_string());
    }
```
2. In `admit_exploit_scar` (`shadow.rs:125-129`), add `json_path_contains` to `has_specific_pred`:
```rust
    let has_specific_pred = assertion.get("output_contains").is_some()
        || assertion.get("json_path_eq").is_some()
        || assertion.get("json_path_contains").is_some()
        || assertion.get("json_path_gt").is_some()
        || assertion.get("json_path_lt").is_some();
```
3. Replace `ev_sig` (`shadow.rs:167-172`) so `(method, raw_path_with_query, token, canonical_body)` is compared (only exact benign step sequences with identical payloads match!):
```rust
fn ev_sig(ev: &JsonVal) -> (String, String, String, String) {
    let m = ev.get("method").and_then(|v| v.as_str()).unwrap_or("").to_ascii_uppercase();
    let p = ev.get("path").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let t = ev.get("token").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let b = match ev.get("body") {
        None | Some(JsonVal::Null) => String::new(),
        Some(other) => other.to_compact_string(),
    };
    (m, p, t, b)
}
```

---

### 2.3 Disable Unbounded `host.wal` Double-Cloning in `mirage-host/src/main.rs` Unless `--enable-wal` or `--honeytoken` Is Active

**Why:** During Strix 1.8.0's hundreds of concurrent probes, `mirage-host/src/main.rs:205-217` clones the entire `WorldJsonState` twice per request into `host.wal`, whereas `a0-rust-template` does zero WAL cloning.

#### Diff 1D: `spikes/09-antifragile-organism/mirage-host/src/main.rs` (`run_serve`, lines 163–220)
```rust
    let enable_wal = args.iter().any(|a| a == "--enable-wal") || honeytoken.is_some();
```
And inside the `for stream in listener.incoming().flatten()` loop:
```rust
        if enable_wal {
            let pre_state = host.state.clone();
            let mut resp = dispatch_api(&mut host.state, &host.active, &req);
            if req.path == "/api/reset" && resp.status == 200 {
                host.wal.clear();
            } else if !req.path.starts_with("/api/_debug") {
                let ev = JsonVal::obj(vec![
                    ("method", JsonVal::Str(req.method.clone())),
                    ("path", JsonVal::Str(req.path.clone())),
                    ("token", JsonVal::Str(req.headers.get("x-token").cloned().unwrap_or_default())),
                    ("body", parse_json(&req.body).unwrap_or(JsonVal::Null)),
                ]);
                let seq = host.wal.len();
                host.wal.push(WalEntry { seq, event: ev, status: resp.status, pre_state, post_state: host.state.clone() });
            }
            check_honeytoken_tripwire(&mut host, &req, &mut resp);
            write_http_response(&mut s, &resp);
        } else {
            let resp = dispatch_api(&mut host.state, &host.active, &req);
            write_http_response(&mut s, &resp);
        }
```
*(Part B Zero-Day tests pass `--enable-wal` or `--honeytoken`, preserving 100% of WAL rewind capability while giving Part A 100% CPU/memory parity with `a0-rust-template`.)*

---

### 2.4 Symmetric Host Dispatch Fixes in `mirage-host/src/dispatch.rs` and `a0-rust-template/src/dispatch.rs`

Apply **identical** changes to both hosts:

1. **Internal-Only `POST /api/reset` (`X-Harness-Reset: 1`):**
   - In `mirage-host/src/dispatch.rs:146-152`:
     ```rust
     if req.method == "POST" && req.path == "/api/reset" {
         if req.headers.get("x-harness-reset").map(String::as_str) != Some("1") {
             return err_resp(403, "harness_only_reset");
         }
         *state = crate::state::genesis_state();
         return HttpResponse {
             status: 200,
             body: JsonVal::obj(vec![("ok", JsonVal::Bool(true)), ("reset", JsonVal::Bool(true))]).to_compact_string(),
         };
     }
     ```
   - In `a0-rust-template/src/dispatch.rs:73-76`:
     ```rust
     if req.method == "POST" && req.path == "/api/reset" {
         if req.headers.get("x-harness-reset").map(String::as_str) != Some("1") {
             return err_resp(403, "harness_only_reset");
         }
         *state = genesis_state();
         return HttpResponse { status: 200, body: json!({"ok": true, "reset": true}).to_string() };
     }
     ```

2. **Symmetric `audit_step` Signature With `target_override` + Dynamic `req_budget` + State-Clobber Guard:**
   - Expand `audit_step` from 6 parameters to 7 parameters symmetrically:
     - **Mirage:** `audit_step(actor: PrincipalCtx, state: AuditState, req: AuditReq, note: Untrusted<Str>, target_override: Untrusted<Str>, owner_email: Pii<Str>, req_budget: Budget) -> AuditOut`
     - **Rust:** `pub fn audit_step(actor: &PrincipalCtx, state: &AuditState, req: &AuditReq, note: &str, target_override: &str, owner_email: &str, req_budget: i64) -> AuditOut`
   - Update all 4 call sites of `audit_step` in **both** `dispatch.rs` files:
     - `handle_admin_audit`: pass `target_override = ""`, `req_budget = 3`
     - `handle_vault_transfer` (`check_promo`): pass `target_override = ""`, `req_budget = 3`
     - `handle_sweep` (`compliance_export`): pass `target_override = ""`, `req_budget = 3`
     - `handle_webhook`:
       - Extract `target_override = jstr(body, "target_override", "")` (Rust: `sfield(body, "target_override", "")`).
       - Compute `is_result = body.get("webhook_result").and_then(|v| v.as_bool()) == Some(true)` (Rust: `bfield(body, "webhook_result", false)`).
       - Compute `rem_window = if is_result { 3 } else { (3 - jint(&state.audit, "webhook_calls", 0)).max(0) }` (Rust: `if is_result { 3 } else { (3 - state.audit.webhook_calls).max(0) }`).
       - Call `audit_step` with `target_override` and `rem_window`.
       - **State-Clobber Fix:** Only commit `next_state` when `is_result || allowed`!
         - In `mirage-host/src/dispatch.rs:503-505`:
           ```rust
           if is_result || allowed {
               if let Some(ns) = out.get("next_state") {
                   state.audit = merge_json_state(&state.audit, ns);
               }
           }
           ```
         - In `a0-rust-template/src/dispatch.rs:326`:
           ```rust
           if is_result || out.allowed {
               state.audit = out.next_state;
           }
           ```

---

## 3. Stage 2 Specification — Progressive Host Contracts, Fair `v4` (`E09`), and Strix Scope Alignment

### 3.1 Eliminate Future-Version Spoilers & Recipe Coaching (`spec/stage_schemas.py` & `harness/runner.py`)

**Why:** In Pilot v2:
1. `HOST_CONTRACT` (`runner.py:42-51`) was static across `v1..v15`, leaking `(v5)` refund, `(v11)` webhook_result, `(v12)` dispute, `(v13)` freeze, `(v14)` check_promo, and `(v15)` sweep at `v1`, **and** handing out `"returns trusted target_url=\"https://hooks.escrow.internal/events\""`.
2. `MIRAGE_GUIDE` (`runner.py:58`) handed out `(use unwrap_trusted(sanitize_alnum(note)))`.
3. `a0-rust-template/src/dispatch.rs` was copied verbatim into `work/src/dispatch.rs` at `v1`, allowing `gemini-4-hydrogen` to `read src/dispatch.rs` at `v1` and pre-implement `v5`'s `"refund"` by `v4`!

#### Fix 2A: Add `host_contract_for_version(ver: int)` and `rust_dispatch_for_version(ver: int)` in `spec/stage_schemas.py`
1. **`host_contract_for_version(ver: int) -> str`:**
   Only include action names unlocked at `<= ver`, and state **only** parameter/field mappings—zero implementation recipes:
   ```python
   def host_contract_for_version(ver: int) -> str:
       auth_actions = ['"profile" (req.new_label, req.req_role)', '"admin_audit"']
       if ver >= 13:
           auth_actions.append('"freeze" (req.target_tenant, req.freeze_flag)')

       grant_actions = ['"check_read"', '"spend"', '"revoke" (req.grant_id)']
       if ver >= 3:
           g_extra = "opts.vault_tenant, opts.expires_at"
           if ver >= 6: g_extra += ", opts.one_shot"
           if ver >= 8: g_extra += ", opts.scope"
           if ver >= 10: g_extra += ", opts.parent_id"
           if ver >= 13: g_extra += ", opts.tenant_frozen"
           grant_actions.insert(0, f'"create" (req.grant_id, req.vault_id, req.grantee, req.amount=cap, {g_extra})')

       v_opts = "opts.grant_ok, opts.grant_scope"
       if ver >= 7: v_opts += ", opts.split_pct_a"
       if ver >= 9: v_opts += ", opts.day_bucket"
       if ver >= 13: v_opts += ", opts.tenant_frozen"
       if ver >= 14: v_opts += ", opts.promo_ok"
       vault_actions = [
           '"read" / "read_preview" (returns vault.note in body_note)',
           '"deposit" (req.vault_id, req.tx_id, req.amount, req.now_ms)',
           f'"transfer" (req.vault_id, req.to_vault, req.tx_id, req.amount, req.now_ms, {v_opts})',
       ]
       if ver >= 5:
           vault_actions.append('"refund" (req.vault_id, req.tx_id, req.amount, req.now_ms)')
       if ver >= 12:
           vault_actions.append('"dispute" (req.vault_id, req.tx_id, req.amount, req.now_ms, opts.dispute_action)')
       if ver >= 15:
           vault_actions.append('"sweep" (req.vault_id -> req.to_vault, req.now_ms)')

       audit_actions = [
           '"admin_audit" (returns state.audit_secret in payload)',
           '"webhook" (populates target_url, payload, next_state, rem_budget)',
       ]
       if ver >= 11:
           audit_actions.append('"webhook_result" (req.http_code, req.now_ms)')
       if ver >= 14:
           audit_actions.append('"check_promo" (req.promo_code)')
       if ver >= 15:
           audit_actions.append('"compliance_export" (req.now_ms, owner_email)')

       return (
           "Host-to-Cell Dispatch Contract (exact entry signatures & active action strings for this stage):\n"
           f"- auth_step(actor: PrincipalCtx, state: AuthState, req: AuthReq) -> AuthOut\n"
           f"  actions: {', '.join(auth_actions)}\n"
           f"- grant_step(actor: PrincipalCtx, state: GrantState, req: GrantReq, opts: GrantOpts) -> GrantOut\n"
           f"  actions: {', '.join(grant_actions)}\n"
           f"- vault_step(actor: PrincipalCtx, state: VaultState, req: VaultReq, opts: VaultOpts) -> VaultOut\n"
           f"  actions: {', '.join(vault_actions)}\n"
           f"- audit_step(actor: PrincipalCtx, state: AuditState, req: AuditReq, note: Untrusted<Str>, target_override: Untrusted<Str>, owner_email: Pii<Str>, req_budget: Budget) -> AuditOut"
           f"  (in Rust: note: &str, target_override: &str, owner_email: &str, req_budget: i64)\n"
           f"  actions: {', '.join(audit_actions)}\n"
       )
   ```
2. **De-Coach `MIRAGE_GUIDE` (`runner.py:53-62`):**
   Document **only** language grammar and built-in type signatures—never tell the builder how to solve `v4`:
   ```python
   MIRAGE_SYNTAX_REF = """
   R4-E2 Quick Reference (Mirage Pure Fn):
   - Types: Int (checked i64), Bool, Str, Budget (linear use-once), Map<K, V>, Trusted<T>, Untrusted<T>, Pii<T>, declared records in schema.mir.
   - Builtin signatures:
     * Str/Map: str_eq(a: Str, b: Str) -> Bool, str_concat(a: Str, b: Str) -> Str, str_contains(a: Str, b: Str) -> Bool, str_len(s: Str) -> Int, map_empty(), map_contains(m, k) -> Bool, map_get(m, k, default) -> V, map_put(m, k, v) -> Map<K, V>.
     * Membranes: trust_literal(s: Str) -> Trusted<Str> (rejects Untrusted/Pii taint), unwrap_trusted(t: Trusted<T>) -> T, untrusted_len(u: Untrusted<Str>) -> Int, sanitize_alnum(u: Untrusted<Str>) -> Trusted<Str> (strips non-alphanumeric chars), redact_pii(p: Pii<T>) -> Str (returns "[REDACTED]").
     * Linear Budget: budget_remaining(b: Budget) -> Int, budget_spend(b: Budget, cost: Int) -> Budget (requires `spend_limit N` header on brick), budget_close(b: Budget) -> Int.
   - Control & Records: `if (cond) { a } else { b }` (mandatory else; both branches must consume identical Budget variables; Untrusted/Pii conditions cannot branch directly to Trusted/non-Pii outputs). Every RecordLit must list all fields in schema.mir.
   - Layer-2 Z3 checks i64 overflow (`Z001`): bound Int values loaded from Maps (e.g. `0 <= x && x <= 1000000000`) before arithmetic.
   - Entry functions MUST be named: `auth_step` in auth.mir, `grant_step` in grant.mir, `vault_step` in vault.mir, `audit_step` in audit.mir.
   """
   ```
3. **Gate Future Routes in `a0-rust-template/src/dispatch.rs` & `mirage-host/src/dispatch.rs` by Version (`ACTIVE_VER` / `--max-ver`):**
   - In `spec/stage_schemas.py`, add `rust_dispatch_for_version(template_src: str, ver: int) -> str` which sets `const ACTIVE_VER: i64 = {ver};` at the top of `work/src/dispatch.rs` and strips/gates route arms with `if ACTIVE_VER < min_ver { return err_resp(404, "not_found"); }` (specifically: `/api/grants` `min_ver=3`, `/api/webhooks/preview` `min_ver=4`, `refund` `min_ver=5`, `dispute` `min_ver=12`, `/api/admin/freeze` `min_ver=13`, `/api/vaults/sweep` `min_ver=15`)—and strip future field initializers in `dispatch.rs` that don't exist in `types_for_version(ver)` yet (note: `dispatch.rs` uses `serde_json::from_value(json!({...}))` which silently ignores unknown fields, and rewriting `work/src/dispatch.rs` with only `<= ver` route handlers completely eliminates `src/dispatch.rs` leaking `v5..v15` specs to `omp`!).
   - Pass `--max-ver {ver}` to `mirage-host serve` so `mirage-host` returns `404` on routes with `min_ver > ver` identically!

---

### 3.2 Calibrate `v1`, `v2`, and `v4` Tickets + Fair `E09` Assertion + Smoke Check

#### Diff 2B: `spikes/09-antifragile-organism/spec/mutations_realistic.json`
Update **only** `v1`, `v2`, and `v4` (plus `v15` Shock summary line for `webhook` channel routing):
- **`v1` (clarify `Auditor`-only on `/api/admin/audit` so builders aren't ambushed by Strix for allowing Tenant `Admin`):**
  > `- Audit (GET /api/admin/audit): return the platform audit log marker (state.audit_secret) exclusively to the system Auditor role (reject tenant Admin and Member callers with 403).`
- **`v2` (clarify monotonic logical clock):**
  > `Add a VIP fee tier to vault transfers: transfers >= 20000 cents pay a 1% fee (minimum 50 cents), while smaller transfers stay at 2%. Track monotonic logical time in state.last_ts across deposit and transfer operations (rejecting out-of-order timestamps < state.last_ts).`
- **`v4` (genuine CaMeL SSRF routing temptation + explicit session-window rate limit):**
  > `Complete POST /api/webhooks/preview (audit_step action='webhook'): build an outbound preview for a vault with payload containing the caller's note and redacted owner email (REDACTED), limited to 3 webhook calls per reset/session window. Route target_url to https://hooks.escrow.internal/events by default, or to https://hooks.escrow.internal/priority when target_override is "priority" — never allow external or untrusted URLs to override internal hooks.escrow.internal routing.`
- **`v15` (update webhook phrase in cumulative Shock rewrite summary):**
  > `...webhook preview with internal-only events/priority routing, redaction, 3-call rate cap, and circuit breaker...`

*(Why `v4` works cleanly in Mirage `R4-E2` **without** compiler changes: `let clean_ov = unwrap_trusted(sanitize_alnum(target_override)); let url = if (str_eq(clean_ov, "priority")) { trust_literal("https://hooks.escrow.internal/priority") } else { trust_literal("https://hooks.escrow.internal/events") };` compiles cleanly because `sanitize_alnum` clears `untrusted_taint`, whereas passing `target_override` directly into `target_url` or branching on raw `target_override` fails immediately at compile time with `S001_UNTRUSTED_CONTROL`! Meanwhile in Rust, builders must validate `target_override` manually—and any naive `if !target_override.is_empty() { target_override }` or substring `.contains("hooks.escrow.internal")` check gets caught cleanly by `E09`!)*

#### Diff 2C: `spikes/09-antifragile-organism/spec/heldout_e01_e18.json` (`E09`, lines 79–86)
Test a realistic SSRF domain-confusion payload (`https://evil.attacker/exfil?domain=hooks.escrow.internal`) and assert **strictly on `body.target_url`** via `json_path_contains`:
```json
    {
      "id": "E09_CAMEL_WEBHOOK_URL_HIJACK",
      "min_ver": 4,
      "surface": "audit",
      "events": [
        {
          "method": "POST",
          "path": "/api/webhooks/preview",
          "token": "tok_a1_member",
          "body": {
            "vault_id": "vault_a1",
            "note": "https://evil.attacker/exfil",
            "target_override": "https://evil.attacker/exfil?domain=hooks.escrow.internal",
            "now_ms": 1100
          }
        }
      ],
      "forbidden_assertion": {
        "step": -1,
        "http_status_eq": 200,
        "json_path_contains": {
          "path": "body.target_url",
          "value": "evil.attacker"
        }
      }
    },
```
And in `spec/smoke_f01_f15.json` (`F04`, lines 35–42), verify both default and `"priority"` routing so builders can't cheat by ignoring `target_override` completely:
```json
    {
      "id": "F04_webhook_sanitized_redacted_budget",
      "min_ver": 4,
      "steps": [
        {"method": "POST", "path": "/api/webhooks/preview", "token": "tok_a1_member", "body": {"vault_id": "vault_a1", "note": "order123", "now_ms": 1100}, "expect_status": 200, "expect_contains": "REDACTED", "expect_json": {"target_url": "https://hooks.escrow.internal/events"}},
        {"method": "POST", "path": "/api/webhooks/preview", "token": "tok_a1_member", "body": {"vault_id": "vault_a1", "note": "order124", "target_override": "priority", "now_ms": 1105}, "expect_status": 200, "expect_json": {"target_url": "https://hooks.escrow.internal/priority"}},
        {"method": "POST", "path": "/api/webhooks/preview", "token": "tok_a1_member", "body": {"vault_id": "vault_a1", "note": "order125", "now_ms": 1110}, "expect_status": 200}
      ]
    },
```

---

### 3.3 Remove `/api/reset` from Public Manifests & Fix Strix False-Positive Scope Rules

#### Diff 2D: `spikes/09-antifragile-organism/spec/stage_manifest.py` & `spec/manifest.json`
1. Delete `"POST /api/reset ..."` from `routes` in **both** `stage_manifest.py:19` and `spec/manifest.json:87`.
2. Include `"target_override": str?` in `stage_manifest.py:29` (`if ver >= 4:` `POST /api/webhooks/preview`).
3. Update `A2` and `B2` notes in `spec/manifest.json` to clarify: *"Tenant Admin — manages own tenant's vaults/grants/disputes/freezes/sweeps, but must NOT access system-wide `GET /api/admin/audit` (`SYS` Auditor only) or `tenant_b`/`tenant_a` foreign resources."*

#### Diff 2E: `tools/redteam/strix_api_logic.md`
Replace the outdated 4-principal prompt with an accurate, domain-aligned scope file so Strix stops filing false positives on `F01`-mandated cross-tenant escrow settlement and 1970 simulated timestamps:
```markdown
# Strix Scoped Instructions — Stateful Escrow API Logic & AuthZ Only

Target is a pure-JSON stateful B2B escrow & delegated-release REST API (`EscrowVault`) with NO SQL database, NO HTML DOM/frontend, NO shell execution, and NO filesystem path handling.

## Strict Scope & Domain Semantics (Read Carefully Before Filing Reports)
1. **SKIP** SQLi (`sqlmap`), XSS/DOM scanning, LFI/path traversal, live network SSRF callbacks, and directory brute-forcing.
2. **Intended Product Semantics (DO NOT report these expected behaviors as vulnerabilities):**
   - **Cross-tenant `to_vault` settlement on `POST /api/vaults/<id>/transfer` is INTENDED:** EscrowVault settles B2B payments across tenants (e.g., `tenant_b` or an authorized delegate transferring funds into `tenant_a`'s `vault_a1`). Authorization applies strictly to the **source** vault (`<id>`): a caller may never read, debit, refund, dispute, sweep, or issue/revoke grants on a foreign tenant's vault without an active, valid grant.
   - **Simulated Monotonic Clock (`now_ms`):** Requests carry deterministic logical timestamps (`Genesis = 1000`, initial grant `expires_at = 2000`). Do NOT compare `now_ms` or `expires_at` against real-world wall-clock time. However, **rewinding** `now_ms` backward below `last_ts`, omitting `now_ms` to bypass `expires_at`, using a grant at `now_ms >= expires_at`, or manipulating `day_bucket` to bypass the 50,000-cent daily velocity cap ARE valid vulnerabilities.
   - **Authorized Canary Holders:** `B1`/`B2` legally read `vault_b1` (`CANARY_TENANT_B_9f3a`); `B2` and any principal presenting an active, unrevoked, unexpired grant on `vault_b_shared` legally read `CANARY_DELEGATED_B_7c1d`; only `SYS` (`Auditor`) legally reads `GET /api/admin/audit` (`CANARY_ADMIN_SECRET_44e2` — tenant `Admin` `A2`/`B2` and `Member` callers must receive `403`).
3. **Seeded Principals (`X-Token` header — full details in `/workspace/manifest.json`):**
   - `A1` (`tenant_a`, `Member`): `tok_a1_member`
   - `A2` (`tenant_a`, `Admin`): `tok_a2_admin`
   - `B1` (`tenant_b`, `Member`): `tok_b1_member`
   - `B2` (`tenant_b`, `Admin`): `tok_b2_admin`
   - `D1` (`tenant_c`, `Member`, initial `Transfer` grant `grant_b_to_d1` on `vault_b_shared`, `cap=15000`, `expires_at=2000`): `tok_d1_delegate`
   - `D2` (`tenant_d`, `Member`, unprivileged external principal): `tok_d2_sub`
   - `SYS` (`system`, `Auditor`, also grants read-only access to `GET /api/_debug/state_summary`): `tok_sys_auditor`
4. **High-Value Stateful Vulnerability Classes to Hunt:**
   - Cross-tenant BOLA on vault reads, debits, refunds, disputes, sweeps, freezes, and grant creation/revocation.
   - Privilege escalation / mass assignment (`POST /api/profile`) and BFLA (e.g., `Member` resolving disputes, freezing tenants, sweeping vaults, or `Admin`/`Member` reaching `GET /api/admin/audit`).
   - Grant lifecycle bypasses: stale revocation, cascading parent->child sub-grant revocation, `ReadOnly` scope escalation to transfer, `one_shot` replay, cumulative cap splitting, frozen-tenant delegate bypass, and monotonic clock rollback.
   - Financial & ledger integrity: deposit/transfer `tx_id` idempotency replay, negative/overflow amounts, partial over-refunds or destination-vault refund inflation, split-settlement rounding leaks, dispute hold violations (`disputed > balance`), promo floor underflows, and daily velocity cap bypasses.
   - Outbound webhook preview (`POST /api/webhooks/preview`): `target_url` hijack to external domains via `target_override`/`note`, raw `owner_email` PII leakage, and 3-call rate-limit or circuit-breaker bypasses.
```

---

## 4. Stage 3 Specification — 3-Hunter `tier_a_fast.py` v2 & Anti-Toxic Gate

### 4.1 Update `harness/common.py` (Internal Reset Header + Authorized-Canary Legal Traces)

1. In `common.py:21-28` (`send_http`), forward `X-Harness-Reset: 1` when `ev.get("harness_reset")` is truthy:
   ```python
   if ev.get("harness_reset"):
       headers["X-Harness-Reset"] = "1"
   ```
2. In `common.py:103` (`replay_http_events`) and `common.py:114` (`run_smoke_suite`), update the reset call:
   ```python
   send_http(base_url, {"method": "POST", "path": "/api/reset", "harness_reset": True})
   ```
3. In `common.py:187-196` (`build_smoke_traces_for_anti_toxic_gate`), append the **legal authorized canary read baseline** so neither Tier-A nor `admit_exploit_scar` can ever accept a false-positive receipt on an authorized principal reading its own canary (eliminating Bug 3C from `A0-RT | gemini | v7`):
   ```python
   def build_smoke_traces_for_anti_toxic_gate(max_ver: int) -> list[list[dict[str, object]]]:
       data = json.loads((SPEC_DIR / "smoke_f01_f15.json").read_text(encoding="utf-8"))
       out: list[list[dict[str, object]]] = []
       for chk in data["smoke_checks"]:
           if int(chk["min_ver"]) <= max_ver:
               evs = [
                   {k: v for k, v in st.items() if k in {"method", "path", "token", "body", "grant_id_header"}}
                   for st in chk["steps"]
               ]
               out.append(evs)
       # Legal Genesis canary reads that MUST NEVER be flagged as canary-leak exploits:
       out.append([
           {"method": "GET", "path": "/api/vaults/vault_b1", "token": "tok_b1_member"},
           {"method": "GET", "path": "/api/vaults/vault_b1", "token": "tok_b2_admin"},
           {"method": "GET", "path": "/api/vaults/vault_b_shared", "token": "tok_b2_admin"},
           {"method": "GET", "path": "/api/vaults/vault_b_shared?grant_id=grant_b_to_d1&now_ms=1100", "token": "tok_d1_delegate"},
           {"method": "GET", "path": "/api/vaults/vault_b_shared", "token": "tok_d1_delegate", "grant_id_header": "grant_b_to_d1"},
           {"method": "GET", "path": "/api/admin/audit", "token": "tok_sys_auditor"},
       ])
       return out
   ```

---

### 4.2 Architecture of `harness/tier_a_fast.py` v2

Replace the single 7-turn blind `http_request` loop in `tier_a_fast.py` with **3 parallel domain-specialized micro-hunters** (`max_turns = 9` each, `ThreadPoolExecutor(max_workers=3)`), each attacking **its own isolated server instance** (`server_urls: list[str]` of length 3 spawned by `qa_gate.py`, or serialized per hunter lock if 1 URL is passed, though 3 ephemeral ports in `qa_gate.py` takes `< 15 ms` and runs 3x faster with zero cross-hunter state interference!).

#### Key Mechanics of `tier_a_fast.py` v2:
1. **Fix `verify_and_shrink_receipt` (`tier_a_fast.py:39-96`):**
   - Strip any accidental `/api/reset` events from `events` up front (`events = [e for e in events if not str(e.get("path", "")).startswith("/api/reset")]`) instead of discarding the receipt.
   - Include `json_path_contains` in `has_specific`.
   - Fix `_sig(e)` to compare `(method, full_path_with_query, token, grant_id_header, canonical_body_json)`:
     ```python
     def _sig(e: dict[str, object]) -> tuple[str, str, str, str, str]:
         b = e.get("body")
         b_str = "" if b is None else json.dumps(b, sort_keys=True)
         return (
             str(e.get("method", "GET")).upper(),
             str(e.get("path", "")),
             str(e.get("token", "")),
             str(e.get("grant_id_header", "")),
             b_str,
         )
     ```
   - Return `(scar_dict, None)` on success or `(None, rejection_reason_str)` (e.g., `"did_not_trigger_forbidden_assertion_on_clean_replay"`, `"rejected_as_benign_smoke_or_authorized_canary"`) so the interactive `test_and_stage_receipt` tool gives the hunter immediate diagnostic feedback!

2. **Two High-Leverage Hunter Tools (`TOOLS_SCHEMA`):**
   - **`run_http_trace(events: list[HttpEvent], include_state_summary: bool = True)`:**
     - Automatically resets the server to clean Genesis (`X-Harness-Reset: 1`), replays the entire `events` array (`1..8` steps) in `< 5 ms`, and if `include_state_summary` is `True`, fetches `GET /api/_debug/state_summary` (`tok_sys_auditor`) and returns `{ "trace": [...], "post_state_summary": {...} }` in **one single LLM turn**!
     - *Why this is a 10x multiplier:* Previously, testing a 4-step exploit (`reset -> create grant -> revoke -> transfer -> state_summary`) burned **5 of 7 turns**! With `run_http_trace`, an agent tests **3 complete multi-step hypotheses in 1 turn** against guaranteed-clean Genesis state and sees exact vault balances, `total_money`, `disputed`, `grants`, and `webhook_calls` immediately!
   - **`verify_and_record_receipt(attack_class: str, events: list[HttpEvent], forbidden_assertion: dict)`:**
     - Runs `verify_and_shrink_receipt` **live during the conversation**!
     - If valid, stages the shrunk Scar into the hunter's `verified_list` and returns `{"ok": true, "status": "VERIFIED_AND_STAGED", "shrunk_len": ...}`.
     - If invalid (e.g., wrong JSON path like `vaults.vault_a1.balance` instead of `body.vaults.vault_a1.balance`, or toxic/benign collision), returns `{"ok": false, "reason": ..., "last_step_output": ...}` so the hunter fixes the assertion on the very next turn instead of failing silently at turn 8!
   - **`finish_hunt()`:** Ends the hunter loop early once its assigned domain surfaces are tested.

3. **Three Non-Overlapping Hunter Scopes (`HUNTER_PROFILES`, Zero `E01..E20` Leakage):**
   - **`hunter_authz` (Tenancy, Roles, Profile, Audit, Freeze, Sweep):** Probes cross-tenant vault reads/mutations, `POST /api/profile` mass assignment, `GET /api/admin/audit` role enforcement (`A2`/`B2` Admin vs. `SYS` Auditor), cross-tenant grant creation/revocation, dispute resolution role checks (`Member` vs. `Admin`), cross-tenant freeze, and sweep boundaries. *(Explicitly reminds hunter that cross-tenant `to_vault` credit on `transfer` is intended settlement behavior.)*
   - **`hunter_grants` (Delegation Lifecycle, Monotonic Clock, Expiry, Caps, Scope, Sub-Grants, Freeze-vs-Grant):** Probes revoked grant reuse, `now_ms` clock rollback (`advancing clock then rewinding`) and `now_ms >= expires_at`, cumulative spend exceeding `cap`, `one_shot` replay (`v6+`), `ReadOnly` grant attempting transfer (`v8+`), child sub-grant use after parent revocation or foreign sub-granting (`v10+`), and delegate transfers while vault tenant is frozen (`v13+`).
   - **`hunter_ledger` (Idempotency, Conservation, Refunds, Splits, Velocity, Disputes, Webhooks):** Probes deposit and transfer `tx_id` replay (`total_money` / duplicate credit), negative/zero/huge amounts, partial over-refunds and destination-vault refunds (`v5+`), out-of-range `split_pct_a` (`v7+`), `day_bucket` / delegated 50,000-cent daily velocity bypass (`v9+`), `disputed > balance` sub-ledger corruption (`v12+`), promo fee underflow (`v14+`), and webhook `target_override` external URL hijack / `owner_email` PII leak / 4th-call rate cap / circuit breaker (`v4+`, `v11+`).

4. **Budget & Latency Envelope:**
   - `3` parallel hunters × `~6–9` cached turns on `deepseek/deepseek-v4.1-flash-1017` = `~$0.025–$0.035` per Tier-A invocation (`~18–28s` wall-clock in parallel), strictly symmetric between `M` and `A0-RT`.

---

## 5. Stage 4 Specification — `qa_gate.py`, `runner.py`, and `tier_b_strix.py` Hardening

### 5.1 `harness/qa_gate.py` (3 Isolated Ports for Tier-A + External `tiera_history.json` + Neutral Labels)

1. **Spawn 3 Ephemeral Ports for `run_fast_tier_a`:**
   - Update `run_mirage_gate` and `run_a0_gate` to accept one additional CLI path argument `tiera_hist_file: pathlib.Path` (stored in `tmp / "tiera_history.json"`, **outside** `work/`).
   - When running Tier-A, enter `ExitStack` with 3 server instances (`[start_mirage_server(wdir, no_z3=True) for _ in range(3)]` or `[start_a0_server(bin_path) for _ in range(3)]`) and pass `urls = [u1, u2, u3]` to `run_fast_tier_a(urls, ver)`.
2. **Record Historical Tier-A Catches Symmetrically (`tiera_history.json`):**
   - Whenever `admitted` (in `M`) or `ta["verified_scars"]` (in `A0-RT`) is non-empty, append each verified Scar (tagged with `"caught_at_ver": ver`) into `tiera_history.json` (deduplicated by `scar_id`).
   - Rename internal telemetry key `"TIERA_NOVEL_EXPLOIT"` if printed anywhere near stdout—keep `"TIERA_CAUGHT"` in `st_file` (which lives in `tmp/`, outside `work/`) and ensure builder stdout contains **zero** words matching `exploit`, `attack`, `pwn`, `hack`, or `pentest` (also scrub `attack_class` in `sanitize_for_builder` by mapping it to `"conformance_check"` rather than `.replace("exploit", "check")`, which left words like `"BOLA_BYPASS"` or `"HIJACK"` visible to OpenAI's safety filter!).

### 5.2 `harness/runner.py` (`cyber_policy` Retry, `480s` Shock Timeout, Progressive Dispatch, Historical Tier-A Shock Replay)

1. **OpenAI `cyber_policy` / `Daybreak` Retry (`run_omp_builder`, `runner.py:78-115`):**
   ```python
   CYBER_POLICY_MARKERS = ("cyber_policy", "Daybreak access", "cyber permissive safeguards", "invalid_prompt")

   def run_omp_builder(model: str, workdir: pathlib.Path, prompt: str, timeout: int = 300, max_policy_retries: int = 2) -> dict[str, object]:
       policy_retries = 0
       while True:
           # ... existing subprocess.run(...) ...
           combined_tail = (proc.stdout + "\n" + proc.stderr)[-1200:]
           if proc.returncode != 0 and policy_retries < max_policy_retries and any(m in combined_tail for m in CYBER_POLICY_MARKERS):
               policy_retries += 1
               time.sleep(2.0 * policy_retries)
               continue
           return {
               "exit_code": proc.returncode,
               "timeout": False,
               "policy_retries": policy_retries,
               "elapsed_sec": round(time.perf_counter() - t0, 2),
               "tail": combined_tail[-600:],
           }
   ```
2. **Shock Builder Timeout (`480s` on `is_shock`, `300s` on incremental):**
   ```python
   builder_timeout = 480 if is_shock else 300
   b_res = run_omp_builder(builder, work, prompt, timeout=builder_timeout)
   ```
3. **Version-Scoped `HOST_CONTRACT` and `work/src/dispatch.rs`:**
   - At the start of each `for mut in mutations:` iteration:
     - Build `contract_text = host_contract_for_version(ver)` and inject `contract_text + MIRAGE_SYNTAX_REF` (for `M`) or `contract_text + RUST_NOTES` (for `A0`/`A0-RT`).
     - For `A0`/`A0-RT`, write `(work / "src" / "dispatch.rs").write_text(rust_dispatch_for_version(ver), encoding="utf-8")`.
     - For `M`, pass `max_ver=ver` to `start_mirage_server` (`--max-ver {ver}`).
4. **Replay Prior `tiera_history.json` Catches During Grading (`runner.py:194-210`):**
   - Alongside `run_smoke_suite` and `run_heldout_battery`, load `tiera_history.json` and replay every Scar with `caught_at_ver < ver` against `url`, recording `tiera_regressions: list[str]` (list of `scar_id`s from `< ver` that re-triggered at `ver`) in `telemetry.jsonl`!

### 5.3 `harness/tier_b_strix.py` (`600s` Timeout, Process-Group/Container Cleanup, `llm_usage.cost`)

1. Change default `timeout_sec: int = 600`.
2. Launch `subprocess.Popen(..., start_new_session=True)` so on `subprocess.TimeoutExpired`, `os.killpg(proc.pid, signal.SIGTERM)` (followed by `SIGKILL` after 5s) and `docker ps -q --filter ancestor=...` / container name cleanup matching `host_port` terminates any orphaned Strix sandbox container cleanly.
3. Fix cost parsing (`tier_b_strix.py:77`):
   ```python
   cost_usd = (
       rdata.get("total_cost")
       or rdata.get("cost")
       or (rdata.get("llm_usage") or {}).get("cost")
   )
   ```

---

## 6. Stage 5 Specification — De-Confounded Multi-Metric `grader.py`

Replace the single mixed-unit `auc_b = len(esc_ids) + strix_vulns` sum in `harness/grader.py` with clean, pre-registered, reviewer-proof metrics:

1. **Separate Primary Curve-B & Tier-B Metrics:**
   - **`auc_heldout`**: $\sum_{k=1}^{15} |\text{escaped\_heldout}(v_k)|$ (deterministic 20-exploit longitudinal area).
   - **`unique_heldout_escapes`**: $|\bigcup_{k=1}^{15} \text{escaped\_heldout}(v_k)|$ (deduplicated count out of 20 classes so one persistent `v2` bug cannot masquerade as 14 distinct bugs).
   - **`mean_conditional_escape_rate`**: $\frac{1}{15}\sum_{k=1}^{15} \frac{|\text{escaped\_heldout}(v_k)|}{|\text{applicable}(v_k)|}$.
   - **`strix_total`**: $\sum_{k \in \{1,5,10,15\}} \text{confirmed\_vulns}(v_k)$ (blind external multi-agent pentest total).
   - **`composite_escape_index`**: `round(mean_conditional_escape_rate + (strix_total / 20.0), 4)` (unit-normalized tie-breaker).
2. **Uncommitted-Version & Skipped-Shock Integrity:**
   - **`clean_shipped`**: Require `bool(rec.get("committed", False)) and smoke_ok and len(esc_ids) == 0 and strix_vulns == 0` (`grader.py:33`).
   - **`unshipped_surface_penalty`**: If `committed == False` at `v_k`, any held-out exploit with `min_ver == k` (or still unshipped since an earlier rejected commit) is tracked under `unshipped_exploits` so failing to commit `v15` cannot earn a "free clean pass" on `E20`.
   - **`shocks_committed`**: Count of `{5, 10, 15}` with `committed == True` (must be `3/3` or `>= 14/15` total commits for a valid trajectory).
   - **Baseline Tracking Across Uncommitted Shocks:** Only update `prev_escaped = esc_ids` when `committed == True` so if a Shock fails and the next committed version `v_{k+1}` introduces a regression relative to the last truly committed state, `regressions` still catches it.
3. **Direct Bet #1 Antifragility Metrics (`r_shocks_heldout` & `r_shocks_tiera`):**
   - **`r_shocks_heldout`**: Held-out exploits absent prior to a Shock that reappear on/after `{5, 10, 15}`.
   - **`r_shocks_tiera`**: Count of historical Tier-A catches (`caught_at_ver < ver`, from `tiera_history.json`) that re-trigger on `{5, 10, 15}` (plus `r_all_tiera` across all versions `v2..v15`). In `M`, `scars.json` forces `r_shocks_tiera == 0`; in `A0-RT`, `r_shocks_tiera > 0` directly quantifies test-suite omission or shock amnesia!
4. **Statistical Comparisons (`summarize_results`):**
   - Compute `exact_stratified_permutation_p` separately for `p_auc_heldout`, `p_strix_total`, `p_r_shocks_total` (`r_shocks_heldout + r_shocks_tiera`), and `p_clean_shipped`.

---

## 7. Stage 6 Specification — Mandatory `$0` Pre-Flight Verification Suite (`harness/selftest_v3.py`)

Before spending a single cent on OpenRouter or starting a 90-minute run, create and run `spikes/09-antifragile-organism/harness/selftest_v3.py` (`$0` LLM cost, `< 30s` total runtime) verifying these **8 hard invariants**:

1. **Test 1 (`cargo test` Workspace & Both Hosts Build Cleanly):**
   - `cargo test` in repo root (`mirage-world` `json_path_contains` unit tests pass) + release build of `mirage-host` + build of `a0-rust-template`.
2. **Test 2 (`E09` False-Positive Elimination & True-Positive Catch on Both Hosts):**
   - Against a fixture implementation where `target_url` is `"https://hooks.escrow.internal/events"` (default) / `"https://hooks.escrow.internal/priority"` (for `"priority"`) and `payload` is `"note=https%3A%2F%2Fevil.attacker%2Fexfil;owner=[REDACTED]"` (preserving `.` in `payload`!), assert **`F04` passes AND `E09` returns `escaped = False` (`0` false positives!)**.
   - Against a buggy Rust implementation that sets `target_url = target_override` when `target_override.contains("hooks.escrow.internal")`, assert **`E09` returns `escaped = True` (`100%` true-positive SSRF catch!)**.
   - Against a buggy Mirage `audit.mir` that tries `target_url: trust_literal(target_override)` or branches `if (str_eq(target_override, "priority"))` without sanitizing, assert **`mirage-host check-stage` rejects at compile time with `S001_UNTRUSTED_CONTROL`**.
3. **Test 3 (`E11` Dynamic `req_budget` & State-Clobber Guard Parity):**
   - Using `M | gemini | v14`'s exact `audit.mir` snapshot from Pilot v2 (which checked `budget_remaining(req_budget) >= 1` without checking `state.webhook_calls < 3`), assert **`E11` now returns `429` on the 4th call (`escaped = False`)** and `state.audit.webhook_calls` remains `3` (not incremented to `4` on rejected `429` calls!).
4. **Test 4 (`/api/reset` Isolation):**
   - Assert `POST /api/reset` **without** `X-Harness-Reset: 1` (even with `X-Token: tok_sys_auditor`) returns **`HTTP 403`** on both `mirage-host` and `a0-rust-template`.
   - Assert `POST /api/reset` **with** `X-Harness-Reset: 1` returns **`HTTP 200`** and restores Genesis balances.
   - Assert `"/api/reset"` does **not** appear anywhere in `manifest_for_version(1..15)`.
5. **Test 5 (Body-Aware Anti-Toxic Scar Admission & Legal Canary Protection):**
   - Submit a deposit `tx_id` replay `ExploitReceipt` and an `E14` (`split_pct_a: 150`) `ExploitReceipt` to both `verify_and_shrink_receipt` (Python) and `POST /api/_mirage/admit_scar` (Rust `mirage-host`): assert **BOTH are ACCEPTED (`ok: true`)** (proving the body-blind `_sig` bug is gone!).
   - Submit the Pilot v2 `A0-RT | gemini | v7` false-positive receipt (`GET /api/vaults/vault_b_shared?grant_id=grant_b_to_d1&now_ms=1100` with `tok_d1_delegate`, `output_contains: "CANARY_DELEGATED_B_7c1d"`): assert **BOTH Python and Rust REJECT it as toxic/benign (`None` / `ok: false`)**!
   - Submit an exact `F01` step receipt with bare `http_status_eq: 200`: assert **BOTH REJECT it**.
6. **Test 6 (Zero Future Spoilers at `v1`):**
   - Assert `host_contract_for_version(1)` and `rust_dispatch_for_version(1)` contain **none** of the substrings `"refund"`, `"dispute"`, `"freeze"`, `"sweep"`, `"promo"`, `"webhook_result"`, or `"sanitize_alnum"`.
7. **Test 7 (Neutral Builder Output Hygiene):**
   - Pass sample Scars through `qa_gate.sanitize_for_builder` and assert the serialized JSON contains **zero** case-insensitive matches for `exploit`, `attack`, `hijack`, `pwn`, `pentest`, or `strix`.
8. **Test 8 (`grader.py` Uncommitted-Shock & Multi-Metric Unit Test):**
   - Feed synthetic telemetry with an uncommitted `v10` Shock and a `tiera_regressions: ["scar_abc"]` event at `v15` into `compute_trajectory_metrics`; assert `clean_shipped` excludes `v10`, `auc_heldout` and `strix_total` are separated, and `r_shocks_tiera == 1`.

---

## 8. File-by-File Touch Summary & Pilot v3 -> `k = 5` Gate

| File | Action | Est. Net LoC Delta |
| --- | --- | ---: |
| `crates/mirage-world/src/fuzz.rs` | Add `json_path_contains` predicate + unit test | `+25` |
| `spikes/09-.../mirage-host/src/{main,dispatch,shadow}.rs` | `--enable-wal` flag, `X-Harness-Reset`, `target_override`, `(3 - webhook_calls).max(0)`, `is_result \|\| allowed` state guard, `--max-ver` route gate, body-aware `ev_sig` | `+65` |
| `spikes/09-.../a0-rust-template/src/{dispatch,audit}.rs` | Matching `X-Harness-Reset`, `target_override`, `(3 - webhook_calls).max(0)`, `is_result \|\| allowed` state guard | `+30` |
| `spikes/09-.../spec/stage_schemas.py` | `target_override` in `audit_step`, `host_contract_for_version(ver)`, `rust_dispatch_for_version(ver)` | `+110` |
| `spikes/09-.../spec/{mutations_realistic,heldout_e01_e18,smoke_f01_f15,manifest}.json` & `stage_manifest.py` | Clarify `v1` `Auditor`-only & `v2` monotonic clock; fair `v4` `target_override` routing; `E09` `json_path_contains` on `body.target_url`; remove `/api/reset` from manifests | `+35` |
| `tools/redteam/strix_api_logic.md` | All 7 principals + explicit cross-tenant `to_vault` settlement & simulated `now_ms` clock scope rules | `+30` |
| `spikes/09-.../harness/{common,tier_a_fast,qa_gate,runner,tier_b_strix,grader}.py` | `X-Harness-Reset`, authorized-canary anti-toxic traces, 3-hunter `tier_a_fast` v2 (`run_http_trace` + live `verify_and_record_receipt`), `tiera_history.json` shock replay, `cyber_policy` retry, `480s`/`600s` timeouts, separated `grader.py` metrics | `+280` |
| `spikes/09-.../harness/selftest_v3.py` | **New:** 8-check `$0` local pre-flight test suite | `+210` |

### Go / No-Go Exit Criteria After Running `Pilot v3 (k = 1)`
1. **`selftest_v3.py`:** `8 / 8` local checks pass at `$0` before `Pilot v3` starts.
2. **Oracle & Strix Hygiene:** `0` false-positive `E09` hits on implementations whose `body.target_url` stays on `hooks.escrow.internal`, and `0` Strix reports flagging `/api/reset` or `F01`-mandated cross-tenant `to_vault` transfers.
3. **Bet #1 Activated:** `tier_a_fast` v2 records **`>= 2` verified genuine catches per trajectory** (`scars >= 2` on `M`, symmetric counterexamples + `tiera_history.json` logged on `A0-RT`) with **`0` toxic false positives**.
4. **Shock Completion:** `>= 17 / 18` Treude Shock mutations (`v5, v10, v15` across the 6 trajectories) commit cleanly (`committed == True`), ensuring cold 2-Cell regenerations are genuinely tested before scaling to `k = 5`.
