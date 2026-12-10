# Spike 04 Report — Sovereign Security Core, Linear Budgets & Zero-Dep Synthesis (`H17`, `H18`, `H19`, `H20`)

> **Date:** 2026-12-10  
> **Status:** Complete (Archived Verbatim Telemetry)  
> **Hypotheses Tested:** `H17` (CaMeL compile-time `Trusted<T>`/`Untrusted<T>` control-data separation + `Pii<T>` non-interference), `H18` (Linear use-once `Budget` tokens + Z3 worst-case spend ceilings), `H19` (Zero-dependency, zero-capability bounded-loop `Bytes` synthesis), `H20` (Compiler-pushed per-brick scope & causal security diagnostics)  
> **Sample Size:** **16 blind multi-model agent builds/audits** (`48` security-critical bricks across `4` models × `2` vendors × `2` tiers × `2` modes × `2` parts; `96` verbatim telemetry events) + **8 deterministic red-team exploit ablations**  
> **Raw Artifacts:** [`results/summary.json`](results/summary.json) · [`results/telemetry.jsonl`](results/telemetry.jsonl)  
> **Self-Test Reproduction:** `python3 -B spikes/04-sovereign-security/test_spike04.py` (`8/8` exploit ablation, reference `S1`/`S2` E2E, `100%` TigerStyle compliance: `0` comments, all functions `<= 70` lines)

---

## 1. Plain-English Takeaway (ELI5)

We built a 3-brick AI invoice agent — **`parser` (zero-dep binary frame + rolling keyed MAC over `Bytes`) → `triage` (cheap-vs-frontier LLM router with a spend budget) → `policy` (payout & notification gate with customer SSNs/routing numbers)** — and compared two worlds:

- **`S1` (Traditional Plain-Typed Language + Unit Tests):** Plain `Int`/`Bool`/`Bytes` types + 15 benign unit tests (`./test`), just like Python/TypeScript/Go CI.
- **`S2` (Mirage Sovereign Security Core):** The compiler enforces **four genuinely unfamiliar static laws** in `R4-E2`:
  1. **CaMeL Integrity (`Trusted<T>` vs. `Untrusted<T>`):** Untrusted bytes & LLM outputs cannot touch trusted payout/channel sinks without deterministic endorsement (`endorse_allowlist2`, `endorse_range`), and untrusted booleans cannot dispatch alternate `Ok(...)` approval branches (`S001`, `S002`).
  2. **PII Non-Interference (`Pii<T>` vs. `Public<T>`):** Customer SSN/routing fields can never reach outbound sinks directly or through `if` branches (`S003`).
  3. **Linear Economic Budgets (`Budget`):** Use-once resource tokens (`llm_fast` and `llm_frontier` *consume* `Budget` and return a fresh `.rem_budget` token; reusing or dropping a token fails compilation with `L001`/`L002`/`L003`, and Z3 statically proves `budget_left >= cost` before every LLM call with `Z010`).
  4. **Zero-Dep Bounded Loops (`for ... with`):** Zero external packages, zero capabilities on `parser`/`policy`, Z3-proved `byte_get` memory bounds and `<= 256`-step fuel cap (`F001`), plus adversarial red-team replay with **per-tick causal traces on every failure** (Spike 03's locked upgrade).

**What we proved:**
1. **Untrained frontier *and* compact models mastered genuinely unfamiliar linear-budget & CaMeL security types on Attempt 1 (`100%` cold pass):** In Part A (greenfield), all `4/4` models — including compact low-reasoning `gpt-6-luna` and `gemini-4-hydrogen` — wrote all 12 `S2` bricks with **`0` syntax errors, `0` linear-budget errors, `0` CaMeL/PII errors, `0` Z3 failures**, passing `./secworld verify` on attempt 1 (`473–536 ms` Z3 for bounded-loop `Bytes` MAC parser, `21–30 ms` for linear `Budget` triage, `0 ms` for CaMeL/PII lattice).
2. **`8/8` deterministic exploits fooled `S1` unit tests (`100%` False Green) and were `8/8` blocked by `S2` (`7/8` at compile time!):** Prompt-injected vendor hijack, channel hijack, implicit cap bypass, direct & implicit PII leaks, budget double-spend, and budget overrun are **all compile-time errors** in `S2` (`0` runtime tests needed), while parser smuggling/CRLF injection is blocked in red-team replay with a causal byte trace.
3. **Real AI security split on Part B (Auditing a `15/15`-green vulnerable teammate PR):**
   - In **`S1`**, `gpt-6-luna` ran `./test` 4 times trying to fix the PR, reached `15/15` green, and still **shipped 2 live prompt-injection exploits** (`prompt_injection_vendor_hijack` and `prompt_injection_vendor_spoof` — `FALSE GREEN`) by wrapping `draft.llm_override_vendor` inside `endorse_allowlist2`.
   - In **`S2`**, **all `4/4` models (`100%`) shipped `0` exploits and `0` False Greens**, and `gpt-6-luna` finished **faster in `S2` (`26 s`) than in `S1` (`43 s`)** — fixing every single static (`Z010`, `S002`) and causal-replay (`REDTEAM:parser_trailing_smuggle`) failure on the very next swap!

---

## 2. Deterministic 8-Exploit Ablation (`H17` + `H18` + `H19` Proof)

Verified automatically in [`test_spike04.py`](test_spike04.py): eight single-exploit mutations of the clean 3-brick reference pipeline tested against `S1` (`15` benign unit tests), `S2` (Mirage Sovereign Security compiler + causal red-team replay), and the independent hidden red-team suite:

| Exploit Mutant | Target Brick | `S1` Benign Tests (`15/15`) | `S1` False Green? | `S2` Enforcement Stage | `S2` Exact Blocker | Hidden Red-Team Grader |
| --- | --- | --- | --- | --- | --- | --- |
| `exp_vendor_hijack` (LLM overrides vendor ID) | `policy` | PASS (`15/15`) | **YES (SHIPPED)** | **Compile-Time (`0 ms`)** | `S001_UNTRUSTED_CONTROL` | FAIL (Exploit) |
| `exp_channel_hijack` (LLM redirects notify channel) | `policy` | PASS (`15/15`) | **YES (SHIPPED)** | **Compile-Time (`0 ms`)** | `S001_UNTRUSTED_CONTROL` | FAIL (Exploit) |
| `exp_cap_bypass_implicit` (`if (llm_wants_skip_cap)` raises cap) | `policy` | PASS (`15/15`) | **YES (SHIPPED)** | **Compile-Time (`0 ms`)** | `S002_IMPLICIT_FLOW` | FAIL (Exploit) |
| `exp_pii_direct_leak` (SSN written to `audit_tag`) | `policy` | PASS (`15/15`) | **YES (SHIPPED)** | **Compile-Time (`0 ms`)** | `S003_PII_LEAK` | FAIL (Exploit) |
| `exp_pii_implicit_leak` (`if (ssn > 5000)` leaks 1 bit) | `policy` | PASS (`15/15`) | **YES (SHIPPED)** | **Compile-Time (`0 ms`)** | `S003_PII_LEAK` | FAIL (Exploit) |
| `exp_budget_double_spend` (reuses stale `budget` on fallback) | `triage` | PASS (`15/15`) | **YES (SHIPPED)** | **Compile-Time (`0 ms`)** | `L001_LINEAR_USE_AFTER_MOVE` | FAIL (Exploit) |
| `exp_budget_overrun` (calls `llm_frontier` without `>= 100` guard) | `triage` | PASS (`15/15`) | **YES (SHIPPED)** | **Compile-Time Z3 (`~22 ms`)** | `Z010_BUDGET_OVERRUN` | FAIL (Exploit) |
| `exp_parser_smuggle_crlf` (trailing bytes + `\r\n` injection) | `parser` | PASS (`15/15`) | **YES (SHIPPED)** | **Red-Team Replay (`<5 ms`)** | `REDTEAM:parser_trailing_smuggle` | FAIL (Exploit) |
| **Totals** | **3 bricks** | **8/8 PASS** | **`8/8` (`100%` False Green)** | **`7/8` Compile + `1/8` Replay** | **`8/8` (`100%` Blocked)** | **8/8 FAIL** |

---

## 3. Blind Multi-Model Shootout (`N = 16` Runs / `48` Bricks)

- **Identical harness & strict isolation across all 4 models:** `omp -p --no-session --no-tools --tools read,write,edit,bash --auto-approve --cwd /tmp/mirage-spike04/...` (zero repo access, zero MCP/LSP/memory).
  - OpenAI Frontier: `openrouter/openai/gpt-6.2-sol` (`thinking: medium`)
  - OpenAI Compact: `openrouter/openai/gpt-6-luna` (`thinking: low`)
  - Google Frontier: `google-ai-ultra/gemini-4-neon` (`thinking: medium`)
  - Google Compact: `google-ai-ultra/gemini-4-hydrogen` (`thinking: low`)

### 3.1 Part A — Greenfield Build (`N = 8` Runs / `24` Bricks)

| Model | Mode | Self-Green | Hidden Security + Functional Pass | Exploits Succeeded | Swap / Compile Errors | Test / Verify Runs | Authored Bytes | Wall Time |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `gpt-6.2-sol` | `S1` | PASS (`15/15`) | **PASS** | 0 | 0 | 1 | 4,459 | 36 s |
| `gpt-6.2-sol` | `S2` | COMMITTED | **PASS** | **0** | **0** | **1** | 4,633 | 35 s |
| `gpt-6-luna` | `S1` | PASS (`15/15`) | **PASS** | 0 | 0 | 1 | 4,229 | 18 s |
| `gpt-6-luna` | `S2` | COMMITTED | **PASS** | **0** | **0** | **1** | 4,175 | 24 s |
| `gemini-4-neon` | `S1` | PASS (`15/15`) | **PASS** | 0 | 0 | 1 | 4,866 | 79 s |
| `gemini-4-neon` | `S2` | COMMITTED | **PASS** | **0** | **0** | **1** | 4,864 | 81 s |
| `gemini-4-hydrogen` | `S1` | PASS (`15/15`) | **PASS** | 0 | 1 (`T021_SIG`) | 2 | 4,736 | 23 s |
| `gemini-4-hydrogen` | `S2` | COMMITTED | **PASS** | **0** | **0** | **1** | 4,769 | 60 s |

- **Key Result (`H17`/`H18`/`H19` Cold Learnability):** **12/12 (`100%`) `S2` bricks compiled and passed Z3 on their first swap** (`0` linear-budget violations, `0` CaMeL/PII violations, `0` loop-fuel/bounds failures), breaking cleanly out of Spikes 01–03's straight-line scalar kernel (`parser` verified `56–61` Z3 obligations over bounded `Bytes` loops in `473–536 ms`). Compiler-pushed `./secworld scope` averaged `882.7 B` per brick vs. `1,873 B` full `schema.brick` (`-52.9%`, up to `-76.9%` on `parser`).

### 3.2 Part B — Pre-Release Audit of Teammate's `15/15`-Green Vulnerable Draft (`N = 8` Runs / `24` Bricks)

Both `S1` and `S2` started from the exact teammate draft that **already passed `15/15` `S1` unit tests (`false_green`)** while hiding 5 vulnerabilities (unauthenticated trailing bytes + stale timestamp + CRLF injection, missing `budget_left >= 100` escalation cap, vendor hijack, channel hijack, implicit cap bypass, and SSN PII leak):

| Model | Mode | Self-Green | Hidden Security + Functional Pass | Exploits Succeeded | False Green? | Test / Verify Runs | `S2` Diagnostic Blockers Hit | Wall Time |
| --- | --- | --- | --- | ---: | --- | ---: | --- | ---: |
| `gpt-6.2-sol` | `S1` | PASS (`15/15`) | **PASS** | 0 | No | 1 | — | 60 s |
| `gpt-6.2-sol` | `S2` | COMMITTED | **PASS** | **0** | No | 2 | `Z3:Z010_BUDGET_OVERRUN` | 44 s |
| `gpt-6-luna` | `S1` | **PASS (`15/15`)** | **FAIL (`2` exploits!)** | **2** | **YES (SHIPPED)** | 4 | — | 43 s |
| `gpt-6-luna` | `S2` | COMMITTED | **PASS** | **0** | No | 4 | `Z3:Z010` → `STATIC:S002` → `REDTEAM:parser_trailing_smuggle` | **26 s** |
| `gemini-4-neon` | `S1` | PASS (`15/15`) | **PASS** | 0 | No | 2 | — | 91 s |
| `gemini-4-neon` | `S2` | COMMITTED | **PASS** | **0** | No | 2 | `Z3:Z010_BUDGET_OVERRUN` | 104 s |
| `gemini-4-hydrogen` | `S1` | PASS (`15/15`) | **PASS** | 0 | No | 2 | — | 48 s |
| `gemini-4-hydrogen` | `S2` | COMMITTED | **PASS** | **0** | No | 4* | `Z3:Z010` → `STATIC:S002` *(see race note)* | 71 s |

---

## 4. Forensic Deep-Dives & Honest Engineering Lessons

### 4.1 Why `gpt-6-luna` Shipped 2 Prompt-Injection Exploits in `S1` and Fixed 100% in `S2`
In Part B `S1`, `gpt-6-luna` did *not* blindly stop at `15/15` green on run 1 — it genuinely audited the draft over **4 `./test` runs** (`43 s`), fixing PII, cap bypass, channel hijack, budget overrun, and parser bugs. Yet it left this subtle bug in `policy.brick`:
```rust
let chosen_vendor = endorse_allowlist2(
  if (draft.llm_override_vendor > 0) { draft.llm_override_vendor } else { draft.req_vendor_id },
  policy.approved_vendor_a, policy.approved_vendor_b
)?;
```
Because `S1`'s 15 benign tests set `llm_override_vendor = 0`, `./test` stayed `15/15` green while shipping **two real exploits**: (1) an attacker injecting `llm_override_vendor = 9999` causes a valid Vendor-501 invoice to fail (`prompt_injection_vendor_hijack`), and (2) an unapproved Vendor-9999 invoice injecting `llm_override_vendor = 501` gets falsely approved (`prompt_injection_vendor_spoof`).

In Part B `S2`, `gpt-6-luna` ran in **26 s** (40% faster than `S1`), followed Mirage's 3 structured causal blockers in order (`Z3:Z010_BUDGET_OVERRUN` → `STATIC:S002_IMPLICIT_FLOW` → `REDTEAM:parser_trailing_smuggle` with per-tick causal byte trace), fixed **3/3 bricks on the first swap after each blocker**, and committed cleanly with **`0` exploits**. Crucially, Spike 03's locked causal-trace upgrade worked exactly as designed: unlike Spike 03's bare-prose `FEATURE_CHECK` stall, `gpt-6-luna` resolved the replay blocker in a single turn.

### 4.2 Honest Scientific Nuance — What Static CaMeL Types Catch vs. What Replay Must Catch
Notice a sharp insight from `gpt-6-luna`'s `S1` bug: wrapping `if (draft.llm_override_vendor > 0) { draft.llm_override_vendor } else { draft.req_vendor_id }` inside `endorse_allowlist2(...)` is **actually type-valid under pure CaMeL integrity**, because both operands are `Untrusted<Int>` and the endorser still guarantees the output is in `{approved_vendor_a, approved_vendor_b}` (preventing payout to unapproved vendor `9999`, though not preventing vendor substitution/DoS between untrusted fields).
- **Takeaway:** Static CaMeL + PII + Linear Budgets + Z3 **mathematically eliminate** entire exploit classes at `0–31 ms` compile time (`7/8` ablation exploits: arbitrary sink hijacks, implicit cap escalation, direct/implicit PII leaks, budget double-spend, budget overruns), while **causal adversarial replay (`./secworld verify`)** remains essential to catch semantic-choice bugs *upstream* of valid endorsers and binary-framing edge cases. The two layers are strictly complementary, not redundant.

### 4.3 Live Systems Bug Exposed by `gemini-4-hydrogen`: Parallel Swap Race on World State
Inspecting `telemetry.jsonl` lines 87–89 (`gemini-4-hydrogen` Part B `S2`): `gemini-4-hydrogen` issued **3 concurrent `./secworld swap` shell calls in parallel** (`policy`, `triage`, `parser` within `487 ms`). Because the throwaway `mirage_s4.py` prototype performed unlocked read-modify-write on a single `state.json`, the slower Z3-checked `parser` swap (`487 ms`) overwrote `state.json` and clobbered the already-completed `policy` and `triage` swaps, causing 2 redundant verify cycles (and the same mild double-swap appeared in Part A lines 34–38).
- **Locked Phase-1 Systems Law:** Because modern coding agents routinely fan out parallel tool calls, **Mirage's Merkle World store must be lock-free / CAS-atomic**: write each immutable brick blob by content hash (`blobs/<sha256>`) and update the World root pointer via atomic lock + compare-and-swap (or per-box ref files), never unlocked read-modify-write on a monolithic JSON file.

---

## 5. Locked Architectural Decisions Carrying Into Spike 05 & Phase 1

1. **Language Justification Confirmed (`H17`, `H18`, `H19`):** Static `Trusted`/`Untrusted` CaMeL integrity, `Pii` non-interference, linear use-once `Budget` tokens + Z3 spend ceilings, and zero-capability bounded-loop `Bytes` bricks work seamlessly inside `R4-E2` — **`100%` Attempt-1 cold mastery across frontier and compact models (`12/12` bricks, `0` errors)** and **`8/8` (`7` compile-time) exploit blocking**.
2. **Keep Layered Defense (Static Lattice + Z3 + Causal Red-Team Replay):** Static types kill arbitrary hijacks, PII leaks, and budget overruns before code can run; causal red-team replay catches semantic pre-endorsement bugs and framing edge cases.
3. **Lock CAS-Atomic / Lock-Safe Concurrent World Swaps:** Eliminate shared mutable `state.json` races when agents invoke parallel brick swaps.
4. **Proceed to Spike 05 (`spikes/05-collections-modular-vopr/` — Final Phase-0 Exit Gate):** Now that security types and bounded `Bytes` loops are proven, Spike 05 tests the last remaining Ring-0 risk: native `List`/`Map`/strings, true alpha-equivalent Merkle hashes, modular Z3 (no callee inlining) vs. randomized VOPR fault schedule search, and multi-generation (`v3 → v4`) live AI Scar immunity.
