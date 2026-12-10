# Mirage

> **Status: Phase 1 Active — Zero-Dependency Ring-0 Rust Compiler & Living World Runtime (`v0.1.0`) Shipped.** Phase-0 Empirical Spike Lab is complete (`8/8` spikes, `225` blind runs archived), and the locked Ring-0 specification (`docs/spec/ring0-spec.md`) is now implemented as a pure-Rust (`std`-only, zero external crate dependencies, 100% TigerStyle) 6-crate Cargo workspace producing the standalone `mirage` CLI + MCP server binary.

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
3. **Static Security & Economic Boundaries (Spike 04 — Confirmed):**
   Enforcing purity, zero ambient capabilities, compile-time `Trusted`/`Untrusted` CaMeL separation, `Pii` non-interference, and linear use-once `Budget` tokens + Z3 spend ceilings achieved **`100%` (`12/12`) Attempt-1 cold mastery** across frontier and compact models, blocked **`8/8` (`7` compile-time) exploits** that passed `15/15` unit tests, and eliminated live compact-model prompt-injection False Greens (`0` exploits vs. `2` shipped in `S1`).
4. **Native Collections, Alpha-Merkle Identity & Hybrid Verification Split (Spike 05 — Confirmed):**
   Moving `List`/`Map`/`Str` state natively into Mirage achieved `12/12` (`100%`) Attempt-1 cold authoring, bit-for-bit alpha-equivalent Merkle hashes across param/local/callee renames, **`19–61 ms` linear Modular-Contract Z3** (vs. `Z009` timeouts for inlining Z3 at `N >= 4`), **`14–15 ms` 80-seed randomized VOPR chaos replay**, CAS-atomic concurrent swaps, and **live multi-generation Scar immunity (`4/4` models blocked on v2 Scars in `0 ms`; `0` False Greens in `V2` vs. `gpt-6-luna` regressing v2 in `V1`)**.

---

## Repository Map

| Path | Purpose |
| --- | --- |
| [`docs/organism-thesis.md`](docs/organism-thesis.md) | **Software as an Antifragile Living Organism** — inverting Lehman's Laws, standing on Mo's BEAM shoulders, strict independent red-teamer law, and Spikes 09–12 lab plan |
| [`docs/research/2026-organism-and-redteam-landscape.md`](docs/research/2026-organism-and-redteam-landscape.md) | 2026 academic landscape (`arXiv:2606.04025`, `2611.04383`, `2604.19827`) & external autonomous AI red-teaming arsenal (`Strix`, `Shannon`, `ARTEX`, `PentAGI`, `PyRIT`, `Garak`, `Promptfoo`) |
| [`docs/critical-audit.md`](docs/critical-audit.md) | Independent adversarial forensic audit of Phase-0 spikes & Phase-1 `crates/` |
| [`docs/phase1-remediation-plan.md`](docs/phase1-remediation-plan.md) | Stage-by-stage soundness hardening blueprint for `crates/mirage-*` |
| [`docs/spec/ring0-spec.md`](docs/spec/ring0-spec.md) | Locked Phase-1 Ring-0 Language, Alpha-Equivalent Merkle IR, 3-Layer Verification, World Runtime, and MCP Protocol Specification |
| [`crates/`](crates/) | Zero-dependency Rust workspace (`mirage-core`, `mirage-ir`, `mirage-lang`, `mirage-z3`, `mirage-world`, `mirage-cli`) building the standalone `mirage` binary |
| [`docs/nucleus.md`](docs/nucleus.md) | Calibrated Ring 0 / Ring 1 / Ring 2 distillation and archived 8-spike Phase-0 Empirical Spike Lab table |
| [`docs/style.md`](docs/style.md) | Mirage TigerStyle engineering laws (Safety → Performance → Experience, 70-line cap, paired assertions, explicit bounds, zero comments) |
| [`docs/hypotheses.md`](docs/hypotheses.md) | Falsifiable scientific hypotheses (`H1`–`H34`) with empirical verdicts from Spikes 01–08 and planned organism Spikes 09–12 |
| [`docs/vision.md`](docs/vision.md) | Original divergent vision and alignment notes from Phase-0 evidence |
| [`docs/sacred-cows.md`](docs/sacred-cows.md) | Archived divergent ideation log (26 sacred cows) |
| [`docs/research/2026-landscape.md`](docs/research/2026-landscape.md) | Grounded synthesis of 2025–2026 PL/AI primary literature and publishability bar |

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
