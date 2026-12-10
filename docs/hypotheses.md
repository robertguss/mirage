# Mirage Hypothesis Register & Future Spike Lab

> **Current Phase: Divergent Ideation.** We are intentionally accumulating bold hypotheses and counter-hypotheses *before* building any spikes. Once we exhaust ideation, each hypothesis below will be tested via small, throwaway, falsifiable prototypes (~300–500 LOC) with blind multi-model telemetry—following the empirical spike-lab discipline proven in `rain/spikes/`.

---

## Falsifiable Central Thesis

> On a brand-new programming language completely absent from LLM pretraining corpora, replacing plain-text file editing and post-hoc compilation with a **Content-Addressed Merkle Graph + Typed-Hole Construction Protocol + Incremental Local SMT Verification + Speculative World-Replay Diffing** significantly closes the *implementation fidelity gap* (higher verified completion rate, fewer repair turns, lower token cost, and zero formatting/symbol drift) across both frontier and compact models—relative to authoring the exact same core language as plain text files.

---

## Candidate Hypotheses to Test (and Try to Disprove)

### H1 — Wire Representation Shootout (Untrained-Model Authoring Surface)
- **Question:** For a tiny (~12-construct) unseen Pure Kernel, which authoring representation maximizes zero-shot accuracy and minimizes tokens and syntax/nesting errors?
- **Variants to pit head-to-head:**
  - `R1`: **Flat SSA / ANF dataflow lines** (`%1 = sub(bal, amt)` — LL(1), zero deep nesting, 1-to-1 with Merkle DAG & Z3).
  - `R2`: **Prefix S-expressions** (`(sub bal amt)` — LL(1), minimal, tests bracket-counting risk).
  - `R3`: **Compact typed JSON micro-trees** (leverages LLM tool-call post-training, tests token verbosity).
  - `R4`: **Minimal zero-sugar explicit text** *(control)*.
  - *(Open ideation slot: add wilder representations discovered during brainstorming before launching spikes.)*
- **What could surprise us:** JSON might beat flat SSA due to heavy tool-calling post-training—or flat SSA might crush JSON on both token cost and small-model accuracy.

### H2 — Authoring Loop & Verifier Feedback Granularity
- **Question:** Does interactive partial-acceptance hole filling + per-hole SMT counterexamples outperform post-hoc whole-brick checking—or does extra round-trip chatter hurt?
- **Variants:**
  - `F1`: Post-hoc whole-brick compile + diagnostics *(control)*.
  - `F2`: Partial-acceptance typed holes (valid outer skeleton commits; failing sub-node collapses to `?hole` with full local scope + full unification trace).
  - `F3`: `F2` + immediate per-hole Z3 counterexamples + Programming-by-Navigation legal-next-move hints.

### H3 — Explicitness vs. Compiler Materialization (Testing Rack 2026)
- **Question:** Does requiring explicit type/effect annotations on every intermediate node help untrained models (Constantin Rack's T1 thesis), or do untrained models converge faster when they declare types/contracts at Brick boundaries and let the compiler infer and freeze canonical explicit types into the Merkle store?
- **Variants:**
  - `E1`: Mandatory explicit types on every intermediate node/op.
  - `E2`: Boundary types + contracts only; compiler materializes explicit types into the canonical Merkle graph.

### H4 — Living World Evolution vs. Traditional Unit Testing (Direction C)
- **Question:** When evolving a multi-box stateful system (fixing a subtle bug or adding a new rule without regressing prior behavior), does `fork_world → swap_hash → replay(real_events + faults) → behavioral_diff` catch more subtle defects and converge faster than traditional test-driven edits?
- **Variants:**
  - `W1`: Edit logic + author/run unit tests *(control)*.
  - `W2`: Fork live Merkle World, swap one Pure Brick hash, replay recorded real events + fault-injected seeds, inspect semantic + capability + invariant diff before atomic commit.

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

### H12 — Counterexample Scars & Dead-End Graveyards
- **Question:** When a fresh AI agent refactors or extends an existing Brick/World, does surfacing its **Counterexample Scars** and **Dead-End Graveyard** measurably prevent regression loops and repeated failed strategies compared to a stateless agent seeing only the current code?

### H13 — Resumable Merkle Continuations Across World Upgrades
- **Question:** Can a suspended algebraic-effect continuation frozen as a Merkle hash safely migrate and resume after the owning Box's Pure Brick hash is upgraded via `commit_world` (verified by a typed continuation migration contract)?

### H14 — Agent-Extensible Compiler Passes Under a Tiny Verified Checker
- **Question:** Given a tiny Lean-verified Kernel Checker, can an AI agent invent a domain-specific shorthand or custom optimization pass whose lowered Pure Kernel output passes automated equivalence verification (`∀ x, pass(p)(x) == p(x)`) without ever expanding the Trusted Computing Base?

### H15 — Active Ambiguity Interrogation (Z3 Edge-Case Interviewer)
- **Question:** When translating natural-language human prompts into Contracts, how many real underspecified boundary bugs does automated Z3 unambiguity probing (`o1 != o2`) surface as concrete human-answerable questions *before* implementation begins?


### H16 — Single-Graph Choreography & CALM Monotonicity
- **Question:** Can an untrained model author a single location-tagged World choreography (`@client` / `@server` / `@worker`) with fewer protocol-mismatch and race bugs than authoring separate client and server programs—and what fraction of real application Boxes can Z3 automatically classify as coordination-free monotonic?

### H17 — Compile-Time Prompt-Injection Immunity (CaMeL Control/Data Types)
- **Question:** When an LLM Box processes adversarial prompt-injected documents inside a Mirage World, does static `TrustedControl` vs. `UntrustedData` separation achieve **0%** unauthorized side-effect execution while preserving task utility?

### H18 — Linear Economic & Token Budgets
- **Question:** Do static linear budget tokens (`Budget<USD>`, `Budget<Tokens>`) let agents reliably construct cost-bounded, tiered-model fallback graphs (cheap model → Z3 check → frontier fallback) with provable worst-case spend ceilings?

### H19 — Sovereign Synthesis vs. Third-Party Libraries (Self-Sufficiency & CVE Surface)
- **Question:** For everyday utility tasks (JWT, CSV, webhook HMAC, rate-limiting, framing), how do agent-synthesized minimal Z3-proved Pure Bricks compare against external libraries in synthesis cost, binary size, performance, and zero-CVE/zero-capability blast radius?

### H20 — The Language-as-Harness Effect (Thin Wrapper vs. Fat External Harness)
- **Question:** Does moving context retrieval, verification, sandboxing, and budget governance *into* the Mirage language protocol let a radically simpler, thinner agent loop match or outperform a complex external coding-agent harness running on traditional languages?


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
