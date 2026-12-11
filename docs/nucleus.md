# Mirage Nucleus & Phase-0 Empirical Spike Plan

> **Status: Phase-0 Empirical Spike Lab Complete (`8/8` Spikes Archived, `225` Blind Runs).** For live post-Phase-0 execution status (Gate 0/1, Spike 09 Pilot v3, Step 2 Ergonomics, and Waves 1–5), see [`docs/ROADMAP.md`](ROADMAP.md). Human PR-review lenses (`H9`) remain deferred to Ring 1 in favor of autonomous verification (revisited via Direct Reality interrogation in [`docs/goat-architecture.md`](goat-architecture.md)).  
> **Vocabulary:** Active architecture uses Mirage's unified Organism vocabulary (**`Organism`**, **`Cell`**, **`Pure Fn`**, **`Channel`**) defined in [`docs/glossary.md`](glossary.md); archived Phase-0 spike directories and telemetry retain their original Phase-0 aliases (`World`, `Box`, `Brick`, `Cable`). See [`docs/organism-thesis.md`](organism-thesis.md) and [`docs/ROADMAP.md`](ROADMAP.md) for active direction.

---

## 1. Master Unifying Thesis

**The programming language *is* the agent harness—and the entire SDLC compresses into the language layer.**

Mirage replaces plain-text source files, brittle external harnesses, third-party package sprawl, and disconnected CI/CD pipelines with one content-addressed Merkle graph of **Pure Fns** wired across stateful **Cells** inside a living **Organism**, authored cold by untrained AI models through an interactive compiler protocol and audited by humans via deterministic verified projections ("mirages").

---

## 2. The Three Concentric Rings

### Ring 0 — The Irreducible Nucleus (Locked After Phase-0 Spikes 01–08)
If any pillar in Ring 0 fails empirically on untrained frontier or compact models, nothing built above it stands.

1. **Familiar Wire Surface → Canonical Alpha-Equivalent Merkle IR (`H1` + `H3` — Locked in Spike 01; Alpha-Equivalence Confirmed in Spike 05):**
   - **Locked:** Zero-sugar Rust-subset expression text (`R4-E2`, boundary-typed) on the authoring wire (`24/24` first-shot, `0` parse errors, `4.8×` smaller than JSON), compiled into a canonical, 100%-explicit typed Merkle IR (`E1`-equivalent for verifiers).
   - **Pruned:** Alien LLM authoring formats (`R1` SSA, `R2` S-expr, `R3` JSON ASTs) are rejected for authoring; `R1` remains optional internal compiler IR only.
   - **Confirmed (Spike 05):** True alpha-equivalent Merkle hashing (de Bruijn variable/param erasure + callee `#hash` substitution) is verified invariant under full variable, parameter, and callee **Pure Fn** renames, with cross-vendor hash convergence observed in live blind runs.
2. **Compiler-Pushed Scope, Surgical Repair & Optional Spec Interrogation (`H20` Confirmed; `H2` & `H15` Reframed in Spike 02):**
   - **Locked (`H20`):** Compiler computes and pushes the minimal transitive type + Pure Fn closure per **Cell** (`-83.8%` to `-89.8%` context reduction) with zero repo grepping.
   - **Reframed (`H2`):** Do **not** force top-down typed-hole decomposition for greenfield functions (`0/24` models decomposed via `?holes`; whole-function `R4-E2` tied or beat `F3` on turns). Retain partial-acceptance typed holes strictly as a **surgical compiler-guided repair & migration protocol** (`--batch` fills + addressable `reopen`/`replace` for committed type-valid bindings). **Hard law:** NEVER shrink a solver `timeout`/`unknown` into a hole — shrink only type errors or concrete `sat` counterexamples.
   - **Reframed (`H15`):** Use Z3 Active Ambiguity Interrogation (`o1 != o2`, `21–41 ms`) as an **optional requirements-clarification interviewer** on critical decision boundaries, **NOT** a mandatory `unsat` compiler gate per Pure Fn (forcing `unsat` unambiguity turns the contract into a duplicate SMT implementation).
3. **Deterministic Living Organisms, Shadow Clones & Causal Scars (`H4` + `H12` — Confirmed Across Spikes 03, 05, 07, 08):**
   - **Locked:** Stateful **Cells** wired by explicit typed **Channels** inside a deterministic **Organism** runtime; mandatory `clone → swap → replay(live + chaos + Scars) → commit` gate (`4–5 ms`, `0/8` blind False Greens, `6/6` mutants blocked where `W1` unit tests went `6/6` False Green).
   - **Locked Phase-1 Upgrade:** **Every** replay failure — invariants, feature checks, and liveness checks alike — must emit an auto-shrunk **per-tick causal Cell/Channel trace** (in Spike 03, `gpt-6-luna` fixed `3/3` bugs given shrunk Scar traces and stalled on `0/1` given bare prose).
   - **Confirmed (Spike 05):** Automated **80-seed randomized VOPR** replayed `1,760` native `List`/`Map`/`Str` events in `14–15 ms`, caught real dead-letter dedup bugs missed by *both* compact models (`VOPR:seed_5`, auto-shrunk to `scar_d9800f3117f5`), and pre-existing v2 Scars fired live on **`4/4` models (`5` `SCAR` blocks in `0 ms`)** while `gpt-6-luna` shipped a v2 False Green regression in `V1`.
4. **Sovereign Security & Economic Membranes (`H17` + `H18` + `H19` — Confirmed in Spike 04, Language-Justification Gate Passed):**
   - **Locked:** Compile-time `Trusted<T>`/`Untrusted<T>` CaMeL integrity (`S001`/`S002`), `Pii<T>` non-interference (`S003`), linear use-once `Budget` tokens (`L001`–`L003`) + Z3 spend ceilings (`Z010`), and zero-dependency, zero-capability bounded-loop `Bytes` **Pure Fns** (`for ... with`, `<= 256` static fuel cap + inductive Z3 bounds proof).
   - **Empirical proof:** All 4 untrained models (`gpt-6.2-sol`, `gpt-6-luna`, `gemini-4-neon`, `gemini-4-hydrogen`) mastered these unfamiliar static rules on Attempt 1 (`12/12` Pure Fns, `0` errors); `S2` blocked `8/8` (`7` compile-time) exploits that went `8/8` False Green in `S1`, and prevented `2` live prompt-injection exploits shipped by `gpt-6-luna` in `S1` Part B (`0/8` False Greens in `S2`).
   - **Confirmed (Spike 05):** CAS blob storage + `fcntl.flock` atomic root commits eliminated concurrent swap races (`3/3` parallel subprocess swaps preserved; `gemini-4-hydrogen` parallel swaps `1 ms` apart had `0` lost updates).
5. **Real Expressiveness & 3-Layer Hybrid Verification Split (`Spike 05` — Confirmed, Phase-0 Exit Gate Passed):**
   - **Locked Expressiveness:** Native immutable `List<T>`, `Map<K, V>`, `Str`, `Bytes`, and bounded pure `for ... with` loops (`12/12` Attempt-1 cold mastery across frontier and compact models).
   - **Locked 3-Layer Verification Split:** (1) `0 ms` static types + CaMeL taint + PII non-interference + linear `Budget` + capabilities; (2) `~20–60 ms` **Modular-Contract Z3 (NO callee inlining)** for scalar/overflow/fuel/budget proofs (`19 → 61 ms` at `N = 2..8` vs. inlining Z3 timeouts at `N >= 4`); (3) `~15 ms` **Historical Scars + Randomized VOPR + Per-Tick Causal Traces** for cross-Cell stateful `List`/`Map`/`Str` invariants.

### Ring 1 — Adaptive Organism Superpowers (Phase 0.5 Validation → Phase 2)
- **E-Class Superposition Pure Fns & Z3-Proved Speed Plans** (Cow 2 / `H5`, `H34` — unlocks high-performance native compute alongside living services)
- **Live Crystallizing Holes** (Cow 1 / `H6`, `H32` — probabilistic Liquid Cells solidify into `$0` deterministic Pure Fns along traversed paths)
- **Multiplayer Swarm Holes & Multi-Model Proof Auctions** (Cow 3 / `H7`, `H34`)
- **Deterministic Mirage Lenses & Live Operational Surfaces** (Cows 6 & 18 / `H9`)
- **Resumable Merkle Continuations & Auto-Shrunk Causal Failure Slices** (Cow 10 / `H13`)
- **Built-In Autonomous QA Property Fuzzer (`mirage fuzz`, renamed from `mirage attack` after Spike 08 `cyber_policy` finding)** (Cow 22 / `H21`, `H29`, proven in Spike 08)
- **Sovereign Strangler-Fig Legacy Membranes** (Cow 24 / `H23`)

### Ring 2 — Moonshot Horizon (Preserve Merkle Compatibility; Zero Implementation Before Ring 1)
- Bidirectional / Invertible Pure Fns (Cow 7 / `H10`)
- Proof-Carrying Cross-Organism Wire Boundaries & Single-Graph Choreographies + CALM Auto-Distribution (Cows 8 & 13 / `H11`, `H16`)
- Tiny Lean-Verified Checker + Agent-Extensible Compiler Passes (Cow 11 / `H14`)
- Autophagic Self-Reforging 50-Year Organisms (Cow 23 / `H22`)
- Hardware-Oblivious GPU/Silicon Placement (Cow 17), Verifiable Execution Receipts / ZK Compliance (Cow 25 / `H24`), Full-Stackless MicroVM Organisms (Cow 26 / `H25`)

---

## 3. Phase-0 Empirical Spike Lab Sequence

Every spike is a self-contained, throwaway prototype with **zero** premature compiler infrastructure, evaluated **blind across both frontier and compact models from multiple vendor families** with verbatim append-only JSONL telemetry.

| Spike | Directory | Hypotheses | Status & Empirical Outcome / Exit Question |
| --- | --- | --- | --- |
| **Spike 01** | [`spikes/01-wire-and-explicitness/`](../spikes/01-wire-and-explicitness/REPORT.md) | `H1`, `H3` | **DONE (`N = 96`).** Falsified alien formats (`SSA`/`S-expr`/`JSON`); locked Rust-subset `R4-E2` (`24/24` Attempt-1, `4.8×` smaller than JSON) → canonical explicit IR. |
| **Spike 02** | [`spikes/02-magnetic-holes-and-ambiguity/`](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md) | `H2`, `H15`, `H20` | **DONE (`N = 43` + `5` benchmarks).** Confirmed `H20` (`-83.8%` context); reframed `H2` from greenfield holes to surgical repair (`reopen`/`replace`, never shrink timeouts); reframed `H15` to optional edge-case interviewer (avoiding spec=impl duplication). |
| **Spike 03** | [`spikes/03-speculative-worlds/`](../spikes/03-speculative-worlds/REPORT.md) | `H4`, `H12` | **DONE (`N = 16` + `6` mutants).** `W1` unit tests gave `6/6` mutant False Greens + `3` live `gpt-6-luna` outages; `W2` blocked `100%` in `4–5 ms` with `2–3` event Scars. Locked mandatory per-tick causal traces on all failures. |
| **Spike 04** | [`spikes/04-sovereign-security/`](../spikes/04-sovereign-security/REPORT.md) | `H17`, `H18`, `H19`, `H20` | **DONE (`N = 16` + `8` exploits).** **Confirmed.** `12/12` (`100%`) Attempt-1 cold mastery of CaMeL taint, PII lattice, linear `Budget` tokens, and bounded-loop `Bytes` MAC parser; `8/8` exploits blocked (`7` compile-time) vs. `8/8` `S1` False Greens; `0` live `S2` exploits vs. `2` shipped by `gpt-6-luna` in `S1`. |
| **Spike 05** | [`spikes/05-collections-modular-vopr/`](../spikes/05-collections-modular-vopr/REPORT.md) | `H4`, `H12`, Ring-0 scale | **DONE (`N = 16` + Z3/CAS/alpha/6-mutant ablations).** **Confirmed.** `12/12` Attempt-1 native `List`/`Map`/`Str`; alpha-Merkle rename invariance; Modular Z3 `19–61 ms` vs. inlining timeout at `N >= 4`; `14–15 ms` 80-seed VOPR caught real live bugs on both compact models; `4/4` live multi-gen `SCAR` blocks (`0` `V2` False Greens vs. `1` in `V1`); `1.64–2.26×` frontier speedup; `0` parallel CAS races. |
| **Spike 06** | [`spikes/06-spec-and-invariant-gaming/`](../spikes/06-spec-and-invariant-gaming/REPORT.md) | `H15`, `H26` | **DONE (`N = 8` + Z3 probe/rule-audit/5-disaster ablations).** **Confirmed.** Messy English brief (brand-new SaaS domain, zero pre-written tests): in self-TDD `U1`, **both frontier `gpt-6.2-sol` and compact `gpt-6-luna` shipped False Greens (`2/4` pass)** confirming their own wrong guess. Mirage `U2` (Z3 `25–29 ms` Edge-Case Interviewer + `5/5` anti-gaming rule audit + built-in `@archetype(Ledger)`/`@archetype(Queue)` Universal Laws blocking `5/5` unspoken disasters) achieved **`4/4` (`100%`) pass, `0` False Greens, and `2.9×` speedup on `gpt-6.2-sol`** (`45 s` vs `132 s`). |
| **Spike 07** | [`spikes/07-live-migration-and-cable-replay/`](../spikes/07-live-migration-and-cable-replay/REPORT.md) | `H4`, durable live ops | **DONE (`N = 16` + real HTTP/WAL/rewind + 6-bug ablation).** **Confirmed.** Real local HTTP `fx_quote`/`bank_wire` Channel recording → `0`-network shadow replay (`44–55 ms`) + `< 1 ms` bit-for-bit WAL rewind; `6/6` migration/wire bugs fooled `M1` unit tests (`14/14`) and were `6/6` blocked in `M2`; `gpt-6-luna M1` shipped 3 live DB catastrophes while `M2` went `4/4` clean and sped up frontier models **`2.6×–2.8×`** (`37 s` vs `96 s`; `49 s` vs `138 s`). |
| **Spike 08** | [`spikes/08-scale-and-redteam-immune/`](../spikes/08-scale-and-redteam-immune/REPORT.md) | `H21`, `H28`, `H29`, `H30` | **DONE (`N = 14` + 4-bug ablation + 2 unseen briefs).** **Confirmed (Phase-0 Complete).** At 10 Cells (`30/30` unit tests), `A1` broke **3/4 models including frontier `gemini-4-neon`** (`3/4` False Greens; `gpt-6.2-sol` took `237 s` editing `7/10` Cells). Mirage `A2` went **`4/4` (`100%`) clean** (`-89.8%` scope context, `47 ms` 80-seed fuzz, **`6.6×` faster** on `gpt-6.2-sol` at `36 s`; both compact models fixed the 10-Cell app pulling only `3/10` Cells). Autonomous AI fuzzers (`probe-trace`) found **`6/6` invariants** on both frontier models (`47 s` / `107 s`); real AI Loose-Spec Translators produced **`8/8` valid specs** and preserved **`21/24` (`87.5%`; `6/6` on `gpt-6.2-sol` & dual-compact union)** ambiguities in `24–33 ms` Z3. Locked CLI naming rule: `mirage fuzz` (not `attack`) to avoid API `cyber_policy` blocks. |

---

## 4. What We Intentionally Leave Out of Phase 0 / 0.5
- Production compiler packaging, CLI polish, IDE/LSP plugins, or custom visual UIs.
- Mechanized Lean 4 proofs (deferred until Phase 0.5 locks the winning Organism kernel calculus).
- All Ring 2 moonshot features (`docs/archive/sacred-cows.md`) — frozen until Phase 0.5 completes.
