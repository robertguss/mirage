# Architectural Blind Spots, Synthesis & Follow-Up Deep-Dive Agenda

> **Date:** 2026-12-11
> **Method:** Cross-referenced Mirage's live codebase (`crates/mirage-*`, `spikes/01..09`, `pilot_v2_realistic`, `pilot_v3_calibrated`, `docs/audits/*`) against [`foundational-lineage-classics.md`](foundational-lineage-classics.md) and [`unseen-2025-2026-frontiers.md`](unseen-2025-2026-frontiers.md).
> **Purpose:** Surface concrete technical vulnerabilities, conceptual blind spots, publishability upgrades, and a prioritized menu of focused follow-up deep-dive sessions.

---

## 1. Where Mirage Stands Relative to the Field (Honest Competitive & Academic Map)

Comparing Mirage's actual implemented artifacts (`6` Rust crates, `225` Phase-0 blind runs, `90`-mutation Pilot v2 + live Docker `Strix 1.8.0` campaigns) against the full classic + 2026 landscape yields a clear positioning edge:

1. **Against 2026 Living-Organism Papers (`MORPH`, `Varela`, `DarwinNet`, `SHSO`, `ANIS`):**
   - `Varela` (`arXiv:2606.04025`) and `MORPH` (`Zenodo:24736282`) are **unimplemented vision papers (`0` code, `0` empirical runs)**.
   - `DarwinNet` (`arXiv:2604.01236`) targets network protocol packets over Wasm; `ANIS` (`arXiv:2606.28270`) is a conceptual agent-defense taxonomy.
   - **Mirage is already an executable compiler, modular SMT verifier, deterministic runtime, and multi-model empirical lab**—with live evidence where others have only diagrams.
2. **Against 2026 Agent-Language Siblings (`Blood`, `Truss`, `rigid`):**
   - **Unison** & **`Blood`** establish content-addressed code + typed effects/refinements, and **Bret Taylor's `Truss`** establishes contract-first + `.proof` provider verification for agent-written code.
   - **None** of them fuses content-addressed code with **CaMeL `Trusted`/`Untrusted` + `Pii` non-interference + linear `Budget` membranes, `< 1 ms` shadow clones with `0`-network recorded external `Channels`, auto-shrunk `Scar` immune memory, and liquid-to-solid crystallization**.
3. **Against Classic Self-Healing & Recovery Systems (`ClearView`, `Rx`, `Brown/Patterson Undo`):**
   - Mirage answers `ClearView` (SOSP 2009) and `Rx` (SOSP 2005) by replacing heuristic binary instrumentation on legacy mutable memory with a pure, alpha-Merkle substrate where formal verification, `< 1 ms` shadow-replay, and rollback are native language primitives.

---

## 2. Seven High-Leverage Technical Blind Spots Exposed by This Synthesis

### Gap 1 (Critical): `mirage rewind` Authority & Budget Leakage (`MORPH` + `arXiv:2610.00347`)
- **The Repo Reality:** `crates/mirage-world` and `spikes/09-antifragile-organism/mirage-host/src/shadow.rs` rewind `host.state` bit-for-bit to `wal[k].pre_state` (and `snapshot_v1.json` in Spike 07).
- **The Unseen Threat (`MORPH` §V.B + Zhu & Wang `arXiv:2610.00347`):** Suppose between `seq #k-1` and rollback trigger `#k+50`, a production system **(a)** revoked a compromised delegation grant or credential, **(b)** consumed external real-world `Budget` / rate limits, or **(c)** spent funds over an external `Channel`. A pure bit-for-bit snapshot rewind **silently un-revokes compromised credentials and re-mints spent external quotas**!
- **Architectural Upgrade:** Partition Organism state into **Rewindable Business State** vs. **Monotonic Forward-Only Authority/Spend/Revocation Ledger**—making every `mirage rewind` a *privilege-safe forward generation* that restores clean code + business state while strictly preserving all post-checkpoint revocations and external quota consumption. *(Also directly informs `organism-thesis.md` §7 Open Question #1 alongside Brown & Patterson's 2003 Three R's compensating-action model.)*

### Gap 2 (Critical): Concrete Trace Scars vs. `P2Patch`'s `41%` Bypass Rate & Why `tier_a_fast` Missed `M | v1`
- **The Repo Reality:**
  - In `pilot_v3_calibrated/telemetry.jsonl`, upgraded 3-hunter `tier_a_fast.py` v2 scored **`0` verified catches** across `7` runs (`v1..v4`), whereas **`Strix 1.8.0` immediately found `3` real vulnerabilities on `M | gpt-6.2-sol | v1`** (fee truncation evasion via split transfers, daily velocity cap unimplemented, `Auditor` revoking cross-tenant grant).
  - Furthermore, Mirage's `ExploitReceipt` Scars (`crates/mirage-world/src/fuzz.rs`) replay **concrete hardcoded HTTP traces** (`events: [...]`).
- **What the Literature Proves:**
  1. **`P2Patch` (`arXiv:2610.20245`):** Across 101 CVEs, **41% of patches that pass their original construction-time exploit fail immediately when an adversarial agent attacks with a distinct variant of the same bug class**! A narrow concrete `ExploitReceipt` Scar only blocks the exact recorded trace—not a sibling endpoint, different principal, or slightly altered parameter.
  2. **`Metamorphic Testing` (`Chen 1998`; `arXiv:2607.12089`) & `RESTler` (`ICSE 2019`):** `tier_a_fast` relies on fixed prompt bullets and single-trace assertions, whereas `fee truncation` is trivially caught by a **metamorphic relation** ($\text{fee}(A) \le \text{fee}(A_1) + \text{fee}(A_2)$ when splitting transfer $A = A_1 + A_2$), and cross-tenant grant bugs by **RESTler producer-consumer dependency graphs + multi-principal permutations**.
  3. **`ICE Learning` (`CAV 2014`; `LimICE 2607.27606`) & `Craig Interpolation` (`McMillan 2003`):** Provide the exact formal mechanism to **lift concrete `1–6` event Scars into parameterized symbolic invariants or Z3 contracts** (`∀ grant, actor: revoke(grant) ⇒ actor == vault.owner`), turning brittle trace antibodies into generalized mathematical immunity.

### Gap 3 (High): Formalizing Anti-Toxic Scars via AIS Danger Theory & `ANIS` Autoimmunity Rate
- **The Repo Reality:** Pilot v2 (`A0-RT | gemini | v7`) suffered a false-positive Scar banning a legitimate `D1` read; Pilot v3 added manual `_is_legal_single_step_genesis_call` heuristics in Python (`tier_a_fast.py:69-116`).
- **Literature Insight:** **Matzinger's Danger Theory** (`arXiv:0801.3549`), **Greensmith's Dendritic Cell Algorithm (2005)**, and **ANIS (`arXiv:2606.28270`)** formalize this exact distinction: immune activation requires **explicit tissue-damage / danger signals** (`CANARY_*` cross-tenant read, `total_money != 250000`, `disputed > balance`, `spent > cap`), never mere "unexpected HTTP 200 on an unseen path." Measuring **Autoimmunity Rate** (`0%` false rejections across `F01..F15` + authorized access matrix) aligns Mirage with AIS & ANIS benchmarks.

### Gap 4 (High): Quantitative Antifragility via Crow-AMSAA Reliability Growth (`DarwinNet` 2026)
- **The Repo Reality:** Spike 09 tracks `AUC_heldout`, `strix_total`, and `R_shocks`.
- **Literature Upgrade:** **`DarwinNet` (`arXiv:2604.01236`)** applies the classic **Crow-AMSAA (Duane) Non-Homogeneous Poisson Process** ($\lambda(t) = \alpha \beta t^{\beta - 1}$) to prove antifragility statistically: **$\beta < 1$** proves failure intensity strictly decays as cumulative mutations/stressors grow, while **$\beta \ge 1$** proves Lehman-style software rot! Fitting Crow-AMSAA $\hat{\beta}$ across `v1..v15` trajectories (`M` vs. `A0` vs. `A0-RT`) gives Spike 09 an unmistakable mathematical signature of Lehman's Law inversion.

### Gap 5 (Medium-High): Grounding Spike 10 (`CrystalOut`) in Deoptimization & Conformal Risk Control
- **The Repo Reality:** `phase-0.5-lab-plan.md` specifies `CrystalOut { Solid | Reliquefy }` + an ad-hoc `5%` async shadow drift canary.
- **Literature Upgrade:**
  1. Adopt **`Progressive Crystallization` (`arXiv:2607.07052`)**'s 3-tier evidence promotion/demotion lifecycle (`Type 3 -> 2 -> 1`, monotonic safety metric) + **`FlashScript` (`arXiv:2610.33876`)**'s localized-neural decomposition—explicitly contrasting Mirage's **compile-time Z3-disjoint guards + CaMeL/Budget membranes** against Malik's runtime-only process mining.
  2. Borrow **Hölzle, Chambers & Ungar (PLDI 1992)**'s **Dynamic Deoptimization** patterns to prevent *deopt/re-liquefaction storms* on boundary inputs.
  3. Replace the arbitrary `5%` canary heuristic with **Compositional Conformal Risk Control (`CompCRC`, `arXiv:2611.11114`)** + **Chow's reject option (1970)** to guarantee finite-sample error risk $\le \alpha$ across `Solid | Reliquefy`.

### Gap 6 (Medium-High): Solving Spike 12 Loop Equivalence via `DDEC` & Strengthening `audit-rules` via `MutDafny`
- **Spike 12 (`H34`) Loop Undecidability:** `phase-0.5-lab-plan.md` falls back on bounded unrolling (`0..=12`) + `1,000`-seed testing because `ForFold` havocks accumulators. **Sharma et al.'s `DDEC` (`OOPSLA 2013`)** uses concrete execution traces (`wal.jsonl` / VOPR!) to **infer a candidate simulation relation between `ref` and `cand` loop states** and discharges inductive unbounded equivalence via Z3! Pair with **`EggMind` (`arXiv:2604.17364`)** and **`Optimism in EqSat` (`arXiv:2511.20782`)**.
- **Rule Auditing (`mirage-z3/src/rule_audit.rs`):** Compare Mirage's current scalar/record mutations against **`MutDafny` (ICSE 2026)**'s 32 mutation operators and **`Spec-Harness` (`arXiv:2604.00280`)**'s 4-quadrant behavioral adequacy checks—plus guard against **`arXiv:2611.07073`**'s cross-agent predicate-shortcutting artifact!

### Gap 7 (Strategic): `Path A` vs. `Path B`, `hash.rs` Alpha-Equivalence & `MirageOS` Name Collision
- **Path A (`R4-E2` custom DSL) vs. Path B (Deterministic Rust Subset):** Look at **`Scaling Verification with Aeneas, Rust, and Lean` (`arXiv:2609.15648`, Sept 2026)**, **`KVerus` (`Oct 2026`)**, and **`Blood`** / **`Truss`**: verifying pure models extracted from a safe Rust subset (via Aeneas → Lean 4) is now production-proven at 16.7 KLOC! Meanwhile, `crates/mirage-ir/src/hash.rs` (`Defect L-3`) still hashes raw record/field/enum names (breaking under field renames where **Edwards & Petricek 2021** + **Cambria 2021** offer structural edit-lens migration). Finally, note **`MirageOS`** (OCaml unikernel, 2013–present) shares the exact name in SOSP/ASPLOS/PLDI circles—worth addressing explicitly in any paper introduction or project subtitle.

---

## 3. Prioritized Follow-Up Deep-Dive Sessions

Each topic below warrants a self-contained follow-up research or design session:

1. **Session A — Lifting Concrete `ExploitReceipt` Scars into Generalized Antibodies (`P2Patch` + `ICE` + `Metamorphic Testing`):**
   Design generalized parameterized Scars, metamorphic Tier-A fuzzing relations (solving Pilot v3's `0`-catch bottleneck), and adversarial post-patch re-attack loops for Spikes 09 & 11.
2. **Session B — Privilege-Safe Forward Rollback & Authority Conservation (`MORPH` + `arXiv:2610.00347` + `Brown & Patterson 2003`):**
   Separate monotonic authority/revocation/external-Channel state from rewindable business state in `mirage-world` and formalize compensating actions for irreversible external side effects.
3. **Session C — Spike 10 Architecture Deep-Dive (`Progressive Crystallization` + `Dynamic Deoptimization` + `CompCRC`):**
   Benchmark Mirage's `CrystalOut` design directly against `arXiv:2607.07052` and `FlashScript`, adding conformal abstention calibration and anti-deopt-storm hysteresis.
4. **Session D — Spike 12 `DDEC` Simulation-Relation Prover & `EggMind` E-Class Auctions:**
   Prototype trace-driven loop-equivalence inference (`DDEC`, OOPSLA 2013) inside `mirage-z3` so E-Class loop optimizations prove sound without an arbitrary `k = 12` ceiling.
5. **Session E — `MutDafny` / `Spec-Harness` Hardening for `rule_audit.rs` & `Loose-Spec`:**
   Expand `rule_audit.rs` using `MutDafny`'s 32-operator taxonomy and test `arXiv:2611.07073` cross-agent shortcut defenses.
6. **Session F — Strategic Architecture & Publication Framing (`Path A` vs. `Path B` + `Unison`/`Blood`/`Truss`/`Aeneas` + `Crow-AMSAA`):**
   Decide whether Phase 1+ stays `R4-E2` or moves to a verified Rust/Aeneas/Lean subset, design `Defect L-3` structural record hashing (`Cambria` / Edwards & Petricek), and map the exact flagship paper positioning (OOPSLA / PLDI / Onward! / SOSP).
