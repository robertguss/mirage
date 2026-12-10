# Mirage Vision & Conceptual Exploration

> **Mode:** Original divergent vision (archived pre-spike framing). **Post-Spike 01–03 Calibration Note:** Three assumptions below have since been updated by empirical evidence—see [`docs/nucleus.md`](../nucleus.md) and [`docs/hypotheses.md`](../hypotheses.md) for current Ring-0 ground truth: (1) alien post-human wire syntaxes lost decisively to familiar Rust-subset text (`R4-E2`), (2) typed holes proved valuable for surgical repair/migration rather than greenfield top-down authoring, and (3) `H15` unambiguity interrogation works best as an optional spec interviewer rather than a mandatory `unsat` gate per brick. Real data structures, modular verification, and static security types are gated on Spikes 04–05.

---

## 1. Honest Audit of Our Four Existing Languages

Before inventing a fifth language, we audited **Mo**, **Dana**, **Rain**, and **`trusted-ts`** to expose what *all four* still inherit from human-first programming:

1. **Every one of them optimizes for a "written by agents, read by humans" compromise:**
   - **Mo** chases Ruby-inspired human warmth ("developer happiness") and calm `.mo` files.
   - **Dana** preserves Ruby/Elixir readability (`fn ... end`, `?` predicates) and human-formatted pipelines.
   - **Rain** targets calm human auditability and C/Rust-adjacent systems ergonomics.
   - **`trusted-ts`** intentionally absorbs TypeScript/JavaScript's legacy semantics (`undefined` vs. `null`, IEEE 754 floats, `try`/`catch`) to leverage existing LLM pretraining weights.
2. **All four treat plain text files as the Source of Truth and compilers as post-hoc gatekeepers:**
   - In **Dana v0.7**'s blind 4-model learnability evaluation, **11 of 16 Attempt-1 runs** missed strict pass purely on `dana format` whitespace and line-wrapping differences—pure human-formatting tax.
   - In **Rain v0.8**'s blind agent trial, **3 of 7 compile iterations** came from struct fields and helper signatures not being delivered in-band until `rain check` failed, plus subtle implicit refinement rules (locals vs. struct field paths).
3. **All four rely on large static reference manuals (`guide` / `REFERENCE.md`) rather than a self-teaching edit protocol:**
   - Even disciplined embedded manuals consume context, drift at the margins, and force the model to mentally reconstruct local scope and legal transitions from memory.

**Design Mandate for Mirage:**
- **Drop human authoring ergonomics completely** (no typing-speed shortcuts, no whitespace formatting wars, no operator overloading, no macros, no implicit coercions).
- **Assume the authoring AI model has never been trained on Mirage**—the language and its construction interface must make zero-shot / unseen-model mastery a structural property, not a pretraining lottery.
- **Elevate human trust instead of human code reading:** Humans specify intent and inspect **compiler-verified projections** (plain-English contracts, capability wiring graphs, formal proof certificates, and live shadow-vs-real behavioral diffs).

---

## 2. The Unified Synthesis: Content-Addressed Pure Bricks Inside Live Worlds

Two seemingly separate ambitious directions collapse into **one minimal, content-addressed Merkle graph** made of only two brick classes:

### Micro-Scale: Pure Bricks + The Magnetic Typed-Hole Workbench
- **No source files as Source of Truth.** Every type, contract, and pure computation is stored in a content-addressed Merkle store identified by cryptographic hash (`#fn_9a2f`). Human-readable names are mutable metadata labels attached to hashes; renaming can never break a caller or cause merge conflicts.
- **Three orthogonal planes per Pure Brick:**
  1. **Contract Plane (What):** Unambiguous preconditions, postconditions, invariants, and zero-effect guarantee.
  2. **Kernel Plane (How):** A radically tiny (~12-construct), 100%-explicit, value-semantic calculus with zero syntactic sugar—small enough for complete mechanized soundness in Lean 4 and fast SMT (Z3) discharge.
  3. **Speed Plan Plane (How Fast — Phase 2+):** Separately swappable lowering, memory-layout, parallelism, or e-graph rewrite strategies proved behaviorally equivalent to the Kernel Plane (inspired by Halide / Amarasinghe 2026 / Cornell Cedar 2026).
- **How an untrained AI authors it:** Instead of freehand-typing raw files, the agent works through a **self-describing Typed-Hole Construction Protocol** (CLI / MCP). Opening a hole `?h` pushes the exact legal local world into the tool response—expected type, every in-scope binding and field, legal constructors, and the exact SMT proof obligation—allowing partial-acceptance edits where valid outer structure commits and broken sub-nodes collapse to localized holes with full unification traces and concrete counterexamples.

### Macro-Scale: Wired Boxes + Speculative Living Worlds
- **Architecture = Program = Security Policy = Runtime.** A stateful **Box** consists solely of:
  - Durable typed state,
  - A **State Invariant** (a Pure Brick hash `State -> Bool`), and
  - A **Transition Function** (a Pure Brick hash `(State, Event) -> (State, OutEvents)`).
- **Zero ambient authority:** Side effects (HTTP, Disk, Clock, Databases, External APIs, LLM inference calls) cannot exist inside Pure Bricks. They exist strictly as **typed capability cables** plugged into the outer boundary of a **World**.
- **A World is a single immutable Merkle root:**
  ```text
  WorldHash = Hash( Topology(Boxes -> #PureBrickHashes, CapabilityCables), LiveState, EventLogCursor )
  ```
- **Speculative evolution (`fork` → `splice` → `replay` → `diff` → `commit`):**
  1. An agent forks the live World in milliseconds (zero-copy state snapshot + ring buffer of real recorded events).
  2. It constructs a new verified Pure Brick (`#fn_v2`) on the workbench and swaps that single hash pointer on a Box in the shadow World.
  3. The runtime replays recorded real traffic **plus** deterministic fault-injected schedules (dropped messages, timeouts, crashes, reordering) against both the live and shadow Worlds.
  4. The runtime produces a **proof-backed reality diff** (exact output changes on real events, zero invariant violations, capability authority delta, latency/resource delta).
  5. The live World swaps atomically—with instant deterministic rewind.

```text
  [External Boundary: HTTP / Clock / Disk / LLM API / Subprocess]
               │ (explicit capability cables only)
               ▼
  ┌────────────────────────── WORLD (#w_41b0) ──────────────────────────┐
  │                                                                      │
  │  ┌──────────────┐   typed    ┌───────────────────┐   typed  ┌──────┐ │
  │  │ RateLimiter  │──cable───▶ │   EscrowLedger    │──cable─▶ │ Hook │ │
  │  │ step: #a10f  │            │   step: #c83e     │          │ Out  │ │
  │  │ inv:  #b22d  │            │   inv:  #991a     │          └──────┘ │
  │  └──────────────┘            └───────────────────┘                   │
  │        ▲                              ▲                              │
  │        └──── Pure Bricks built & Z3-proved on Magnetic Workbench ────┘
  └──────────────────────────────────────────────────────────────────────┘
        │
        └── fork_world() → swap #c83e to #d901 → replay real events +
            injected faults → behavioral & capability diff → commit_world()
```

---

## 3. Versatility Without Compromise: Two Shells, One Pure Kernel

Human languages struggle to serve both long-lived operational services and high-performance native compute because their surface syntax forces a single memory/execution trade-off. Mirage decouples them cleanly:

- **One Universal Pure Kernel:** Explicit numeric widths + exact `Decimal`, algebraic records/unions, bounded iteration/recursion, zero implicit heap boxing, zero side effects. Equally expressive for protocol parsers, crypto primitives, ledger state machines, and agent guardrails.
- **Shell A — Living World Runtime:** Stateful boxes, capability cables, durable event logs, speculative world forks, fault simulation, atomic swaps (also naturally hosts AI/LLM agent nodes as bounded capability cables).
- **Shell B — Native Compute & Verified Speed Plans:** Ahead-of-time native compilation (`C17` / Cranelift / LLVM) plus swappable, equivalence-proved performance schedules (memory packing, arenas, SIMD, parallelism) that never alter Contract or Kernel semantics.

---

## 4. Open Ideation Parking Lot (Unexplored Territory)

Ideas deliberately still wide open as we continue brainstorming before writing spikes:
- **Multi-projection human views:** What does the *ultimate* human audit interface look like when humans never see code? Interactive "what-if" querying, proof-obligation trees, capability blast-radius maps, live replay timelines?
- **Unambiguity constraints (Djinnlang-style):** Should Mirage enforce or optionally check that contracts are *deterministic/unambiguous* so an AI cannot satisfy a weak spec with unintended edge-case behavior?
- **Executable partial worlds (Hazel-style):** Can a *World* run live even while some Pure Brick holes are still unfilled—pausing cleanly or invoking an agent/oracle only if execution actually reaches an open hole?
- **Proof-carrying cross-agent collaboration:** Can 10 independent AI agents simultaneously build different holes or different Boxes inside the same Merkle graph with *zero* merge conflicts, negotiating interface changes by contract compatibility?
- **Versioned history & semantic Git:** How does a post-text Merkle graph interoperate cleanly with GitHub, PR review, and long-term archival?
- **Native neural/symbolic hybrids:** What happens when a Box is explicitly marked probabilistic (an LLM node with a schema + cost budget + fallback) wired directly into deterministic Z3-proved validator Boxes?
- **Non-human wire representations:** Beyond SSA/ANF, S-expr, and JSON—what truly alien or hyper-structured representations (binary/indexed tables, Datalog/relational graphs, equality-saturation e-graphs as the primary AST!) deserve a shot in the lab?
