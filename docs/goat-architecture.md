# Mirage GOAT Architecture: AX-First Direct Reality Programming & The Physics of Living Software

> **Date:** 2026-12-11 (Updated after Pillar 1–6 Co-Architect Alignment)  
> **Status:** Aligned AX-First, Local-Model & Molting-Organism Manifesto (`Pillars 1–6 Reviewed ✅` · Governed by Empirical Discovery Spikes `H35`–`H46`)  
> **Canonical Execution Plan:** [`ROADMAP.md`](ROADMAP.md) · **Hypotheses:** [`hypotheses.md`](hypotheses.md) (`H1`–`H46`)  
> **Grounded In:** Full repository audit (`crates/mirage-*`, `spikes/01..09`, `docs/organism-thesis.md`, `docs/nucleus.md`, `docs/audits/critical-audit.md`, `docs/audits/spike-09-pilot-v3-audit.md`) + foundational CS classics (`1957–2023`) + `2025–2026` formal verification, RLVR/GRPO small-model synthesis, multilingual LLM pretraining, neuro-symbolic, and physics-of-computation literature.

---

## Executive Premise: DX Is AX, Intelligence Moves Into the Language, and Mirage Molts

Mirage has already built and empirically tested an immune and verification substrate that none of the 69 agent-first languages tracked on [`agentlanguages.dev`](https://agentlanguages.dev/) (`Blood`, `Truss`, `Tacit`, `Vera`, `Millipede`, `Edict`) or the 2026 self-evolving organism vision papers (`Varela` `arXiv:2606.04025`, `MORPH` `Zenodo:24736282`, `DarwinNet` `arXiv:2604.01236`) possess in working code:

- **`225` Phase-0 blind multi-model runs + `90` Spike 09 Pilot v3 longitudinal mutations** (`22` live Docker `Strix 1.8.0` offensive scans) + **Step 2 Core Ergonomics (`2ceb4ad464`)**.
- **`0` vs. `13` de-confounded post-fix Treude Shock regressions** (`0/25` on Mirage vs. `8` on frontier `A0-RT | neon` and `5` on compact `A0-RT | hydrogen` when core cells were wiped and regenerated).
- **`0/30` CaMeL SSRF, PII, and linear `Budget` escapes** across all Mirage mutations vs. live subdomain SSRF (`scar_51fffc7e0f9f`) and `v15` Shock regression in Rust.
- **`-83.8%` to `-89.8%` compiler-pushed scope reduction** (`mirage scope`), enabling compact models to repair a 10-Cell system while touching only `3/10` Cells where frontier models failed in unit-tested baselines.

Reviewing Pillars 1–6 anchored four foundational truths that define Mirage's long-term identity:

1. **DX Is Really AX (Agent Experience):** For 70 years, every file, folder, formatting rule, and language construct existed because slow humans wrote code. Humans no longer write the code—AI agents do. Software engineers will reach for Mirage for the exact reason they reach for **LLVM, Docker, or SQLite**: not to hand-author source files, **but because pointing an AI agent swarm at Mirage turns a flaky 80%-reliable coding agent into a 99.99%-reliable autonomous engineering machine running `10×` faster at a fraction of the token cost.**
2. **Syntax Lives Nowhere on Disk—It Is a Disposable Transport Packet:** At rest, Mirage is a database of pure, language-neutral mathematical operation trees (`IrExpr` keyed by SHA-256) wired into stateful **Cells**. Programming syntax (`TypeScript`, `Python`, `Rust`, or direct tree opcodes) exists *only* in RAM for a few seconds inside an MCP tool call to communicate a change—and is discarded the instant the new operation tree is verified and committed.
3. **Co-Designed Small Local Models (`3B–14B`) Challenge the `2T` Cloud Monopoly:** Frontier models need trillions of parameters because conventional software forces them to memorize millions of third-party libraries and juggle 80k-token multi-file repos. Because Mirage pushes minimal `~300`-token local scope, bans external package sprawl, and grades candidates deterministically in `< 100 ms`, we can train **purpose-built `3B–14B` Mirage-RL models via GRPO on Colab GPUs** that run 100% locally on consumer laptops (`3–8 GB` RAM, `$0` API dependency).
4. **Mirage Itself Is a Living, Molting Organism (Discovery Over Dogma):** Conventional languages calcify because billions of lines of dead text files lock in old syntax forever. Because Mirage stores pure operation trees + formal contracts + Scars + recorded reality, **Mirage itself can molt**: shedding wire syntaxes as AI models evolve, migrating its own kernel IR in Shadow Clones with `0` regressions, and letting **blind empirical spikes (`H35`–`H46`)**—not armchair guesses—reveal where Mirage wins.

---

## Pillar 1: Post-File Operation-Tree Database & AX Transport Physics (`H35` + `H36`)

### 1.1 Where Code Actually Lives When Files Cease to Exist

Think of a Mirage Organism like a **SQLite database** rather than a `src/` directory of text files. On disk, zero syntax exists anywhere—only two canonical structures:

1. **The Logic Tree Table (CAS keyed by SHA-256):** Stores pure, language-independent operation trees (e.g., `#9f2a = GreaterOrEqual(arg0, arg1)` with canonical parameter/return types and optional non-hashed display labels `["balance", "amount"]`). `#9f2a` is neither Rust, TypeScript, nor Python.
2. **The `Cells` Table (Live Service Topology):** Holds zero code—only each Cell's live durable state pointer (`#state_7f1a`), an action dispatch map pointing to `#PureFn` hashes (`transfer -> #fn_c83e`, `deposit -> #fn_a10f`), its invariant hash (`#inv_991a`), and its wired external `Channel` handles.

**Where syntax enters and vanishes:**
- **`mirage_read("Vault.can_withdraw", format="typescript")`:** Mirage loads tree `#9f2a`, renders a 5-line TypeScript (or Python, or Rust) projection **in RAM**, and returns it in the MCP JSON payload.
- **`mirage_write("Vault.can_withdraw", format="typescript", code="...")`:** Mirage parses the agent's snippet in RAM into a new operation tree `#c41b`, verifies Layer-1 membranes + Layer-2 Z3 + Layer-3 VOPR/Scars in `< 60 ms` (`500×` faster feedback than `cargo test`, creating an AlphaZero-grade verifiable RL environment), flips the Cell pointer `#9f2a -> #c41b`, and **discards the text string**.
- *(Prototype Debt Target:* Delete the leftover `active_sources: BTreeMap<String, String>` shortcut in `crates/mirage-world/src/cas.rs:15` in favor of pure binary/canonical `IrExpr` persistence + bidirectional wire projectors.)*

### 1.2 Transformer Physics & What Spike 01 Never Tested

Spike 09 Pilot v3 ([`audits/spike-09-pilot-v3-audit.md`](audits/spike-09-pilot-v3-audit.md)) showed `M | neon` running `3.6×` slower than Rust before Step 2 (`2ceb4ad464`) flattened 10-level `if/else` pyramids with `guard`, added `..base` record spread, and added `Int[LO..=HI]` schema bounds (`460 -> 366 LOC`, `397 ms` batched Z3). Viewing authoring strictly through **LLM hardware and pretraining physics** exposes two untested variables:

- **The `500:1` Prefill-to-Decode Asymmetry & Causal Nesting Horizon:** LLMs read (parallel prefill) at `~100,000` tok/s yet write (sequential autoregressive decode) at `~150–300` tok/s. Every redundant output token compounds latency and omission probability, while deep brace nesting taxes causal attention heads (*GramTrans*, *arXiv:2510.02887*). Re-emitting a 180-line multi-action Cell when changing 1 action wastes `80%+` of decode bandwidth.
- **Unexplored Pretraining Priors (`TypeScript` & `Python` vs. `Rust`):** Spike 01 (`spikes/01-wire-and-explicitness/REPORT.md`) only compared Rust-ish `R4` against alien formats (`SSA`, `S-expr`, `JSON`) on 30-line scalar tasks—it **never tested TypeScript or Typed Python wire projections**! Recent 2026 empirical benchmarks show massive pretraining gaps: on **Multi-LCB** (*arXiv:2606.20517*, June 2026, 12 languages post-cutoff), reasoning models exceeding `60%` `Pass@1` in Python drop below `30%` in Rust, and 19-language BPE tokenizer benchmarks (Jan 2026) place Python and concise TS/functional surfaces near minimum token cost while Rust, Go, and C++ sit in the expensive upper half.

### 1.3 Falsifiable Pillar 1 Experiments (`H35` & `H36`)

Rather than guessing a permanent surface syntax, we run a controlled shootout compiling into the **exact same `mirage-ir` Merkle tree and Z3/VOPR verifier**:
- **`H35` (Pretraining-Prior Wire Shootout):** Compare **`Strict Functional TypeScript`** (`function`, `{ ...base }`, `===`, flat `if (!cond) return ...`) vs. **`Strict Typed Python`** (`def ... -> Out:`, lowest BPE token count) vs. **`Flat Algebraic Rust v2`** (`fn`, `guard`, `..base`, postfix `expr?` with `hole!(name)`)—plus whether polyglot per-model wire selection beats a single universal wire.
- **`H36` (Edit Action-Space Granularity Shootout):** Compare **`Whole-Cell Replacement`** (`~180` lines) vs. **`Atomic Per-Action Fn Slots`** (`Vault.transfer`, `~20` lines, zero sibling-action corruption risk) vs. **`Structured Clause Patches`** (testing AWS *CODESTRUCT*, *ACL 2026*).

---

## Pillar 2: Direct Reality Programming for AI Agents (`H37` + `H38`)

### 2.1 Ending the 1957 Blindfolded Agent Loop

Even frontier coding agents today operate blindfolded: editing static text detached from live state, hallucinating fake mocks for external APIs, burning 5–9 turns guessing why an assertion failed, and fixing Feature #12 while silently breaking Behavior #3 where no unit test existed.

Connecting Mirage's recorded `wal.jsonl` + `cables.jsonl`, sub-millisecond Cell evaluator, and Z3 solver over MCP equips agents with three **Direct Reality AX Superpowers**:

```mermaid
flowchart LR
    A["Live Organism (WAL + Channels)"] --> B["AX Counterfactual Feedback (mirage_why / why_not)"]
    B --> C["Atomic Tree Swap (Stateless Wire Packet)"]
    C --> D["Z3 + Scars + VOPR Gate (0-Network, < 60ms)"]
    D --> E["Reality Blast-Radius & Z3 Frame Proof (50k Events)"]
    E --> F["Atomic Pointer Flip in Cell"]
    F --> A
```

### 2.2 Superpower 2A — Counterfactual Repair Feedback (`mirage_why` & `mirage_why_not`, `H37`)

- **Lineage:** Andrew Ko & Brad Myers' **Whyline** (*CHI 2004* / *ICSE 2008*) proved `68%` of debugging queries ask *"Why didn't X happen?"*, cutting debugging time by `~8×`, while **VERDICT** (*arXiv:2609.03366* / *EMNLP 2026*) uses **Weighted MaxSMT** to compute exact minimal counterfactual flips (`PivotalFlipRate == 1`).
- **AX Mechanism:** Whenever a candidate tree fails a check, Scar, or trace expectation, Mirage automatically returns both the causal branch path (`mirage_why`) and the **Z3 MaxSMT minimal counterfactual delta (`mirage_why_not`)** in `~20 ms` (*"Predicate `cur_vol + amount > 50000` in `#fn_8a1c` blocked `200`; minimal input delta to flip: `amount <= 1800` or `day_bucket >= 4`"*).
- **Spike Test (`H37`):** Measure repair turns, token burn, and compact-model solve rate with vs. without automatic MaxSMT counterfactuals on multi-Cell bugs.

### 2.3 Superpower 2B — Unsupervised Collateral-Damage Detection & Z3 Frame Proofs (`mirage_diff_reality`, `H38`)

- **The Collateral-Damage Paradox:** Suppose an agent implementing *"Waive the 2% fee for VIPs under $250"* writes `if (is_vip || amount < 25000)` (`||` instead of `&&`). Types pass, Z3 (`0 <= fee <= amount`) passes, and money conservation passes—yet replaying `10,000` real recorded transactions in `45 ms` (`mirage_diff_reality`) reveals that alongside **`300` intended VIP changes**, **`6,400` Standard non-VIP transfers** also dropped to `$0` fee!
- **Solving `organism-thesis.md` Open Question #2 via Empirical Governance Shootout (`H38`):** Because valid feature evolutions *do* alter intended historical slices, we empirically test three governance architectures on planted collateral-damage bugs:
  1. **Arm 1 (Builder Self-Diff):** Surface the grouped behavioral diff slices back to the builder agent before commit (zero extra model calls, tests self-correction rate vs. self-grading rationalization).
  2. **Arm 2 (Independent Cross-Vendor Change-Scope Judge + Z3 Frame Proof):** An independent Judge model (seeing *only* the ticket) emits the permitted `ChangeScope` predicate, and Z3 proves mathematically across **all $2^{64}$ possible inputs** that outside that scope nothing changed:
     $$\forall x \notin \text{ChangeScope}: f_{\text{new}}(x) == f_{\text{old}}(x)$$
  3. **Arm 3 (Autonomous Z3 Frame Proof + Dual-Judge Ambiguity Escalation):** Run Arm 2 autonomously and escalate to a human *only* when two independent Judge models disagree on the ticket's `ChangeScope` (`o1 != o2`).

### 2.4 Superpower 2C — Zero-Mock Execution (`mirage_clone --scrub-pii`)

Agents never author or maintain fake Stripe, Auth, or database mocks. Every candidate tree executes directly against recorded `cables.jsonl` boundary traffic and type-directed homomorphically scrubbed `Pii<T>` live state (preserving exact Z3 lengths, ranges, and equality classes).

---

## Pillar 3: Pushing Software to the Limits of Physics (Five Testable Mechanisms)

Biological metaphors (`Organism`, `Cell`, `Membrane`, `Scar`) inspire the system, but **physics provides exact, unbreakable laws**. All five mechanisms below are queued for empirical falsification across Waves 3–5:

| Physical / Information Law | Seminal CS & Math Lineage | Mirage Primitive | Audit Gap Eliminated & Hypothesis |
| :--- | :--- | :--- | :--- |
| **3A. Noether's Theorem** (Symmetry $\leftrightarrow$ Conservation) | Quantitative / Graded Type Theory (Atkey *LICS 2018*; *Granule ICFP 2019*), Baez *Open Petri Nets* (2020), Pitts *Nominal Logic* (2003) | First-class `conserved Quantity<Tag>` linear types + nominal `TenantId` permutation symmetry | Eliminates money/dust/quota leaks & cross-tenant BOLA/IDOR at `0 ms` compile time (**`H39`**) |
| **3B. Landauer's Limit & Relativistic Light Cones** | Landauer (1961), Bennett (1973), Lanese *CauDEr* (2014–2024), Budiu et al. *DBSP* (*VLDB 2023*), Reinking & Leijen *Perceus* (*PLDI 2021*) | Two-Sector State (`±ΔS` $\mathbb{Z}$-set Perceus HAMTs vs. Forward-Only Entropy Ledger) + **Causal Tweezers (`mirage excise`)** | Solves `rewind` credential un-revocation (`Gap 1`), $O(N)$ clones, and wiping honest users on rollback (**`H40`**) |
| **3C. Variational Free Energy Principle** | Friston *Active Inference*, Futamura (1971), Hölzle *Self Deopt* (*PLDI 1992*), Malik *Progressive Crystallization* (*arXiv:2607.07052*), *CompCRC* (*arXiv:2611.11114*) | Metabolic Phase Transitions (`Liquid LLM` $\rightleftharpoons$ `Solid Tree`) cutting physical energy by $10^{12}\times$ ($10^4\text{ J} \to 10^{-9}\text{ J}$) | Replaces ad-hoc `5%` drift canary with finite-sample conformal surprise bounds & hysteresis (**`H32` / Spike 10**) |
| **3D. Quantum Superposition & Least Action** | Tate *EqSat* (*POPL 2009*), *egg* (*POPL 2021*), Sharma & Aiken *DDEC* (*OOPSLA 2013*), *EggMind* (*arXiv:2604.17364*), Lafont *Interaction Nets* / HVM | E-Class Superposition slots + `DDEC` trace-driven unbounded inductive loop equivalence + confluent parallel eval | Removes Spike 12's `k = 12` loop-unroll cap (`Gap 6`) & races cross-vendor models by `fuel_used` (**`H34` / Spike 12**) |
| **3E. Popperian Falsification & Danger Theory** | Matzinger *Danger Theory* (2001), McMillan *Craig Interpolation* (*CAV 2003*), *ICE* / *LimICE* (*arXiv:2607.27606*), Chen *Metamorphic Testing* (1998), *P2Patch* (*arXiv:2610.20245*) | Danger-Gated Symbolic Antibody Generalization + metamorphic relations + post-patch variant re-attack | Closes `P2Patch`'s `41%` sibling-bypass rate on concrete Scars (`Gap 2`) & enforces `0%` Autoimmunity (**`H41`**) |

### Key Architectural Mechanics in Pillar 3

```mermaid
flowchart LR
    T["Cell Transition (State, Event)"] --> R["Reversible Z-Set Interior (±ΔS over Perceus HAMT)"]
    T --> I["Irreversible Entropy Ledger (Forward-Only Semi-Lattice)"]
    R --> C["Causal Tweezers (mirage excise: Undo Light-Cone Only)"]
    I --> O["Thermodynamic Channel Outbox (Idempotent / Compensatable / Escrowed)"]
```

- **Why Global `rewind` Must Evolve Into Two-Sector State + Causal Tweezers (`3B / H40`):** Rolling back `snapshot.json` 15 minutes to undo one exploit both wipes out 10,000 innocent concurrent user orders and silently un-revokes credentials revoked after the checkpoint (*arXiv:2610.00347*; `MORPH`). Keeping revocations, spent external quotas, and Scars in a **forward-only join-semilattice** while storing business state as **$\mathbb{Z}$-set deltas (`±ΔS`)** with tracked read/write key footprints lets `mirage excise <bad_event>` reverse *only* the future causal light cone of an exploit while outbound Channels enforce explicit thermodynamic grades (`Idempotent`, `Compensatable(inverse_fn)`, `Escrowed { window_ms, blast_cap }`).
- **Why Concrete Scars Must Generalize (`3E / H41`):** Admitting Scars strictly on algebraic tissue-damage witnesses locks Autoimmunity at `0%`, while ICE/metamorphic lifting (e.g., $\text{fee}(A_1 + A_2) \le \text{fee}(A_1) + \text{fee}(A_2)$) plus an automated post-patch variant probe inoculates the entire equivalence class of vulnerabilities rather than one hardcoded HTTP trace.

---

## Pillar 4: `Path C` — A Molting Organism Absorbing `Mo`, `Dana`, `Rain` & `trusted-ts`

Rather than choosing prematurely between a restricted toy DSL (`Path A`) or wrapping `rustc` (`Path B`), **`Path C` keeps Mirage's canonical Operation-Tree Database at the center while absorbing the strongest DNA of all four sibling projects**—and uses empirical discovery spikes (`H42`–`H44`) to reveal Mirage's natural application boundaries:

| Capability Layer | `Path C` Discovery Architecture | Sibling & Historical Lineage | Falsifiable Spike |
| :--- | :--- | :--- | :--- |
| **Rename-Proof Schemas & Live Evolution** | Structural field slot IDs (`slot #0`, `slot #1`) decoupled from labels + bidirectional **Edit Lenses** (`v1` $\leftrightarrow$ `v2`), fixing `hash.rs` `Defect L-3` | Smalltalk Living Images + Edwards & Petricek (*arXiv:2110.08993*) + *Cambria* (2021) | **`H42`** |
| **Native/Wasm Speed & Real Types** | Compile canonical operation trees via **Perceus (`FBIP`)** in-place reference-counted reuse over structural HAMTs + exact fixed-point **`Decimal`** | **Rain** zero-GC Mutable Value Semantics + **Mo** Perceus & VOPR + Alan Kay VPRI *STEPS* | **`H43`** |
| **Full-Stack Choreographies, Views & Legacy Cages** | Single-graph `@client`/`@edge`/`@server`/`@worker` **Choreographies** (Montesi *Mech* in Lean 4, *arXiv:2607.15174*) + incremental **DBSP** `[pii]`-aware views + `Landlock`/`seccomp` **Quarantined Legacy Cells** | **Mo** hot-swap/`mo-vcr` + **Dana** `[pii]` relational pushdown + **`trusted-ts`** OS sandboxes | **`H44`** |

---

## Pillar 5: Sovereign Local Mirage-RL Models (`3B–14B` Verifier-RL & Adversarial Self-Play, `H45` + `H46`)

### 5.1 Why Mirage Unlocks Consumer-Laptop Coding Models (`3–8 GB` RAM vs. `2T` Cloud Monopolies)

Giant `1T–2T` frontier models burn 95% of their parameter budget memorizing human encyclopedic trivia, undocumented quirks across millions of npm/PyPI/crates packages (*arXiv:2606.08444*), and long-range dependencies across 500-file repositories. Mirage strips all three taxes away: **zero external libraries**, **`-90%` pushed scope (`~300` input tokens)**, and **20-line atomic Pure Fns (`~120` output tokens)** guided by `mirage_why_not` counterfactuals.

Recent 2026 formal-verification ML literature confirms that small open-weight models (`1.7B–8B`) thrive when coupled with fast formal verifiers: **`Kimina-Prover-RL-1.7B`**, **`DeepSeek-Prover-V2-7B`**, **`SpecRL-7B`** (*arXiv:2604.05820*), and Dafny **RLVR/GRPO** (*arXiv:2605.30914*) lifted verified pass rates from `2.2% -> 58.1%` (`+50%` over SFT alone) and rivaled or beat frontier cloud models on formal code synthesis.

### 5.2 Two-Stage Google Colab GPU Pipeline (`Unsloth` + `TRL` GRPO + Zero-Dep `mirage` Binary)

Because `mirage` is a zero-dependency pure-Rust binary (`Cargo.lock` < 1 KB), the entire compiler, batched Z3 verifier, Rule Auditor, and VOPR engine compiles inside an Ubuntu Google Colab `A100`/`H100` VM in `~10 seconds`, scoring 16 parallel rollouts in `< 100 ms`:

1. **Stage 1 — LoRA SFT Syntax Warm-Up (`~45 mins` on 1 Colab A100):** Train `~1–2%` LoRA adapters on an Apache-2.0 small coder base (`3B–4B`, `7B–8B`, `14B` Qwen/DeepSeek) over `2,000–3,000` synthetically verified `(scope + contract -> tree)` tasks. *(Honest boundary: per AWS COLM 2026 and `SpecRL`, SFT alone teaches syntax without deep invariant reasoning; it serves strictly to lift cold pass@1 to `~30%` so RL has positive reward signal.)*
2. **Stage 2 — GRPO Online Verifier-RL (`~3–6 hours` on Colab A100/H100):** Sample `8–16` candidates per task and update policy weights via a staged, ungameable Mirage reward ladder:
   - `+0.15` for valid types + CaMeL/PII/linear `Budget` membranes (`< 1 ms`)
   - `+0.35` for Modular Z3 safety & postconditions (`~50 ms`)
   - `+0.25` for **`rule_audit.rs` mutant killing** *(directly defeating the "specification hacking" failure mode reported in May 2026 Dafny GRPO runs, `arXiv:2605.30914`!)*
   - `+0.25` for 80-seed VOPR + all Scars + lower `fuel_used` efficiency bonus (`~15 ms`)
3. **Export to Consumer Hardware (`GGUF` & Apple Silicon `MLX`):** Merged 4-bit/8-bit weights run 100% offline in `2.5–6 GB` RAM at `80–150` tok/s on ordinary developer laptops (`$0` API spend, total code privacy).

### 5.3 Three Co-Design Unlocks (`H45` & `H46`) & Honest Scope Boundaries

- **Direct Tree-Opcode Emission + Grammar-Constrained Decoding (`H45`):** Untrained cloud models require TS/Python/Rust wire skins (`H35`). With a Mirage-trained local model, we A/B test whether training directly on **compact canonical operation-tree opcodes** under grammar-constrained decoding (`XGrammar` / `llguidance`) achieves **`0%` syntax/parse errors** and `2–3×` lower token latency than natural-language wire skins.
- **AlphaZero Adversarial Self-Play (`Mirage-Builder-4B` vs. `Mirage-Breaker-4B`, `H46`):** Train a tiny local attacker model via GRPO rewarded whenever its `probe-trace` / `ExploitReceipt` sequences trigger algebraic danger signals against `Builder-4B` inside `< 1 ms` Shadow Clones—continuous offline adversarial hardening with `$0` API cost and zero cloud `cyber_policy` blocks.
- **`$0` Private On-Device `Liquid Holes` (`Spike 10` Synergy):** A local `3B–4B` model handles rare runtime `Liquid Hole` edge cases on-device with zero data exfiltration, going completely idle once Mirage crystallizes stabilized paths into `50 ns` native trees.
- **Honest Pushback / Division of Labor:** Small `4B–8B` models are not encyclopedias of obscure world regulations or vague 20-page PM prose; separating **Intent & Ambiguity Pinning** (`Loose-Spec` + human edge-case answers) from **Verified Tree Synthesis, Counterfactual Repair, E-Class Optimization & Fuzzing** keeps local models squarely inside the formal-reasoning regime where small RL models excel.

---

## Pillar 6: 5-Cluster Discovery Sequence (Letting Telemetry Lead)

Because we refuse to lock unmeasured dogma, experiments are sequenced strictly so foundational AX, local-RL, and runtime discoveries de-confound downstream red-teaming and scale benchmarks (tracked live in [`ROADMAP.md`](ROADMAP.md)):

1. **Cluster 1 — Post-File Tree DB & AX Transport Shootout (`H35` + `H36`, Wave 1B):** Delete raw `active_sources` text persistence, serialize canonical `IrExpr` trees, and benchmark `TypeScript` vs. `Typed Python` vs. `Flat Rust v2` wire projections × `Atomic Per-Action` vs. `Whole-Cell` vs. `Clause Patch` granularity.
2. **Cluster 2 (Parallel Colab GPU Track, `$0` OpenRouter Spend) — Sovereign Local Mirage-RL Lab (`H45` + `H46`, Wave 1C):** Using Google AI Ultra Colab `A100`/`H100` credits, train `4B–8B` open-weight LoRA SFT + GRPO Verifier-RL models on `mirage` + `z3`, comparing wire-skin vs. grammar-constrained tree-opcode emission (`H45`), `Builder-4B` vs. `Breaker-4B` self-play (`H46`), and local laptop `GGUF`/`MLX` accuracy against `2T` cloud APIs.
3. **Cluster 3 — AX Counterfactuals, Blast-Radius Governance & Unified Daemon (`H37` + `H38`, Wave 2):** Unified `mirage` daemon + `mirage_why_not` MaxSMT repair feedback (`H37`) + `mirage_diff_reality` / Z3 Frame-Proof governance shootout (`H38`) + `mirage clone --scrub-pii`.
4. **Cluster 4 — Thermodynamic State, Generalized Scars, Noether Conservation & `DDEC` (`H39`, `H40`, `H41`, Waves 3–4):** Two-Sector State & `mirage excise` Causal Tweezers (`H40`), Danger-gated Symbolic/Metamorphic Scars (`H41`), `conserved Quantity<Tag>` (`H39`), and `DDEC` unbounded loop equivalence.
5. **Cluster 5 — Publication-Power `k = 5` Red-Team Gate (`Spikes 09–12` / `H31`–`H34`, Wave 5, including Local Mirage-RL Arm!) & Horizon Discovery (`H42`–`H44`, Wave 6):** Full `k = 5` external red-team evaluation (`Strix`, `Shannon`, `Promptfoo`, Crow-AMSAA $\hat{\beta} < 1$) comparing frontier cloud builders *and* our local Mirage-RL model against `A0`/`A0-RT`, followed by structural lenses, Perceus native/Wasm speed, and single-graph full-stack/legacy-strangler exploration.

---

## Pillar Review & Alignment Ledger (Completed 2026-12-11)

- [x] **Pillar 1 Aligned:** Mirage optimizes 100% for **AX (Agent Experience)**. Syntax lives nowhere on disk—only in-flight over MCP to communicate tree mutations. Surface choice (`TS` vs. `Python` vs. `Rust`) and granularity (`Atomic Action` vs. `Cell`) will be decided empirically via `H35` + `H36`.
- [x] **Pillar 2 Aligned:** Re-engineered for AX over MCP (`mirage_why_not` MaxSMT repair feedback, `mirage_diff_reality` + Z3 Frame Proofs, `mirage_clone --scrub-pii`), testing governance arms empirically via `H37` + `H38`.
- [x] **Pillar 3 Aligned:** Test **all five** physics mechanisms empirically (`3A` `conserved` assets `H39`, `3B` Two-Sector State & Causal Tweezers `H40`, `3C` `CompCRC` crystallization `H32`, `3D` E-Class + `DDEC` `H34`, `3E` Symbolic/Metamorphic Scars `H41`).
- [x] **Pillar 4 Aligned:** Absorb the best DNA of `Mo`, `Dana`, `Rain`, and `trusted-ts` while treating Mirage itself as a **living, molting organism** whose optimal application domains emerge from spikes (`H42`–`H44`).
- [x] **Pillar 5 Aligned:** Use Google AI Ultra Colab GPUs (`$0` OpenRouter spend) to train **Sovereign Local Mirage-RL models (`3B–14B`, `Unsloth` + `TRL` GRPO)** for consumer-laptop offline authoring, direct tree-opcode generation (`H45`), and `Builder` vs. `Breaker` self-play (`H46`).
- [x] **Pillar 6 Aligned:** Sequence foundational post-file AX, Colab Local-RL, and physics spikes first so empirical results guide Waves 2–6 before spending `$35` on the Wave 5 `k = 5` campaign.
