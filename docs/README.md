# Mirage Documentation Index

Start here to navigate Mirage's vocabulary, thesis, empirical evidence, formal specifications, audits, and research dossiers.

## Core Vocabulary, Vision & Active Plan
- [`glossary.md`](glossary.md) — **Domain Glossary**: canonical definitions (`Organism`, `Cell`, `Pure Fn`, `Channel`, `Membrane`, `Scar`, `Shadow Clone`, `Liquid Cell`) and the legacy Phase-0 alias map (`World`, `Box`, `Brick`, `Cable`).
- [`organism-thesis.md`](organism-thesis.md) — **Software as an Antifragile Living Organism**: inverting Lehman's Laws, standing on sibling Mo's BEAM shoulders, and why the language substrate itself must change.
- [`phase-0.5-lab-plan.md`](phase-0.5-lab-plan.md) — **Active Experimental Protocol**: Gate 0 Soundness, external red-team arsenal (`Strix`, `Shannon`, `Promptfoo`, OpenRouter `deepseek-v4.1-flash-1017`), `A0` (`Rust + proptest`, `k = 5`) controls, and Spikes `09–12`.
- [`nucleus.md`](nucleus.md) — **Ring 0 / 1 / 2 Distillation** and complete Phase-0 Empirical Spike Lab summary (`Spikes 01–08`, `225` blind runs).
- [`hypotheses.md`](hypotheses.md) — **Falsifiable Hypothesis Register (`H1`–`H34`)** with empirical verdicts and links to raw telemetry.
- [`style.md`](style.md) — **Mirage TigerStyle Engineering Laws** (Safety → Performance → Experience, 70-line function cap, paired assertions, explicit bounds, zero inline comments).

## Technical Specifications
- [`spec/ring0-spec.md`](spec/ring0-spec.md) — Locked Phase-1 Ring-0 grammar (`R4-E2`), alpha-equivalent de Bruijn Merkle IR, Layer-1 CaMeL/PII/Budget rules, Layer-2 Modular Z3, Layer-3 runtime, and JSON CLI + MCP server protocol *(retains pre-rename Phase-0 identifiers matching `crates/`)*.

## Independent Audits, Hardening & Gate Reports
- [`audits/critical-audit.md`](audits/critical-audit.md) — Independent adversarial forensic audit of Phase-0 spikes and Phase-1 `crates/mirage-*`.
- [`audits/phase1-remediation-plan.md`](audits/phase1-remediation-plan.md) — Stage-by-stage soundness remediation blueprint for `crates/mirage-*`.
- [`audits/phase-0.5-organism-audit.md`](audits/phase-0.5-organism-audit.md) — Independent audit of the Organism thesis & Phase-0.5 lab plan (7 experimental traps & architectural fixes).
- [`gate1-redteam-smoke-report.md`](gate1-redteam-smoke-report.md) — Gate-1 external red-team arsenal installation, smoke proofs (`deepseek-v4.1-flash-1017`, `Promptfoo`, `Strix 1.8.0`, `Shannon`), and live findings.
- [`audits/spike-09-design-audit.md`](audits/spike-09-design-audit.md) — Independent critical audit of Spike 09 (`DESIGN.md`: Toxic-Scar shrinking, `Budget` linearity, positive functional smoke gate, permutation power).
- [`audits/spike-09-pilot-v3-audit.md`](audits/spike-09-pilot-v3-audit.md) — Independent adversarial forensic audit of Spike 09 Pilot v3 (`90` mutations, `90` Scars, `22` Strix scans, de-confounded Bet #1 & `R4-E2` ergonomics diagnosis).
- [`audits/step2-ergonomics-and-spike09-hygiene-plan.md`](audits/step2-ergonomics-and-spike09-hygiene-plan.md) — Step 2 execution blueprint: 6 Spike 09 harness hygiene fixes + `guard`, `..base` spread, `Int[LO..=HI]` schema bounds, math/string builtins, span-pinpointed Z3, and actionable Scar diffs.

## Primary-Source Research
- [`research/foundational-lineage-classics.md`](research/foundational-lineage-classics.md) — Foundational PL, systems, AIS/Danger Theory, recovery/undo, IFC/non-interference, deoptimization, and equivalence-checking classics (`1957–2021`).
- [`research/unseen-2025-2026-frontiers.md`](research/unseen-2025-2026-frontiers.md) — Unseen 2025–2026 peer systems & papers (`MORPH`, `Progressive Crystallization`, `DarwinNet`, `P2Patch`, `Blood`, `Truss`, `Aeneas+Rust+Lean`, and the 69-language [`agentlanguages.dev`](https://agentlanguages.dev/) landscape).
- [`research/architectural-gaps-and-deep-dive-agenda.md`](research/architectural-gaps-and-deep-dive-agenda.md) — Repo-grounded synthesis of architectural blind spots, Spikes `09–12` upgrades, `Path A` vs. `Path B`, and prioritized follow-up deep-dive agenda.
- [`research/2026-organism-and-redteam-landscape.md`](research/2026-organism-and-redteam-landscape.md) — 2026 organism/evolution papers (`arXiv:2606.04025`, `2611.04383`, `2604.19827`) & 39+ open-source autonomous AI red-teaming tools.
- [`research/2026-landscape.md`](research/2026-landscape.md) — Pre-spike 2025–2026 PL/AI primary literature survey and publishability bar.

## Archived Pre-Spike Ideation
- [`archive/vision.md`](archive/vision.md) — Original divergent vision (with post-Spike 01–03 calibration notes).
- [`archive/sacred-cows.md`](archive/sacred-cows.md) — Original 26 sacred-cow first-principles brainstorm log.
