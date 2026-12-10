# Mirage Nucleus & Phase-0 Empirical Spike Plan

> **Status:** Locked Distillation (Pre-Spec). All 26 sacred-cow breakthroughs from [`docs/sacred-cows.md`](sacred-cows.md) are organized below into three concentric rings. **No production language syntax or compiler architecture is locked until the Phase-0 Empirical Spike Lab proves what actually works on untrained frontier and compact models.**

---

## 1. Master Unifying Thesis

**The programming language *is* the agent harness—and the entire SDLC compresses into the language layer.**

Mirage replaces plain-text source files, brittle external harnesses, third-party package sprawl, and disconnected CI/CD pipelines with one content-addressed Merkle graph of **Pure Bricks** wired inside **Living Speculative Worlds**, authored cold by untrained AI models through an interactive compiler protocol and audited by humans via deterministic verified projections ("mirages").

---

## 2. The Three Concentric Rings

### Ring 0 — The Irreducible Nucleus (Prove First in Phase-0 Spikes)
If any pillar in Ring 0 fails empirically on untrained frontier or compact models, nothing built above it stands.

1. **Wire Format & Explicitness (`H1` + `H3`):** How an untrained model reads and writes a tiny (~12-op) universal Pure Kernel (`R1` Flat SSA/ANF vs. `R2` Prefix S-expr vs. `R3` Compact JSON micro-trees vs. `R4` Minimal zero-sugar text; crossed with `E1` Explicit types everywhere vs. `E2` Boundary-typed + compiler-materialized types).
2. **Language-as-Harness: Magnetic Typed-Hole Workbench & Ambiguity Interrogation (`H2` + `H15` + `H20`):** Partial-acceptance typed holes, exact local scope pushed per slot, full unification traces, per-hole Z3 counterexamples, and Z3 Active Ambiguity Interrogation (`o1 != o2` boundary questions).
3. **Speculative Living Worlds & Counterexample Scars (`H4` + `H12`):** Content-addressed Merkle Worlds (stateful Boxes + explicit capability cables + logical time), `fork → swap_hash → replay(real_events + injected_faults) → behavioral_diff → commit`, plus permanent Counterexample Scars that block regressions forever.
4. **Sovereign Security Core (`H17` + `H18` + `H19`):** Compile-time `TrustedControl` vs. `UntrustedData` separation (CaMeL prompt-injection immunity), privacy taint (`[pii]`), linear `$`/token budgets, and zero-dependency Pure Brick synthesis over third-party package managers.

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

| Spike | Directory | Hypotheses | What It Proves or Disproves |
| --- | --- | --- | --- |
| **Spike 01** | `spikes/01-wire-and-explicitness/` | `H1`, `H3` | Head-to-head shootout of `4` wire formats (`R1` SSA/ANF, `R2` S-expr, `R3` JSON micro-trees, `R4` minimal text) × `2` explicitness modes (`E1` explicit-everywhere, `E2` boundary-typed + compiler-materialized) on identical Pure Kernel semantics + Z3 proofs across 3 versatile workloads. |
| **Spike 02** | `spikes/02-magnetic-holes-and-ambiguity/` | `H2`, `H15`, `H20` | Using the winning format from Spike 01, compare post-hoc whole-brick checking vs. partial-acceptance typed holes + unification traces + per-hole Z3 counterexamples, plus Active Ambiguity Interrogation (`o1 != o2`). |
| **Spike 03** | `spikes/03-speculative-worlds/` | `H4`, `H12` | Merkle World runtime (`RateLimiter → EscrowLedger → WebhookOut`) with logical time, `fork → swap_hash → fault_replay → diff → commit`, and Counterexample Scars vs. traditional unit-test evolution. |
| **Spike 04** | `spikes/04-sovereign-security/` | `H17`, `H18`, `H19` | `TrustedControl`/`UntrustedData` CaMeL prompt-injection firewall + linear `$`/token budgets + zero-dependency Pure Brick synthesis under adversarial red-team inputs. |

---

## 4. What We Intentionally Leave Out of Phase 0
- Production compiler packaging, CLI polish, IDE/LSP plugins, or custom visual UIs.
- Mechanized Lean 4 proofs (deferred until Phase 1 locks the winning Pure Kernel calculus from Spikes 01–04).
- Ring 1 and Ring 2 features—nothing leaps ahead of empirical Ring-0 evidence.
