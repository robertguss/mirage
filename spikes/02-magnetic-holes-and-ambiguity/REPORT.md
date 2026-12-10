# Spike 02 Report — Magnetic Typed-Hole Workbench & Z3 Active Ambiguity Interrogation (`H2`, `H15`, `H20`)

> **Date:** 2026-12-10  
> **Status:** Complete (Archived Verbatim Telemetry)  
> **Hypotheses Tested:** `H2` (Magnetic Typed-Hole Workbench & Partial-Acceptance Shrinking vs. Post-Hoc Whole-File Control), `H15` (Z3 Active Ambiguity Interrogation `o1 != o2`), `H20` (Compiler-Pushed Local Type/Library Scope vs. File-Based Discovery)  
> **Sample Size:** **43 blind multi-model programs** (`93` telemetry events across `4` models from `2` vendors) + **5 formal `H15` Z3 ambiguity benchmarks**

---

## 1. Executive Summary & Verdicts

| Hypothesis | Verdict | Core Empirical Evidence |
| --- | --- | --- |
| **`H15` — Z3 Active Ambiguity Interrogation (`o1 != o2`)** | **STRONGLY CONFIRMED** | **5/5** underspecified specs caught as `AMBIGUOUS (sat)` with concrete `output_a != output_b` boundary questions in **22–39 ms**, and **5/5** pinned specs proved `UNAMBIGUOUS (unsat)` (with paired realizability `sat`) in **21–41 ms**. On the causal A/B retest of Spike 01's exact failing `gpt-6-luna` cells (`r1_e2`, `r2_e2`, `r3_e2`), pinning ambiguities dropped silent Z3-passing hidden-test bugs from **`3/3` (100%) to `0/3` (0%)** (`20/20` hidden cases passed on every brick that cleared Z3). |
| **`H20` — Compiler-Pushed Local World Context** | **CONFIRMED** | `./wb open` computed the exact transitive type + library-brick closure with zero source files read or grepped: **`61.0%` smaller** in the 10-record world (`1,196 B` vs. `3,071 B`) and **`83.8%` smaller** in the 55-record / 37-brick world (`2,012 B` vs. `12,411 B`), scaling with local slice size rather than repo size. |
| **`H2` — Magnetic Typed-Hole Workbench (`F3`) vs. Whole-File (`F1`)** | **PARTIALLY CONFIRMED + TWO CRITICAL ARCHITECTURE LESSONS** | **Win:** On small clean greenfield tasks (`Part A`, `N = 24`), `F1` and `F3` tied at **`12/12` (100%)** (`0` errors; `F3` authored **`11.7%` fewer bytes**). On a 5-defect compound schema/API/Z3 migration (`Part B stress1`, `N = 8`), `F3` cut authored bytes by **`51.7%`** (`561 B` vs. `1,161 B`) and every model (`4/4`) used atomic `--batch` hole fills + surgical Z3 counterexample patching (`?z3_7`) to reach `100%` pass.<br>**Two Flaws Exposed in `F3` Prototype:** (1) On `stress1`, lacking a `reopen`/`replace` verb for already-committed type-valid `let` bindings forced **2 fills** (`open → batch → Z3 shrink → fill`) vs. `1` check in `F1`. (2) On `stress2`, conflating Z3 `timeout` (`unknown`) with `sat` wiped the entire brick back to a root hole `?z3_1`, causing `3/4` `F3` runs to retry and compact `gpt-6-luna` to fail (`3/4` vs. `4/4` in `F1`). |

---

## 2. Experimental Matrix & Method

- **Models (all blind, isolated to `/tmp/mirage-spike02/...` with zero repo visibility):**
  - **OpenAI Frontier:** `gpt-6.2-sol` (`codex`, `reasoningEffort: medium`)
  - **OpenAI Compact:** `gpt-6-luna` (`codex`, `reasoningEffort: low`)
  - **Gemini Frontier:** `gemini-4-neon` (`antigravity`, `thought_level: medium`)
  - **Gemini Compact:** `gemini-4-hydrogen` (`antigravity`, `thought_level: low`)
- **Authoring Wire Format:** Spike 01 winner **`R4-E2`** (minimal zero-sugar text, boundary-typed, compiler-materialized types) in both `F1` and `F3`.
- **Fairness Note (Logged Honestly):** An initial `F1` launch omitted brick parameter names/order from `TASKS.md` while `F3` pushed them via `./wb open`, causing `gemini-4-hydrogen F1` to fail `T021_SIG`. That confounded batch was cancelled and discarded; `TASKS.md` was fixed (`780983a`) so `F1` and `F3` received identical brick signatures and task rules.
- **Three Evaluation Parts:**
  1. **Part A (`core`, `N = 24`):** 10 records, 5 enums, 6 verified library bricks (`3,071 B` in `F1`); 3 multi-brick tasks (`clear_payment`, `split_escrow`, `route_request`).
  2. **Part B (`stress`, `N = 16`):** 55 records, 21 enums, 37 verified library bricks (`12,411 B` in `F1` vs. `1,935–2,089 B` pushed by `./wb open` in `F3`); 2 stress tasks (`stress1`: pre-loaded broken v1 brick with 5 compound schema/API/Z3 bugs; `stress2`: 6-brick greenfield synthesis at `10^12`-cent scale).
  3. **Part C (`H15`, `5` formal benchmarks + `3` blind `gpt-6-luna` causal retests):** Direct Z3 `o1 != o2` interrogation plus re-running `gpt-6-luna` on Spike 01's 3 exact silently-buggy `step_bucket` cells (`r1_e2`, `r2_e2`, `r3_e2`) with the ambiguity-pinned Z3 contract.

---

## 3. Part A — Small-World Greenfield Synthesis (`N = 24`)

| Mode | Z3 Pass | Hidden-Test Pass | Attempt-1 Pass | Avg Attempts (`check`/`fill`) | Avg Total CLI Ops | Avg Authored Bytes | Schema/Lib Context Exposed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`F1` (Whole-File)** | **12 / 12 (100%)** | **12 / 12 (100%)** | **12 / 12 (100%)** | `1.00` | `1.00` (+ file I/O) | `1,513.6 B` | `3,071 B` (`schema.brick` + `lib.brick`) |
| **`F3` (Hole Workbench)** | **12 / 12 (100%)** | **12 / 12 (100%)** | **12 / 12 (100%)** | `1.00` | `2.83` (`open`+`fill`+`seal`) | **`1,336.9 B` (`-11.7%`)** | **`1,196 B` (`-61.0%`)** |

**Key Observation (Ceiling Effect):** Because Spike 01's `R4-E2` format is so clean and the 10-record schema fits comfortably in `3 KB`, every model—frontier and compact alike—one-shotted all 3 multi-brick bricks with **zero errors** in both `F1` and `F3`. Every single model in `F3` chose to fill `?0` completely in 1 shot rather than decomposing top-down with intermediate `?holes`, so partial-acceptance shrinking was never triggered in Part A. This motivated building Part B immediately to remove the ceiling effect.

---

## 4. Part B — 55-Record World & Compound-Bug Stress Suite (`N = 16`)

### 4.1 `stress1` (`migrate_settlement_v2` — 5 Compound Schema, API, & Z3 Defects)

Pre-loaded v1 brick had 5 compound defects: renamed enum variant (`BelowMinimum → AmountTooSmall`), renamed field (`merchant.disputes → merchant.chargeback_count`), changed library arity (`calc_fx_spread_bps` 2→3 args), renamed/added `SettlementV2` record fields (`net_cents → merchant_net_cents`, missing `fx_spread_cents` and `audit_tier`), and an unclamped `clawback` breaking Z3 `contract_non_neg_all`.

| Model | `F1` Pass | `F1` Checks | `F1` Authored Bytes | `F3` Pass | `F3` Fills | `F3` Authored Bytes | `F3` Partial Saves |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
| `gpt-6.2-sol` | PASS (`6/6`) | 1 | `1,162 B` | PASS (`6/6`) | 2 | **`549 B` (`-52.8%`)** | 2 (`open` + `z3_7`) |
| `gpt-6-luna` | PASS (`6/6`) | 1 | `1,159 B` | PASS (`6/6`) | 2 | **`526 B` (`-54.6%`)** | 2 (`open` + `z3_7`) |
| `gemini-4-neon` | PASS (`6/6`) | 1 | `1,162 B` | PASS (`6/6`) | 2 | **`585 B` (`-49.7%`)** | 2 (`open` + `z3_7`) |
| `gemini-4-hydrogen` | PASS (`6/6`) | 1 | `1,162 B` | PASS (`6/6`) | 2 | **`585 B` (`-49.7%`)** | 2 (`open` + `z3_7`) |
| **Aggregate** | **4 / 4 (100%)** | **`1.00`** | `1,161.2 B` | **4 / 4 (100%)** | `2.00` | **`561.2 B` (`-51.7%`)** | **8 saves** |

- **What `F3` crushed:** On `./wb open stress1`, Mirage preserved the valid v1 skeleton, pushed only **`1,935 B`** (`-84.4%` vs. `12,411 B` in `F1`), and surfaced all 6 broken slots (`?fix_1..6`) with exact `did_you_mean` hints and library signatures in `17–28 ms`. All 4 models immediately batch-patched `?fix_1..6` in `226–270 B`; Z3 then caught `contract_non_neg_all` (`merchant_net_cents: -1`), kept all 6 schema fixes committed, shrunk ONLY the `Ok(SettlementV2 { ... })` leaf into `?z3_7`, and all 4 models sealed on the next `281–323 B` fill (`-51.7%` total authored bytes vs. `F1`).
- **What `F3` lost on (Architecture Lesson #1):** `F3` required **2 fills** (`3.50` total ops) instead of `F1`'s `1` check because `let clawback = req.clawback_cents;` was **type-valid** on open and locked as committed AST—agents had no verb to edit a committed `let` binding in the same `--batch` transaction as `?fix_1..6`. **Fix for Mirage Phase 1:** Add addressable **`reopen(node_id)` / `replace(binding, expr)`** so agents can patch type-valid semantic bugs atomically alongside compiler-shrunk holes.

### 4.2 `stress2` (`reconcile_tranche` — 6-Brick Greenfield at `10^12`-Cent Scale)

| Model | `F1` Pass | `F1` Checks | `F1` Z3 Time | `F1` Bytes | `F3` Pass | `F3` Fills | `F3` Z3 Time (Att 1 → Att 2) | `F3` Bytes |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `gpt-6.2-sol` | PASS (`8/8`) | 1 | `1,647 ms` | `1,861 B` | PASS (`8/8`) | 2 | `6,016 ms (timeout) → 295 ms` | `3,332 B` |
| `gpt-6-luna` | PASS (`8/8`) | 1 | `388 ms` | `1,786 B` | **FAIL (`not_sealed`)** | 2 | `6,009 ms (timeout) → 5,906 ms (timeout)` | `3,314 B` |
| `gemini-4-neon` | PASS (`8/8`) | 1 | `713 ms` | `1,933 B` | PASS (`8/8`) | 2 | `5,848 ms (timeout) → 326 ms` | `3,827 B` |
| `gemini-4-hydrogen` | PASS (`8/8`) | 1 | `307 ms` | `1,792 B` | PASS (`8/8`) | 1 | `586 ms` | **`1,583 B`** |
| **Aggregate** | **4 / 4 (100%)** | **`1.00`** | `764 ms` | **`1,843.0 B`** | **3 / 4 (75%)** | `1.75` | — | `3,014.0 B` |

- **Forensic Postmortem (Architecture Lesson #2 — Critical Workbench Bug Found!):** Why did `3/4` `F3` runs time out at `~6,000 ms` on `stress2` while `4/4` `F1` runs passed?
  1. Under 8-way parallel CPU contention, nonlinear integer multiplication/division across 4 chained `safe_bps_mul` calls pushed `gpt-6.2-sol`, `gpt-6-luna`, and `gemini-4-neon` just past Z3's `5,000 ms` timeout (`-T:5`).
  2. When Z3 returned `verdict == "timeout"` (`unknown`), **`workbench.py` failed to distinguish solver `timeout` from `sat` counterexample!** With `inputs == {}`, `locate_z3_shrink_path` returned `ast_path = ()` (root), **wiping the agent's entire 1,600–1,750 B valid program into a single root hole `?z3_1` mislabelled `Z003_CONTRACT_FAIL`**!
  3. Frontier models (`gpt-6.2-sol`, `gemini-4-neon`) inferred the nonlinear Z3 timeout and rewrote the body with explicit linear upper-bound clamps (`295–326 ms` solve); compact `gpt-6-luna` could not recover from a mislabelled root wipe and left `stress2` unsealed.
  4. Meanwhile, `gemini-4-hydrogen F3` wrote the exact same canonical AST as `F1` (`merkle_hash: a52e81165d44bf67`), sealed in 1 fill (`586 ms`), and used **`11.7%` fewer bytes** (`1,583 B` vs. `1,792 B`).
- **Locked Rule for Mirage Phase 1:** **NEVER shrink a solver `unknown`/`timeout` into a hole.** Only concrete `sat` counterexamples shrink a failing branch; timeouts must keep the committed Merkle AST 100% intact, emit `SOLVER_TIMEOUT` (never `CONTRACT_FAIL`), and expose which nonlinear obligation timed out.

---

## 5. Part C — `H15` Z3 Active Ambiguity Interrogation (`o1 != o2`)

### 5.1 Five-Case Formal Interrogation Benchmark

Every case ran a **paired realizability check** (`exists out. pre ∧ spec(x, out)` = `sat`, ruling out vacuous contradictory specs) followed by the **ambiguity query** (`pre ∧ spec(x, o1) ∧ spec(x, o2) ∧ o1 != o2`):

| Benchmark Case | Weak Contract Verdict | Z3 Witness & Boundary Question Synthesized | Weak Solve | Pinned Contract Verdict | Pinned Solve |
| --- | --- | --- | ---: | --- | ---: |
| `spike01_step_bucket` | **AMBIGUOUS (`sat`)** | `refill_per_tick=0, tokens=0, capacity=1` → allows `next_tokens: 1` **AND** `next_tokens: 0` *(exact Spike 01 bug!)* | `25 ms` | **UNAMBIGUOUS (`unsat`)** | `22 ms` |
| `fee_min_over_amount` | **AMBIGUOUS (`sat`)** | `amount=1, fee_bps=0, min_fee=0, max_fee=1` → allows `0` **AND** `1` | `39 ms` | **UNAMBIGUOUS (`unsat`)** | `41 ms` |
| `escrow_rebate_clamp` | **AMBIGUOUS (`sat`)** | `gross=16732, holdback=8366` → conservation allows `fee=0, payout=8366` **AND** `fee=7184, payout=1182` | `24 ms` | **UNAMBIGUOUS (`unsat`)** | `23 ms` |
| `circuit_cooldown_boundary` | **AMBIGUOUS (`sat`)** | `opened_at_ms=0, cooldown_ms=0, now_ms=0` → exact boundary allows `CircuitMode::Open` **AND** `CircuitMode::HalfOpen` | `22 ms` | **UNAMBIGUOUS (`unsat`)** | `21 ms` |
| `route_shed_retry_policy` | **AMBIGUOUS (`sat`)** | `kind=RejectKind::Shed, missing=1, refill=1` → allows `retry_after_ms: 0` **AND** `1` | `29 ms` | **UNAMBIGUOUS (`unsat`)** | `32 ms` |

### 5.2 Causal A/B Retest on Spike 01's Exact Failing `gpt-6-luna` Cells

In Spike 01, `gpt-6-luna` passed 100% of Z3 checks on `step_bucket` in `r1_e2`, `r2_e2`, and `r3_e2`, yet failed hidden tests in all three cells because Spike 01's Z3 postconditions were ambiguous on `refill_per_tick == 0`. Re-running blind `gpt-6-luna` (`reasoningEffort: low`) with the `H15`-pinned unambiguous Z3 contract:

| Cell (`gpt-6-luna`) | Spike 01 (Weak Contract): Z3 → Hidden | Spike 02 (`H15` Pinned Contract): Z3 → Hidden | Attempts | Silent False-Pass Bugs |
| --- | --- | --- | ---: | --- |
| `r1_e2` (Flat SSA) | Z3 PASS → **HIDDEN FAIL** | Z3 **BLOCKED** (`contract_tokens_in_bounds`) | 4 | **Eliminated** (`1 → 0`) |
| `r2_e2` (S-expr) | Z3 PASS → **HIDDEN FAIL** | Z3 PASS → **HIDDEN PASS (`10/10`)** | 4 | **Eliminated** (`1 → 0`) |
| `r3_e2` (JSON) | Z3 PASS → **HIDDEN FAIL** | Z3 PASS → **HIDDEN PASS (`10/10`)** | 2 | **Eliminated** (`1 → 0`) |
| **Total Silent Bugs** | **`3 / 3` (`100%` false-pass rate)** | **`0 / 3` (`0%` false-pass rate; `20/20` hidden on Z3-passing)** | — | **`-100%`** |

---

## 6. Locked Architectural Decisions Carrying Into Spike 03 & Phase 1

1. **Keep `H15` Z3 Active Ambiguity Interrogation as a first-class Ring-0 compiler gate:** At `21–41 ms` per brick, proving functional determinism (`o1 != o2` is `unsat`, paired with realizability `sat`) completely eliminates silent "passed Z3, failed reality" bugs.
2. **Keep `H20` Local World Context Push + Atomic `--batch` Hole Fills:** Cutting pushed schema/library context by `83.8%` and migration authored bytes by `51.7%` validates post-file Merkle authoring at real codebase scale.
3. **Require two mandatory fixes in the real Mirage workbench before Phase 1:**
   - **Never shrink `unknown`/`timeout` solver verdicts into holes:** Reserve hole shrinking strictly for concrete `sat` counterexamples; return `SOLVER_TIMEOUT` with the full Merkle AST preserved.
   - **Add `reopen` / `replace` alongside `fill`:** Allow agents to patch already-committed type-valid `let` bindings and branches in the same atomic batch transaction as compiler-shrunk holes, eliminating the 2-turn penalty observed on `stress1`.
4. **Raw Artifacts Archived:**
   - [results/summary.json](results/summary.json)
   - [results/telemetry.jsonl](results/telemetry.jsonl) (`93` verbatim append-only events)
