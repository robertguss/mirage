# Mirage Nucleus & Phase-0 Empirical Spike Plan

> **Status: Phase-0 Active Calibration (`4/5` Spikes Complete).** Spikes 01–04 are finished and archived; Ring 0 below reflects empirical results from all four spikes. **No production compiler code begins until Spike 05 clears the final Phase-0 expressiveness & modular-verification gate.**

---

## 1. Master Unifying Thesis

**The programming language *is* the agent harness—and the entire SDLC compresses into the language layer.**

Mirage replaces plain-text source files, brittle external harnesses, third-party package sprawl, and disconnected CI/CD pipelines with one content-addressed Merkle graph of **Pure Bricks** wired inside **Living Speculative Worlds**, authored cold by untrained AI models through an interactive compiler protocol and audited by humans via deterministic verified projections ("mirages").

---

## 2. The Three Concentric Rings

### Ring 0 — The Irreducible Nucleus (Calibrated After Spikes 01–03)
If any pillar in Ring 0 fails empirically on untrained frontier or compact models, nothing built above it stands.

1. **Familiar Wire Surface → Canonical Explicit Merkle IR (`H1` + `H3` — Locked in Spike 01; Alpha-Equivalence Deferred to Spike 05):**
   - **Locked:** Zero-sugar Rust-subset expression text (`R4-E2`, boundary-typed) on the authoring wire (`24/24` first-shot, `0` parse errors, `4.8×` smaller than JSON), compiled into a canonical, 100%-explicit typed Merkle IR (`E1`-equivalent for verifiers).
   - **Pruned:** Alien LLM authoring formats (`R1` SSA, `R2` S-expr, `R3` JSON ASTs) are rejected for authoring; `R1` remains optional internal compiler IR only.
   - **Unverified Gap:** Spike 01–03 hashes still include local/callee string names rather than de Bruijn / callee-hash alpha-equivalence; must be implemented and tested in Spike 05.
2. **Compiler-Pushed Scope, Surgical Repair & Optional Spec Interrogation (`H20` Confirmed; `H2` & `H15` Reframed in Spike 02):**
   - **Locked (`H20`):** Compiler computes and pushes the minimal transitive type + brick closure (`-83.8%` context in a 55-record world) with zero repo grepping.
   - **Reframed (`H2`):** Do **not** force top-down typed-hole decomposition for greenfield functions (0/24 models decomposed via `?holes`; whole-function `R4-E2` tied or beat `F3` on turns). Retain partial-acceptance typed holes strictly as a **surgical compiler-guided repair & migration protocol** (`--batch` fills + addressable `reopen`/`replace` for committed type-valid bindings). **Hard law:** NEVER shrink a solver `timeout`/`unknown` into a hole — shrink only type errors or concrete `sat` counterexamples.
   - **Reframed (`H15`):** Use Z3 Active Ambiguity Interrogation (`o1 != o2`, `21–41 ms`) as an **optional requirements-clarification interviewer** on critical decision boundaries, **NOT** a mandatory `unsat` compiler gate per brick (forcing `unsat` unambiguity turns the contract into a duplicate SMT implementation).
3. **Deterministic Speculative Living Worlds & Causal Scars (`H4` + `H12` — Strongly Supported in Spike 03; Scaled in Spike 05):**
   - **Locked:** Pure stateful Boxes wired by explicit capability cables inside a deterministic World runtime; mandatory `fork → swap → replay(live + chaos + Scars) → commit` gate (`4–5 ms`, `0/8` blind False Greens, `6/6` mutants blocked where `W1` unit tests went `6/6` False Green).
   - **Locked Phase-1 Upgrade:** **Every** replay failure — invariants, feature checks, and liveness checks alike — must emit an auto-shrunk **per-tick causal cable trace** (in Spike 03, `gpt-6-luna` fixed `3/3` bugs given shrunk Scar traces and stalled on `0/1` given bare prose).
   - **Unverified Gap (Spike 05):** Replace hand-authored fault scenarios with **automated randomized VOPR fault schedule search**, and test **multi-generation Scar immunity** (fresh AI evolving `v3 → v4` against `v3` Scars; `scar_blocks` was `0` in Spike 03's single-hop live runs).
4. **Sovereign Security Core (`H17` + `H18` + `H19` — Confirmed in Spike 04, Language-Justification Gate Passed):**
   - **Locked:** Compile-time `Trusted<T>`/`Untrusted<T>` CaMeL integrity (`S001`/`S002`), `Pii<T>` non-interference (`S003`), linear use-once `Budget` tokens (`L001`–`L003`) + Z3 spend ceilings (`Z010`), and zero-dependency, zero-capability bounded-loop `Bytes` bricks (`for ... with`, `<= 256` static fuel cap + inductive Z3 bounds proof).
   - **Empirical proof:** All 4 untrained models (`gpt-6.2-sol`, `gpt-6-luna`, `gemini-4-neon`, `gemini-4-hydrogen`) mastered these unfamiliar static rules on Attempt 1 (`12/12` bricks, `0` errors); `S2` blocked `8/8` (`7` compile-time) exploits that went `8/8` False Green in `S1`, and prevented `2` live prompt-injection exploits shipped by `gpt-6-luna` in `S1` Part B (`0/8` False Greens in `S2`).
   - **Locked Phase-1 Systems Law (from `gemini-4-hydrogen` Part B):** World stores must use **atomic CAS / per-box ref locks**, never unlocked read-modify-write on a shared JSON file, because coding agents issue parallel brick swaps.
5. **Real Expressiveness & Verification Boundary (`Spike 05` — Added Phase-0 Exit Gate):**
   - Spikes 01–03 exercised only straight-line scalar/Bytes expressions with Python-hosted state collections and callee-inlining Z3 (which already hit `5s` NIA timeouts on 4 chained `safe_bps_mul` calls in Spike 02 `stress2`).
   - Before Phase 1, Spike 05 must prove bounded loops, native `List`/`Map`/strings, alpha-equivalent Merkle hashing, and determine the clean split between **modular Z3 proofs** (no inlining; scalar/policy/security invariants) and **randomized VOPR simulation + Scars** (complex stateful/collection behavior).

### Ring 1 — Second-Order Superpowers (Phase 2–3, After Ring 0 Locks)
- **E-Class Superposition Bricks & Z3-Proved Speed Plans** (Cow 2 / `H5` — unlocks high-performance native compute alongside living services)
- **Live Crystallizing Holes** (Cow 1 / `H6` — probabilistic AI solidifies into `$0` deterministic proved code along traversed paths)
- **Multiplayer Swarm Holes & Multi-Model Proof Auctions** (Cow 3 / `H7`)
- **Deterministic Mirage Lenses & Live Operational Surfaces** (Cows 6 & 18 / `H9`)
- **Resumable Merkle Continuations & Auto-Shrunk Causal Failure Slices** (Cow 10 / `H13`)
- **Built-In Adversarial Immune System (`mirage attack`)** (Cow 22 / `H21`)
- **Sovereign Strangler-Fig Legacy Membranes** (Cow 24 / `H23`)

### Ring 2 — Moonshot Horizon (Preserve Merkle Compatibility; Zero Implementation Before Ring 1)
- Bidirectional / Invertible Pure Bricks (Cow 7 / `H10`)
- Proof-Carrying Cross-World Wire Boundaries & Single-Graph Choreographies + CALM Auto-Distribution (Cows 8 & 13 / `H11`, `H16`)
- Tiny Lean-Verified Checker + Agent-Extensible Compiler Passes (Cow 11 / `H14`)
- Autophagic Self-Reforging 50-Year Worlds (Cow 23 / `H22`)
- Hardware-Oblivious GPU/Silicon Placement (Cow 17), Verifiable Execution Receipts / ZK Compliance (Cow 25 / `H24`), Full-Stackless MicroVM Worlds (Cow 26 / `H25`)

---

## 3. Phase-0 Empirical Spike Lab Sequence

Every spike is a self-contained, throwaway prototype with **zero** premature compiler infrastructure, evaluated **blind across both frontier and compact models from multiple vendor families** with verbatim append-only JSONL telemetry.

| Spike | Directory | Hypotheses | Status & Empirical Outcome / Exit Question |
| --- | --- | --- | --- |
| **Spike 01** | [`spikes/01-wire-and-explicitness/`](../spikes/01-wire-and-explicitness/REPORT.md) | `H1`, `H3` | **DONE (`N = 96`).** Falsified alien formats (`SSA`/`S-expr`/`JSON`); locked Rust-subset `R4-E2` (`24/24` Attempt-1, `4.8×` smaller than JSON) → canonical explicit IR. |
| **Spike 02** | [`spikes/02-magnetic-holes-and-ambiguity/`](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md) | `H2`, `H15`, `H20` | **DONE (`N = 43` + `5` benchmarks).** Confirmed `H20` (`-83.8%` context); reframed `H2` from greenfield holes to surgical repair (`reopen`/`replace`, never shrink timeouts); reframed `H15` to optional edge-case interviewer (avoiding spec=impl duplication). |
| **Spike 03** | [`spikes/03-speculative-worlds/`](../spikes/03-speculative-worlds/REPORT.md) | `H4`, `H12` | **DONE (`N = 16` + `6` mutants).** `W1` unit tests gave `6/6` mutant False Greens + `3` live `gpt-6-luna` outages; `W2` blocked `100%` in `4–5 ms` with `2–3` event Scars. Locked mandatory per-tick causal cable traces on all failures. |
| **Spike 04** | [`spikes/04-sovereign-security/`](../spikes/04-sovereign-security/REPORT.md) | `H17`, `H18`, `H19`, `H20` | **DONE (`N = 16` + `8` exploits).** **Confirmed.** `12/12` (`100%`) Attempt-1 cold mastery of CaMeL taint, PII lattice, linear `Budget` tokens, and bounded-loop `Bytes` MAC parser; `8/8` exploits blocked (`7` compile-time) vs. `8/8` `S1` False Greens; `0` live `S2` exploits vs. `2` shipped by `gpt-6-luna` in `S1`. |
| **Spike 05** | `spikes/05-collections-modular-vopr/` | `H4`, `H12`, Ring-0 scale | **NEXT (Final Phase-0 Exit Gate).** Break out of scalar/fixed-byte kernel: native `List`/`Map`, strings, alpha-equivalent Merkle hashes, modular Z3 (no inlining) vs. randomized VOPR fault search, and multi-gen (`v3 → v4`) live AI Scar immunity. |

---

## 4. What We Intentionally Leave Out of Phase 0
- Production compiler packaging, CLI polish, IDE/LSP plugins, or custom visual UIs.
- Mechanized Lean 4 proofs (deferred until Phase 1 locks the winning Pure Kernel calculus after Spike 05).
- All Ring 1 and Ring 2 features (`docs/sacred-cows.md`) — frozen until Spikes 04–05 pass.
