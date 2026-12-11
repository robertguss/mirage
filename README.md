# Mirage

> **Status: Phase 0 (`8/8` Spikes) ✅ · Gate 0 Soundness ✅ · Gate 1 Red-Team Arsenal ✅ · Spike 09 Pilot v3 (`k = 1`) ✅ · Step 2 / Wave 1 Ergonomics ✅**  
> **Roadmap:** See [`docs/ROADMAP.md`](docs/ROADMAP.md) for the single canonical execution plan (completed milestones + Waves 1–5) and [`docs/goat-architecture.md`](docs/goat-architecture.md) for the long-term architectural manifesto.  
> **Vocabulary:** See [`docs/glossary.md`](docs/glossary.md) for canonical definitions (`Organism`, `Cell`, `Pure Fn`, `Channel`, `Membrane`, `Scar`) and legacy Phase-0 aliases (`World`, `Box`, `Brick`, `Cable`).

**What does a programming language become when humans stop authoring or reviewing code, AI agents evolve running systems continuously, and the language substrate itself is the verification, simulation, and immune system?**

For fifty years, programming languages and the SDLC (`dev` / `staging` / `prod`, text files, git line diffs, PR reviews, annual pentests) existed to protect slow, fallible human authors under **Lehman's Laws** (continuous change causes rot). **Mirage** explores what happens when we invert that assumption:
- **Ontological vs. Epistemic Split:** The canonical program is a **content-addressed, alpha-equivalent Merkle graph of Pure Fns wired across stateful Cells inside one Living Organism**—not raw text files. Any text syntax (`R4-E2`) is a disposable wire projection ("a mirage").
- **Continuous Per-Change Selection:** Instead of pentesting once a year, every candidate mutation clones live Cell state + recorded external **Channels** (`0` live network hits) and faces **Layer-1 static membranes (`Trusted`/`Untrusted`, `Pii`, linear `Budget`)**, **Layer-2 modular Z3 proofs**, **Layer-3 millisecond VOPR fuzzing**, and **independent external offensive AI swarms** before atomic integration.
- **Compounding Adaptive Immunity:** Every exploit, fuzz failure, or `< 1 ms` live rollback crystallizes into a **permanent `1–6` event cryptographic antibody (`Scar`)** embedded inside the Organism, while repeated probabilistic AI behavior progressively **crystallizes into `$0` deterministic verified Pure Fns**.

---

## Empirical Evidence So Far (Spikes 01–09)

All Phase-0 spikes (`01–08`) and Spike 09 Pilot v3 ran blind across frontier and compact models with verbatim append-only JSONL telemetry:
| Spike | Focus | Key Empirical Result | Report |
| --- | --- | --- | --- |
| **01** | Wire Syntax & Explicitness (`N = 96`) | Falsified alien formats (`0/6` JSON, `1/6` S-expr on compact); `R4-E2` swept `24/24` first-shot (`4.8×` smaller than JSON) → canonical IR | [`spikes/01-wire-and-explicitness/REPORT.md`](spikes/01-wire-and-explicitness/REPORT.md) |
| **02** | Pushed Scope, Holes & Ambiguity (`N = 43`) | Compiler-pushed scope cut context `-83.8%`; falsified greenfield holes & mandatory `unsat` specs; locked surgical repair + `o1 != o2` interviewer | [`spikes/02-magnetic-holes-and-ambiguity/REPORT.md`](spikes/02-magnetic-holes-and-ambiguity/REPORT.md) |
| **03** | Speculative Shadow Clones & Scars (`N = 16`) | Unit tests gave `6/6` mutant False Greens + `3` live compact outages; `4–5 ms` replay + `2–3` event causal Scars blocked `100%` | [`spikes/03-speculative-worlds/REPORT.md`](spikes/03-speculative-worlds/REPORT.md) |
| **04** | CaMeL Taint, PII & Linear `Budget` (`N = 16`) | `12/12` Attempt-1 cold mastery; `8/8` exploits blocked (`7` compile-time) vs. `8/8` unit-test False Greens | [`spikes/04-sovereign-security/REPORT.md`](spikes/04-sovereign-security/REPORT.md) |
| **05** | Collections, Alpha-Merkle & Modular Z3 (`N = 16`) | `12/12` native `List`/`Map`/`Str`; alpha-Merkle rename invariance; linear `19–61 ms` modular Z3 (vs. inlining timeout at `N >= 4`); `15 ms` 80-seed VOPR | [`spikes/05-collections-modular-vopr/REPORT.md`](spikes/05-collections-modular-vopr/REPORT.md) |
| **06** | Messy Briefs & Anti-Gaming (`N = 8`) | Self-TDD fooled even frontier `gpt-6.2-sol` (`2/4` pass); Mirage Z3 probing + `@archetype` laws hit `4/4` (`2.9×` faster on frontier) | [`spikes/06-spec-and-invariant-gaming/REPORT.md`](spikes/06-spec-and-invariant-gaming/REPORT.md) |
| **07** | Live Disk Migration & HTTP Channel Replay (`N = 16`) | Real local HTTP record → `0`-network replay (`45 ms`) + `< 1 ms` rewind; blocked `6/6` migration disasters + `3` compact DB catastrophes | [`spikes/07-live-migration-and-cable-replay/REPORT.md`](spikes/07-live-migration-and-cable-replay/REPORT.md) |
| **08** | 10-Cell Scale, AI Fuzzer & Loose-Spec (`N = 14`) | At 10 Cells, `A1` broke `3/4` models including frontier `gemini-4-neon`; Mirage hit `4/4` (`-89.8%` scope, `6.6×` faster on `gpt-6.2-sol`); dual-compact Loose-Spec union preserved `6/6` ambiguities | [`spikes/08-scale-and-redteam-immune/REPORT.md`](spikes/08-scale-and-redteam-immune/REPORT.md) |
| **09 (Pilot v3)** | Antifragility Curve & Treude Shocks (`90` mutations, `22` live `Strix 1.8.0` scans) | **Bet #1 proven:** `0` Mirage vs. `13` de-confounded (`24` raw) `A0-RT` post-fix Shock regressions; **`0/30` CaMeL SSRF/PII/Budget escapes** vs. live Rust subdomain SSRF + `v15` Shock regression; exposed `R4-E2` friction now fixed in Step 2 (`460 -> 366` LOC, `397 ms` Z3) | [`spikes/09-antifragile-organism/results/pilot_v3_calibrated/PILOT_V3_CALIBRATED_NOTES.md`](spikes/09-antifragile-organism/results/pilot_v3_calibrated/PILOT_V3_CALIBRATED_NOTES.md) |

---

## Active Roadmap

See [`docs/ROADMAP.md`](docs/ROADMAP.md) for full details and checklists:
1. **Wave 1A (Done ✅), Wave 1B & Wave 1C — Post-File Tree DB (`H35`–`H36`) + Sovereign Local Mirage-RL Models (`H45`–`H46`):** Step 2 core ergonomics landed (`guard`, `..base` spread, `Int[LO..=HI]` bounds, `< 400 ms` batched Z3 spans, Scar diffs). Next: replace `active_sources` text persistence with pure `IrExpr` tree storage, benchmark `TS` vs. `Python` vs. `Rust v2` wire projections × `Atomic Per-Action Slots`, and use Colab `A100`/`H100` GPUs (`Unsloth` + `TRL` GRPO) to train consumer-laptop `3B–14B` Mirage-RL models (testing grammar-constrained tree opcodes + `Builder` vs. `Breaker` self-play at `$0` API spend).
2. **Wave 2 — AX Direct Reality Superpowers & Unified Organism Daemon (`H37` + `H38`):** Unified `mirage` daemon, `mirage_why` / `mirage_why_not` (Weighted MaxSMT counterfactual repair feedback), `mirage_diff_reality` + Z3 Frame-Proof governance shootout, and `mirage clone prod --scrub-pii`.
3. **Waves 3–4 — Thermodynamic State, Symbolic Scars, `conserved` Types & `DDEC` (`H39`–`H41`):** Reversible `±ΔS` HAMTs vs. forward-only Entropy Ledger (`mirage excise` Causal Tweezers), danger-gated symbolic/metamorphic Scars, linear `conserved Quantity<Tag>`, and `DDEC` unbounded loop equivalence.
4. **Waves 5–6 — Milestone Red-Team Gate (`k = 5` across Spikes `09–12`) & Scale/Full-Stack Discovery (`H42`–`H44`):** Full statistical-power external red-teaming (`Strix`, `Shannon`, `Promptfoo`, Crow-AMSAA $\hat{\beta} < 1$) comparing frontier cloud + local Mirage-RL builders against `A0`/`A0-RT`, followed by rename-proof schema Edit Lenses, Perceus (`FBIP`) native/Wasm compilation + `Decimal`, and single-graph `@client`/`@server`/legacy-strangler applications.

---


## Repository Map

| Path | Purpose |
| --- | --- |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | **Single Canonical Roadmap:** Completed milestones ledger, aligned Pillars 1–6 decisions, and Waves 1B–6 plan |
| [`docs/README.md`](docs/README.md) | Complete categorized documentation index |
| [`docs/goat-architecture.md`](docs/goat-architecture.md) | **AX-First, Local-Model & Molting-Organism Manifesto:** Disposable syntax over pure tree DB, `3B–14B` Local Mirage-RL, AX counterfactuals, physics primitives, `Path C` DNA absorption |
| [`docs/glossary.md`](docs/glossary.md) | **Domain Glossary:** Canonical definitions (`Organism`, `Cell`, `Pure Fn`, `Channel`, `Scar`) & Phase-0 alias map |
| [`docs/organism-thesis.md`](docs/organism-thesis.md) | **Flagship Thesis:** Software as an Antifragile Living Organism & Mo comparison |
| [`docs/phase-0.5-lab-plan.md`](docs/phase-0.5-lab-plan.md) | **Experimental Protocol:** Gate 0/1 (done) & Spikes `09–12` (`H31`–`H34`) benchmark protocol |
| [`docs/nucleus.md`](docs/nucleus.md) | Ring 0 / 1 / 2 distillation & Phase-0 Spikes `01–08` scoreboard |
| [`docs/hypotheses.md`](docs/hypotheses.md) | Falsifiable Hypothesis Register (`H1`–`H46`) |
| [`docs/style.md`](docs/style.md) | Mirage TigerStyle engineering laws |
| [`docs/spec/ring0-spec.md`](docs/spec/ring0-spec.md) | Ring-0 grammar (`guard`, spread, `Int[LO..=HI]`), Merkle IR, Z3, runtime, and MCP spec |
| [`docs/audits/`](docs/audits/) | Independent forensic audits, Gate-1 report, and completed remediation blueprints |
| [`docs/research/`](docs/research/) | 1957–2026 PL/AI/systems classics, frontiers, architectural gaps, and external red-team landscape |
| [`docs/archive/`](docs/archive/) | Archived pre-spike divergent ideation (`vision.md`, `sacred-cows.md`) |
| [`crates/`](crates/) | Zero-dependency 6-crate Rust compiler & runtime (`mirage-core`, `mirage-ir`, `mirage-lang`, `mirage-z3`, `mirage-world`, `mirage-cli`) |
| [`spikes/`](spikes/) | Archived empirical harnesses, verbatim JSONL telemetry, grades, and reports (`01`–`09`) |

---

## Sibling Languages & Distinct Roles

Mirage intentionally builds beyond—rather than duplicating—its four sibling projects:
- **[Mo](https://github.com/robertguss/mo):** Human-readable `.mo` living services, BEAM actors, TLA+-verified hot swaps (`Swap.tla`), `mo-vcr`, Perceus reuse, and Arvo web apps.
- **[Dana](https://github.com/robertguss/dana):** Fast columnar data pipelines, SQL pushdown, and compile-time `[pii]`/`[ferpa]` non-interference.
- **[Rain](https://github.com/robertguss/rain):** Zero-GC native systems programming with Mutable Value Semantics, deadlock-free `Cown`s, and VOPR fault simulation.
- **[trusted-ts](https://github.com/robertguss/trusted-ts):** Hardened, formally verifiable sandbox runtime for strict TypeScript and Landlock/seccomp npm sandboxes.
- **Mirage:** Post-text, antifragile living-organism substrate with content-addressed Merkle identity, compile-time CaMeL/PII/linear-Budget membranes, continuous per-change independent external red-teaming, auto-shrunk Scar immunity, and liquid-to-solid crystallization.

---

## License

Dual-licensed under either [Apache License, Version 2.0](LICENSE-APACHE) or [MIT License](LICENSE-MIT), at your option.
