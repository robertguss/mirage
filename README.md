# Mirage

**Mirage explores how an application can participate in its own development.** We are designing a computational environment for AI agents to build, operate, understand and change software. Humans set its purpose and judge proposed changes. What the application learns should outlast any particular agent or implementation.

[Start with the Mirage philosophy](docs/philosophy.md) · [Vision and diagram](docs/vision.md) · [Research progress](docs/ROADMAP.md#learning-from-experience) · [Vocabulary](docs/glossary.md)

A database can tell us that Alice has a reservation. Who can tell the next agent whether moving it should preserve her original terms, and why? Mirage aims to connect that promise to the decision behind it, the logic that enforces it, the records it affects and the evidence that a proposed change still honors it. PostgreSQL, SQLite, existing frameworks and external services can all participate.

The repository contains a working Rust language and runtime, formal models and small experiments. The runtime stores executable operations by content hash. Some connections across the application still live in experiment scripts or research notes. The [café example](docs/vision.md#where-the-evidence-ends) shows exactly where that boundary falls.

## Design conversation

[What can an agent inherit?](docs/research/what-agents-inherit.md) asks whether we can teach the first version of Mirage in a single Markdown file. What would remain of a framework's accumulated experience if we could pass it on without its code?

[What should an application remember?](docs/research/application-knowledge.md) connects five decades of research to Mirage. See [what 16 fresh readers opened](spikes/cafe-knowledge/pilot/live/README.md) when given prose, structured Markdown or a task map.

[Building is thinking](docs/research/building-is-thinking.md) asks how Mirage could let an application change as we discover what people need while keeping the promises we have already made. [What can Mirage prove?](docs/research/what-mirage-can-prove.md) follows that question through the TLA+ model, Lean core, and Rust runtime.

[What an application learns](docs/research/what-an-application-learns.md) continues the discussion through human authority, self-directed research, specialized runtimes, dormancy, and sharing experience across applications.

## Small experiments

[Does an exclusive booking stay exclusive when it moves?](spikes/reservation-promises/README.md) A running reservation service changes from rooms to shared seats. Two policies pass the same checks and disagree after two requests. A later replacement exposes a difference between recorded and live state.

The [living image experiment](spikes/living-image/README.md) asks whether Mirage can keep an application's legal choices alive while its implementation and its own selection rule change. Run it to build an image from Mirage, try Python and JavaScript policies, emit a third policy in Rust and reproduce a case where replay chooses the wrong policy.

The [build scheduler experiment](spikes/change-contracts/README.md) tests a narrower question about promises across requests. The [research note](docs/research/change-contracts.md) also revisits the pilot results.

## Empirical Evidence So Far (Spikes 01–09)

All Phase-0 spikes (`01–08`) and Spike 09 Pilot v3 ran blind across frontier and compact models with verbatim append-only JSONL telemetry:
| Spike | Focus | Key Empirical Result | Report |
| --- | --- | --- | --- |
| **01** | Wire Syntax & Explicitness (`N = 96`) | R4 passed on the first attempt in 24/24 runs across two explicitness modes. R4-E2 passed 12/12 and averaged 1,051 final bytes versus 5,053 for JSON E2. | [Spike 01 report](spikes/01-wire-and-explicitness/REPORT.md) |
| **02** | Pushed Scope, Holes & Ambiguity (`N = 43`) | Compiler-pushed scope cut context `-83.8%`; falsified greenfield holes & mandatory `unsat` specs; locked surgical repair + `o1 != o2` interviewer | [`spikes/02-magnetic-holes-and-ambiguity/REPORT.md`](spikes/02-magnetic-holes-and-ambiguity/REPORT.md) |
| **03** | Speculative Shadow Clones & Scars (`N = 16`) | Unit tests gave `6/6` mutant False Greens + `3` live compact outages; `4–5 ms` replay + `2–3` event causal Scars blocked `100%` | [`spikes/03-speculative-worlds/REPORT.md`](spikes/03-speculative-worlds/REPORT.md) |
| **04** | CaMeL Taint, PII & Linear `Budget` (`N = 16`) | `12/12` Attempt-1 cold mastery; `8/8` exploits blocked (`7` compile-time) vs. `8/8` unit-test False Greens | [`spikes/04-sovereign-security/REPORT.md`](spikes/04-sovereign-security/REPORT.md) |
| **05** | Collections, Alpha-Merkle & Modular Z3 (`N = 16`) | `12/12` native `List`/`Map`/`Str`; alpha-Merkle rename invariance; linear `19–61 ms` modular Z3 (vs. inlining timeout at `N >= 4`); `15 ms` 80-seed VOPR | [`spikes/05-collections-modular-vopr/REPORT.md`](spikes/05-collections-modular-vopr/REPORT.md) |
| **06** | Messy Briefs & Anti-Gaming (`N = 8`) | Self-TDD fooled even frontier `gpt-6.2-sol` (`2/4` pass); Mirage Z3 probing + `@archetype` laws hit `4/4` (`2.9×` faster on frontier) | [`spikes/06-spec-and-invariant-gaming/REPORT.md`](spikes/06-spec-and-invariant-gaming/REPORT.md) |
| **07** | Live Disk Migration & HTTP Channel Replay (`N = 16`) | Real local HTTP record → `0`-network replay (`45 ms`) + `< 1 ms` rewind; blocked `6/6` migration disasters + `3` compact DB catastrophes | [`spikes/07-live-migration-and-cable-replay/REPORT.md`](spikes/07-live-migration-and-cable-replay/REPORT.md) |
| **08** | 10-Cell Scale, AI Fuzzer & Loose-Spec (`N = 14`) | At 10 Cells, `A1` broke `3/4` models including frontier `gemini-4-neon`; Mirage hit `4/4` (`-89.8%` scope, `6.6×` faster on `gpt-6.2-sol`); dual-compact Loose-Spec union preserved `6/6` ambiguities | [`spikes/08-scale-and-redteam-immune/REPORT.md`](spikes/08-scale-and-redteam-immune/REPORT.md) |
| **09 (Pilot v3)** | Regeneration shocks (90 changes, one trial per builder and arm) | Prior cases recurred in 0/5 committed Mirage shocks and 4/6 Rust A0-RT shocks after the audit exclusions. The original grader counted 7 clean Mirage versions and 12 for A0-RT. | [Pilot report](spikes/09-antifragile-organism/results/pilot_v3_calibrated/PILOT_V3_CALIBRATED_NOTES.md) · [Recount and limitations](docs/research/change-contracts.md#3-reading-the-pilots-as-experiments) |

---

## Active Roadmap

The [canonical roadmap](docs/ROADMAP.md) records the sequence and full checklists. Try [Daybreak Coffee](spikes/cafe-handoff/README.md) to replace a live customer view while Mirage and SQLite keep serving orders.

1. **Track A through Wave 2** delivered operation-tree persistence, per-action replacement, formal models, the generic daemon and the first Spike 11 checks. Alternative syntax and local model research remain optional.
2. **Learning from experience** begins with the [reservation comparison](spikes/reservation-promises/retention.md). [C1](spikes/recipe-realizations/README.md) tests what agents can inherit across Python, JavaScript and Go from one recipe. The [seven research questions](docs/hypotheses.md#learning-from-experience) describe how to challenge each hypothesis.
3. **Waves 3–4 — Thermodynamic State, Symbolic Scars, `conserved` Types & `DDEC` (`H39`–`H41`):** Reversible `±ΔS` HAMTs vs. forward-only Entropy Ledger (`mirage excise` Causal Tweezers), danger-gated symbolic/metamorphic Scars, linear `conserved Quantity<Tag>`, and `DDEC` unbounded loop equivalence.
4. **Waves 5–6 — Milestone Red-Team Gate (`k = 5` across Spikes `09–12`) & Scale/Full-Stack Discovery (`H42`–`H44`):** Full statistical-power external red-teaming (`Strix`, `Shannon`, `Promptfoo`, Crow-AMSAA $\hat{\beta} < 1$) comparing frontier cloud + local Mirage-RL builders against `A0`/`A0-RT`, followed by rename-proof schema Edit Lenses, Perceus (`FBIP`) native/Wasm compilation + `Decimal`, and single-graph `@client`/`@server`/legacy-strangler applications.

---


## Repository Map

| Path | Purpose |
| --- | --- |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | **Single Canonical Roadmap:** Completed milestones ledger, aligned Pillars 1–6 decisions, and Waves 1B–6 plan |
| [`docs/README.md`](docs/README.md) | Complete categorized documentation index |
| [`docs/philosophy.md`](docs/philosophy.md) | A standalone introduction for an agent taking responsibility for an application |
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
- **Mirage** asks how the application and its development environment can learn and change together. The [language and runtime](docs/vision.md#where-the-evidence-ends) are one part of that investigation.

---

## License

Dual-licensed under either [Apache License, Version 2.0](LICENSE-APACHE) or [MIT License](LICENSE-MIT), at your option.
