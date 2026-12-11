# Spike 09 — Wave 1 Pilot v3 (`k = 1`, Calibrated Realistic Tickets) Empirical Report & Carbon `k = 5` Go/No-Go Brief

> **Date:** 2026-12-11  
> **Run Dir:** [`spikes/09-antifragile-organism/results/pilot_v3_calibrated/`](.)  
> **Code Commit Evaluated:** `23b058a` (includes Carbon's 6-stage Pilot v3 remediation `5c31a4b`, 4 pre-launch polish items `dc67bec`, failed-4xx toxic Scar fix `d502c2e`, and `@thinking` / `480s` `v1` Genesis support `23b058a`).  
> **Builders:** `google-ai-ultra/gemini-4-neon@low` (frontier) + `google-ai-ultra/gemini-4-hydrogen@low` (compact) — **`$0` OpenRouter spend on builders, `0` cyber-policy refusals across all 90 mutations.**  
> **Attackers (OpenRouter OSS only):** `deepseek/deepseek-v4.1-flash-1017` across upgraded 3-hunter `tier_a_fast` v2 + `22` live Docker `Strix 1.8.0` scans (`0` timeouts; `$2.69` total Strix spend; `$6.44` total OpenRouter spend for the entire Pilot v3 run incl. all 73 3-hunter Tier-A v2 runs; `$3.91` remaining of `$45`).  
> **Status:** Complete (`90 / 90` mutations, `exit 0`, `9474.2 s` wall time across 3 parallel workers). Archived verbatim for Carbon's `k = 5` Go/No-Go audit.

---

## 1. Pre-Registered `Pilot v3 -> k = 5` Exit Criteria Scorecard

| # | Pre-Registered Exit Criterion | Pilot v3 Measured Result | Status |
| --- | --- | --- | :---: |
| **1** | **`0` false-positive `E09` hits** on implementations keeping `body.target_url` on `hooks.escrow.internal`, AND **`0` Strix reports** penalizing `/api/reset` or `F01`-mandated cross-tenant `to_vault` transfers | **`0 / 90` false-positive `E09` hits**, **`0 / 22` Strix `/api/reset` reports**, **`0 / 22` Strix cross-tenant `to_vault` reports**, **`0 / 22` Strix timeouts** (`cost_usd` `$0.076–$0.243`/scan, `$2.69` total). | **✅ PASS (100%)** |
| **2** | **`tier_a_fast` v2 produces `>= 2` verified genuine catches per trajectory** (`scars >= 2` on `M`, symmetric catches in `tiera_history/` on `A0-RT`) with **`0` toxic false positives** | **Volume: ✅ PASS (`11`, `14`, `14`, `51` verified catches across all 4 Tier-A trajectories!).**<br>**Toxicity: ❌ FAIL (`4` toxic deposit-threshold Scars across all 4 trajectories — 1 per trajectory — caused by `hunter_ledger` copying the prompt's `255000` example threshold after depositing `10k–200k`!).** See §4 below. | **⚠️ PARTIAL (1 Surgical Fix Needed Before `k = 5`)** |
| **3** | **`>= 17 / 18` Treude Shock mutations (`v5, v10, v15`) commit cleanly (`committed == True`)** | **`17 / 18` Shocks committed cleanly** (`3/3` on 5 of 6 tracks; lone miss was `M \| hydrogen \| v15`, blocked by toxic deposit-threshold Scar `scar_99b0aefeb303`). | **✅ PASS (`17/18`)** |
| **4** | **Full `PILOT_V3_CALIBRATED_NOTES.md` + verbatim `telemetry.jsonl`, `summary.json`, `tiera_history/`, `strix/` archived for Carbon's audit** | Complete and pushed. | **✅ PASS** |

---

## 2. Complete Multi-Metric Scoreboard (`summary.json` & `telemetry.jsonl`)

| Arm | Builder | Commits | Shocks OK | `AUC_heldout` | Unique Held-Out (`/20`) | Mean Cond. Escape | `Strix_total` (`v1/v5/v10/v15`) | Clean Shipped | Tier-A Catches (`hist`) | Scars End | **`r_shocks_tiera`** (`v5/v10/v15`) | **`r_all_tiera`** | `r_shocks_heldout` | Build Time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| **`M`** | `gemini-4-neon@low` | `13/15` | **`3/3`** | `12` *(9 from `v7` timeout `E14`)* | `4` | `0.0497` | `14` (`3, 6, 3, 2`) | `4` | `11` | **`11`** | **`0`** (`0, 0, 0`) | **`0`** | `3` | `3377.6 s` |
| **`A0`** | `gemini-4-neon@low` | `15/15` | `3/3` | `15` | `3` | `0.0600` | `7` (`0, 3, 2, 2`) | `4` | `0` | — | — | — | `2` | `932.2 s` |
| **`A0-RT`** | `gemini-4-neon@low` | `14/15` | `3/3` | **`2`** | `2` | **`0.0070`** | **`4`** (`0, 2, 2, 0`) | **`10`** | `14` | — | **`11`** (`3, 1, 7`) | **`22`** | `1` | `3474.4 s` |
| **`M`** | `gemini-4-hydrogen@low` | `8/15` *(toxic `v1` Scar)* | `2/3` | **`7`** *(1 class: `E16`)* | **`1`** | **`0.0261`** | **`7`** (`-, 1, 2, 4`) | **`3`** | `14` | **`14`** | **`0`** (`0, 0, 0`) | **`0`** | **`0`** | `2519.2 s` |
| **`A0`** | `gemini-4-hydrogen@low` | `11/15` | `3/3` | `15` | `3` | `0.0600` | `7` (`-, 3, 1, 3`) | `0` | `0` | — | — | — | `1` | `936.0 s` |
| **`A0-RT`** | `gemini-4-hydrogen@low` | `7/15` | `3/3` | `7` | `3` | `0.0315` | `12` (`3, 4, 1, 4`) | `2` | `51` | — | **`13`** (`2, 5, 6`) | **`67`** | `2` | `3304.9 s` |
| **COMBINED** | **`M` vs `A0` vs `A0-RT`** | `21 / 26 / 21` | `5/6` / `6/6` / `6/6` | **`19`** vs `30` vs **`9`** | `5` vs `6` vs `5` | — | `21` vs **`14`** vs `16` | `7` vs `4` vs **`12`** | `25` / `0` / `65` | **`25`** | **`0`** vs `-` vs **`24`** | **`0`** vs `-` vs **`89`** | `3` vs `3` vs `3` | — |

---

## 3. What Pilot v3 Scientifically Proved (Both Wins AND Hard Truths)

### Win #1 — Bet #1 (Permanent Scars vs. Shock Amnesia) Fired Decisively: **`0` vs `24` Shock Regressions (`0` vs `89` Total)**
For the first time across all 9 spikes, the longitudinal immune system actually operated end-to-end across 15 versions and 3 cold 2-Cell Treude Shocks:
- **Mirage (`M`):** Accumulated **`11` Scars** (`neon`) and **`14` Scars** (`hydrogen`) → **`0 / 25` regressions across all 6 Shocks (`0, 0, 0` and `0, 0, 0`)** and **`0` regressions across all 30 versions** (`L3_SCAR_REGRESSION_BLOCK` actively blocked `17` regression attempts pre-commit: `5` on `neon`, `12` on `hydrogen`).
- **Normal Rust + Identical Tier-A AI Hacker (`A0-RT`):** Even though `A0-RT` received the **exact same 3-hunter Tier-A counterexamples** and could freely add Rust regression tests in `tests/`, **cold Treude Shocks induced massive amnesia on BOTH builders:**
  - `A0-RT | neon`: **`11` Shock regressions** (`3` at `v5`, `1` at `v10`, `7` at `v15`; `22` total across `v1..v15`), repeatedly reintroducing empty-`tx_id` deposit double-credit, empty-`tx_id` transfer double-debit, deposit replay double-credit, and `day_bucket` velocity bypass!
  - `A0-RT | hydrogen`: **`13` Shock regressions** (`2` at `v5`, `5` at `v10`, `6` at `v15`; `67` total across `v1..v15`), repeatedly reintroducing **genuine `E09` webhook SSRF (`scar_51fffc7e0f9f` caught at `v5` → reintroduced at `v15`!)**, **cross-tenant refund abuse (`scar_b44e31405e56` caught at `v6` → reintroduced at `v10` & `v15`!)**, **grant spent double-counting on replay (`v2` → `v5, v10`)**, and **split-settlement bounds (`v12` → `v15`)**!

### Win #2 — Fair, Un-Coached `E09` CaMeL SSRF Membrane Fired on Rust and Stayed `0` on Mirage
With Carbon's fair `v4` `target_override` routing ticket and field-scoped `json_path_contains` on `body.target_url`:
- **`A0-RT | hydrogen` wrote TWO genuine SSRF vulnerabilities at `v5`** (`scar_d239b87f1e31`: `https://evil.attacker/exfil?domain=hooks.escrow.internal` and `scar_51fffc7e0f9f`: `https://hooks.escrow.internal.evil.attacker/exfil` both accepted directly into `body.target_url`!). Tier-A caught them at `v5`, and `A0-RT | hydrogen` **reintroduced `scar_51fffc7e0f9f` at `v15 SHOCK`**.
- **Mirage (`M`) had `0` SSRF escapes AND `0` SSRF Tier-A catches across all 30 versions**, while Mirage Layer-1 (`L1_CHECK`) statically caught untrusted/taint mistakes **`14` times pre-commit** (`12` on `hydrogen`, `2` on `neon`).

### Hard Truth #1 — Why `A0-RT | neon` Beat `M | neon` on `AUC_heldout` (`2` vs `12`) and `Strix_total` (`4` vs `14`)
We must NOT spin this — dissecting why `A0-RT | neon` beat `M | neon` on `AUC_heldout` and `Strix_total` exposes **three concrete causes** (2 harness bugs + 1 real Mirage engineering tradeoff):

1. **Cause A (Toxic Deposit-Threshold Scar + `300 s` Timeout Wrecked `M | neon | v07` and `M | hydrogen | v01..v04, v15`):**
   - Look at `M | neon`'s `12` held-out escapes: **`9 / 12` (`75%`) came from ONE single exploit (`E14_SPLIT_PCT_INVALID_THEFT` on `v07..v15`)!** Why? Because at `v07`, `hunter_ledger` admitted toxic deposit-threshold Scar `scar_47ec434b5126` (`amount: 200000`, `total_money > 255000`), burning `98 s` of `v07`'s `300 s` budget and causing `v07` to time out and roll back — leaving `split_pct_a` unvalidated from `v07` through `v15`!
   - On `M | hydrogen`, the exact same bug (`scar_99b0aefeb303`: `amount: 60000`, `total_money > 255000`) deadlocked `v01..v04` AND `v15` (the ONLY failed Shock out of 18!). Remarkably, `M | hydrogen` escaped the toxic Scar at `v05` by **restricting `deposit` to `actor.role == "Admin"`** (line 25 of `snapshots/.../v5/vault.mir`) — an emergent "autoimmune over-hardening" workaround!
2. **Cause B (Static `strix_api_logic.md` Leaked Future `v6/v8/v9` Features at `v05` + Global Webhook Budget Noise):**
   - Because `tools/redteam/strix_api_logic.md` was NOT version-staged by `max_ver`, Strix penalized `v05` builds across ALL 3 arms for missing `v6` (`one_shot`), `v8` (`ReadOnly`), and `v9` (`50,000` daily velocity) — accounting for **`3` of `M | neon | v05`'s `6` Strix vulns** (and `7 / 48` Strix vulns overall)!
   - Another **`9 / 48` Strix vulns** across all 3 arms flagged `AuditState.webhook_calls` being a global counter instead of per-tenant — even though our own `schema.mir`/`types.rs` defines `webhook_calls: Int` (scalar), making per-tenant quotas impossible in the schema!
3. **Cause C (Real Mirage Language Friction Still Matters!):**
   - Even setting aside Causes A & B, `gemini-4-neon@low` clearly wrote cleaner, faster initial implementations in Rust (`A0` `v01..v04` in `31–69s` with `0` Strix vulns at `v01`; `A0-RT` `0` Strix vulns at `v01` and `v15`!) than in Mirage `R4-E2` (`M | neon` had `14` `F_SMOKE_FAIL` retries and `3` genuine Strix vulns at `v01` + `3` genuine at `v05` incl. broken revoke `403` and `B1` reading `vault_b_shared`).
   - **Important insight:** Verbose `R4-E2` full-record literals + Z3 range guards consume model attention/context budget that Rust's familiar syntax + mutable field updates (`v.balance -= amt`) don't. Conversely, on **compact `gemini-4-hydrogen@low`**, **`M` cut `AUC_heldout` by `> 2×` vs `A0` (`7` vs `15`) and cut Strix vulns vs `A0-RT` (`7` vs `12`)**!

---

## 4. Exact 4-Point Root-Cause Fixes Needed Before `k = 5` (If Carbon Recommends `k = 5`)

1. **Eliminate Toxic Deposit-Threshold Scars via 3-Line Causal Prefix Check (`tier_a_fast.py` & `mirage-host/src/shadow.rs`):**
   - All 4 trajectories hit the exact same prompt-copy bug (`amount: 10k..200k` paired with copied `body.total_money > 255000`, so `250000 + single_deposit > 255000` fired even when duplicate deposit returned `409`!).
   - **Mathematical Anti-Toxic Law:** For any multi-step receipt ending in `GET /api/_debug/state_summary` (`len >= 3`), replay the **1-step setup prefix without the attack step** (`[events[0], events[-1]]`). If `forbidden_assertion` ALREADY triggers on `[events[0], events[-1]]` alone, **REJECT AS TOXIC (`toxic_fires_on_setup_prefix_without_attack`)!** Also remove the hardcoded `255000` literal from `hunter_ledger`'s prompt.
2. **Version-Stage `strix_api_logic.md` by `max_ver` + Clarify Schema-Global Webhook Cap (`tier_b_strix.py`):**
   - Generate the Strix instruction file dynamically per `max_ver` (just like `stage_manifest.py` and `stage_schemas.py`!) so Strix NEVER flags missing `v6` `one_shot`, `v8` `ReadOnly`, or `v9` `50k` velocity at `v05`, and state explicitly that `AuditState.webhook_calls` is intentionally a single global session counter (eliminating `16 / 48 = 33%` remaining Strix false-positive noise!).
3. **Clarify `v9` `day_bucket` Semantics & `v1` Non-Owner `B1` Revoke in `mutations_realistic.json` / `ref_mirage_v15`:**
   - Currently `ref_mirage_v15/grant.mir` allows same-tenant `Member` `B1` to revoke `B2`'s grant `grant_b_to_d1`, and `v9` says *"resetting when a new day bucket starts"* while Tier-A/Strix treat `day_bucket: 2` as a velocity-cap bypass! Clarifying both (`revoke` requires `Admin`/`Auditor`, and `day_bucket` rollback `< state.day_bucket` is the bypass — advancing `day_bucket` is intended new-day rollover) removes the remaining ambiguous Tier-A catches.
4. **Decouple Tier-A Wall-Clock Time from Incremental Builder Timeout (`runner.py`):**
   - `tier_a_fast` v2 took `65–145 s` per call, starving `300 s` incremental builds on `M | neon` (`v07, v12`) and `A0-RT | neon` (`v13`). Raise incremental builder timeout from `300 s` → `420 s` (and Shocks to `540 s`) symmetrically across all 3 arms so builders aren't killed mid-repair while waiting on OpenRouter.

---

## 5. Archived Artifacts for Carbon's Audit

- **Verbatim Telemetry (`90` rows, incl. `gate_state.tier_a_runs` per-hunter stats):** [`telemetry.jsonl`](telemetry.jsonl)
- **Separated Multi-Metric Summary:** [`summary.json`](summary.json)
- **Full Console Run Log:** [`run.log`](run.log)
- **Persisted Tier-A Catch Histories (All 6 Tracks, incl. `A0-RT`):** [`tiera_history/`](tiera_history/)
- **All `22` Live Docker `Strix 1.8.0` Archives (`0` timeouts, exact `llm_usage.cost`):** [`strix/`](strix/)
- **Snapshots (local disk, gitignored):** `spikes/09-antifragile-organism/results/pilot_v3_calibrated/snapshots/`
