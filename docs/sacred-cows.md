# Sacred Cows Smashed — Mirage Ideation Log

> **Mode:** Unconstrained first-principles ideation. Every entry below names a deeply ingrained assumption inherited from 1970–2025 human programming, breaks it, and sketches what replaces it in **Mirage**. Nothing here is prematurely locked into `v0.1`—we are mapping the full possibility space before selecting empirical spikes.

---

## Wave 1: Foundational Sacred Cows (Core Synthesis)

### Cow 0A — "Programs Are Plain Text Files Edited by Hand"
- **The replacement:** Content-addressed Merkle graph of immutable **Pure Bricks** (identified by cryptographic hash, with human names as mutable metadata) authored through a **Magnetic Typed-Hole Workbench** that pushes exact local scope, legal constructors, full unification traces, and per-hole SMT counterexamples at edit time. Zero formatting diffs, zero broken renames, zero text-merge conflicts.

### Cow 0B — "Code, Running State, Architecture, Tests, and Deploys Are Five Separate Things"
- **The replacement:** **Living Speculative Worlds.** A running system is a single content-addressed Merkle root binding wired stateful **Boxes**, explicit **capability cables**, live state, and a recorded event log. Evolution happens via `fork_world → swap_hash → replay(real_events + injected_faults) → proof-backed behavioral diff → commit_world`.

---

## Wave 2: Six Deeper Sacred Cows Smashed

### Cow 1 — "A Program Must Be 100% Finished Before It Runs"
- **The replacement: Live Crystallizing Holes.**
  A Mirage World can run live while rare or unforeseen branches remain **open typed holes** (`?unhandled_edge_case`) with cryptographically sealed contracts and capability ceilings.
  - On the 99.9% hot path, deterministic Z3-proved Pure Bricks execute at native speed (`$0`, zero LLM calls).
  - The first time reality hits an open hole, the runtime pauses *only that isolated event*, snapshots the exact typed inputs + contract, wakes an AI agent in a **forked shadow World** to fill and Z3-prove that hole, replays history, and **crystallizes the proved deterministic Brick into the Merkle graph forever**.
  - **Security guarantee:** Because the hole's contract and zero-capability boundary are sealed *before* the agent wakes, untrusted runtime inputs can never escalate into prompt-injection RCE. Probabilistic intelligence literally solidifies into zero-cost proved machine code only along paths reality actually traverses.

### Cow 2 — "Every Function Has Only One Implementation"
- **The replacement: Superposition Bricks (First-Class Equivalence Classes / E-Classes).**
  A Pure Brick hash points not to a single algorithm, but to an **E-Class** of multiple implementations proved mathematically identical by Z3 (`∀ x, fast(x) == simple(x)`):
  - *Reference implementation:* A tiny, crystal-clear `O(n²)` specification algorithm (trivial to prove and project to humans).
  - *Optimized implementations:* Aggressive branchless, SIMD, arena-packed, or small-N specialized implementations written by agents or e-graph rewrites.
  - The runtime profiles live traffic inside the World and **auto-dispatches** to whichever proved-equivalent implementation is fastest on the current hardware and workload—zero trust required in the optimizer.

### Cow 3 — "Agents Edit Programs Sequentially Like Solo Humans"
- **The replacement: Multiplayer Swarm Holes & Proof Auctions.**
  Text files force sequential or conflict-prone concurrent editing. In Mirage, a World or Brick containing `N` open typed holes (`?h1 .. ?hN`) is **embarrassingly parallel by construction**: every hole is a sealed mathematical interface.
  - `N` independent agents (even across heterogeneous model vendors—Claude, Gemini, GPT, local Qwen) can fill `N` holes simultaneously with **zero possibility of merge conflicts**.
  - Multiple models can **race on the same hard hole**, with the Z3 verifier + fuel meter automatically committing the fastest proved winner and discarding the rest.

### Cow 4 — "Type Systems Only Track Data Shapes (`Int`, `String`)"
- **The replacement: 5-Axis Post-Human Semantic Types.**
  Mainstream type systems stay shallow because humans refuse to write verbose annotations. Since humans never type Mirage, every value and Brick carries a **5-axis semantic lattice** checked automatically by the kernel:
  1. **Shape & Refinement:** Exact widths, exact `Decimal`, algebraic types, and mathematical predicates (`Int64 where 0 <= x < len`).
  2. **Information-Flow / Privacy Lattice:** `Public ⊑ Internal ⊑ PII ⊑ FERPA ⊑ Secret` (generalizing Dana's compile-time non-interference to all programs).
  3. **Epistemic Grade (Determinism vs. AI Uncertainty):** `PureDeterministic` vs. `AmbientEntropy (Clock/Rng)` vs. `Probabilistic (LLM/Human)`—making it statically visible where AI uncertainty enters a World and where a deterministic Z3 validator clamps it back down.
  4. **Worst-Case Resource / Fuel Bound:** Static upper bounds on operations and allocation (DoS and non-termination immunity).
  5. **Transitive Capability Blast Radius:** Exact external cables reachable through any call graph.

### Cow 5 — "Software Depends on Mutable Third-Party Package Registries (`npm`, `PyPI`, `crates.io`)"
- **The replacement: Import-by-Contract (Zero-Trust Merkle Composition).**
  Rather than importing mutable version ranges (`pkg@^14.2`) with hundreds of transitive dependencies, Mirage resolves pure logic by **Contract + Proof + Zero-Capability signature**—or synthesizes a minimal, custom Pure Brick tailored to the exact schema on the spot and pins its Merkle hash forever. Pure dependencies cannot phone home, read environment variables, or silently mutate upstream.

### Cow 6 — "There Is One Canonical 'Source Code View' Humans Must Read"
- **The replacement: True 'Mirage' Lenses (Interrogate Software Like a Database).**
  Because the Source of Truth is a typed, proof-carrying Merkle graph, humans never scroll through static code files. Instead, they query the graph through **deterministic, un-hallucinated lenses** generated directly from the compiler/verifier:
  - *Security lens:* "Highlight every path where `[pii]` reaches an outbound capability cable."
  - *What-if lens:* "Trace a `$150` withdrawal from a `$100` balance with a 2% fee and show which contract rule fired."
  - *Epistemic lens:* "Show every boundary where `Probabilistic/LLM` output enters a `PureDeterministic` box without a Z3 sanitizer."
  - *Performance lens:* "Rank hot Bricks by fuel cost and list candidate E-Class implementations."

### Cross-Cow Synergy Snapshot: Probabilistic-to-Deterministic Crystallization
Combine **Cow 1 + Cow 2 + Cow 4**: An invoice-processing World launches on Day 1 with a messy vendor-PDF extraction Box explicitly typed `Probabilistic/LLM` (capped to `$0.05/doc`, zero write cables), feeding directly into a `PureDeterministic` Z3-proved accounting Box. Every time the LLM encounters a recurring vendor layout, an agent synthesizes and Z3-proves a deterministic parser Brick for that layout inside an E-Class, automatically retiring the LLM call for that vendor forever.


---

## Wave 3: Six Deeper Bedrock Sacred Cows Smashed

### Cow 7 — "Programs Only Run Forward (`input → output`)"
- **The replacement: Bidirectional & Invertible Pure Bricks.**
  Because Pure Bricks are tiny, side-effect-free mathematical relations backed by Z3, a single Brick can run forward, backward, or symbolically:
  - Define a protocol or schema mapping once → derive **both** `parse` and `serialize`, proved round-trip identical (`parse(serialize(x)) == Ok(x)`).
  - Define a forward state migration (`v1 → v2`) → automatically derive or check its exact inverse rollback (`v2 → v1`).
  - Run any Brick **in reverse** (`solve_for_input`): ask *"What input `x` makes `fee_calc(x) == 0`?"* or *"Find an input reaching `Err(Overdraft)`."* Execution, inversion, and formal bug-finding collapse into one engine.

### Cow 8 — "Databases, Networks, and Wire Formats Live Outside the Language"
- **The replacement: Proof-Carrying Wire Boundaries & Zero-ORM Merkle State.**
  - Across machines, Mirage Worlds exchange `(payload, #type_hash, #proof_certificate)` rather than untrusted raw JSON strings. The receiver verifies the cryptographic proof in microseconds (*"guaranteed `#PositiveBalance` and `#NoPII`"*) without trusting the sender's code.
  - Durable state *is* the World's Merkle DAG + append-only event log, directly queryable via relational lenses. Zero ORMs, zero SQL injection, zero code-vs-DB schema drift.

### Cow 9 — "Code Has Amnesia (It Forgets *Why* It Exists and What Failed)"
- **The replacement: The Causal Lineage & Dead-End Graveyard.**
  Every Brick hash carries immutable, zero-runtime-cost sidecar provenance inside the Merkle store:
  1. **Intent Anchor:** the exact requirement or example that created it.
  2. **Counterexample Scars:** every production failure or Z3 counterexample that forced a guard to exist—future refactors are statically blocked from re-triggering a recorded scar.
  3. **Dead-End Graveyard:** rejected alternative hashes plus why they failed (*"`#7f2a` was 2× faster on small lists but failed Z3 overflow at `2^31`"*). Future AI agents inherit permanent institutional memory and never repeat dead ends.

### Cow 10 — "Runtime Errors Are Dead Strings, and Long Workflows Need Callback Spaghetti"
- **The replacement: Auto-Shrunk Causal Failure Slices & Resumable Merkle Continuations.**
  - A runtime failure inside a World is a **minimal replayable causal slice**: the auto-shrunk subgraph of events, state hashes, and violated contract node that produced it.
  - Via first-class algebraic effects, a Box hitting a human/policy gate (e.g., *"transfer > $10,000 requires CFO sign-off"*) **freezes its exact execution frame as a Merkle continuation hash**, renders a plain-English decision card, and **resumes from that exact frozen micro-step days later**—even across restarts or World upgrades.

### Cow 11 — "The Compiler Is a Rigid Black Box Only Language Authors Can Extend"
- **The replacement: A Tiny Lean-Verified Checker Kernel + Agent-Extensible Compiler.**
  Only one tiny permanent Trusted Computing Base (~2,000 lines: Pure Kernel semantics + proof/equivalence checker, fully verified in Lean 4) is fixed. Everything above (domain dialects: relational queries, state machines, tensor algebra) and below (custom optimization and hardware passes) can be invented or evolved by AI agents themselves, accepted **if and only if** they lower into the Pure Kernel with a machine-checked **Equivalence Proof**.

### Cow 12 — "Ambiguous Human Requirements Are Discovered in Production"
- **The replacement: Active Ambiguity Interrogation (The Compiler Interviews the Human).**
  Weaponizing Harvard *Djinnlang*'s unambiguity check (`∃ x, o1, o2. pre(x) ∧ spec(x, o1) ∧ spec(x, o2) ∧ o1 ≠ o2`), Z3 detects underspecified corner cases where two distinct outputs satisfy a Contract and automatically generates concrete plain-English boundary questions *before* shipping:
  > *"Ambiguity in `apply_fee`: at `amount = $100.00`, your contract allows both `$0.00 fee` and `$2.00 fee`. Which one do you mean?"*
  One reply pins the missing rule into the Contract permanently.
