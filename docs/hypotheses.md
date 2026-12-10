# Mirage Hypothesis Register & Future Spike Lab

> **Current Phase: Phase-0 Empirical Spike Lab (`3/5` Spikes Complete).** Hypotheses below now carry empirical verdicts as spikes finish, including falsifications and scope reframings. Untested hypotheses remain open candidates.

---

## Falsifiable Central Thesis (Calibrated After Spikes 01–03)

> Combining a **familiar zero-sugar Rust-subset wire surface (`R4-E2`) over a Content-Addressed Canonical Merkle Graph + Compiler-Pushed Local Scope (`H20`) + Surgical Partial-Acceptance Repair (`H2`) + Static Capability/Taint/Budget Safety (`H17`/`H18`) + Millisecond Deterministic World-Replay Diffing with Auto-Shrunk Causal Scars (`H4`/`H12`)** yields higher verified system reliability, zero cross-service False Greens, and lower context/repair cost across both frontier and compact models—relative to plain-text files, isolated unit tests, and external agent harnesses.
>
> *(Updated from initial thesis: Spike 01 falsified alien post-human syntax in favor of pretraining-aligned `R4-E2`; Spike 02 narrowed typed holes from greenfield authoring to surgical repair/migration; Spikes 04–05 remain required to test genuinely unfamiliar security types, collections/loops, modular Z3, and randomized VOPR.)*

---

## Candidate Hypotheses to Test (and Try to Disprove)

### H1 — Wire Representation Shootout (Untrained-Model Authoring Surface) — **FALSIFIED (Alien Syntax) / LOCKED `R4`**
- **Verdict ([Spike 01](../spikes/01-wire-and-explicitness/REPORT.md), `N = 96`):** Alien/structured authoring formats lost decisively. `R4` (minimal zero-sugar Rust-subset text) swept `24/24` (`100%`) Attempt-1, `0` parse errors, `4.08×` smaller than JSON (`R3`). On compact `gpt-6-luna`, Attempt-1 collapsed from `6/6` (`R4`) → `4/6` (`R1` SSA) → `1/6` (`R2` S-expr) → `0/6` (`R3` JSON).
- **Honest caveat:** `R4` succeeded largely by riding Rust expression pretraining priors on scalar tasks, not by overcoming an unfamiliar language. **Decision:** Use `R4` as the authoring wire projection; keep canonical typed IR in the Merkle store.

### H2 — Authoring Loop & Verifier Feedback Granularity — **PARTIALLY CONFIRMED / REFRAMED**
- **Verdict ([Spike 02](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md), `N = 40`):**
  - *Greenfield (`Part A`, `N = 24`):* `F1` and `F3` tied at `12/12` (`100%`), and **0 models used top-down `?hole` decomposition** (`2.83` ops in `F3` vs. `1.00` in `F1`).
  - *Compound migration (`stress1`, `N = 8`):* `4/4` tie; `F3` cut authored bytes by **`51.7%`** via `--batch` hole fills + Z3 leaf shrinking, but needed `2` turns vs. `1` because committed `let` bindings lacked `reopen`/`replace`.
  - *Large greenfield (`stress2`, `N = 8`):* `F3` **lost `3/4` vs. `4/4`** when a `5s` Z3 nonlinear-inlining timeout wiped the AST to a root hole.
- **Decision:** Keep whole-function `R4-E2` for greenfield writes; narrow typed holes to **surgical repair/migration** (`reopen`/`replace` + `--batch` fills; NEVER shrink solver `timeout`/`unknown`).

### H3 — Explicitness vs. Compiler Materialization (Testing Rack 2026) — **CONFIRMED (`E2` Wire → `E1` Store)**
- **Verdict ([Spike 01](../spikes/01-wire-and-explicitness/REPORT.md), `N = 96`):** `0` type-annotation errors across all 96 tasks (`E1` `40/48` vs. `E2` `41/48` Attempt-1). On `R4`, `r4_e2` tied `r4_e1` at `12/12` (`100%`) while cutting bytes `26%` (`1,051 B` vs. `1,423 B`) and compiling to the exact same canonical typed hash.
- **Decision:** Boundary types (`E2`) on the authoring wire; compiler materializes full explicit types (`E1`) into the canonical Merkle store.

### H4 — Living World Evolution vs. Traditional Unit Testing — **STRONGLY SUPPORTED (Needs VOPR Fuzzing & Native Collections in Spike 05)**
- **Verdict ([Spike 03](../spikes/03-speculative-worlds/REPORT.md), `N = 16` + `6` mutants):** `W1` isolated unit tests + local Z3 produced **`6/6` (`100%`) False Greens** on realistic distributed mutants and allowed compact `gpt-6-luna` to ship **3 live outages** on a teammate v3 PR (`19/19` green). `W2` (`fork → swap → replay → commit`) blocked **`6/6` mutants and `100%` of unsafe AI runs (`0/8` False Greens)** in **`4–5 ms`** with zero greenfield workflow friction (`4/4` commit on replay 1).
- **Open caveats for Spike 05:** `W2`'s 5 fault scripts closely mirrored the hidden grader (needs automated randomized VOPR fault generation), and stateful collections (`seen_txs`, `pending_queue`) lived in Python rather than Mirage.

### H5 — Proof-Carrying Optimization & E-Class Superposition Bricks (Option 2 Bridge)
- **Question:** Can an untrained agent replace a simple reference Pure Brick with a faster implementation—or propose an e-graph rewrite rule (Cornell *Cedar* style)—while Z3 automatically proves behavioral equivalence (`∀ x, fast(x) == slow(x)`) so the runtime can auto-dispatch across an E-Class without touching contracts or callers?
- **Variants:**
  - `O1`: Reference Pure Brick vs. agent-proposed fast Pure Brick verified equivalent by Z3 + runtime auto-dispatch micro-benchmark.

### H6 — Live Crystallizing Holes (Probabilistic → Deterministic Solidification)
- **Question:** Can a running World safely ship with sealed-contract open typed holes (`?edge`) and automatically crystallize deterministic, Z3-proved Pure Bricks on demand when novel inputs arrive—converting expensive `Probabilistic/LLM` paths into `$0` deterministic execution without ever risking capability escalation?

### H7 — Multiplayer Swarm Holes & Multi-Model Proof Auctions
- **Question:** Does decomposing a multi-brick specification into sealed independent typed holes allow `N` concurrent heterogeneous models to build and verify a system in parallel with zero merge conflicts—and does racing 2–3 models on hard holes (letting Z3 + fuel meter select the winner) strictly beat single-model iteration?

### H8 — 5-Axis Semantic Type Burden vs. Safety Yield
- **Question:** When an untrained model authors code inside a 5-axis semantic type lattice (Shape/Refinement + Privacy Taint + Epistemic `Deterministic`/`Probabilistic` Grade + Fuel Bound + Capability Blast Radius), how much can the compiler infer/propagate automatically versus require explicitly—and does the epistemic boundary catch real LLM-to-deterministic firewall bugs?

### H9 — Deterministic Mirage Lenses vs. Raw Code Review for Human Auditing
- **Question:** Can humans audit unfamiliar software *faster and more accurately* (catching planted privacy leaks, capability escalations, and logic bugs) using generated deterministic Mirage lenses (security slices, what-if traces, contract projections) than by reading traditional human-formatted source code?

---

## Planned Experimental Protocol (When We Shift Into Spike Mode)

To prevent self-deception and ensure publishable rigor:
1. **Dual-tier blind model testing:** Every spike runs cold on **at least one frontier model and one compact/fast model** (because *CODESTRUCT* ACL 2026 showed small models expose design friction that frontier models brute-force past).
2. **Three fixed, diverse workloads across spikes:**
   - *Workload 1 (Compute/Bounds):* Binary frame parser or saturating ring-buffer step.
   - *Workload 2 (Stateful Invariants):* Financial/escrow ledger with balance conservation and fee rules.
   - *Workload 3 (Live Evolution):* Multi-box pipeline (`RateLimiter → Ledger → WebhookOut`) with an injected edge-case bug plus a live behavior change.
3. **Append-only JSONL telemetry:** Every single tool call, compile attempt, error code, token count, Z3 verdict, and hidden-test result logged verbatim without cherry-picking.
4. **Strict anti-premature-lock rule:** No hypothesis becomes a locked Mirage Pillar until its spike produces hard comparative numbers.


### H10 — Bidirectional / Invertible Pure Bricks
- **Question:** For what subset of the Pure Kernel can Z3/inversion cleanly synthesize or verify inverse transforms (`serialize` from `parse`, rollback from migration, input-finding from output predicates) fast enough to be a first-class authoring primitive?

### H11 — Proof-Carrying Wire Boundaries
- **Question:** What is the verification latency and byte overhead of exchanging `(payload, #type_hash, #proof_cert)` between two isolated Mirage Worlds vs. redundant schema re-validation—and does it eliminate whole classes of boundary-parsing bugs?

### H12 — Counterexample Scars & Dead-End Graveyards — **MECHANICALLY SUPPORTED + KEY TRACE FINDING (Multi-Gen AI Retest in Spike 05)**
- **Verdict ([Spike 03](../spikes/03-speculative-worlds/REPORT.md)):** Every newly discovered bug auto-shrank to **2–3 deterministic events** (`2.5` avg) and blocked mutants on step 1 upon re-replay. Crucially, `gpt-6-luna` fixed **`3/3` (`100%`)** bugs when given shrunk Scar traces, yet stalled (`0/1`) on Bug #4 when `FEATURE_CHECK` emitted bare prose without a per-tick cable trace.
- **Open caveats for Spike 05:** `scar_blocks` was `0` across all 16 single-hop live AI runs (multi-generation `v3 → v4` Scar non-regression by a fresh agent is not yet empirically tested); unify *all* replay failures under per-tick causal cable traces.

### H13 — Resumable Merkle Continuations Across World Upgrades
- **Question:** Can a suspended algebraic-effect continuation frozen as a Merkle hash safely migrate and resume after the owning Box's Pure Brick hash is upgraded via `commit_world` (verified by a typed continuation migration contract)?

### H14 — Agent-Extensible Compiler Passes Under a Tiny Verified Checker
- **Question:** Given a tiny Lean-verified Kernel Checker, can an AI agent invent a domain-specific shorthand or custom optimization pass whose lowered Pure Kernel output passes automated equivalence verification (`∀ x, pass(p)(x) == p(x)`) without ever expanding the Trusted Computing Base?

### H15 — Active Ambiguity Interrogation (Z3 Edge-Case Interviewer) — **CONFIRMED WITH SPEC=IMPL CAVEAT / REFRAMED**
- **Verdict ([Spike 02](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md), `5` formal cases + `3` causal retests):** Caught `5/5` underspecified specs as `AMBIGUOUS (sat)` in `22–39 ms`, proved `5/5` pinned specs `UNAMBIGUOUS (unsat)` (+ realizability `sat`) in `21–41 ms`, and eliminated `3/3` (`100% → 0%`) silent Z3-passing hidden-test bugs on `gpt-6-luna`.
- **Critical caveat:** Achieving full `unsat` unambiguity required encoding the entire branching implementation in SMT (`ambiguity.py:95-107`). **Decision:** Keep `H15` as an **optional interactive edge-case interviewer** during spec authoring, not a mandatory `unsat` compiler gate per brick.

### H16 — Single-Graph Choreography & CALM Monotonicity
- **Question:** Can an untrained model author a single location-tagged World choreography (`@client` / `@server` / `@worker`) with fewer protocol-mismatch and race bugs than authoring separate client and server programs—and what fraction of real application Boxes can Z3 automatically classify as coordination-free monotonic?

### H17 — Compile-Time Prompt-Injection Immunity (CaMeL Control/Data Types)
- **Question:** When an LLM Box processes adversarial prompt-injected documents inside a Mirage World, does static `TrustedControl` vs. `UntrustedData` separation achieve **0%** unauthorized side-effect execution while preserving task utility?

### H18 — Linear Economic & Token Budgets
- **Question:** Do static linear budget tokens (`Budget<USD>`, `Budget<Tokens>`) let agents reliably construct cost-bounded, tiered-model fallback graphs (cheap model → Z3 check → frontier fallback) with provable worst-case spend ceilings?

### H19 — Sovereign Synthesis vs. Third-Party Libraries (Self-Sufficiency & CVE Surface)
- **Question:** For everyday utility tasks (JWT, CSV, webhook HMAC, rate-limiting, framing), how do agent-synthesized minimal Z3-proved Pure Bricks compare against external libraries in synthesis cost, binary size, performance, and zero-CVE/zero-capability blast radius?

### H20 — The Language-as-Harness Effect (Thin Wrapper vs. Fat External Harness) — **PARTIALLY CONFIRMED (Context Push Proven; Security/Budget Gate in Spike 04)**
- **Verdict ([Spike 02](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md)):** Compiler-pushed transitive local closure cut exposed schema/library context by **`61.0%`** (10-record world) and **`83.8%`** (`2,012 B` vs. `12,411 B` in 55-record world) with zero source grepping. Remaining harness pillars (static prompt-injection firewall + linear budgets) move to **Spike 04**.

### H21 — Built-In Adversarial Immune System (`mirage attack`)
- **Question:** Does running automated symbolic Z3 + VOPR chaos + prompt-injection red-team probes inside a forked shadow World prior to `commit_world` uncover real exploits missed by contract proofs alone, and do captured Counterexample Scars permanently block re-introduction?

### H22 — Self-Reforging Worlds Across Model Generations (`mirage reforge`)
- **Question:** Can a stronger model regenerate cleaner, lower-fuel Pure Bricks solely from existing Contracts + Counterexample Scars + real replay traces while passing Z3 equivalence and zero-regression World replay diffs?

### H23 — Sovereign Strangler-Fig Differential Replacement
- **Question:** Can a Quarantined Legacy Box (e.g., an external Python/Node parser or handler) be shadowed against an agent-synthesized zero-dependency Mirage Pure Brick across thousands of real recorded events to verify parity and safely retire the legacy dependency?

### H24 — Verifiable Execution Receipts
- **Question:** What is the runtime overhead of hash-chained deterministic execution receipts linking `(world_hash, brick_hash, proof_cert, event_hash, state_hash)` per committed Box transition?

### H25 — Minimal Capability Footprint Compilation
- **Question:** Can a Mirage World statically tree-shake its entire runtime capability surface down to only the exact OS syscalls/cables wired in the World graph (enforced via Landlock/seccomp or minimal microVM target)?
