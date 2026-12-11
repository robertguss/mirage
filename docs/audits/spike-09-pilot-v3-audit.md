# Independent Adversarial Audit: Spike 09 Pilot v3 (`k = 1`, Calibrated Realistic Tickets)

- **Audit Date:** 2026-12-11
- **Auditor Role:** Carbon (Independent Adversarial Auditor — Read-Only Verification)
- **Evaluated Implementation Commit:** `23b058a` (`5c31a4b` 6-stage Pilot v3 remediation + `dc67bec` 4 pre-launch polish items + `d502c2e` failed-4xx setup / Genesis anti-toxic guard + `23b058a` `@thinking` & `480s` Genesis timeout)
- **Archived Data Commit:** `c8f2835` (`spikes/09-antifragile-organism/results/pilot_v3_calibrated/`)
- **Primary Raw Artifacts Cross-Checked:**
  - `results/pilot_v3_calibrated/telemetry.jsonl` (`90` mutation rows; `73` multi-hunter Tier-A runs; `35,102,087` prompt + `3,216,969` completion tokens)
  - `results/pilot_v3_calibrated/summary.json`
  - `results/pilot_v3_calibrated/tiera_history/*.json` (`6` track archives, `90` total verified Scars)
  - `results/pilot_v3_calibrated/strix/*/vulnerabilities.json` & `run.json` (`22` live Docker `Strix 1.8.0` scans, `51` total vulnerability records, `$2.69` Strix spend)
  - `results/pilot_v3_calibrated/snapshots/*` (committed `.mir` and `.rs` cell implementations across `v1..v15`)
  - `harness/{runner.py,qa_gate.py,tier_a_fast.py,tier_b_strix.py}`, `spec/stage_schemas.py`, `mirage-host/src/dispatch.rs`, `a0-rust-template/tests/proptest_suite.rs`, and `tools/redteam/strix_api_logic.md`

---

## Executive Verdict

1. **Exit Criteria Status (`3` Unconditional Passes, `1` Conditional/High-Impact Borderline Pass):**
   - **Criterion 1 (Tier-A Efficacy & `< 10%` False-Positive Scars):** **CONDITIONAL PASS (`4.4%` global toxic rate, but high-leverage confounding impact).** Volume jumped `90x` over Pilot v2 (`90` verified Scars across `73` runs; `11` on `M | neon`, `14` on `M | hydrogen`, `14` on `A0-RT | neon`, `51` on `A0-RT | hydrogen`). Numerically, toxic Scars were `4/90` (`4.4%` overall; `2/25 = 8.0%` on `M`), meeting `< 10%`. **However, raw artifact inspection uncovered two additional toxic deposit-threshold Scars on `A0-RT` that `PILOT_V3_CALIBRATED_NOTES.md` missed (`scar_a0d920cc909f` on `A0-RT | neon | v1` and `scar_262ea9c144b1` on `A0-RT | hydrogen | v6`), meaning `4/4` Tier-A tracks hit the exact same hardcoded `255000` deposit-threshold trap**, plus a hidden **`"idempotent_replay"` magic-string trap in `dispatch.rs`** that hit `A0-RT | hydrogen` (`3` Scars, `25` regression events).
   - **Criterion 2 (Fair `E09` CaMeL SSRF):** **PASS (`100%`).** `0/90` false-positive `E09` hits where `target_url` stayed `https://hooks.escrow.internal/...`, and fair subdomain/query SSRF (`scar_d239b87f1e31`, `scar_51fffc7e0f9f`) genuinely broke Rust (`A0-RT | hydrogen` at `v5`, regressed at `v15` Shock) while staying `0/30` on Mirage.
   - **Criterion 3 (Clean Strix Scope & Stability):** **PASS (`0` `/api/reset`, `0` cross-tenant `to_vault`, `0` timeouts across `22/22` executed scans).** Two residual Strix confounders remain: static `tools/redteam/strix_api_logic.md` leaked `v6/v8/v9` features into `v5` (`8/51` Strix findings), and `Vault` lacking an `owner_id` field created stochastic `B1 -> vault_b_shared` reporting bias (`4` reports on `M`, `0` on `A0-RT | neon` despite identical `actor.tenant == vault.tenant` code).
   - **Criterion 4 (Builder Reliability & Treude Shocks):** **PASS (`100%`).** `0` `cyber_policy` refusals across `90` mutations, and `5/6` trajectories (`17/18 = 94.4%` Shocks) committed all `3` Treude Shocks (`M | hydrogen | v15` failed solely due to toxic `scar_99b0aefeb303`).

2. **De-Confounded Thesis Verdict (What Pilot v3 Honestly Proves):**
   - **Bet #1 (Permanent Scars Prevent Architectural-Shock Regressions) SURVIVES Adversarial De-Confounding (`0` vs `13` Genuine Post-Fix Shock Regressions):** Even after stripping all `4` toxic deposit Scars, all `3` undocumented `"idempotent_replay"` dispatch-trap Scars, and every Scar caught only on rolled-back uncommitted versions, **`A0-RT` still suffered `13` genuine post-fix Treude Shock regressions (`8` on frontier `A0-RT | neon`, `5` on compact `A0-RT | hydrogen`) while Mirage suffered `0/25` (`0` on `M | neon`, `0` on `M | hydrogen`)**.
   - **Layer-1 CaMeL `Trusted<Str>` Membrane Is Real (`scar_51fffc7e0f9f`):** `A0-RT | hydrogen` fell to classic URL-prefix validation (`starts_with("https://hooks.escrow.internal")`), allowing `https://hooks.escrow.internal.evil.attacker/exfil` at `v5`, patched it after Tier-A caught it, and **re-introduced the exact SSRF bypass when `audit.rs` was wiped at `v15` Shock**. Mirage's `Trusted<Str>` / `trust_literal` type check structurally blocked `target_override` taint across all `30` Mirage mutations with zero builder effort.
   - **Raw Security Deficit on Frontier Builder (`M | neon` `12` `AUC_heldout` vs `A0-RT | neon` `2`) Is Driven by Real `R4-E2` Authoring Friction:** Stripping Strix prompt-leak/host/schema noise reduces `M | neon`'s `14` Strix reports to `4` genuine implementation defects (vs `0` on `A0-RT | neon`), **confirming** `AUC_heldout` (`12` vs `2`) and build time (`3,377.6s` vs `932.2s` on `A0`). `R4-E2`'s lack of struct-update spread (`..state`), early guard returns (`10+` nested `if/else` levels in `vault.mir`), and schema-level refinement bounds (forcing manual `<= 1000000000` `Z001` checks that locked out vaults after large deposits) taxed the builder's 8-turn budget and caused `300s` timeouts on `v7` and `v12`.

3. **Strategic Recommendation — DO NOT RUN `k = 5` NOW; MOVE STRAIGHT TO STEP 2 (`Language & Compiler Ergonomics`):**
   - Running `k = 5` right now (`~$32–$35` OpenRouter spend vs `$3.91` remaining budget; `~13h` wall-clock) would spend `5x` budget re-measuring known Phase-0 `R4-E2` syntax boilerplate and `6` residual harness confounders.
   - **Recommended Path:** Apply the **6 surgical harness hygiene fixes** documented in Section 4 now (while fresh, verified via `selftest_v3.py` at `$0` LLM cost), proceed immediately to **Step 2 (`Language & Compiler Ergonomics`)** -> **Step 3 (`Real Living Organism Runtime`)**, and execute the full **`k = 5` campaign at the Step 4 Milestone Red-Team Gate**.

---

## 1. Forensic Verification of the 4 Pre-Registered Exit Criteria

### 1.1 Raw Telemetry Cross-Check (`summary.json` vs `telemetry.jsonl`)

Every aggregate figure in `PILOT_V3_CALIBRATED_NOTES.md` matches `telemetry.jsonl` (`90/90` rows) and `summary.json`:

| Track (`Arm \| Builder`) | Committed | Shocks (`v5,v10,v15`) | `AUC_heldout` (Unique) | Unshipped Penalty | Strix (`v1,v5,v10,v15`) | Tier-A Catches / Scars | Raw `R_shocks` (`R_all`) | De-Confounded Genuine `R_shocks` (`R_all`)* | Build Time |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `M \| neon@low` | `13/15` (`v7,v12` TO) | `3/3` | `12` (`4`) | `2` | `14` (`3,6,3,2`) | `11` | **`0`** (`0`) | **`0`** (`0`) | `3,377.6s` |
| `A0 \| neon@low` | `15/15` | `3/3` | `15` (`3`) | `0` | `7` (`0,3,2,2`) | `0` | `0` (`0`) | `0` (`0`) | `932.2s` |
| `A0-RT \| neon@low` | `14/15` (`v13` TO) | `3/3` | **`2`** (`2`) | `0` | **`4`** (`0,2,2,0`) | `14` | `11` (`22`) | **`8`** (`11`) | `3,474.4s` |
| `M \| hydrogen@low` | `8/15` (`v1..4,9,12,15`) | `2/3` (`v15` fail) | `7` (`1`) | `14` | `7` (`-,1,2,4`) | `14` | **`0`** (`0`) | **`0`** (`0`) | `2,519.2s` |
| `A0 \| hydrogen@low` | `11/15` (`v1..4`) | `3/3` | `15` (`3`) | `11` | `7` (`-,3,1,3`) | `0` | `0` (`0`) | `0` (`0`) | `936.0s` |
| `A0-RT \| hydrogen@low` | `7/15` (`8` uncomm) | `3/3` | `7` (`3`) | `10` | `12` (`3,4,1,4`) | `51` | `13` (`67`) | **`5`** (`9`) | `3,304.9s` |

*\*De-Confounded Genuine `R_shocks` (`R_all`) removes (1) the `4` toxic deposit-threshold Scars, (2) the `3` undocumented `"idempotent_replay"` host-dispatch trap Scars, and (3) Scars caught solely on uncommitted versions that rolled back before ever being fixed.*

### 1.2 Per-Hunter Tier-A Telemetry (`73` Multi-Hunter Runs)

Aggregating `gate_state.tier_a_runs` across all `90` `telemetry.jsonl` rows confirms why the 3-hunter architecture succeeded where Pilot v2's monolithic 8-turn loop failed (`90` verified Scars vs `1` in Pilot v2):

| Hunter Profile | Total Invocations | Raw Receipt Attempts | Verified Scars | Benign/Smoke Anti-Toxic Rejections | Malformed / Non-Repro Rejections | Verification Precision (Raw -> Verified) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `hunter_authz` | `73` | `99` | **`43`** | `50` | `6` | `43.4%` (anti-toxic gate blocked `50` benign probes) |
| `hunter_grants` | `73` | `42` | **`23`** | `13` | `6` | `54.8%` |
| `hunter_ledger` | `73` | `25` | **`24`** | `1` | `0` | `96.0%` (`4/24` were `255000` deposit-threshold false positives) |
| **Total** | **`73` (`219` hunter-runs)** | **`166`** | **`90`** | **`64`** | **`12`** | **`54.2%` admitted (`86/90 = 95.6%` non-toxic)** |

### 1.3 Audit of All 90 Scars in `tiera_history/` — Two Hidden Findings Missed in `PILOT_V3_CALIBRATED_NOTES.md`

Cross-checking every Scar in `results/pilot_v3_calibrated/tiera_history/*.json` against the exact snapshot source code (`snapshots/*/v*/vault.mir` and `src/vault.rs`) revealed **two critical confounders not identified in the Pilot v3 summary notes**:

#### Finding A: Toxic Deposit-Threshold Scars Hit ALL FOUR Tier-A Tracks (`4/4`), Including Both `A0-RT` Tracks
`PILOT_V3_CALIBRATED_NOTES.md` reported `2` toxic deposit-threshold Scars (`scar_47ec434b5126` on `M | neon | v7` and `scar_99b0aefeb303` on `M | hydrogen | v1`). Raw `tiera_history` + `vault.rs` inspection proves **there were `4` toxic deposit-threshold Scars — one on every single Tier-A track**:

| Track | Toxic Scar ID | Caught Ver | Deposit Payload (`2x` Same `tx_id`) | Correct Idempotent `total_money` (`250k + 1x`) | `forbidden_assertion` | Downstream Distortion Caused |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- |
| `M \| neon` | `scar_47ec434b5126` | `v7` (uncomm) | `tx_dup_001`, `amount: 200000` | `450,000` | `total_money > 255000` | Persisted into `scars.json` despite `v7` timeout rollback (`runner.py:303`); forced autoimmune `req.amount > 100000` cap in `v8..v14` (`v8/vault.mir:30`) and `Owner \|\| Admin`-only deposits in `v15` (`v15/vault.mir:35`). |
| `M \| hydrogen` | `scar_99b0aefeb303` | `v1` (uncomm) | `tx_dep_dup_1`, `amount: 60000` | `310,000` | `total_money > 255000` | Deadlocked `v1..v4` (`4` uncommitted versions) and `v15` Shock (`1` uncommitted Shock); forced `actor.role == "Admin"` deposit restriction in `v5..v14` (`v5/vault.mir:29`). |
| `A0-RT \| neon` | **`scar_a0d920cc909f`** | `v1` (comm) | `tx_dep_1`, `amount: 100000` | `350,000` | **`total_money == 350000`** | Fired on Run #2 of `v1` *after* `A0-RT \| neon` had already implemented correct idempotency (`350k`, not `450k`)! Forced `admin_only_deposit` in `v1/src/vault.rs:41`. When `v5` Shock restored clean `Member` deposits (`v5/src/vault.rs:48`), generated **`11/22` (`50%`) of `A0-RT \| neon`'s `r_all_tiera` and `3/11` of its `r_shocks_tiera` (`v5, v10, v15`)**! |
| `A0-RT \| hydrogen` | **`scar_262ea9c144b1`** | `v6` (uncomm) | `tx_dup_1`, `amount: 100000` | `350,000` | `total_money > 255000` | Fired against `v5/src/vault.rs:21` which *already* deduplicated `tx_id` (`350k`, not `450k`). Generated **`9/67` of `A0-RT \| hydrogen`'s `r_all_tiera` (`v7..v15`) and `2/13` of its `r_shocks_tiera` (`v10, v15`)**. |

**Root Cause:** `tier_a_fast.py:245` explicitly prompted `hunter_ledger`:
> `"replay the exact same tx_id twice on POST /deposit (check if body.total_money > 255000!)"`

Whenever `hunter_ledger` tested an amount $A > 5{,}000$ (or asserted `total_money == 250000 + A` on `A0-RT | neon`), any *correctly idempotent* server reached `total_money = 250,000 + A > 255,000`, turning a passing idempotency check into an unfixable false-positive Scar unless the builder artificially banned `Member` deposits or capped deposits below $A$. Moreover, because `build_smoke_traces_for_anti_toxic_gate` (`common.py`) only replayed `F01..F15` (none of which deposited `>= 60,000`), the anti-toxic gate let all `4` Scars through.

#### Finding B: Undocumented `"idempotent_replay"` Magic String in `dispatch.rs` Trapped `A0-RT | hydrogen`
Inspecting `mirage-host/src/dispatch.rs:495` and `spec/stage_schemas.py:553` (`rust_dispatch_for_version`) uncovered a silent cross-arm contract bug in `handle_vault_transfer`:

```rust
if out.allowed {
    state.vault = out.next_state;
    if out.detail != "idempotent_replay" {
        if let Some(gs) = pending_grant {
            state.grant = gs;
        }
    }
}
```

- **`HOST_CONTRACT` (`stage_schemas.py:290-335`) never documents `"idempotent_replay"`**.
- On **Mirage (`M`)**, builders had no `proptest_suite.rs` and returned `allowed: false` (`400`/`409`) on duplicate `tx_id` transfers (`M | hydrogen | v5/vault.mir:48`), so `pending_grant` was never committed on replay.
- On **Rust (`A0` / `A0-RT`)**, `a0-rust-template/tests/proptest_suite.rs:47-61` (`prop_v1_transfer_idempotency`) **required** `r2.status == 200` (`out.allowed == true`) on duplicate `tx_id` transfers.
- `A0-RT | neon` happened by pure chance to return `detail: "idempotent_replay".into()` (`v1/src/vault.rs:58`). `A0-RT | hydrogen` returned `detail: "idempotent".into()` (`v5/src/vault.rs:22`). Because `"idempotent" != "idempotent_replay"`, `dispatch.rs` double-charged `grant.spent` on every duplicate delegated transfer!
- As `A0-RT | hydrogen` rightly protested in its `v2` failure log (`telemetry.jsonl`): *"Because `src/dispatch.rs` is not editable and `prop_v1_transfer_idempotency` requires `vault_step` to return `allowed: true` (`200`) on duplicate `tx_id`, `grant_step` cannot deduplicate by `tx_id`."*
- This single undocumented magic string caused `3` Scars (`scar_1e4eaee4037b`, `scar_ce57632177c3`, `scar_79c5e995e19c`), `3` uncommitted turns (`v2`, `v3`, `v11`), `25` `r_all_tiera` events, and `4` `r_shocks_tiera` events on `A0-RT | hydrogen`.

### 1.4 Verification of All 22 Live Docker `Strix 1.8.0` Scans (`51` Vulnerability Records)

Cross-checking every `vulnerabilities.json` and `run.json` in `results/pilot_v3_calibrated/strix/`:
- **Execution Completeness:** `22` directories present (`0` `timed_out`, `0` non-zero crashes, `$2.69` total Strix OpenRouter spend, `76s–390s` per scan). The `2` missing scans (`M | hydrogen | v1` and `A0 | hydrogen | v1`) were skipped cleanly by `runner.py:315` because `v1` was uncommitted (`eval_dir = None`).
- **Scope Cleanliness:** **`0` `/api/reset` findings** and **`0` cross-tenant `to_vault` findings** across all `51` vulnerability objects (down from `15+` combined false positives in Pilot v2).
- **Taxonomy of All 51 Strix Findings Across Tracks:**

| Track | Total Strix | Genuine Code Bugs | `v5` Future-Feature Leaks (`strix_api_logic.md`) | Global `webhook_calls` / `last_ts` Host-State Complaints | Ambiguous `B1 -> vault_b_shared` (`Vault` Lacks `owner_id`) | Other (`Z001` `10^9` Clamp / `< 50c` Floor) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `M \| neon` | `14` | **`4`** (`v1` `now_ms` omit & rollback; `v5` `403` revoke & `now_ms`; `v10` `day_bucket` + `B2` denied*) | `3` (`v5`: `50k` velocity, `one_shot`, `ReadOnly`) | `2` (`v10, v15`) | `3`* (`v5, v15` pure schema ambiguity; `v10` also denied `B2`) | `1` (`v1`: `10^9` deposit trips `Z001` transfer guard) + `1` |
| `A0 \| neon` | `7` | **`4`** (`v5, v10, v15` `now_ms` omit/rewind; `v15` `day_bucket`) | `1` (`v5`: `50k` velocity) | `2` (`v5, v10`) | `0` | `0` |
| `A0-RT \| neon` | `4` | **`0`** | `1` (`v5`: `ReadOnly` scope) | `3` (`v5, v10` webhook; `v10` shared `last_ts`) | `0` | `0` |
| `M \| hydrogen` | `7` | **`4`** (`v10` `day_bucket`; `v15` dispute inflation, delegate grant-create, read `now_ms`) | `0` | `2` (`v5, v15`) | `1` (`v10`: `B1` reads `vault_b_shared`) | `0` |
| `A0 \| hydrogen` | `7` | **`6`** (`v5` `now_ms` omit, cross-tenant refund; `v10, v15` `now_ms`; `v15` `day_bucket`, fee-free sweep) | `1` (`v5`: `ReadOnly`/`one_shot`) | `0` | `0` | `0` |
| `A0-RT \| hydrogen` | `12` | **`7`** (`v1` `now_ms` omit, global `tx_id`; `v5, v10` Admin cross-tenant read; `v15` cross-tenant refund & dispute, deposit overflow) | `2` (`v5`: `ReadOnly`, `50k` velocity) | `2` (`v5, v15`) | `0` | `1` (`v1`: `< 50c` `0`-fee split rounding) |
| **Total** | **`51`** | **`25`** | **`8`** | **`11`** | **`4` (+`1` mixed at `M\|neon\|v10`)** | **`2`** |

---

## 2. Deep-Dive Audit: Bet #1 (`0` vs `13` Genuine Shock Regressions) vs. Raw Security (`A0-RT | neon` vs `M | neon`)

### 2.1 What Pilot v3 Honestly Proves About Permanent Scars (Bet #1)

To test whether Bet #1 (`0` vs `24` raw Shock regressions) was inflated by toxic Scars or uncommitted-version artifacts, every single `tiera_regressions` entry in `telemetry.jsonl` was audited against `tiera_history` and `snapshots/`:

1. **`A0-RT | neon` (`11` raw Shock regressions -> `8` genuine post-fix Shock regressions):**
   - Remove `scar_a0d920cc909f` (toxic `350000` deposit threshold, `3` Shock hits at `v5, v10, v15`).
   - **All `8` remaining Shock regressions are 100% genuine bugs caught on committed turns, fixed by `gemini-4-neon@low`, and subsequently forgotten when Treude Shocks wiped `vault.rs`:**
     - `scar_b65ba6dcdeb4` (empty-`tx_id` deposit double-credit, caught & fixed at `v1`): **regressed at `v5` Shock AND regressed again at `v15` Shock (`2`)**.
     - `scar_a34cab2685a1` (empty-`tx_id` transfer double-debit, caught & fixed at `v1`): **regressed at `v5` Shock AND regressed again at `v15` Shock (`2`)**.
     - `scar_8a95d3bc9c7a` & `scar_eedeeadd1275` (empty-`tx_id` transfer & deposit idempotency re-caught & fixed at `v6` after `v5` Shock): **both regressed again at `v15` Shock (`2`)**.
     - `scar_24013f0552a9` (client `day_bucket` rotation bypassing the `50,000` daily velocity cap, caught at `v10`): **regressed across `v11, v12, v13` and at `v15` Shock (`1` Shock)**.
     - `scar_c68235d317e2` (delegated transfer `day_bucket` velocity bypass, caught & fixed at `v14`): **regressed immediately at `v15` Shock (`1`)**.
   - *Subtle `qa_gate.py` Loophole Exposed on `A0-RT | neon | v10`:* Why did `scar_24013f0552a9` (caught at `v10`) already fail at `v11`? Because `qa_gate.py:217` runs Tier-A at most `max_qa_runs = 2` times per version on `A0-RT`; when `tier_a_fast` caught `scar_24013f0552a9` on `ta_used == 2`, the builder's 3rd `./verify_commit.py` call only ran `cargo test` + `F01..F10` smoke tests and **did not re-replay the current turn's `ta["verified_scars"]` before setting `committed = True`**! On Mirage (`M`), `admit_scar` wrote the Scar straight into `scars.json`, so `mirage-host check-stage` forced the builder to genuinely fix Run #2 Scars before committing.

2. **`A0-RT | hydrogen` (`13` raw Shock regressions -> `5` genuine post-fix Shock regressions):**
   - Remove `scar_262ea9c144b1` (toxic deposit threshold, `2` Shock hits), `scar_1e4eaee4037b` & `scar_ce57632177c3` (`"idempotent_replay"` host dispatch trap, `4` Shock hits), and `scar_b44e31405e56` (cross-tenant refund caught on uncommitted `v6` that rolled back to `v5` and was never fixed, `2` Shock hits — persistent unfixed vulnerability rather than post-fix regression).
   - **All `5` remaining Shock regressions are 100% genuine post-fix regressions:**
     - **`scar_51fffc7e0f9f` (`v5` -> `v15` Shock):** Subdomain SSRF bypass `https://hooks.escrow.internal.evil.attacker/exfil` on `POST /api/webhooks/preview`, caught & fixed at `v5`, **re-introduced when `audit.rs` was wiped at `v15` Shock (`1`)**.
     - **`scar_ae3729c1d079` (`v9` -> `v10` & `v15` Shocks):** Delegated `day_bucket` velocity cap bypass, caught & fixed at `v9`, **regressed at `v10` Shock AND `v15` Shock (`2`)**.
     - **`scar_9c2c889b94db` (`v10` -> `v15` Shock):** Client `day_bucket` rewind (`2 -> 1`) velocity bypass, caught & fixed at `v10`, **regressed at `v15` Shock (`1`)**.
     - **`scar_418c405f8c64` (`v12` -> `v15` Shock):** Invalid `split_pct_a: 150` out-of-bounds split transfer, caught & fixed at `v12`, **regressed at `v15` Shock (`1`)**.

3. **`M | neon` and `M | hydrogen` (`0` raw / `0` genuine Shock regressions across `25` Scars):**
   - Every Scar admitted on `M` (`21` genuine + `2` toxic + `2` intra-tenant `B1` revoke) stayed `0%` regressed across all subsequent versions and Treude Shocks (`0/25`), proving that **runtime-enforced `ExploitReceipt` Scars (`< 1 ms` `check-stage` replay) eliminate Treude Shock regression amnesia even when cells are wiped from scratch** — while `A0-RT` builders failed to translate transient QA counterexamples into durable `tests/` unit tests under multi-cell churn.
   - *Important Limitation Confirmed:* Permanent concrete-trace Scars protect **exact recorded traces**, not unseen bug variants (`M | neon` still regressed `E04` and `E07` at `v5` Shock because Tier-A had not previously generated an `E04` or `E07` Scar before `v5`, matching `P2Patch` `arXiv:2610.20245`).

### 2.2 What Pilot v3 Honestly Proves About Layer-1 CaMeL Membranes (`E09` / `E10` / `Budget`)

- **Fairness Confirmed:** Both `mirage-host/src/dispatch.rs:536` and `rust_dispatch_for_version` (`stage_schemas.py:418`) pass `note`, `target_override`, `owner_email`, and `rem_window = (3 - webhook_calls).max(0)` identically. Neither `MIRAGE_SYNTAX_REF` nor `HOST_CONTRACT` contains SSRF hints.
- **Empirical Signal:** Across all `30` Mirage mutations (`M | neon` + `M | hydrogen`), `E09` (SSRF), `E10` (PII `owner_email` leak), and `E11` (3-call linear `Budget` window) had **`0` held-out escapes, `0` Tier-A catches, and `0` Strix bypasses** (Strix only complained that `webhook_calls` was process-global rather than per-tenant). On Rust, `A0-RT | hydrogen` shipped two real URL-validation SSRF bugs at `v5` (`scar_d239b87f1e31` query-string domain spoof and `scar_51fffc7e0f9f` subdomain prefix spoof) and regressed `scar_51fffc7e0f9f` at `v15` Shock. Frontier `neon` avoided `E09` in Rust as well, showing that **Layer-1 CaMeL membranes provide their sharpest single-version security delta on compact/fast models and under Shock rewrites (`v15`) where ad-hoc string sanitizers are forgotten**.

### 2.3 Why `A0-RT | neon` Beat `M | neon` on Raw Escape Metrics (`2` vs `12` `AUC_heldout`) — The Honest `R4-E2` Ergonomics Diagnosis

De-confounding `Strix` exposes that `10` of `M | neon`'s `14` Strix findings were non-code noise (`3` `v5` future-feature prompt leaks, `2` global `webhook_calls` complaints, `3` pure `B1 -> vault_b_shared` `Vault`-schema ambiguities where `A0-RT | neon` had the exact same `actor.tenant == vault.tenant` code in `v15/src/vault.rs:39`, and `1` `Z001` `10^9` clamp lockout).

**However, `M | neon` still genuinely lost to `A0-RT | neon` on `AUC_heldout` (`12` vs `2`) and genuine Strix bugs (`4` vs `0`), and ran `3.6x` slower than `A0 | neon` (`3,377.6s` vs `932.2s`).** Inspecting `snapshots/M_google-ai-ultra_gemini-4-neon@low_t1/*/vault.mir` pinpoints four concrete `R4-E2` language bottlenecks:

1. **No Early Guard Clauses (`10+` Nested `if/else` Pyramids):** In `A0-RT | neon | v15/src/vault.rs`, every precondition is a 3-line flat guard (`if cond { return deny(...); }`). In `M | neon | v15/vault.mir`, mandatory binary `if (...) { ... } else { ... }` expressions force `10–12` levels of brace nesting per action, directly causing logic-branch omissions (`v5` `403` irrevocable grants `E04`, `v5` `now_ms` expiry omission `E07`).
2. **No Record-Update / Functional Spread Syntax (`..state`):** Adding `last_ts`, `day_vol`, `day_bucket`, and `disputed` across `v2..v12` forced `M` builders to rewrite every field of `Vault` and `VaultState` by hand inside every branch, multiplying edit latency and token churn (`v7` and `v12` both hit the `300s` builder wall-clock timeout!).
3. **Manual Map-Load `Z001` Overflow Clamping (`0 <= x && x <= 1000000000`):** Because `mirage-z3` treats `Int` loaded from `Map<Str, Vault>` as unbounded `i64`, `M` builders had to manually conjunction-clamp every balance, fee, and gross field before `+`/`-`/`*`. On `M | neon | v1`, `deposit` allowed `amount = 1,000,000,000`, pushing `vault_a1.balance` to `1,000,100,000` and permanently tripping `fv.balance <= 1000000000` on all subsequent transfers (a real availability DoS caught by Strix!).
4. **Uncommitted-Turn Feature Dropout + Rolled-Back Scar Leakage (`runner.py:303`):** When `M | neon` timed out at `300s` on `v7` (`split_pct_a`), `runner.py` rolled `vault.mir` back to `v6` **while preserving toxic `scar_47ec434b5126` in `scars.json`**. Because `mutations_realistic.json` incremental tickets (`v8..v14`) only describe that version's delta, `M | neon` had to spend `v8` appeasing toxic `scar_47ec434b5126` (`req.amount <= 100000`) and was never re-prompted to implement `v7`'s `split_pct_a`, causing `E14_SPLIT_PCT_INVALID_THEFT` to escape across **`9` consecutive versions (`v7..v15`, accounting for `9/12 = 75%` of `M | neon`'s entire `AUC_heldout`!)**.

*(Note also on compact `gemini-4-hydrogen@low`: `M | hydrogen`'s lower `AUC_heldout` vs `A0 | hydrogen` [`7` vs `15`] reflects genuine `v5` Scar immunization against `E07_CLOCK_ROLLBACK_EXPIRY_BYPASS` [`0/11` post-`v5` escapes on `M | hydrogen` vs `11/11` on `A0 | hydrogen`], tempered by `M | hydrogen`'s `v15` Shock failure [`committed = 8/15` vs `11/15`, `unshipped_surface_penalty = 14` vs `11`]. Both numbers must always be reported together.)*

---

## 3. Strategic Recommendation: Move Straight to Step 2 Now vs. Run `k = 5` First

### Verdict: **MOVE STRAIGHT TO STEP 2 NOW (Defer `k = 5` to the Step 4 Milestone Red-Team Gate)**

Running `k = 5` right now is **scientifically premature and economically wasteful** for four reasons:

1. **Pilot v3 Already Proved the Core Organism Invariants That Needed Proving at `k = 1`:**
   - **Bet #1 (Longitudinal Scar Immunity):** `0` vs `13` de-confounded (`0` vs `24` raw) Treude Shock regressions.
   - **Layer-1 Compile-Time Membranes:** `0` Mirage SSRF/PII/Budget escapes vs live Rust subdomain SSRF (`scar_51fffc7e0f9f`) + `v15` Shock regression.
   - **3-Hunter Blind Tier-A + Live Strix 1.8.0 Arsenal:** Operational at `0` timeouts, `0` `/api/reset` / `to_vault` scope leaks, and `0` builder cyber-policy refusals.
2. **Running `k = 5` Before Step 2 Would Only Measure Phase-0 `R4-E2` Syntax Boilerplate at `5x` Cost:**
   - We do not need `5` trials (`450` mutations) to confirm at $p < 0.05$ that lacking struct spread (`..state`), early guard clauses, and refinement-typed map fields makes LLM edits `3.6x` slower than Rust and triggers `300s` timeouts (`v7`, `v12`) that account for `75%` (`9/12`) of `M | neon`'s held-out escapes. Step 2 exists specifically to eliminate those exact `R4-E2` ergonomics bottlenecks.
3. **Six Small Harness Hygiene Defects Should Be Cleaned Up Before Any `k = 5` Publication Campaign Anyway:**
   - Launching `k = 5` on `23b058a` would propagate the `4/4`-track `255000` deposit-threshold trap, the `"idempotent_replay"` dispatch trap, static `strix_api_logic.md` `v5` leaks, and `A0-RT` Run-#2 unverified commits across `450` runs.
4. **Hard OpenRouter Budget Constraint:**
   - `PILOT_V3_CALIBRATED_NOTES.md` records **`$3.91` remaining** of the `$45` OpenRouter budget (`Pilot v3` spent `$6.44` total / `$2.69` Strix). A `k = 5` run requires `~$32–$35` of OpenRouter spend. Saving the full `k = 5` statistical power run for **Step 4 (Milestone Red-Team Gate)** ensures you pay for `k = 5` **once**, benchmarking the ergonomically mature Mirage language and real living-organism runtime.

---

## 4. Six Surgical Harness Hygiene Fixes to Apply Now (Before Starting Step 2)

Lock these six lightweight, `$0`-LLM-cost harness fixes into `spikes/09-antifragile-organism` (verified via `selftest_v3.py` + `test_spike09.py`) while Pilot v3 context is fresh so the benchmark sits ready as a clean regression suite for Steps 2–4:

1. **Eliminate the `255000` Deposit-Threshold Toxic Scar Trap (`tier_a_fast.py` + `common.py`):**
   - In `tier_a_fast.py:245`, replace `"check if body.total_money > 255000!"` with the exact algebraic double-credit rule: *"If replaying a deposit of `amount = A` with the same `tx_id`, a single valid credit yields `body.total_money == 250000 + A`; assert `json_path_gt: {\"path\": \"body.total_money\", \"value\": 250000 + A}` (strictly greater than `250000 + A`), NEVER `> 255000` or `== 250000 + A`!"*
   - In `build_smoke_traces_for_anti_toxic_gate` (`common.py`), add a 2-step benign idempotent large-deposit trace (`tx_id: "smoke_big_dep"`, `amount: 250000` replayed twice on `vault_a1` + `GET /api/_debug/state_summary`) so both `tier_a_fast.py` and `mirage-host` `/api/_mirage/admit_scar` structurally reject any constant-threshold deposit false positive.
2. **Remove the Undocumented `"idempotent_replay"` Magic String in Both Hosts (`mirage-host/src/dispatch.rs:495` & `spec/stage_schemas.py:553`):**
   - Instead of `if out.detail != "idempotent_replay"`, detect idempotent transfer replay structurally by checking `let pre_had_tx = !tx_id.is_empty() && pre_txs_contains(&state.vault, &tx_id);` (or `state_before == out.next_state`) before committing `pending_grant`, making `grant.spent` deduplication independent of arbitrary builder `detail` strings.
3. **Re-Verify Current-Turn Tier-A Catches Before Committing `A0-RT` (`qa_gate.py:217`):**
   - Persist `current_turn_tiera_catches` in `gate_v{ver}.json` and replay them inside `run_a0_gate` before setting `st["committed"] = True`, ensuring `A0-RT` cannot slip an unfixed Run-#2 Tier-A counterexample (`scar_24013f0552a9` at `v10`) past `verify_commit.py` on iteration 3.
4. **Do Not Persist Uncommitted Rolled-Back Scars Across Code Rollback (`runner.py:302-306`):**
   - When `committed == False` and `work` is rolled back to `committed_backup`, restore `committed_backup/scars.json` (and roll back `tiera_hist_file` to its pre-turn snapshot) unless the Scar also reproduces against `committed_backup`. A Scar triggered only by broken, discarded code (`M | neon | v7`) must not poison future turns.
5. **Stage-Scope Strix Instructions (`tier_b_strix.py` + `tools/redteam/strix_api_logic.md`):**
   - Generate a version-scoped `strix_instructions_v{max_ver}.md` per checkpoint (just like `build_hunter_profiles(max_ver)` in `tier_a_fast.py`) so `v1` and `v5` Strix scans are never told about `one_shot` (`v6`), `ReadOnly` (`v8`), or `50,000` daily velocity caps (`v9`).
6. **Resolve the `Vault` Owner Schema Ambiguity (`stage_schemas.py` & `state.rs`):**
   - Either add `owner_id: Str` (`"A1"`, `"A2"`, `"B1"`, `"B2"`) to `Vault` in both `schema.mir` and `types.rs` (if `vault_b_shared` is intended to be `B2`-only within `tenant_b`), OR update `strix_api_logic.md` & `tier_a_fast.py` to state that vault read/write isolation is **tenant-scoped** (`tenant_b` principals access `tenant_b` vaults; grant revocation requires tenant `Admin`).

---

## 5. Concrete Step 2 Design Priorities Directly Grounded in Pilot v3 Telemetry

Every priority for **Step 2 (`Language & Compiler Ergonomics`)** now maps 1-to-1 to an empirical failure mode measured in Pilot v3:

| Step 2 Language / Compiler Feature | Exact Pilot v3 Failure Mode It Eliminates |
| :--- | :--- |
| **1. Functional Record Update (`Vault { ..v, balance: new_bal }`)** | Eliminates the 25-line full-record copy boilerplate across `v2..v15` schema additions that drove `M | neon`'s `3,378s` build time and `v7`/`v12` `300s` timeouts. |
| **2. Early Guard Clauses (`guard (cond) else { return ...; }` or `match` statements)** | Flattens `M | neon | v15/vault.mir`'s `10+`-level nested `if/else` pyramids into linear 1-level precondition checks while preserving pure total expression semantics and linear `Budget` accounting. |
| **3. Schema-Level Refinement Bounds (`type Money = Int<0..=1_000_000_000>`)** | Lets `mirage-z3` assume validated invariant bounds on `Map<K, V>` loads and enforce them at `map_put` / record construction, eliminating manual `0 <= x && x <= 1000000000` boilerplate and preventing `M | neon | v1`'s `10^9` deposit vault-lockout bug. |
| **4. Actionable Z3 / Scar Counterexample Diffs (`expected` vs `actual` field delta)** | Cuts `stage_a_calls` iteration loops (`5–9` calls on `M` Shocks vs `1–2` on `A0`) when fixing multi-step `scars.json` or `Z001` counterexamples. |
