# Mirage

> **Status: Phase-0 Empirical Spike Lab (`3/5` Spikes Complete).** No production compiler code yet. Spikes 01–03 have been run blind across frontier and compact models from two vendor families (`155` programs/evolutions + formal ablations); Ring 0 has been pruned and reframed around that evidence ahead of Spikes 04–05.

**What does a programming language become when AI agents—not humans—are the primary authors, and the language itself acts as the security, verification, and deployment harness?**

Almost every language in existence still optimizes for a human-era compromise: raw text files as the source of truth, style/formatting wars, ambient runtime authority, isolated unit tests, and a hard split between "code" and "the running system."

**Mirage** explores dropping that compromise at the kernel and runtime layers. The canonical program is a **content-addressed, proof-carrying Merkle graph of Pure Bricks wired inside deterministic, forkable Worlds**—authored over a familiar, zero-sugar Rust-subset wire projection (`R4-E2`, proven in Spike 01) and audited by humans through **compiler-verified projections ("mirages")** rather than manual line-by-line review.

---

## Core Thesis (Refined After Spikes 01–03)

Mirage tests whether four Ring-0 pillars combine into one minimal substrate that neither mainstream languages nor external agent harnesses can match:

1. **Familiar Wire Projection Over a Canonical Merkle Kernel (Spikes 01–02):**
   Spike 01 falsified alien post-human syntaxes (`SSA`, `S-expr`, `JSON`): a zero-sugar Rust-subset surface (`R4-E2`) swept `24/24` first-shot while compiling to a canonical, explicitly typed IR with zero formatting rules. Spike 02 showed that **compiler-pushed transitive scope** cuts context by `83.8%` and **surgical partial-acceptance repair** cuts migration bytes by `51.7%` (while whole-function writes still beat top-down hole decomposition on greenfield code).
2. **Deterministic Living Worlds & Shrunk Causal Scars (Spike 03):**
   Pure Bricks plug into stateful **Boxes** wired by explicit **capability cables** inside a deterministic **World**. Instead of trusting isolated unit tests (which produced `6/6` mutant False Greens and shipped `3` live outages on a compact model in Spike 03), agents `fork → swap → replay(traffic + chaos + Scars)` in **4–5 ms** and cannot commit while any cross-box rule or permanent 2–3 event **Scar** fails.
3. **Static Security & Economic Boundaries (Spike 04 — Next):**
   Enforcing purity, zero ambient capabilities, compile-time `TrustedControl`/`UntrustedData` prompt-injection separation (CaMeL), and linear `$`/token budgets at the language layer—the core guarantee that cannot be cleanly retrofitted onto external harnesses.
4. **Real Data Structures & Modular Verification Boundary (Spike 05 — Phase-0 Exit Gate):**
   Before Phase 1 starts, Mirage must break out of Spike 01–03's scalar straight-line kernel to test bounded loops, `List`/`Map`, strings, modular Z3 (no inlining), randomized VOPR fault search, and multi-generation Scar immunity.

---

## Repository Map

| Document | Purpose |
| --- | --- |
| [`docs/nucleus.md`](docs/nucleus.md) | Calibrated Ring 0 / Ring 1 / Ring 2 distillation, Spike 01–03 locked decisions, and the 5-spike Phase-0 Empirical Spike Lab plan |
| [`docs/style.md`](docs/style.md) | Mirage TigerStyle engineering laws (Safety → Performance → Experience, 70-line cap, paired assertions, explicit bounds) |
| [`docs/vision.md`](docs/vision.md) | Original divergent vision, honest critiques of human-era compromises, and alignment notes from Spikes 01–03 |
| [`docs/sacred-cows.md`](docs/sacred-cows.md) | Archived divergent ideation log (26 sacred cows; Ring 1–2 frozen until Phase 0 completes) |
| [`docs/research/2026-landscape.md`](docs/research/2026-landscape.md) | Grounded synthesis of 2025–2026 PL/AI primary literature and publishability bar |
| [`docs/hypotheses.md`](docs/hypotheses.md) | Falsifiable scientific hypotheses (`H1`–`H25`) with empirical verdicts from Spikes 01–03 |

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
