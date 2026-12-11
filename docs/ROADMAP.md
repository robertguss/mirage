# Mirage Roadmap (Single Source of Truth)

> **Last Updated:** 2026-12-11 (Aligned with Pillars 1–6 Review of [`goat-architecture.md`](goat-architecture.md))  
> **Current State:** **Phase 0 (`8/8` Spikes) ✅ · Gate 0 Soundness ✅ · Gate 1 Red-Team Arsenal ✅ · Spike 09 Pilot v3 (`k = 1`) ✅ · Step 2 / Wave 1A Core Ergonomics ✅ · GOAT Pillars 1–6 Aligned ✅**  
> **Core Operating Principle:** **DX Is AX, Intelligence Moves Into the Language (Unlocking Small Local Models), Syntax Is a Disposable Transport Packet, and Blind Spikes Lead Architecture.** We run fast AX, Colab GPU Local-RL (`$0` API spend), and physics discovery spikes (`Waves 1B–4`, [`hypotheses.md`](hypotheses.md) `H35`–`H46`) *before* spending `~$35` OpenRouter budget once at **Wave 5 (`k = 5` Milestone Red-Team Gate across Spikes `09–12`)**, followed by **Wave 6 (`H42`–`H44` Scale & Full-Stack Boundary Discovery)**.

This roadmap consolidates the Phase-0.5 protocol ([`phase-0.5-lab-plan.md`](phase-0.5-lab-plan.md)), the completed Step 2 blueprint ([`archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md`](archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md)), and the aligned 6-pillar architecture manifesto ([`goat-architecture.md`](goat-architecture.md)).

---

## 1. Completed Milestones Ledger

| Milestone | Scope & Key Proof | Commit / Artifact |
| --- | --- | --- |
| **Phase-0 Spike Lab (`Spikes 01–08`)** | `225` blind multi-model runs + `45` ablations locking `R4-E2` wire surface → alpha-equivalent de Bruijn Merkle IR, `-83.8%` to `-89.8%` compiler-pushed scope, surgical holes, CaMeL/PII/linear `Budget` membranes, modular Z3 (`19–61 ms`), 80-seed VOPR, real HTTP Channel replay (`45 ms`), `< 1 ms` rewind, and 10-Cell scale. | [`docs/nucleus.md`](nucleus.md), [`spikes/01..08`](../spikes/) |
| **Gate 0 — Soundness Hardening** | Closed all P0/P1 Z3, CaMeL, PII, Rule-Auditor, Channel-replay, and `i64::MIN` defects in `crates/mirage-*` (`16/16` `gate0_soundness` + `8/8` `ring0_integration` tests, strict TigerStyle). | [`docs/archive/plans/phase1-remediation-plan.md`](archive/plans/phase1-remediation-plan.md), `crates/mirage-*` |
| **Gate 1 — Independent Red-Team Arsenal** | Installed and proved live end-to-end execution of OpenRouter `deepseek/deepseek-v4.1-flash-1017`, `Promptfoo`, and Docker `Strix 1.8.0` under strict builder/attacker separation. | [`docs/audits/gate1-redteam-smoke-report.md`](audits/gate1-redteam-smoke-report.md) |
| **Spike 09 Pilot v3 (`k = 1`, Calibrated)** | `90` longitudinal mutations + `22` live Docker `Strix 1.8.0` scans (`$6.44` OpenRouter spend, `0` timeouts, `0` cyber-policy refusals). Proved **Bet #1**: **`0` Mirage vs. `13` de-confounded (`24` raw) `A0-RT` Treude Shock regressions**, plus **`0/30` CaMeL SSRF/PII/Budget escapes** vs. live Rust subdomain SSRF (`scar_51fffc7e0f9f`) + `v15` Shock regression. Exposed `R4-E2` surface friction on frontier models (`M \| neon` `3.6×` slower than `A0`). | `c8f2835`, [`PILOT_V3_CALIBRATED_NOTES.md`](../spikes/09-antifragile-organism/results/pilot_v3_calibrated/PILOT_V3_CALIBRATED_NOTES.md), [`docs/audits/spike-09-pilot-v3-audit.md`](audits/spike-09-pilot-v3-audit.md) |
| **Spike 09 Harness Hygiene (6 Surgical Fixes)** | Removed undocumented `"idempotent_replay"` magic string, eliminated the `255000` deposit-threshold toxic Scar trap, added `Vault.owner_id`, added `A0-RT` `pending_scars` recheck, rolled back uncommitted draft-only Scars, and version-scoped `Strix` prompts (`selftest_v3.py` `14/14` pass). | `bb15ea0c1f`, [`docs/archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md`](archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md) |
| **Step 2 / Wave 1A Core — Language & Compiler Ergonomics** | Shipped flat `guard (cond) else { ... };` (iterative chaining, bit-identical Merkle hashes), leading/trailing `Record { ..base, f: v }` spread (`L002` Budget non-overwrite), schema `Int[LO..=HI]` bounds (`Z023_FIELD_RANGE` + `E011_FIELD_RANGE` + VOPR sampling), `int_min`/`int_max`/`int_clamp`/`str_starts_with`/`str_ends_with`, span-pinpointed Z3 obligations, sound batched Z3 fast-path (`397 ms` median across all 4 `ref_mirage_v15` cells), and actionable `ExploitReceipt` Scar diffs (`460 -> 366 LOC`). | `2ceb4ad464`, [`docs/spec/ring0-spec.md`](spec/ring0-spec.md) |
| **GOAT Architecture Pillars 1–6 Alignment** | Reframed Mirage around **AX (Agent Experience)**, **zero-file canonical operation-tree storage** with disposable MCP wire skins, **Sovereign Local Mirage-RL models (`3B–14B` Colab GRPO)**, **Mirage itself as a molting organism**, and **12 falsifiable discovery hypotheses (`H35`–`H46`)**. | `ba09a3c`, [`docs/goat-architecture.md`](goat-architecture.md), [`docs/hypotheses.md`](hypotheses.md) |

---

## 2. Active Discovery & Execution Roadmap (Waves 1B–6)

### Wave 1B — True Post-File Tree DB & AX Transport Shootout (`H35` + `H36`)
*Eliminates leftover raw-text persistence and empirically discovers the optimal LLM wire dialect and edit granularity before locking surface conventions.*
- [x] **Wave 1A Core Ergonomics (`2ceb4ad464`):** `guard`, `Record { ..base }`, `Int[LO..=HI]`, math/string builtins, batched Z3 spans (`< 400 ms`), Scar failure diffs.
- [ ] **Pure Operation-Tree Persistence (`crates/mirage-ir`, `crates/mirage-world`):** Serialize/deserialize canonical `IrExpr` trees + non-hashed symbol label sidecars directly in `.mirage/cas/`, deleting `WorldManifest::active_sources` / `candidate_sources` raw-text storage (`cas.rs:15`) so zero source text lives on disk.
- [ ] **Stateless Bidirectional Wire Projectors (`IrExpr <-> WireText`):** Add clean, lossless parsers + pretty-printers for **`Strict Functional TypeScript`**, **`Strict Typed Python`**, and **`Flat Algebraic Rust v2`** (incorporating `hole!(name)` + postfix `expr?` and `fn`).
- [ ] **Run AX Discovery Spike (`H35` × `H36`):** Benchmark `TS` vs. `Python` vs. `Rust v2` wire skins (`H35`, including polyglot per-model projection) and `Atomic Per-Action Fn Slots` (`Vault.transfer`) vs. `Whole-Cell` vs. `Structured Clause Patch` (`H36`) across frontier and compact models on multi-mutation stateful edits.

### Wave 1C (Parallel Colab GPU Track, `$0` OpenRouter Spend) — Sovereign Local Mirage-RL Models (`H45` + `H46`)
*Leverages Google AI Ultra Colab `A100`/`H100` GPUs + Mirage's zero-dep Linux binary (`< 100 ms` 16-rollout verifier) to train consumer-laptop (`3–8 GB` RAM) Mirage-native models.*
- [ ] **Colab Verifier-RL Harness (`Unsloth` + `TRL` GRPO + `mirage` + `z3`):** Build synthetic `(scope + contract -> verified IrExpr)` generator (`2k–3k` tasks) for a `~45-min` LoRA SFT warm-up on Apache-2.0 `3B–4B` / `7B–8B` / `14B` coder bases, followed by `3–6 hr` online **GRPO** using Mirage's staged anti-gaming reward ladder (Layer-1 Membranes + Layer-2 Z3 + `rule_audit.rs` mutant killing + Layer-3 VOPR/Scars + `fuel_used`).
- [ ] **Wire Skin vs. Direct Grammar-Constrained Tree Opcodes (`H45`):** A/B test whether a GRPO-trained local `4B/8B` model emitting **canonical tree opcodes** under grammar-constrained decoding (`XGrammar`/`llguidance`, `0%` parse errors) beats natural-language wire skins and matches/beats `2T` cloud APIs on verified Cell synthesis, speed, and RAM footprint (`GGUF` / Apple Silicon `MLX`).
- [ ] **`Builder-4B` vs. `Breaker-4B` Adversarial Self-Play & Local Liquid Holes (`H46`):** Train a local `Breaker-4B` attacker via GRPO rewarded for discovering danger-gated `ExploitReceipt` Scars in `< 1 ms` Shadow Clones (`$0` API cost, zero `cyber_policy` blocks), and test local `4B` inference inside Spike 10 `Liquid Holes` for 100% offline, zero-cloud runtime operation.

### Wave 2 — AX Direct Reality Superpowers & Unified Living Organism Runtime (`H37` + `H38`)
*Promotes the living daemon into `mirage` and tests counterfactual agent debugging and unsupervised collateral-damage governance.*
- [ ] **Unified Organism Daemon (`crates/mirage-world` + `crates/mirage-cli`):** Promote durable HTTP/CAS/WAL/hot-swap/`< 1 ms` rewind from `spikes/09-antifragile-organism/mirage-host` into core `mirage` + `mirage mcp` over pure operation-tree Cells.
- [ ] **AX Counterfactual Repair Feedback (`mirage_why` & `mirage_why_not`, `H37`):** Add Weighted MaxSMT counterfactual solving to `mirage-z3` and A/B test agent repair turns, token burn, and compact/local-model solve rate with vs. without automatic minimal counterfactual flips.
- [ ] **Reality Blast-Radius & Z3 Frame-Proof Governance Shootout (`mirage_diff_reality`, `H38`):** Replay `50k` recorded `wal.jsonl` + `cables.jsonl` events (`0` network calls, `< 100 ms`) and empirically compare (1) Builder Self-Diff vs. (2) Independent Cross-Vendor Change-Scope Judge + Z3 Frame Proof ($\forall x \notin \text{ChangeScope}: f_{\text{new}}(x) == f_{\text{old}}(x)$) vs. (3) Autonomous Frame Proof + Dual-Judge Ambiguity Escalation on planted collateral-regression traps.
- [ ] **Zero-Mock Production Clones (`mirage clone prod --scrub-pii`):** Type-directed homomorphic scrubbing of `Pii<T>` fields across snapshots, WAL, and recorded Channels preserving Z3/equality classes so agents never write mocks.

### Wave 3 — Thermodynamic Two-Sector State, Causal Tweezers & Symbolic Antibodies (`H40` + `H41`)
*Tests physical reversibility/causality laws (`Pillar 3B`) and generalized immune memory (`Pillar 3E`) to close Audit Gaps 1–3.*
- [ ] **Two-Sector State Separation (`mirage-world`):** Partition state into (1) Reversible $\mathbb{Z}$-set persistent HAMT business state (`±ΔS`, $O(1)$ shadow forks) and (2) an inflationary, forward-only **Entropy/Revocation Ledger** (credential revocations, spent quotas, and Scars never retract on rewind).
- [ ] **Surgical Causal Tweezers (`mirage excise <event_id>`, `H40`):** Track per-event read/write key footprints + Z3 commutativity, attach Thermodynamic Channel Grades (`PureRead`, `Idempotent`, `Compensatable`, `Escrowed`), and benchmark surgical causal light-cone excision against global `mirage rewind` under live attacks mixed with 10,000 concurrent benign transactions + mid-attack revocations.
- [ ] **Danger-Gated Symbolic & Metamorphic Antibodies (`H41`):** Enforce Matzinger algebraic danger witnesses (`0%` Autoimmunity Rate), add Metamorphic Relations (split-transfer subadditivity, principal permutations), lift concrete `ExploitReceipt` traces into parameterized symbolic invariants (`ICE` / `LimICE`), and run post-patch sibling-variant re-attacks (testing reduction of `P2Patch`'s `41%` bypass rate).

### Wave 4 — Noether `conserved` Quantities & `DDEC` Unbounded Loop Equivalence (`H39` + Spike 12 Prep)
*Tests `0 ms` compile-time conservation/symmetry physics (`Pillar 3A`) and unbounded loop equivalence (`Pillar 3D`).*
- [ ] **First-Class `conserved Quantity<Tag>` Linear Types & Nominal Tenant Symmetry (`H39`):** Generalize `Budget` (`L001`–`L003`) to user-declared conserved assets (`merge`/`split`, capability-gated `Mint`/`Burn`) + nominal `TenantId` permutation symmetry, benchmarking Attempt-1 agent ergonomics and bug-prevention yield vs. plain `Int` + Z3 invariants.
- [ ] **`DDEC` Trace-Driven Inductive Loop Equivalence (`mirage-z3`):** Infer candidate loop simulation relations from `wal.jsonl`/VOPR traces and discharge unbounded inductive equivalence in Z3 (eliminating the `k <= 16` unroll ceiling for Spike 12).

### Wave 5 — Milestone Red-Team Gate: Full `k = 5` Empirical Campaign (`Spikes 09–12` / `H31`–`H34`)
*Executes [`phase-0.5-lab-plan.md`](phase-0.5-lab-plan.md) at publication power (`~$32–$35` OpenRouter budget spent once, evaluating both frontier cloud builders AND our Wave 1C Local Mirage-RL model against `A0` and `A0-RT`).*
- [ ] **Spike 09 (`H31` — Full `k = 5`):** `Mirage` (Frontier + Local Mirage-RL `4B/8B` arm) vs. `A0` (`Idiomatic Rust + proptest`) vs. `A0-RT` across `15` longitudinal mutations, `3` Treude Shocks, live `Strix 1.8.0`, and Crow-AMSAA reliability growth fit ($\hat{\beta} < 1$).
- [ ] **Spike 10 (`H6`, `H32` — $10^{12}\times$ Metabolic Phase Transitions):** `CrystalOut { Solid | Reliquefy }` (including local `$0` on-device `4B` Liquid Holes) with `CompCRC` finite-sample conformal risk bounds, anti-deopt hysteresis, and `Promptfoo`/`PyRIT` prompt-injection campaigns.
- [ ] **Spike 11 (`H33` — Non-Financial Organisms):** Multi-Tenant RBAC + Tool-Routing Gateway with `< 1 ms` Differential Two-Organism Non-Interference (`INV_TENANT_NON_INTERFERENCE`), nominal tenant symmetry, and external `Strix`/`Shannon`/`Promptfoo` red-teaming.
- [ ] **Spike 12 (`H5`, `H7`, `H34` — E-Class Multi-Model Proof Auctions):** Cross-vendor + local Mirage-RL proof-carrying optimization race verified by Z3 + `DDEC` and hot-swapped live by `fuel_used` + batch latency with zero behavioral drift.

### Wave 6 — Scale, Native Speed & Full-Stack Boundary Discovery (`H42` + `H43` + `H44`)
*Absorbs sibling DNA (`Mo`, `Dana`, `Rain`, `trusted-ts`) to discover empirically what real-world application classes Mirage dominates.*
- [ ] **Rename-Proof Structural Schema Slots & Bidirectional Edit Lenses (`H42`):** Decouple field slot IDs from ASCII labels (`hash.rs` `Defect L-3`) and test zero-downtime live schema evolution via Cambria-style Edit Lenses.
- [ ] **Perceus (`FBIP`) Native/Wasm Compilation & Exact `Decimal` (`H43`):** Compile canonical operation trees to native/Wasm with Perceus reference-counted in-place mutation over HAMTs + exact fixed-point `Decimal`, benchmarking throughput vs. `eval.rs` and Rust/Axum.
- [ ] **Single-Graph Full-Stack Choreographies, DBSP Views & Legacy Strangler Cells (`H44`):** Test single-graph `@client`/`@server`/`@worker` endpoint projection (`Mech`), `[pii]`-redacting incremental DBSP read views, and `Landlock`/`seccomp` Quarantined Legacy Cells vs. multi-repo full-stack authoring.

---

## 3. Aligned Architectural Decisions Ledger (Reviewed 2026-12-11)

- [x] **Pillar 1 (AX-First & Disposable Syntax):** Mirage optimizes 100% for AI Agent Experience (AX). Syntax lives nowhere on disk—only in-flight inside MCP payloads over a pure operation-tree database. Surface dialect (`TS` vs. `Python` vs. `Rust`) and edit granularity (`Atomic Action` vs. `Whole Cell`) are empirical variables decided by `H35` + `H36`.
- [x] **Pillar 2 (AX Direct Reality Loop):** `mirage_why_not` (MaxSMT counterfactuals), `mirage_diff_reality` + Z3 Frame Proofs, and `mirage_clone --scrub-pii` are built as MCP agent tools and benchmarked via `H37` + `H38`.
- [x] **Pillar 3 (All 5 Physics Mechanisms Tested):** Test all five physical mechanisms (`conserved` Noether quantities `H39`, Two-Sector State & `mirage excise` Causal Tweezers `H40`, `CompCRC` metabolic phase transitions `H32`, E-Class + `DDEC` loop proofs `H34`, and Danger-gated Symbolic/Metamorphic Scars `H41`).
- [x] **Pillar 4 (Molting Organism & `Path C` DNA Absorption):** Absorb the best DNA of `Mo`, `Dana`, `Rain`, and `trusted-ts` without premature domain lock-in; let `H42`–`H44` spikes reveal Mirage's strongest real-world application frontiers while Mirage itself evolves safely via shadow-verified self-migration.
- [x] **Pillar 5 (Sovereign Local Mirage-RL Models on Consumer Hardware):** Use Google AI Ultra Colab `A100`/`H100` GPUs (`$0` OpenRouter spend) to train `3B–14B` open-weight LoRA SFT + GRPO Verifier-RL models (`H45` wire-skin vs. grammar-constrained tree opcodes, `H46` `Builder` vs. `Breaker` self-play & local `$0` Liquid Holes) exported to laptop `GGUF`/`MLX`.
- [x] **Pillar 6 (Discovery-First Wave Sequencing):** Run post-file AX, Colab Local-RL, and physics spikes (`Waves 1B–4`) before executing the single `$35` `k = 5` external red-team gate (`Wave 5`).
