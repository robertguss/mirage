# Mirage

> **Status: Pre-Spike Research & Ideation (working title).** No language spec or compiler architecture is locked yet. Mirage is currently in open divergent exploration—mapping first principles, auditing 2025–2026 PL/AI research, and designing falsifiable empirical spikes before committing to a single line of production compiler code.

**What does a programming language become when humans stop writing or reading source code, and AI agents—including models that have never seen or been trained on the language—are the sole authors?**

Almost every language in existence, even modern AI-friendly ones, still optimizes for a human-era compromise: plain text files edited by hand, human-friendly formatting and syntax sugar, post-hoc compilation, and a hard split between "code" and "the running system."

**Mirage** asks what happens if we drop that compromise completely. There are no human-authored source code files. The real program is a **content-addressed, proof-carrying Merkle graph of Pure Bricks wired inside live, forkable Worlds**—and every human-readable explanation, contract summary, wiring map, or diff is a **verified projection ("a mirage")** generated from the ground-truth graph.

---

## Core Thesis (Working Hypothesis)

Mirage explores the synthesis of two radical shifts into one unified substrate:

1. **Post-Text Authoring via a Magnetic Typed-Hole Workbench (Micro-Scale):**
   Untrained AI models fail sharply when freehand-typing unfamiliar text syntax (the 2026 *implementation fidelity gap*). Instead of editing raw files and hoping a post-hoc compiler accepts them, agents construct tiny, zero-sugar, content-addressed **Pure Bricks** through an interactive compiler protocol that hands them exact local scope, legal constructors, full unification traces, and immediate SMT (Z3) counterexamples per hole—with zero formatting tax and zero symbol breakage on rename.
2. **Living Speculative Worlds (Macro-Scale):**
   Pure Bricks plug into stateful **Boxes** wired by explicit **capability cables** inside a single content-addressed **World**. Instead of editing files, running toy mocks, and restarting servers, agents fork a live World in milliseconds, swap a single Pure Brick hash, replay recorded real events plus simulated faults, inspect a proof-backed behavioral and capability diff, and commit atomically.
3. **One Universal Pure Kernel, Multiple Execution Shells:**
   Because the Pure Kernel carries zero human syntax compromises and zero runtime-specific magic, the same verified Pure Bricks can drive **both** living stateful/agentic services (World Shell) **and** high-performance native compute with separately equivalence-proved **Speed Plans** (Compute Shell).

---

## Repository Map

| Document | Purpose |
| --- | --- |
| [`docs/nucleus.md`](docs/nucleus.md) | Locked Ring 0 / Ring 1 / Ring 2 distillation and the 4-spike Phase-0 Empirical Spike Lab plan |
| [`docs/style.md`](docs/style.md) | Mirage TigerStyle engineering laws (Safety → Performance → Experience, 70-line cap, paired assertions, explicit bounds) |
| [`docs/vision.md`](docs/vision.md) | Why Mirage exists alongside Mo, Dana, Rain, and `trusted-ts`, honest critiques of human-era compromises, and the unified Pure-Brick + Living-World architecture |
| [`docs/sacred-cows.md`](docs/sacred-cows.md) | Ongoing divergent ideation log smashing 26 foundational assumptions of 1970–2025 human programming |
| [`docs/research/2026-landscape.md`](docs/research/2026-landscape.md) | Grounded synthesis of 2025–2026 PL/AI primary literature, the open research gap, and the bar for a publishable paper |
| [`docs/hypotheses.md`](docs/hypotheses.md) | Falsifiable scientific hypotheses (`H1`–`H25`) and our planned empirical spike lab methodology |

---

## Sibling Languages & Distinct Roles

Mirage intentionally does **not** duplicate the domains already served by its four sibling projects:

- **[Mo](https://github.com/robertguss/mo):** Human-readable living services, BEAM-style actors/HTTP APIs, Perceus reuse, and Arvo web apps.
- **[Dana](https://github.com/robertguss/dana):** Fast columnar data pipelines, SQL pushdown, and compile-time `[pii]`/`[ferpa]` non-interference.
- **[Rain](https://github.com/robertguss/rain):** Zero-GC native systems programming with Mutable Value Semantics, deadlock-free `Cown`s, and VOPR fault simulation.
- **[trusted-ts](https://github.com/robertguss/trusted-ts):** Hardened, formally verifiable sandbox runtime for strict TypeScript and Landlock/seccomp npm boxes.
- **Mirage:** Clean-slate post-human, post-text language and living semantic substrate designed exclusively for untrained AI authors, mechanized formal verification, and speculative world evolution.

---

## License

Dual-licensed under either [Apache License, Version 2.0](LICENSE-APACHE) or [MIT License](LICENSE-MIT), at your option.
