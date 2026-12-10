# 2025–2026 Research Landscape & Publishability Analysis

This survey grounds **Mirage** in primary 2025–2026 programming-languages and AI-systems literature retrieved via Exa. It maps what is already proven, what remains unsolved, and the exact scientific bar required for a publishable paper (PLDI / OOPSLA / POPL / NeurIPS Vericoding Workshop).

---

## 1. Rethinking the Source of Truth & Post-Human IRs

- **Saman Amarasinghe (MIT CSAIL, 2026) — [*Rethinking the Source of Truth for Programming in the Intelligence Age*](https://mit-commit.github.io/commit-website/papers/2026/amarasinghe-zenodo26-source-of-truth.pdf)**
  - Argues that storing Python/C text files written by agents is a transitional local minimum.
  - Defines 7 required properties of a next-generation Source of Truth (SOT): **Deterministic, Authoritative, Explainable, Malleable, Composable, Checkable, Compilable**, and 12 superpowers/desiderata (Declarative, Goal-Driven, Interactive, Reasoned, Proven, Evolving, Whole-System, Structured, Multi-Notation, Model-Native, Active, Retargetable).
  - **Open gap left explicitly by Amarasinghe:** *"The design of the ultimate SOT is beyond the scope of this document... I have not found one that asks what the SOT should be for both the agent that writes it and the compiler that reads it."*
- **Constantin Rack (2026) — [*Programming Languages as Intermediate Representations in the AI-Generated-Code Era*](https://www.constantin-rack.com/papers/rack-2026-intermediate-representations.pdf)**
  - Argues code is becoming the new assembly. Short keywords, type inference, syntactic sugar, overloading, macros, and human-terse errors are accommodations for slow human typing that now act as pure cost—increasing target-distribution variance for generators and blowing up mechanized metatheory cost super-linearly.
  - **Three theses:** (T1) Deliberately small, explicit surface; (T2) Fully mechanized static semantics as the new floor; (T3) End-to-end formal compilation chains. *Position paper only—no implemented language or empirical evaluation.*
- **Armin Ronacher (Feb 2026) — [*A Language For Agents*](https://lucumr.pocoo.org/2026/2/9/a-language-for-agents/)**
  - Highlights practical agent failure modes: whitespace sensitivity, counting nested closing parentheses (the "strawberry problem" in Lisp/nested delimiters), context-without-LSP fragility, and compiler-materialized effect annotations.
- **Content-Addressed & Graph-Native 2026 Kernels:**
  - **David Dudaš (Aug 2026) — [*rigid: a text-first, content-addressed language kernel*](https://doi.org/10.5281/zenodo.21813959):** SHA-256 identity of canonical form with bound names erased; makes semantic diffs, real merge conflicts, capability deltas, and cache invalidation decidable.
  - **Yoni Lavi (July 2026) — [*Architecture as Program: Capability-Injected, Model-Driven Software Development*](https://doi.org/10.5281/zenodo.21473360):** Proposes capability-wired functional reactive signal graphs as simultaneous architecture model, security policy, and source of truth.
  - **Early LLM-targeted syntax experiments:** [Synoema](https://doi.org/10.5281/zenodo.19653609) (Bubnov, Apr 2026 — BPE-aligned syntax + MCP), [SPELL](https://doi.org/10.5281/zenodo.17826540) (Santino, Dec 2025 — JSON dataflow), [Multi-Projection Semantics / NP-LANG](https://doi.org/10.5281/zenodo.24080763) (Ejike, Nov 2026 — canonical AST with transient human projections).

---

## 2. The Unseen-Language Paradox (Empirical Reality Check)

Any language designed for models that have **never been trained on it** must confront brutal empirical data:

- **Bannihatti Kumar et al. (AWS AI Labs, COLM 2026) — [*Syntax Without Semantics: Teaching Large Language Models to Code in an Unseen Language*](https://arxiv.org/html/2605.15607v2)**
  - Introduces `PyLang`, absent from all pretraining corpora. Finds a stubborn **implementation fidelity gap**: frontier models select the exact same algorithm as Python **80%** of the time (internal representation similarity `CKA > 0.97`), yet suffer up to **19–30%** accuracy drops when realizing it in the unseen language. Even SFT/DPO/GRPO fine-tuning quickly teaches syntax without closing semantic realization!
- **Giagnorio, Martin-Lopez, Bavota (June 2026) — [*No Resource, No Benchmarks, No Problem?*](https://arxiv.org/html/2606.16827)**
  - Evaluates LLMs on "no-resource" languages (Gleam, MoonBit). On hard coding benchmarks (`McEval-Hard`), zero-shot `pass@1` collapses to **0–1%** (vs. `59–89%` for Python/Java).
- **Sharma, Thorat, Chopra (June 2026) — [*Frontier Coding Agents Use Metaprogramming to Adapt to Unfamiliar Programming Languages*](https://arxiv.org/abs/2606.10933)**
  - On `EsoLang-Bench`, the strongest agents spontaneously refuse to hand-write unfamiliar syntax directly—they build local executable scaffolds/generators and test iteratively. Written prose instructions fail to transfer to weaker models, whereas executable scaffolds do.

**Key takeaway for Mirage:** Designing a quirky text syntax (even BPE-aligned or JSON-encoded) and asking untrained models to type it freehand will hit the implementation fidelity wall. Beating this wall requires rethinking **the representation AND the interactive compiler-agent construction loop**.

---

## 3. Representations, Structured Action Spaces & Typed-Hole Guidance

- **Kim et al. (AWS AI Labs, ACL 2026) — [*CODESTRUCT: Code Agents over Structured Action Spaces*](https://aclanthology.org/2026.acl-long.607.pdf)**
  - Reframing codebases into structured AST action spaces (`readCode`/`editCode` on named entities) improves frontier `Pass@1` by `+1.2–5.0%`, cuts token consumption `12–38%`, and boosts a small model (`GPT-5-nano`) by **`+20.8` percentage points** (empty-patch failures drop from `46.6% → 7.2%`).
- **Sepidband et al. (York University, Nov 2026) — [*How Should Agents See Code?*](https://arxiv.org/html/2611.07286v1)**
  - Read-only AST/call-graph maps cut retrieval tokens `17–39%` and lift fault-localization recall (`0.717 → 0.829`), **but** gains narrow when patch authoring remains raw text editing. *Both reading and writing must be structural.*
- **Zhang et al. (Oct 2025) — [*GramTrans: A Better Code Representation Approach in Code Generation*](https://arxiv.org/abs/2510.02887)**
  - Empirically validates the conjecture that **easier-to-parse representations (specifically LL(1)) yield higher LLM accuracy** than LR(1) or raw syntax.
- **Mündler, Song, Vechev et al. (ETH Zurich) — [*Type-Constrained Code Generation* (PLDI 2025)](https://dl.acm.org/doi/full/10.1145/3729274) & [*Generative Compilation* (July 2026)](https://arxiv.org/abs/2607.13921)**
  - Token-level constrained decoding requires white-box sampler access (unavailable on frontier APIs). *Generative Compilation* bridges the gap using a **sealor** (mechanized in Lean) that closes partial programs with typed placeholders to emit immediate compiler feedback during generation—working with **black-box frontier models** and preventing downstream error cascades.
- **Krishnamurthi & Flatt (June 2026) — [*Type-Error Ablation and AI Coding Agents*](https://arxiv.org/abs/2606.01522)**
  - Across 2,400 controlled trials, **detailed unification stacks dramatically outperform human-terse error messages** for AI repair—and agents accurately reconstruct program semantics even when 100% of identifier names are obfuscated.
- **Cyrus Omar Lab (Hazel, OOPSLA 2024/2025) — [*Statically Contextualizing LLMs with Typed Holes*](https://doi.org/10.1145/3689728)** & **Lubin, Ziegler, Chasins (UC Berkeley, PLDI 2025) — [*Programming by Navigation*](https://doi.org/10.1145/3729264)**
  - Hazel proves incomplete programs with typed holes can be incrementally typed and even executed live; *Programming by Navigation* (`Honeybee`) uses a Datalog type-inhabitation oracle to surface **all and only** valid next steps guaranteed not to dead-end.

---

## 4. Verification, Unambiguity, E-Graphs & Formalized Traces

- **Agarwal, Stoica, Zaharia et al. (UC Berkeley & Google, May 2026) — [*Inductive Deductive Synthesis (IDS)*](https://arxiv.org/html/2605.23109v1)**
  - Treating verification as a post-hoc step causes even frontier agents to fail `5/7` distributed KV-store specs. Advancing code and proof **jointly and incrementally** with partial-proof feedback + performance benchmarks solves **`7/7`** (and beats hand-written expert throughput by up to `3×`).
- **Henniger, Chong, Amin (Harvard, NeurIPS 2026 Workshop) — [*Djinnlang*](https://people.seas.harvard.edu/~chong/pubs/vericodegen2026djinnlang.pdf)**
  - Introduces the **unambiguity constraint** (`∀ x, o1, o2. pre(x) ∧ spec(x, o1) ∧ spec(x, o2) ⇒ o1 = o2`), proving a specification pins exact deterministic behavior so an untrusted LLM implementer has zero semantic leeway.
- **Gloeckle et al. (Meta FAIR, March 2026) — [*WybeCoder*](https://arxiv.org/abs/2603.29088)**
  - Co-evolves imperative code, loop invariants, and proofs across hybrid CVC5 SMT + interactive Lean 4 subgoal decomposition (`74.1%` on Verina).
- **Cornell Zhang Lab (ICCAD 2026) — [*Cedar*](https://github.com/cornell-zhang/cedar)**
  - Combines an AI agent with **e-graphs (`egglog`) + Z3**: the agent proposes rewrites and generalizes verified ones into Z3-proved rewrite rules for automated optimization.
- ***Shepherd* (May 2026) — [*A Runtime Substrate Empowering Meta-Agents with a Formalized Execution Trace*](https://arxiv.org/html/2605.10913v1)**
  - Elevates execution trajectories into queryable formal runtime artifacts rather than opaque static states.

---

## 5. The Open Research Gap & Publishable Paper Bar

Nobody has yet synthesized these threads into a **working, formally mechanized, post-text Merkle-graph language + typed-hole workbench + speculative live World runtime** *and* tested whether it closes the 2026 **unseen-language implementation fidelity gap**.

To meet PLDI / OOPSLA / POPL / NeurIPS-workshop standards, Mirage must deliver three concrete artifacts:
1. **A complete mechanized metatheory in Lean 4** of the tiny core calculus (validating Rack's T1+T2 claim empirically: dropping human sugar makes full mechanization tractable).
2. **A controlled multi-model A/B ablation** across both frontier and compact models (zero pretraining on Mirage) comparing the **exact same core semantics** under:
   - *Control:* Plain-text file authoring + post-hoc checking.
   - *Treatment:* Post-text Merkle workbench + partial-acceptance typed holes + per-hole SMT feedback + speculative World replay diffing.
3. **Reproducible, append-only telemetry** measuring first-verified pass rate, repair turns, token cost, error-category elimination, and behavioral-regression capture across diverse workloads.


---

## 6. Wave 4–5 Supplementary Literature (Security, Choreographies & Sovereign Compilers)

- **Prompt-Injection-Proof PL & Capability Security:**
  - **CaMeL (IEEE SaTML, March 2026) — [*Defeating Prompt Injections by Design*](https://doi.org/10.1109/satml68715.2026.00040):** Extracts explicit control and data flows from trusted intent and enforces security policies over flow tags on every tool call.
  - **[Preventing Prompt Injection with Type-Directed Privilege Separation](https://arxiv.org/html/2509.25926v2) (May 2026)**, **[Language-Based Agent Control (LBAC)](https://arxiv.org/abs/2605.12863) (May 2026)**, and **[Authority Is Not a String](https://doi.org/10.1145/3843750.3843843) (Sept 2026):** Establish type-level and capability-scoped defenses against indirect prompt injection in coding and tool-use agents.
- **Choreographic Programming, Logical Time & CALM Monotonicity:**
  - **Choreographic Programming:** [*Efficient, Portable, Census-Polymorphic Choreographic Programming* (PLDI 2025)](https://dl.acm.org/doi/full/10.1145/3729296), [*Formalizing a Hoare Calculus for Choreographic Programming* (ITP 2026)](https://drops.dagstuhl.de/storage/00lipics/lipics-vol382-itp2026/LIPIcs.ITP.2026.15/LIPIcs.ITP.2026.15.pdf), and [*Accompanist: A Runtime for Resilient Choreographic Programming* (March 2026)](https://www.arxiv.org/pdf/2603.20942).
  - **Logical Time & Monotonic State:** [*Timetide: A Programming Model for Logically Synchronous Distributed Systems* (Aug 2025)](https://doi.org/10.1145/3763794) and UC Berkeley Hellerstein Lab [*Programming Models for Correct and Modular Distributed Systems* (May 2025)](https://www2.eecs.berkeley.edu/Pubs/TechRpts/2025/Archive/EECS-2025-85.pdf) (Hydro / CALM coordination-free monotonicity).
- **Verified Agent-Written Compilers & Full-Stackless Systems:**
  - **Martin Rinard (MIT, May 2026) — [*Axon Verified Compiler in Lean and Claude Code*](https://arxiv.org/abs/2605.01660):** Credible compilation / translation validation with machine-checked Lean proofs authored by an agent.
  - **[*TinyMonOS* (Nov 2026)](https://arxiv.org/abs/2611.38658)** and **[*Full-stackless Computing / Crust* (2026)](https://doi.org/10.2139/ssrn.7226482):** Demonstrate minimal self-contained compiler-to-OS stacks eliminating sprawling legacy OS/dependency layers.
