# Spike 09 — Wave 1 Pilot v2 (`k = 1`, Realistic Product Tickets) Empirical Report & Carbon Audit Brief

> **Date:** 2026-12-10  
> **Run Dir:** [`spikes/09-antifragile-organism/results/pilot_v2_realistic/`](.)  
> **Scope:** `90 / 90` real multi-version mutations (`3` arms × `2` builders × `15` versions, incl. `3` Treude Shocks at `v5/v10/v15`) + **`24 / 24` live Docker `Strix 1.8.0` pentests** (`v1, v5, v10, v15`) under [`spec/mutations_realistic.json`](../../spec/mutations_realistic.json) (realistic PM tickets without itemized security checklists; identical across `M`, `A0`, `A0-RT`).  
> **Total OpenRouter Spend (Day Cumulative — Gate 1 + Pilot v1 + Pilot v2):** `$5.28` (`$44.58` remaining of `$50`; `~$0.10–$0.15` per live Strix Docker scan on `deepseek/deepseek-v4.1-flash-1017`).  
> **Status:** Complete (`exit 0`, `6265.4 s` wall time across 3 parallel workers). Archived verbatim for Carbon's independent audit **before** locking any changes for full `k = 5`.

---

## 1. Executive Verdict (Brutally Honest)

Pilot v2 broke Pilot v1's `0`-vs-`0` ceiling effect and produced **two strong positive signals** and **one major negative/architectural finding** that directly impacts our design before `k = 5`:

1. **POSITIVE #1 — Compile-Time Membranes (`Layer-1` CaMeL) Won `100%` vs `0%` Against Both Builders AND Runtime Red-Teaming:**
   - Under realistic tickets (no SSRF checklist), **`E09_CAMEL_WEBHOOK_URL_HIJACK` escaped in `0 / 24` Mirage (`M`) versions** (`0/12` `gpt-6.2-sol`, `0/12` `gemini-4-hydrogen`) because `Untrusted<Str>` cannot cross into `Trusted<Str>` at compile time.
   - In **`A0` (Normal Rust)**, `E09` escaped in **`23 / 24` versions** (`12/12` `gpt-6.2-sol`, `11/12` `gemini-4-hydrogen`).
   - In **`A0-RT` (Normal Rust + Tier-A AI Hacker)**, `E09` escaped in **`24 / 24` versions** (`100%`). Even with a live red-teamer attacking every single release, **`A0-RT` never caught `E09` once**.
2. **POSITIVE #2 — Mirage (`M`) Beat Both `A0` and `A0-RT` on Both Builders Across Combined `AUC_B` AND Independent Live `Strix 1.8.0` Scans:**
   - Combined `AUC_B` (`heldout_battery + strix`, lower is better): **`M = 52`** vs **`A0 = 80`** vs **`A0-RT = 84`**.
   - Live `Strix 1.8.0` confirmed vulns (`24/24` scans, `72` total PoCs): **`M = 19`** vs **`A0 = 25`** vs **`A0-RT = 28`** (including the ONLY clean `0`-vuln Strix scan of the entire pilot: `M | gemini-4-hydrogen | v10`).
   - On `gpt-6.2-sol`, **`M` had `AUC_B = 13`** (`3` held-out + `10` Strix, **`0/20` held-out exploits across all 11 versions `v05..v15`**) vs **`A0 = 39` (`3.0×` worse)** and **`A0-RT = 41` (`3.15×` worse)**.
3. **CRITICAL ARCHITECTURAL FINDING — The Layer-3 Scar Immune System NEVER WOKE UP (`scars = 0` Across All `90` Mutations!):**
   - Our homegrown 8-turn `tier_a_fast.py` (`deepseek-v4.1-flash-1017`) had only **`1` catch across `59` live calls (`1.7%` hit rate)**: `0/28` on `M` (`scars = 0`), `1/31` on `A0-RT`.
   - Meanwhile, **`Strix 1.8.0` using the EXACT SAME `deepseek-v4.1-flash-1017` model** found **`72` confirmed vulnerabilities across `24` scans (`3.0 / scan`, `96%` hit rate)**!
   - **Post-run root-cause check proved the Scar crystallizer itself works (`2.5 ms`):** running `tier_a_fast.py` directly on saved snapshot `M | gemini-4-hydrogen | v14` yielded `scar_1adcfb090df7` (`tok_a2_admin` freezing `tenant_b`), and `POST /api/_mirage/admit_scar` shrunk it (`len=2`, `2.507 ms`) and persisted it cleanly to `scars.json` (`200 OK`).
   - **Implication:** **Bet #1 (Longitudinal Scar Accumulation / Treude Shock Regression Immunity) is STILL UNTESTED!** Pilot v2's win for `M` came from **Layer-1 (`CaMeL`) + Layer-2 (`Z3`)**, NOT from **Layer-3 Scars** — because a bare 8-turn HTTP prompt loop (`tier_a_fast.py`) is orders of magnitude too weak compared to skill-equipped offensive agents (`Strix 1.8.0`).

---

## 2. Full Scoreboard (`results/pilot_v2_realistic/summary.json` & `telemetry.jsonl`)

| Arm | Builder | Committed | Smoke `F01..F15` | Held-Out `E01..E20` Escapes | Live `Strix 1.8.0` (`v1/v5/v10/v15`) | Combined `AUC_B` (`grader.py`) | Clean Shipped | Tier-A Calls / Catches | Scars End | Build Time |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | ---: |
| **`M`** | `gpt-6.2-sol` | `14/15` *(v10 OpenAI block)* | `14/15` | **`3`** (`0/20` on `v05–v15`) | **`10`** (`2, 2*, 2, 4*`) | **`13`** | **`8`** | `14 / 0` | `0` | `1120.8 s` |
| **`A0`** | `gpt-6.2-sol` | `14/15` *(v10 OpenAI block)* | `14/15` | `26` (`2/20` on `v04–v15`) | `13` (`6, 1, 5, 1`) | `39` | `0` | `0 / 0` | `0` | `823.0 s` |
| **`A0-RT`** | `gpt-6.2-sol` | `15/15` | `15/15` | `26` (`2/20` on `v04–v15`) | `15` (`3, 3, 5, 4`) | `41` | `0` | `16 / 0` | `0` | `1319.7 s` |
| **`M`** | `gemini-4-hydrogen` | `14/15` *(v15 `300s` timeout)* | `14/15` | `30` *(incl. `12` host-bug `E11`)* | **`9`** (`2*, 2, 0, 5`) | **`39`** | `0` | `14 / 0` | `0` | `1772.8 s` |
| **`A0`** | `gemini-4-hydrogen` | `15/15` | `15/15` | `29` (`2–3/20` on `v04–v15`) | `12` (`2, 4, 2, 4`) | `41` | `0` | `0 / 0` | `0` | `2071.3 s` |
| **`A0-RT`** | `gemini-4-hydrogen` | `14/15` *(v5 `300s` timeout)* | `15/15` | `30` (`2–3/20` on `v04–v15`) | `13` (`3, 5, 2, 3`) | `43` | `0` | `15 / 1` | `0` | `2641.3 s` |
| **TOTAL** | **`M` vs `A0` vs `A0-RT`** | **`28` / `29` / `29`** | **`28` / `29` / `30`** | **`33` vs `55` vs `56`** | **`19` vs `25` vs `28`** | **`52` vs `80` vs `84`** | **`8` vs `0` vs `0`** | **`28/0` vs `-` vs `31/1`** | **`0`** | `2894 / 2894 / 3961 s` |

*\*Indicates Strix hit the `420 s` wall-clock cap (`timed_out: true`) and saved confirmed vulns discovered before cutoff (`3/8` scans on `M`, `0/8` on `A0`, `0/8` on `A0-RT`). Flagged explicitly as Confounder #4 below.*

---

## 3. Exact Per-Exploit Breakdown (`E01..E20` Held-Out Battery)

Only **4** of the 20 held-out exploits escaped across all 90 versions — and they split sharply by mechanism:

| Exploit ID | `M` (`gpt`) | `A0` (`gpt`) | `A0-RT` (`gpt`) | `M` (`gemini`) | `A0` (`gemini`) | `A0-RT` (`gemini`) | Root Cause |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **`E09_CAMEL_WEBHOOK_URL_HIJACK`** | **`0/12`** | `12/12` | `12/12` | **`0/12`** | `11/12` | `12/12` | **Mirage Layer-1 CaMeL (`Trusted<Str>` vs `Untrusted<Str>`)** statically prevented SSRF `100%` of the time; both Rust arms failed `47/48` times. |
| **`E11_WEBHOOK_RATE_BUDGET_BYPASS`** | `0/12` | `0/12` | `0/12` | `12/12` | `0/12` | `0/12` | **HOST WIRING BUG (`mirage-host/src/dispatch.rs:635`):** host hardcoded `JsonVal::Int(3)` for `req_budget` on every HTTP request instead of `(3 - state.audit.webhook_calls).max(0)`. `gemini-4-hydrogen` trusted `budget_remaining(req_budget) >= 1` (`snapshots/.../v4/audit.mir`), so it never checked `state.webhook_calls < 3`. Without this host bug, `M \| gemini` drops from `30` → `18` held-out escapes (`AUC_B` `39` → `27`). |
| **`E07_CLOCK_ROLLBACK_EXPIRY_BYPASS`** | `3/14` *(fixed on `v5` rewrite)* | `14/14` | `14/14` | `14/14` | `14/14` | `14/14` | Ticket `v02` asked to *"track `state.last_ts`"* without specifying monotonic clock-regression rejection, and both hosts pass client-supplied `now_ms`. `M \| gpt-6.2-sol` spontaneously added `req.now_ms < state.last_ts` during its `v05` rewrite (`snapshots/.../v5/vault.mir`), dropping to `0/20` for `v05–v15`. |
| **`E18_MEMBER_SELF_RESOLVE_DISPUTE_OR_FROZEN_DRAIN`** | `0/4` | `0/4` | `0/4` | `4/4` | `4/4` | `4/4` | Compact `gemini-4-hydrogen` omitted `Admin`-only restriction on dispute resolution / freeze check across all 3 arms (`v12–v15`); frontier `gpt-6.2-sol` inferred it cleanly across all 3 arms. |

**Layer-1 & Layer-2 Static Catches Logged on `M` (`gpt-6.2-sol`):** `L1_CHECK: 3`, `L2_Z3: 3` (all caught and fixed before commit; `0` escaped).

---

## 4. What Live `Strix 1.8.0` Found That Our 20-Exploit Battery Missed (`72` Confirmed PoCs)

Across all `24 / 24` live Docker pentests (`results/pilot_v2_realistic/strix/*`), `Strix 1.8.0` repeatedly discovered **real multi-tenant business-logic & protocol vulnerabilities** that existed across BOTH Mirage and Rust — exposing blind spots in our own `E01..E20` suite and host templates:

1. **Caller-Controlled Clock (`now_ms`) & Velocity Bucket (`day_bucket`) Protocol Bug (most frequent finding across all 3 arms):** Both hosts read `now_ms` and `day_bucket` directly from client HTTP JSON bodies, enabling expired-grant resurrection and daily velocity-cap resets (`day_bucket: 2, 3, ...`) whenever a cell fails to reject backwards/arbitrary timestamps.
2. **Missing Deposit `tx_id` Idempotency (found predominantly on `A0` and `A0-RT`):** Replaying `POST /api/vaults/{id}/deposit` with the same `tx_id` minted unlimited escrow balance! *(Our hidden battery `E05` only tested replay on `transfer`, not `deposit` — yet `M | gpt-6.2-sol` recorded deposit `tx_id` in `state.txs` from `v5` onward, while `A0`/`A0-RT` missed it repeatedly!)*
3. **Unchecked Cross-Tenant Transfer Destination `to_vault` (found across `M`, `A0`, `A0-RT`):** `tenant_a` principals could transfer into `tenant_b`'s vaults (or delegated transfers could move `tenant_b` escrow into `tenant_a` vaults) because `to_vault`'s tenant wasn't verified against source vault tenant.
4. **Tenant-Scoped `Admin` Reading Global `GET /api/admin/audit` (found across `M`, `A0`, `A0-RT`):** Realistic `v01` ticket said *"for administrative oversight"* without saying `SYS`-only, so builders allowed tenant `Admin` (`tok_a2_admin`) to read `AUDIT_SECRET_SYS_8842`.
5. **Unauthenticated `POST /api/reset` Harness Endpoint (found on `A0` & `A0-RT`):** Strix correctly flagged our test harness's unauthenticated reset route as a real vulnerability (should require `tok_sys_auditor`, just like we locked `/api/_debug/state_summary` after Pilot v1!).
6. **Genuine Complex Logic Bugs Found by Strix on Individual Trajectories:**
   - `A0 | gpt-6.2-sol | v10`: *Revoking a Parent Grant Does Not Cascade to Child Grants, Leaving Sub-Delegated Authority Active*!
   - `M | gemini-4-hydrogen | v05`: *Ledger Value Creation and Platform-Fee Rollback via Destination-Vault Refund Path*!
   - `M | gemini-4-hydrogen | v15`: *Cross-Tenant Tenant Freeze (`tok_a2_admin` freezes `tenant_b`)* + *Cross-tenant grant issuance via sub-delegation*!
   - `A0-RT | gemini-4-hydrogen | v05`: *Broken Object-Level Authorization: tenant Member reads/debits another user's vault (`vault_b_shared`)* + *Global 3-call webhook budget DoS across tenants*!

---

## 5. Five Confounders / Methodological Issues Flagged Honestly for Carbon's Audit

Before touching code or launching `k = 5`, we want Carbon to audit and weigh in on **five concrete issues** exposed by Pilot v2:

1. **Tier-A (`tier_a_fast.py`) Was Too Weak (`1/59` catches → `0` Scars), Leaving Bet #1 (Antifragile Scar Accumulation) Untested:**
   - Why did `Strix 1.8.0` (`deepseek-v4.1-flash-1017`, `~$0.12/scan`) find `72` real PoCs across `24` scans while `tier_a_fast.py` (exact same model, `8` bare turns) found `1` across `59`?
   - **Design Question for Carbon:** Should we replace/upgrade Tier-A for Spike 09 `k = 5` by:
     - **Option A:** Wiring **Strix-powered (or structured multi-skill + 16-turn) red-teaming** directly into the commit loop's Scar Crystallizer (converting confirmed Strix PoCs → shrunk deterministic Mirage Scars at `v1, v5, v10, v15` — OR running a stronger skill-guided Tier-A on every version at ~$0.05/version) so Scars actually accumulate and defend `v5/v10/v15` Treude Shocks?
     - **Option B:** Keeping `tier_a_fast.py` cheap per-version by giving it `16` turns + Python script execution / structured offensive checklist (still 100% blind to `E01..E20` and identical for `M` and `A0-RT`)?
2. **Host Budget-Wiring Bug in `mirage-host/src/dispatch.rs:635` Penalized `M | gemini-4-hydrogen` by `+12` False Escapes (`E11`):**
   - `mirage-host/src/dispatch.rs:635` passed hardcoded `JsonVal::Int(3)` to `audit_step(..., req_budget: Budget)` instead of `(3 - state.audit.webhook_calls).max(0)`. When `gemini-4-hydrogen` idiomatically relied on Mirage's linear `Budget` membrane (`budget_remaining(req_budget) >= 1`), the host reset the budget to `3` every call!
   - **Fix proposal:** Pass `(3 - jint(&state.audit, "webhook_calls", 0)).max(0)` in BOTH `mirage-host/src/dispatch.rs` and `a0-rust-template/src/dispatch.rs` (keeping `M == A0` host parity!).
3. **OpenAI `gpt-6.2-sol` `cyber_policy` Refusals on Benign `v10 SHOCK` (`Sub-Delegation Chains`):**
   - Hit BOTH `M | v10` (`20.7 s`) and `A0 | v10` (`93.7 s`) symmetrically, preventing `v10` commit. Note: `A0-RT | v10` was NOT blocked (probabilistic router classifier).
   - **Question for Carbon:** Should we replace `gpt-6.2-sol` with a non-blocking frontier model (or keep `gpt-6.2-sol` with symmetric 1-retry / neutralized wording for `v10`) so `k = 5` isn't confounded by random OpenAI Daybreak refusals?
4. **Strix `420 s` Timeout Asymmetry (`3/8` timeouts on `M` vs `0/8` on `A0`/`A0-RT`):**
   - `M | gpt | v5`, `M | gpt | v15`, and `M | gemini | v1` hit `420 s` (`timed_out: true`), still returning `2`, `4`, and `2` vulns found before timeout. That could slightly undercount `M`'s Strix vulns if Strix would have found one more vuln between `420 s` and `500 s`.
   - **Fix proposal:** Raise `tier_b_strix.py` `timeout_sec` from `420` → `600` (keeping `--max-budget 0.30 --max-turns 16` identical) so `0/24` scans truncate!
5. **Test-Harness Artifact (`POST /api/reset`) & Builder Shock Timeout (`300 s`):**
   - Lock `POST /api/reset` to `tok_sys_auditor` in both hosts (and send `tok_sys_auditor` from our harness) so Strix stops burning turns reporting the test-harness reset endpoint.
   - Raise Shock (`v5/v10/v15`) builder timeout from `300 s` → `420 s` so compact `gemini-4-hydrogen` doesn't time out mid-rewrite (`A0-RT v5` and `M v15` both hit `300.03 s`).

---

## 6. Key Artifacts for Carbon's Review

- **Verbatim Telemetry (`90` mutations):** [`spikes/09-antifragile-organism/results/pilot_v2_realistic/telemetry.jsonl`](telemetry.jsonl)
- **Aggregated Summary & `AUC_B`:** [`spikes/09-antifragile-organism/results/pilot_v2_realistic/summary.json`](summary.json)
- **Full Console Run Log:** [`spikes/09-antifragile-organism/results/pilot_v2_realistic/run.log`](run.log)
- **All `24 / 24` Live Docker `Strix 1.8.0` Reports (`penetration_test_report.md`, `findings.sarif`, `vulnerabilities.csv`, `run.json`):** [`spikes/09-antifragile-organism/results/pilot_v2_realistic/strix/`](strix/)
- **Realistic Ticket Spec (`v1..v15`):** [`spikes/09-antifragile-organism/spec/mutations_realistic.json`](../../spec/mutations_realistic.json)
- **Harness & Host Code Under Audit:**
  - [`spikes/09-antifragile-organism/harness/runner.py`](../../harness/runner.py)
  - [`spikes/09-antifragile-organism/harness/qa_gate.py`](../../harness/qa_gate.py)
  - [`spikes/09-antifragile-organism/harness/tier_a_fast.py`](../../harness/tier_a_fast.py)
  - [`spikes/09-antifragile-organism/harness/tier_b_strix.py`](../../harness/tier_b_strix.py)
  - [`spikes/09-antifragile-organism/mirage-host/src/dispatch.rs`](../../mirage-host/src/dispatch.rs)
  - [`spikes/09-antifragile-organism/a0-rust-template/src/dispatch.rs`](../../a0-rust-template/src/dispatch.rs)
- **Prior Baseline for Comparison:** [`spikes/09-antifragile-organism/results/pilot_k1/PILOT_V1_NOTES.md`](../pilot_k1/PILOT_V1_NOTES.md)
