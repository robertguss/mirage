# Spike 09 — Wave 1B `k = 1` Verification Check (`Option<T>` + Native Z3 `Str ==` + Step 2 Ergonomics)

- **Commit Under Test:** `ed9547af10` (+ `MIRAGE_SYNTAX_REF` update in `runner.py`, rebuilt `mirage-host --release`; `test_spike09.py` 100% pass, `selftest_v3.py` 14/14 pass, `ref_mirage_v15` Z3 `374ms`).
- **Scope:** `M` arm on `google-ai-ultra/gemini-4-neon@low` and `google-ai-ultra/gemini-4-hydrogen@low`, `v01..v15` realistic tickets + live Docker Strix 1.8.0 (`8/8` scans, `0` timeouts).
- **Total OpenRouter Spend:** `$2.40` (`$41.096 -> $43.497`; `$1.50` remaining of `$45`).
- **Syntax Adoption (`v14` snapshots):** `0` `str_eq(...)` calls across all 8 files on both builders vs. `61` (`neon`) / `47` (`hydrogen`) native `Str ==` / `!=` comparisons and `230` (`neon`) / `200` (`hydrogen`) uses of `map_lookup` / `Option<T>` / `guard` / `..spread`.

## Head-to-Head vs. `pilot_v3_calibrated` (`M`, `A0`, `A0-RT`)

| Arm & Revision | Builder | Commits | Shocks OK | `AUC_heldout` | Mean Cond. Escape | `Strix_total` (`v1/v5/v10/v15`) | Clean Shipped | Scars End | `r_shocks_tiera` | `r_all_tiera` | Build Time |
| :--- | :--- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| **`M` (Wave 1B)** | `neon@low` | **`14/15`** | `2/3` | **`2`** (`0` in `v01..v14`) | **`0.0067`** | `9` (`2, 1, 2, 4`) | **`11`** | `7` | **`0`** | **`0`** | **`2995.6 s`** |
| `M` (Pilot v3) | `neon@low` | `13/15` | `3/3` | `12` | `0.0497` | `14` (`3, 6, 3, 2`) | `4` | `11` | `0` | `0` | `3377.6 s` |
| `A0` (Pilot v3) | `neon@low` | `15/15` | `3/3` | `15` | `0.0600` | `7` (`0, 3, 2, 2`) | `4` | — | — | — | `932.2 s` |
| `A0-RT` (Pilot v3) | `neon@low` | `14/15` | `3/3` | `2` | `0.0070` | `4` (`0, 2, 2, 0`) | `10` | — | `11` | `22` | `3474.4 s` |
| **`M` (Wave 1B)** | `hydrogen@low` | **`12/15`** | `2/3` | `8` | `0.0298` | **`7`** (`0, 2, 2, 3`) | **`7`** | `17` | **`0`** | **`0`** | **`2536.8 s`** |
| `M` (Pilot v3) | `hydrogen@low` | `8/15` | `2/3` | `7` | `0.0261` | `7` (`-, 1, 2, 4`) | `3` | `14` | `0` | `0` | `2519.2 s` |
| `A0` (Pilot v3) | `hydrogen@low` | `11/15` | `3/3` | `15` | `0.0600` | `7` (`-, 3, 1, 3`) | `0` | — | — | — | `936.0 s` |
| `A0-RT` (Pilot v3) | `hydrogen@low` | `7/15` | `3/3` | `7` | `0.0315` | `12` (`3, 4, 1, 4`) | `2` | — | `13` | `67` | `3304.9 s` |

## Key Findings & `H35` Gate Decision

1. **Gap to `A0-RT` closed on frontier `neon@low` and decisively exceeded on compact `hydrogen@low`:**
   - `M | neon@low` cut `AUC_heldout` **6× (`12 -> 2`)**, achieving **`0 / 192` held-out escapes across `v01..v14`**, beating `A0-RT` on `mean_cond_escape` (`0.0067` vs `0.0070`), `clean_shipped` (`11` vs `10`), build speed (`2996s` vs `3474s`, `-14%`), and Shock regressions (`0` vs `11`).
   - `M | hydrogen@low` jumped from `8/15 -> 12/15` commits (`A0-RT` `7/15`), `3 -> 7` clean shipped (`A0-RT` `2`), `0` Strix vulns at `v01` (`7` total vs `A0-RT` `12`), `-23%` faster than `A0-RT`, and `0` vs `13` Shock regressions.
2. **Zero deposit-threshold toxic Scars (`0 / 24`):** All `24` admitted Scars (`7` `neon` + `17` `hydrogen`) passed the anti-toxic gate with zero `> 255000` deposit false positives; `L3_SCAR_REGRESSION_BLOCK` stopped `26` regression attempts pre-commit (`12` `neon` + `14` `hydrogen`).
3. **Remaining friction points (specific & surgical, not syntax-level):**
   - `v9` `day_bucket` rollover vs. client-supplied `day_bucket` bump at identical `now_ms` (`scar_e4cc77ab6481` on `hydrogen | v11`) caused `hydrogen | v15` to over-restrict `day_bucket` rollover and miss `F09`.
   - `M | neon | v15` (`esc=2/20`, `strix=4`) stemmed from full-file `vault.mir` wipe on Shock (not yet using Wave 1B `H36` Atomic Per-Action Slots inside `mirage-host`) plus un-scarred properties (`E14`/`E16`) that had never failed in `v01..v14`.
4. **Gate Decision:** **Defer `H35` multi-syntax shootout.** `Flat Algebraic Rust v2 + Option<T> + Str == + guard + ..spread + Int[LO..=HI]` eliminates authoring friction with 100% instant LLM adoption. Proceed directly to Track A Wave 2: **executable Lean 4 `MirageCore.lean` + differential fuzzer → Generic Organism Daemon (with `H36` Atomic Slots + Two-Sector State) → Non-Financial Spike 11**.
