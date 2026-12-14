# Mirage Documentation Index

**Start with [the canonical roadmap](ROADMAP.md) (`Phase 0` – `Phase 10`).** Read [the Mirage philosophy](philosophy.md) for the agent's perspective, [the vision and handoff](vision.md) for the persistent environment model and evidence boundary, and [the glossary](glossary.md) for the mapping between conceptual terms and live `crates/` identifiers.

## Roadmap, Vision & Core Vocabulary
- [**Phase 10 Report · Polyglot Copy-and-Compare & AI-First Crystallization Trial**](research/phase10-crystallization-report.md) — `mirage compare` (HTTP/CLI/recorded-baseline with shape-preserving masking + `mirage ui` comparison cards + 32nd MCP tool) and a 30-ticket Support Triage Crystallization trial (`30/30` hybrid accuracy, `0/30` false-solid errors vs. `6/10` without `reliquefy`, `-73.3%` LLM calls, `66.2 µs` in-process vs. `766 ms` batched LLM).
- [**Phase 8 Report · Living App Memory (`facts.jsonl` + SQLite WAL) Cold-Agent Trial**](research/phase8-app-memory-experiment.md) — Standalone `crates/mirage-memory` engine, `mirage memory` CLI + 4 MCP tools (31 total), and a candid cold-agent rewrite A/B comparison against plain Markdown (`8/8` score tie, bucket-by-bucket usefulness audit, and concrete Phase 9 DX fixes).
- [**Phase 7 Report · Security, Privacy & Budget `flash` Trial (`Beacon Desk`)**](research/phase7-security-separation-report.md) — 8-session `flash` A/B trial (`apps/beacon-desk/` vs. Plain Python) + 4-mutation False-Green security ablation testing CaMeL `Untrusted<T>`, FERPA `Pii<T>`, linear `Budget`, Phase 6 `spec-probe --signature`, and `obligate review`/`approve`.
- [**Phase 5 Report · Owner-Locked Authority Boundary & `flash` Outcome Separation**](research/phase5-separation-report.md) — Opt-in `mirage obligate lock-owner` + `pending_owner_approval` hard ship gate, multi-input `spec-probe --union` merge, and the `flash` separation trial achieving **`5/5` vs. `3/5`** oracle parity break alongside candid `spec-probe` limits.
- [**Phase 4 Report · DX Hardening & De-Saturated `flash` A/B Trial**](research/phase4-flash-ab-report.md) — `mirage obligate migrate`, CLI `--help`, two-candidate `diff-histories`, and a 10-session `flash` A/B separation test isolating the dual-translator ambiguity & self-authorization gaps.
- [**Phase 3 Report · Daybreak Coffee End-to-End A/B Trial**](research/phase3-daybreak-report.md) — 10-session fresh-agent A/B evaluation (`apps/daybreak-coffee/` vs. `apps/daybreak-coffee-eval/plain_baseline/`), candid cost/proof findings, and the `horizon.md` re-evaluation gate (**KEEP FROZEN**).
- [What can an agent inherit?](research/what-agents-inherit.md) records the 13 December discussion about programming Mirage itself, the Ship of Theseus, framework knowledge and how a philosophy could precede the tools that support it.
- [E1 · Two café handoffs](../spikes/cafe-knowledge/README.md) and [E2 · What 16 fresh readers opened](../spikes/cafe-knowledge/pilot/live/README.md) document the café trials. The [E1–E5 plan](research/application-knowledge-experiments.md) separates representation, agent continuity, stale evidence, learning from mistakes and storage choices.
- [D1 · Daybreak Coffee](../spikes/cafe-handoff/README.md) replaces a live pickup board with an agent-built view and repeats the handoff using plain HTTP and SQLite.
- [D1.1 · What depends on readiness?](../spikes/cafe-handoff/impact.md) follows a single decision through the application and predicts how a proposed change will affect each view.
- [Mirage after C1.1](research/mirage-in-practice.md) reviews what works, what the experiment scripts still supply and three small ways to test the broader vision.
- [One recipe, independent realizations](../spikes/recipe-realizations/README.md) tests what a fresh implementation can inherit from an owner decision and a recorded example.
- [What an application learns](research/what-an-application-learns.md) continues the design record. See the [active research sequence](ROADMAP.md#learning-from-experience), [H47–H53](hypotheses.md#learning-from-experience), [B1/B2 protocol](../spikes/reservation-promises/retention-protocol.md), [initial results](../spikes/reservation-promises/retention.md), [lost capabilities](../spikes/reservation-promises/capabilities.md) and [changing terms](../spikes/reservation-promises/lifecycle.md).
- [Building is thinking](research/building-is-thinking.md) records the design conversation through 12 December 2026, from Mo and disposable syntax to the distinction between learning from a failure and discovering what the application is for.
- [`ROADMAP.md`](ROADMAP.md) — **Single Source of Truth Roadmap (Direction A Locked):** Phases 0–3 fusing Mirage's Rust/Z3/CAS kernel with scoped stateful obligations and cross-stack impact, plus completed baseline ledger.
- [`archive/horizon.md`](archive/horizon.md) — **Frozen Horizon & Deferred Research Archive:** Parked Waves 3–6 (`H35`, `H39`–`H46`), Colab Local-RL, `Path C` absorption, Rails archaeology, and paused `F1`/`E3`–`E5`/`D3` proposals (kept frozen after the Phase 3 re-evaluation gate).
- [`goat-architecture.md`](goat-architecture.md) — *(Horizon reference; Waves 3–6 frozen in [`archive/horizon.md`](archive/horizon.md))* AX-First, Local-Model & Molting-Organism Manifesto (`H35`–`H46`).
- [`glossary.md`](glossary.md) — **Domain Glossary:** Conceptual vocabulary (`Organism`, `Cell`, `Pure Fn`, `Channel`, `Scoped Obligation`) mapped truthfully to live `0.1.0` code/CLI names (`world`, `box`, `brick`, `cable`).
- [`organism-thesis.md`](organism-thesis.md) — **Flagship Thesis:** Software as an Antifragile Living Organism, inverting Lehman's Laws, and Mo comparison.
- [`phase-0.5-lab-plan.md`](phase-0.5-lab-plan.md) — **Experimental Protocol (Spikes `09–12`):** Independent external red-team protocol (`Strix`, `Shannon`, `Promptfoo`, OpenRouter `deepseek-v4.1-flash-1017`) and `A0`/`A0-RT` `k = 5` controls *(Gate 0 ✅, Gate 1 ✅, Spike 09 Pilot v3 ✅; full `k = 5` campaign frozen in [`archive/horizon.md`](archive/horizon.md))*.
- [`nucleus.md`](nucleus.md) — **Ring 0 / 1 / 2 Distillation** and complete Phase-0 Empirical Spike Lab summary (`Spikes 01–08`, `225` blind runs).
- [`hypotheses.md`](hypotheses.md) — **Falsifiable Hypothesis Register (`H1`–`H53`)** with empirical verdicts and discovery spike designs.
- [`style.md`](style.md) — **Mirage TigerStyle Engineering Laws** (Safety → Performance → Experience, 70-line function cap, paired assertions, explicit bounds, zero inline comments).

## Technical Specifications & Formal Models
- [`spec/ring0-spec.md`](spec/ring0-spec.md) — Ring-0 grammar (`R4-E2` + Step 2 `guard`, `..base` spread, `Int[LO..=HI]` bounds, math/string builtins), alpha-equivalent de Bruijn Merkle IR, Layer-1 CaMeL/PII/Budget rules, Layer-2 Modular Z3 with spans, Layer-3 runtime + actionable Scar diffs, and JSON CLI + MCP server protocol *(retains pre-rename Phase-0 identifiers matching `crates/`)*.
- [What can Mirage prove about a changing application?](research/what-mirage-can-prove.md) traces a release decision through the formal work and the runtime, including the limits of the evidence.
- The [TLA+ models](../specs/tla/OrganismLifecycle.tla) (`OrganismLifecycle`, `Recovery`, `CrashConsistency`, `Admission`) and [TLC driver](../specs/tla/check.sh) verify 6 positive configurations, 17 negative fault controls, and Rust daemon traces via [the trace validator](../specs/tla/validate_trace.py).
- The [Lean 4 core](../specs/lean/MirageCore.lean) includes an executable checker and evaluator, zero-`sorry` soundness & noninterference proofs ([`Audit.lean`](../specs/lean/Audit.lean)), decoded call checks ([`CheckCalls.lean`](../specs/lean/CheckCalls.lean)), and [differential checks against Rust + Z3](../specs/lean/diff_fuzz.py).
- [`plans/formal-verification.md`](plans/formal-verification.md) — Formal verification implementation notes covering Lean, TLA+, Z3, and Kani proof coverage.

## Independent Forensic Audits & Gate Reports
- [`audits/formal-verification.md`](audits/formal-verification.md) — **Formal Verification Audit:** Audit of Lean 4, TLA+, Kani, Z3, and crash-recovery guarantees (remediated in Phase 1).
- [`audits/spike-09-pilot-v3-audit.md`](audits/spike-09-pilot-v3-audit.md) — **Latest Forensic Audit:** Independent adversarial audit of Spike 09 Pilot v3 (`90` mutations, `90` Scars, `22` Strix scans, de-confounded Bet #1 & `R4-E2` ergonomics diagnosis).
- [`audits/spike-09-pilot-v2-audit.md`](audits/spike-09-pilot-v2-audit.md) — Forensic audit of Spike 09 Wave 1 Pilots (`v1` & `v2`: false-positive `E09`, Tier-A budget, Strix scope).
- [`audits/spike-09-design-audit.md`](audits/spike-09-design-audit.md) — Independent critical audit of Spike 09 (`DESIGN.md`: Toxic-Scar shrinking, `Budget` linearity, positive functional smoke gate, permutation power).
- [`audits/gate1-redteam-smoke-report.md`](audits/gate1-redteam-smoke-report.md) — Gate-1 external red-team arsenal installation & live smoke proofs (`deepseek-v4.1-flash-1017`, `Promptfoo`, `Strix 1.8.0`).
- [`audits/phase-0.5-organism-audit.md`](audits/phase-0.5-organism-audit.md) — Independent audit of the Organism thesis & Phase-0.5 lab plan (7 experimental traps & fixes).
- [`audits/critical-audit.md`](audits/critical-audit.md) — Independent adversarial forensic audit of Phase-0 spikes and initial Phase-1 `crates/mirage-*`.

## Primary-Source Research
- [What should an application remember, and when should it reconsider?](research/application-knowledge.md) connects truth maintenance, persistent programming, requirements at runtime, agent memory and databases to the café and reservation cases. Includes a [BibTeX bibliography](research/application-knowledge.bib).
- [Does an exclusive booking stay exclusive when it moves?](../spikes/reservation-promises/README.md) follows a change in product understanding through three live versions, two possible decisions, and a later regression that passes recorded replay.
- [Can Mirage carry a living application image?](../spikes/living-image/README.md) — Simulated changes to a warehouse policy and the Mirage rule that selects it, source generation from the image, and a counterexample to fixed replay.
- [What should survive a rewrite?](research/change-contracts.md) — A review of the agent workflow, a recount of Pilot v3 and a [runnable example](../spikes/change-contracts/README.md) of preserving behavior across event histories.
- [`research/foundational-lineage-classics.md`](research/foundational-lineage-classics.md) — Foundational PL, systems, AIS/Danger Theory, recovery/undo, IFC/non-interference, deoptimization, and equivalence-checking classics (`1957–2021`).
- [`research/unseen-2025-2026-frontiers.md`](research/unseen-2025-2026-frontiers.md) — Unseen 2025–2026 peer systems & papers (`MORPH`, `Progressive Crystallization`, `DarwinNet`, `P2Patch`, `Blood`, `Truss`, `Aeneas+Rust+Lean`, and the 69-language [`agentlanguages.dev`](https://agentlanguages.dev/) landscape).
- [`research/architectural-gaps-and-deep-dive-agenda.md`](research/architectural-gaps-and-deep-dive-agenda.md) — Repo-grounded synthesis of architectural blind spots, Spikes `09–12` upgrades, `Path A` vs. `Path B`, and prioritized follow-up deep-dive agenda.
- [`research/2026-organism-and-redteam-landscape.md`](research/2026-organism-and-redteam-landscape.md) — 2026 organism/evolution papers (`arXiv:2606.04025`, `2611.04383`, `2604.19827`) & 39+ open-source autonomous AI red-teaming tools.
- [`research/2026-landscape.md`](research/2026-landscape.md) — Pre-spike 2025–2026 PL/AI primary literature survey and publishability bar.

## Archive

### Completed Remediation & Execution Blueprints
- [`archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md`](archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md) — **Completed (`bb15ea0c1f`, `2ceb4ad464`):** 6 Spike 09 harness hygiene fixes + Step 2 Mirage ergonomics.
- [`archive/plans/spike-09-pilot-v3-remediation-plan.md`](archive/plans/spike-09-pilot-v3-remediation-plan.md) — **Completed (`5c31a4b`):** 6-stage Pilot v3 calibration & remediation specification.
- [`archive/plans/phase1-remediation-plan.md`](archive/plans/phase1-remediation-plan.md) — **Completed (Gate 0):** Stage-by-stage soundness remediation blueprint for `crates/mirage-*`.

### Pre-Spike Ideation
- [`archive/vision.md`](archive/vision.md) — Original divergent vision (with post-Spike 01–03 calibration notes).
- [`archive/sacred-cows.md`](archive/sacred-cows.md) — Original 26 sacred-cow first-principles brainstorm log.
