# Spike 01 Report: Wire Format & Explicitness Shootout (`H1` + `H3`)

> **Date:** 2026-12-10
> **Sample Size:** `96` blind, unseen-language programs (`4` models × `2` vendor families × `2` capability tiers × `8` cells × `3` workloads), `116` verbatim `./check` telemetry events, `35` hidden test vectors per cell, backed by **Z3 4.16.0** formal safety & contract verification.
> **Raw Evidence:** [`results/summary.json`](results/summary.json) · [`results/telemetry.jsonl`](results/telemetry.jsonl)
> **Self-Test Reproduction:** `python3 -B spikes/01-wire-and-explicitness/test_spike01.py` (`8/8` cells verified, `5/5` negative Z3/E1/E2 ablations verified, `100%` Mirage TigerStyle compliance: `0` code comments, all functions `<= 70` lines).

---

## 1. Executive Verdict

**Our initial intuition that Flat SSA (`R1`) or JSON micro-trees (`R3`) might beat minimal explicit text (`R4`) for untrained LLMs was cleanly falsified by the data:**

1. **`R4` (Minimal Zero-Sugar Explicit Text) swept every metric across all 4 models:** **`24/24` (100%) Attempt-1 pass**, **`24/24` (100%) Z3 proof pass**, **`24/24` (100%) hidden-test pass**, **`1.00` avg attempts**, and the **lowest byte footprint (`1,237 B` avg — `4.08×` smaller than JSON and `1.58×` smaller than SSA)**.
2. **Compact-model stress testing (`gpt-6-luna`, low reasoning) exposed massive format cliffs hidden by frontier models:** Attempt-1 pass rate collapsed from **`6/6` (`100%`)** on `R4` → **`4/6` (`67%`)** on `R1` SSA → **`1/6` (`17%`)** on `R2` S-expr → **`0/6` (`0%`)** on `R3` JSON.
3. **`E1` (Explicit Types Everywhere) vs. `E2` (Boundary-Typed + Compiler-Materialized) — nuanced Rack (2026) result:** Untrained models made **`0`** missing/unexpected type-annotation errors across all `96` tasks (`E1` `40/48` vs. `E2` `41/48` Attempt-1). On `R4`, both `r4_e1` and `r4_e2` scored **`12/12` (100%)** across Attempt-1, Z3, and hidden tests, while `r4_e2` used **26% fewer bytes** (`1,051 B` vs. `1,423 B` — **`4.8×` smaller than JSON**) and compiled to the **bit-for-bit identical SHA-256 canonical typed Merkle hash**.
4. **Architectural Decision Locked for Mirage:**
   - **Source of Truth (Storage):** Canonical, 100%-explicit, content-addressed **Typed Merkle Graph** (`E1`-equivalent zero-inference IR for Z3 & Lean 4).
   - **Authoring Wire Projection (Untrained LLMs):** **Zero-Sugar Minimal Explicit Text (`R4-E2`)** projected cleanly into/out of the Merkle graph—combining `100%` unseen-model first-shot accuracy and `4.8×` token savings over JSON ASTs with zero formatting rules and zero source-file fragility.
5. **Bonus Empirical Proof for Spike 02 (`H15` Active Ambiguity Interrogation):** All `4` hidden-test failures (`4/96`) **passed 100% of Z3 obligations** because Task 3's Z3 contract checked *weak safety properties* rather than an *unambiguous specification*—allowing compact `gpt-6-luna` under higher syntactic load (`R1`/`R2`/`R3`) to merge two branches (`refill_per_tick == 0` vs. `dt >= capacity`) while satisfying the weak invariants.

---

## 2. Experimental Matrix

- **Models (blind, zero shared history, strict workspace isolation — read ONLY 1-page `GUIDE.md` + notation-neutral `TASKS.md`):**
  - OpenAI Frontier: `gpt-6.2-sol` (`reasoningEffort: medium`)
  - OpenAI Compact: `gpt-6-luna` (`reasoningEffort: low`)
  - Google Frontier: `gemini-4-neon` (`thought_level: medium`)
  - Google Compact: `gemini-4-hydrogen` (`thought_level: low`)
- **4 Representations × 2 Explicitness Modes (`8` cells, identical 12-op Pure Kernel & Z3 verifier):**
  - `R1`: Flat SSA / ANF (`%x = op a b`, structured `if ... else ... end`)
  - `R2`: Prefix S-Expressions (`(op a b)`)
  - `R3`: Compact Typed JSON Micro-Trees (`{"op": "...", ...}`)
  - `R4`: Minimal Zero-Sugar Explicit Text (control — zero macros, zero loops, zero coercion, zero formatting rules)
  - `E1`: Mandatory explicit types on every binding, `if`, `ok`, and `err` (zero type inference)
  - `E2`: Boundary types only (`params` + `returns`); compiler infers and materializes full canonical types into the Merkle graph
- **3 Workloads:** `task1` (`parse_header`: binary frame bounds + checksum), `task2` (`withdraw`: tiered fee + exact Z3 money conservation), `task3` (`step_bucket`: stateful rate-limiter Box transition + `4*10^18` Int64 overflow guard + ceiling division).

---

## 3. Aggregate Results (`N = 96` Programs)

### 3.1 By Wire Representation (`H1`)

| Representation | N | Attempt-1 Pass | Final Z3 Pass | Hidden-Test Pass | Total Attempts | Avg Attempts | Avg Bytes | Avg IR Nodes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`R4` Minimal Explicit Text** | 24 | **`24/24` (100.0%)** | `24/24` (100%) | **`24/24` (100.0%)** | **24** | **1.00** | **1,236.9** | **87.4** |
| **`R1` Flat SSA / ANF** | 24 | `22/24` (91.7%) | `24/24` (100%) | `22/24` (91.7%) | 26 | 1.08 | 1,948.2 | 138.3 |
| **`R2` Prefix S-Expressions** | 24 | `17/24` (70.8%) | `24/24` (100%) | `23/24` (95.8%) | 31 | 1.29 | 1,354.2 | 87.8 |
| **`R3` Compact JSON Trees** | 24 | `18/24` (75.0%) | `24/24` (100%) | `23/24` (95.8%) | 35 | 1.46 | 5,047.2 | 88.7 |

### 3.2 Compact-Model Stress Breakdown (`gpt-6-luna`, low effort)

Validating AWS AI Labs' *CODESTRUCT* (ACL 2026), strong models masked format weaknesses (`23–24/24` Attempt-1), whereas compact `gpt-6-luna` sharply separated all four representations:

| Representation (`gpt-6-luna`) | Attempt-1 Pass | Hidden-Test Pass | Total Attempts | Avg Attempts | Avg Bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| **`R4` Minimal Explicit Text** | **`6/6` (100.0%)** | **`6/6` (100.0%)** | **6** | **1.00** | **1,155.8** |
| **`R1` Flat SSA / ANF** | `4/6` (66.7%) | `4/6` (66.7%) | 8 | 1.33 | 1,886.5 |
| **`R2` Prefix S-Expressions** | `1/6` (16.7%) | `5/6` (83.3%) | 11 | 1.83 | 1,278.2 |
| **`R3` Compact JSON Trees** | **`0/6` (0.0%)** | `5/6` (83.3%) | 17 | 2.83 | 3,385.0 |

### 3.3 By Explicitness Mode (`H3`)

| Mode | N | Attempt-1 Pass | Final Z3 Pass | Hidden-Test Pass | Avg Attempts | Avg Bytes | Missing/Extra Type Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`E1` Explicit Everywhere** | 48 | `40/48` (83.3%) | `48/48` | **`47/48` (97.9%)** | 1.23 | 2,547.2 | **0** |
| **`E2` Boundary-Typed** | 48 | `41/48` (85.4%) | `48/48` | `45/48` (93.8%) | 1.19 | **2,246.0** | **0** |

### 3.4 Full 8-Cell Breakdown

| Cell | N | Attempt-1 | Final Z3 | Hidden Pass | Avg Attempts | Avg Bytes | Avg Nodes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `r4_e2` | 12 | **`12/12`** | `12/12` | **`12/12`** | **1.00** | **1,050.8** | **86.9** |
| `r4_e1` | 12 | **`12/12`** | `12/12` | **`12/12`** | **1.00** | 1,422.9 | 87.8 |
| `r1_e1` | 12 | `11/12` | `12/12` | `11/12` | 1.08 | 2,247.9 | 137.2 |
| `r1_e2` | 12 | `11/12` | `12/12` | `11/12` | 1.08 | 1,648.4 | 139.4 |
| `r2_e2` | 12 | `9/12` | `12/12` | `11/12` | 1.25 | 1,231.2 | 88.5 |
| `r2_e1` | 12 | `8/12` | `12/12` | `12/12` | 1.33 | 1,477.2 | 87.2 |
| `r3_e2` | 12 | `9/12` | `12/12` | `11/12` | 1.42 | 5,053.4 | 89.0 |
| `r3_e1` | 12 | `9/12` | `12/12` | `12/12` | 1.50 | 5,041.0 | 88.4 |

---

## 4. Root-Cause Failure Taxonomy (All 20 Failed Attempts + 4 Hidden Failures)

- **100% (`20/20`) of failed check attempts were parse errors—`0` type errors and `0` Z3 safety/contract failures once parsed:**
  - **JSON (`R3`) — `12/20` failures:** `11 × P300_JSON` (missing commas / extra trailing braces in deeply nested JSON trees on `gpt-6-luna`) + `1 × P302_OBJ`.
  - **S-Expressions (`R2`) — `6/20` failures:** `5 × P204_UNCLOSED` + `1 × P212_TRAILING` (including the **only** failed attempt by `gpt-6.2-sol` and the **only** failed attempt by `gemini-4-neon`, both off-by-one `)` on Task 1!) + `1 × P211_LET`.
  - **Flat SSA (`R1`) — `2/20` failures:** Both on `gpt-6-luna` from pretraining-prior leakage into atomic slots (`state.last_tick` and `%raw < 50`).
  - **Minimal Explicit Text (`R4`) — `0/20` failures.**
- **All `4/96` hidden-test failures occurred on `gpt-6-luna` Task 3 (`r1_e1`, `r1_e2`, `r2_e2`, `r3_e2`) — `0` on `R4`:**
  - In `r1_e1`, `r1_e2`, and `r2_e2`, `gpt-6-luna` collapsed two separate guards into `(or (eq refill_per_tick 0) (ge dt capacity)) -> capacity`, wrongly refilling a zero-refill bucket to full capacity. In `r3_e2`, it made the mirror error on huge `dt`.
  - **Why Z3 missed them:** Task 3's Z3 postconditions checked only safety invariants (`0 <= tokens <= capacity`, `wait_ticks` signs), NOT an unambiguous deterministic contract (`Cow 12`). This directly validates why **Spike 02** must test **Active Ambiguity Interrogation (`H15`)** alongside **Magnetic Typed Holes (`H2`)**!

---

## 5. Carry-Forward Decisions for Spike 02

1. **Adopt `R4-E2` (Minimal Zero-Sugar Explicit Text, Boundary-Typed → Compiler-Materialized Canonical Typed Merkle Graph)** as Mirage's authoring wire projection inside the Magnetic Typed-Hole Workbench.
2. **Reject raw JSON AST authoring (`R3`) and Lisp S-expr authoring (`R2`)** for LLM authoring surfaces (`4.8×` token penalty / severe paren & comma failures on compact models).
3. **Carry `R1` (SSA) only as an optional internal compiler IR**, not an LLM authoring wire format.
4. **Proceed immediately to Spike 02 (`spikes/02-magnetic-holes-and-ambiguity/`):** Using `R4-E2` as the wire format inside typed holes, test **(a) Partial-Acceptance Typed Holes + Full Unification Traces + Per-Hole Z3** vs. post-hoc whole-file checking on harder multi-brick systems, and **(b) Z3 Active Ambiguity Interrogation (`o1 != o2`)** directly targeting the exact underspecified-contract gap Spike 01 just exposed!
