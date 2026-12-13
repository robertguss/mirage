# Mirage Roadmap (Single Source of Truth)

> **Updated 13 December 2026** · [Mirage philosophy](philosophy.md) · [Current research](#learning-from-experience)
> **Current State:** **Phase 0 (`8/8` Spikes) ✅ · Gate 0 Soundness ✅ · Gate 1 Red-Team Arsenal ✅ · Spike 09 Wave 1B (`k = 1`) ✅ · Track A Wave 1B Core + Kani + TLA+ ✅ · Track A Wave 2 (Lean 4 + Generic Organism Daemon + AX Reality + Spike 11) ✅**  
> **Research direction** · [Mirage as a persistent environment](vision.md) explains what the language, runtime, data and accumulated knowledge should make possible together. Track A built the language and runtime foundation. The broader question is whether the connections between these parts help an unfamiliar agent change a real application while humans retain authority over its behavior.

Keep experiments small, check formal claims against the implementation, and pursue publication when the results warrant it. This roadmap consolidates the [Phase-0.5 protocol](phase-0.5-lab-plan.md), the [completed Step 2 blueprint](archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md) and the [earlier architecture manifesto](goat-architecture.md).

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
| **Track A Step 1 — TLA+ Organism Lifecycle Proof (`TLC`)** | Exhaustively verified **`2,198,102` distinct states** across 3 positive configs (`OrganismLifecycle.cfg` `1.29M` states, 3-hop `OrganismTransitiveExcise.cfg` `898K` states, liveness `OrganismProgress.cfg` `14.9K` states proving `EventuallyHardened`) and **8/8 negative-control fault injections** (`OrganismBad*.cfg`). Caught a live race bug in `crates/mirage-world/src/cas.rs:193` where admitting a new Scar fails to invalidate `fuzz_passed_hashes`. | [`specs/tla/OrganismLifecycle.tla`](../specs/tla/OrganismLifecycle.tla), [`specs/tla/check.sh`](../specs/tla/check.sh) |

---

## 2. Active Execution Roadmap (Track A First → Discovery Waves)

### Track A / Wave 1B Core — Formal Protocol Safety, Post-File Tree DB & End-to-End Usable `mirage` (`H36` + Kani)
*Closes real plumbing defects in `crates/`, locks runtime protocol safety with TLA+, and fixes the remaining ergonomic warts before benchmarking or training models.*
- [x] **Wave 1A Core Ergonomics (`2ceb4ad464`):** `guard`, `Record { ..base }`, `Int[LO..=HI]`, math/string builtins, batched Z3 spans (`< 400 ms`), Scar failure diffs.
- [x] **Track A Step 1 — TLA+ Organism Lifecycle Proof (`specs/tla/OrganismLifecycle.tla`):** Verified 12 safety invariants (`2.2M` distinct states, incl. 3-hop transitive causal excision & liveness `EventuallyHardened`) plus 8/8 negative controls.
- [x] **Pure Operation-Tree Persistence + TLA+ Race Fix + Kani Codecs (`crates/mirage-ir`, `crates/mirage-world`):** Canonical binary `IrExpr`/`Schema` CAS (`.mirb`/`.mirs`) + non-hashed label sidecars (`.labels.json`) + on-the-fly R4 wire projection (`project_brick_r4`), deleted raw-text `active_sources`/`candidate_sources`/`schema_src`, fixed TLA+-exposed `cas.rs` stale-Scar race (`fuzz_passed_scars` + `flock` invalidation + `validate_lifecycle_wal`), and verified 6 **`Kani`** (`#[kani::proof]`) codec/cursor proofs.
- [x] **End-to-End CLI & MCP Usability (`crates/mirage-cli`):** Wired **`mirage fuzz`**, **`mirage rollback`**, and **`mirage admit-scar`** into `main.rs` and `mcp.rs`, emitted complete JSON Schema `properties`/`required`/`additionalProperties: false` for all 12 MCP tools, handled `notifications/initialized`, and removed the `ring0_integration.rs` manifest workaround.
- [x] **Remaining Ergonomic Blockers + Atomic Per-Action Slots (`H36`):** Added **`Option<T>`** (`Some`/`None`/`map_lookup`/`list_get_opt`/`option_unwrap_or`/`option_is_some` + full Z3/CaMeL/PII/Budget membranes), native SMT-LIB `String` theory **`==`/`!=` on `Str`** (fixing the `Opaque` Z3 branch-skip bug), and **Atomic Per-Action Fn Slots** (`Vault.transfer`, sibling-signature scoping, automatic caller re-linking).
- [x] **Cheap `k = 1` Post-Wave-1B Verification Check on Spike 09 (`$2.40` OpenRouter, `results/wave1b_k1_check/`):** Re-ran `M | neon@low` and `M | hydrogen@low` with `Option<T>` + `map_lookup` + native Z3 `Str ==` + Step 2 ergonomics (`0` `str_eq` calls left — 100% adoption). On `neon@low`: `AUC_heldout` plunged **`12 -> 2`** (matching `A0-RT` `2`, `0/192` escapes across `v01..v14`), `mean_cond_escape` **`0.0067`** (beating `A0-RT` `0.0070`), `clean_shipped` **`4 -> 11`** (beating `A0-RT` `10`), build time **`2996s`** (14% faster than `A0-RT` `3474s`), `r_shocks_tiera` **`0`** vs `A0-RT` `11`. On `hydrogen@low`: commits jumped **`8/15 -> 12/15`** (beating `A0-RT` `7/15`), `clean_shipped` **`3 -> 7`** (vs `A0-RT` `2`), `Strix` **`7`** (vs `A0-RT` `12`), build time **`2537s`** (23% faster than `A0-RT` `3305s`), `r_shocks_tiera` **`0`** vs `A0-RT` `13`. **Gate verdict:** Defer `H35` multi-syntax shootout; proceed directly to Track A Wave 2 (`Lean 4` `MirageCore.lean` + differential fuzzer → Generic Organism Daemon → Spike 11).

### Track A / Wave 2 — Lean 4 Core Metatheory (`MirageCore.lean`), Unified Generic Organism Daemon & Non-Financial Proof (`Spike 11`) ✅
*Mechanizes Mirage's core membrane physics with zero model-to-code drift, promotes a real domain-generic runtime validated against `OrganismLifecycle.tla`, and proves Mirage works outside financial ledgers.*
- [x] **Executable Lean 4 Core Soundness + `Diffo`-Style Differential Auditing (`specs/lean/MirageCore.lean`):** Mechanized Mirage's executable type/membrane checker and big-step evaluator in Lean 4 (`4.36.0`) with **18 machine-checked theorems** (zero `sorryAx`, zero custom axioms) covering CaMeL Integrity (`S001`), Goguen-Meseguer Termination-Insensitive PII Non-Interference (`pii_noninterference_tini`, `S003`), Linear `Budget` conservation (`L001–L003`, `E010`), `guard`/alpha-de-Bruijn equivalence, and checked `i64` arithmetic. Formalization immediately caught and closed **2 live membrane bugs** in `crates/mirage-lang/src/checker.rs` (`for`-loop `S001` untrusted bounds + `sanitize_int_range`/`sanitize_alnum` untrusted/PII bounds). Native `mirage-lean-oracle` vs. Rust `mirage diff-oracle` achieved **1,000 / 1,000 exact matches (`0` mismatches)** across 13 error codes (`37 ms` Lean, `~200 ms` Rust).
- [x] **Unified Generic Organism Daemon + TLA+ Trace Validation (`crates/mirage-world/src/organism.rs` + `crates/mirage-cli/src/serve.rs` + `specs/tla/validate_trace.py`):** Built schema-driven `mirage serve` HTTP/CAS/durable-WAL/hot-swap daemon with **Two-Sector State** (reversible Sector 1 business state + forward-only Sector 2 `revoked_creds`/`spent_budget`/`scars`), `< 1 ms` in-memory rewind (plus crash-durable fsync), surgical forward causal light-cone `POST /api/_mirage/excise`, `POST /api/_mirage/check_noninterference`, and JSONL lifecycle traces validated directly against `OrganismLifecycle.tla` via **real TLC (`validate_trace.py`)** + negative-control self-test.
- [x] **Non-Financial Proof (`Spike 11` / `H33` Early Validation — `spikes/11-multitenant-rbac-gateway/`):** Built and verified the 3-slot Multi-Tenant RBAC + Tool-Routing Gateway (`Gateway.{can_read,read_resource,route_tool}`) on live `mirage serve` (`test_spike11.py` 7/7 pass): static rejection of `S001` prompt hijack / `S003` PII leak / Z3 RBAC escalation, **50/50 `INV_TENANT_NON_INTERFERENCE`** checks (`< 100 µs` max) + negative-control leak detection, surgical causal light-cone excision preserving benign Tenant A state, `< 1 ms` live rewind preserving revoked credentials & Sector 2 budget/Scars, and TLC trace validation of the live 13-step Rust trace.
- [x] **AX Direct Reality Superpowers (`H37` + `H38`) & Zero-Mock Clones (`crates/mirage-z3/src/{why_not,frame_proof}.rs`, `crates/mirage-world/src/reality.rs`, CLI + 15 MCP tools):** Shipped `mirage why-not` / `mirage_why_not` (concrete causal branch slicing + Z3 Weighted MaxSMT `(assert-soft ...)` minimal counterfactual input deltas), `mirage diff-reality` / `mirage_diff_reality` (recorded `runtime_wal.jsonl` replay diffing + Z3 Frame Equivalence / Divergence Witness proofs), and `mirage clone --scrub-pii` / `mirage_world_clone` (zero-mock schema-aware deterministic PII scrubbing).

### Learning from experience

**Current direction · 13 December 2026.** How much of Mirage can an agent learn from a way of working? [What can an agent inherit?](research/what-agents-inherit.md) records the change of direction after the [live café trials](../spikes/cafe-knowledge/pilot/live/README.md). The existing compiler, runtime and formal work give us ways to address needs we discover.

1. **Philosophy · first draft written.** Read [the standalone text](philosophy.md) as an agent arriving without the conversation. Review what it would change about a real decision. Whether the text alone helps an agent remains untested.
2. **Primitives · open.** Discover which concepts and operations recur in real application work. Keep candidates provisional until we have evidence for what needs to be shared or enforced.
3. **Rails investigation · proposed.** Study one capability in depth. Explore which knowledge about running and changing software survives an independent realization in another technology. Compare with the concepts that emerge from building an application.

**F1 · Acquired capabilities · paused.** Preserve the [three-way comparison](research/what-agents-inherit.md#could-the-first-distribution-be-a-way-of-thinking) of an application alone, accumulated knowledge and reusable tools. The search comparison after E2.1 is also open.

#### Reservations and regressions

After a regression, can an application keep what it learned when its implementation changes? The [design discussion](research/what-an-application-learns.md) records the decisions, alternatives, and limits. This small investigation builds on Track A Wave 2 and informs Waves 3–6. The existing wave numbers and work remain in place. Here B refers to the reservation investigation.

- [x] **Baseline.** The [reservation experiment](../spikes/reservation-promises/README.md) reproduced a policy reversal after a move. Two recorded calls passed when replay reused old intermediate state. An agent could also omit the rule governing the move.
- [x] **B1 · H47.** [Causal replay](../spikes/reservation-promises/retention.md) caught the original reversal under both decisions. A variation in which Bob booked first escaped.
- [x] **B2 · H48.** Rechecking the owner’s conditional rule caught one variation B1 missed. Explicit eligibility caught the other. [Both clauses](../spikes/reservation-promises/move-contracts.json) still missed the loss of sharing between two new customers under carry.
- [x] **B2.1 · Lost capabilities.** [Compare an example, an eligibility rule and a search over histories](../spikes/reservation-promises/capabilities.md). A cancellation mistake passed all one-step comparisons. A simulated decision to end new sales left existing move rights intact.
- [x] **B2.2 · Changing terms.** [Paired histories](../spikes/reservation-promises/lifecycle.md) exposed all three planted recurrences across a sales pause, restart, rewrite and restoration. They also missed a blanket ban and objected to an approved waiting period.
- [ ] **B2.3 · deferred.** [Test recovery of existing bookings](../spikes/reservation-promises/lifecycle.md#what-if-the-bad-state-already-exists). Start with a database query as the baseline if we return to this question.
- [ ] **B3 · proposed, after review.** Investigate deriving candidate properties from experience. A person decides whether a generalization is warranted. Challenge it with legitimate behavior and unseen examples before considering integration with H41.

#### Can agents share behavior across languages?

- [x] **C1 · Independent realizations.** [The journal recipe](../spikes/recipe-realizations/README.md) yielded identical V1 decisions across Python, JavaScript and Go. Each agent raised the same open question. A fresh Go agent given a decision, reason and example matched the simulated owner across all 54,475 histories. The [design discussion](research/what-an-application-learns.md#sharing-a-recipe) records the motivation.
- [x] **C1.1 · What communicated the decision?** [Eight fresh Go implementations](../spikes/recipe-realizations/ablation/README.md) passed their supplied examples. The example alone exchanged mistaken refusals for mistaken approvals. All four agents given the written decision matched the simulated owner throughout. Pause the editorial investigation here.

#### Project review after C1.1

The [project review](research/mirage-in-practice.md) proposes three different tests on one small café pickup board.

- [x] **D1 · Application continuity, H44.** [Both café handoffs](../spikes/cafe-handoff/README.md) preserved in-progress orders through a live board replacement and restart. HTTP and SQLite also sufficed. The Mirage operation explained how the pickup key was created. Both agents inferred display order.
- [x] **D1.1 · Capability impact, H38 and H44.** [Query a change to readiness](../spikes/cafe-handoff/impact.md) across Mirage, SQLite, HTTP and four views. With manually declared connections, the prototype predicted which two customer boards would still announce a drink when the revised operation returned key zero.
- [ ] **D2 · Agent experience, H37–38 and H49, proposed.** Add a recall for a ticket marked ready by mistake. Compare fresh agents with equivalent observations. Can they identify affected consumers and discover the queue policy question?
- [ ] **D3 · Adaptation, H50–52, proposed.** Let two deployments with different workloads propose an improvement or choose to do nothing. Check the benefit independently and respect the owner's research switch.

#### Can a new agent tell which lessons still apply?

The [study plan](research/application-knowledge-experiments.md) separates five questions. D2 would test changing software and D3 would test adaptation. Both remain open. E1 used existing evidence without changing the café.

- [x] **E1 · Representation.** [Both Markdown handoffs](../spikes/cafe-knowledge/README.md) preserve the observations, candidate explanations and hypothetical request. Each takes four new observations without editing earlier passages. Robert prefers B and wants all formats tested.
- [x] **E2 · Continuity pilot.** [All three formats](../spikes/cafe-knowledge/pilot/live/README.md) supported correct forecasts in the 12 intact comparisons. The café task could not distinguish them on accuracy.
- [x] **E2.1 · Selective context pilot.** [Scripted checks](../spikes/cafe-knowledge/pilot/README.md) underestimated actual reading. One reader recovered a missing route before forecasting and one found it afterward. Comparing a map with selective search remains open.
- [ ] **E3 · Knowledge maintenance.** Change one dependency at a time. Count missed effects and unnecessary rechecks against full replay.
- [ ] **E4 · Compounding experience.** Revisit reservations after policy changes. Count recurring mistakes and newly obstructed legitimate behavior separately.
- [ ] **E5 · Architecture.** Compare storage alternatives on a measured problem with the same information and agent interface.

#### Research beyond the first pair

The [hypothesis register](hypotheses.md#learning-from-experience) gives each question a comparison and a way to fail. These are research options. Scheduling depends on results and human direction.

| Area | Next small test | How it connects |
| --- | --- | --- |
| Acquired knowledge and obligations, H47–H48 | After B2.2, test which evidence is needed to distinguish an old promise from a stale ticket. | H38, H40–41 and schema changes in H42 |
| Behavioral discovery, H49 | Give a fresh agent only the V2 image and request. See if a behavior scenario exposes a decision the agent cannot settle. | H37–38, BDD and agent experience |
| Human-directed research, H50 | Optimize one function with a fixed budget and an independent evaluator. Require a proposal, then compare predicted and observed benefit in isolation. | H34, H43, and evaluating Mirage’s own tools |
| Runtime specialization, H51 | Vary workloads across two deployments, then swap workloads and runtimes. Measure whether gains follow the deployment. | H43 and the changing runtime |
| Maturity and dormancy, H52 | Disable research for one component, advance simulated time, then deliberately resume. Check cost and recoverability. | H40 and H42 |
| Shared experience, H53, deferred | Transfer a minimized question or case to another domain. Check whether the recipient benefits while retaining independent policy. | Only after local retention and evaluation work |

Humans choose which investigations can run, their scope, budget and duration. Agents may propose changes with evidence. New deployments, changes to authority, and revised obligations require human decisions. Any automatic recovery must be within an existing grant. Research may remain disabled indefinitely. These are design goals for future experiments.

### Optional Discovery Track — Multi-Syntax Wire Shootout (`H35`, Gated on Step-2 Re-Check) & Sovereign Local Mirage-RL (`Wave 1C`, `H45`–`H46`)
*Triggered once Track A locks the core IR and hardens `rule_audit.rs` so RL rewards cannot be gamed and datasets don't churn.*
- [ ] **Multi-Syntax Wire Shootout (`H35`, only if post-Step-2 + `H36` still shows authoring friction):** Test `Strict Functional TypeScript` and `Strict Typed Python` wire projections against `Flat Algebraic Rust v2` over the canonical `IrExpr` store.
- [ ] **Colab Verifier-RL Harness (`Unsloth` + `TRL` GRPO + hardened `rule_audit.rs` + single-call `mirage grade`):** Fix `rule_audit.rs` (`Z001` overflow false-kill bug, multi-field/Err/Str mutations), then train consumer-laptop (`3B–14B`) LoRA SFT + GRPO models on Google Colab `A100`/`H100` GPUs (`$0` OpenRouter spend) to test grammar-constrained canonical tree opcodes (`H45`) and `Builder-4B` vs. `Breaker-4B` adversarial self-play + offline `Liquid Holes` (`H46`).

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
- [x] **Pillar 6 (Track A — Usable Language First & Code-Coupled Formal Verification):** Prioritize making `mirage` genuinely usable end-to-end and closing core empirical gaps (post-Step-2 Spike 09 re-check + non-financial Spike 11) alongside a three-tier formal verification stack: **TLA+** (`TLC` + trace validation) for Organism runtime protocols, **Kani** for actual Rust IR/codec/evaluator safety, and executable **Lean 4** (`MirageCore.lean` + `Diffo`-style differential fuzzing) for core membrane metatheory. Publishing (arXiv → OOPSLA) follows as a clean byproduct of real working software.
