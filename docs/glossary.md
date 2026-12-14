# Mirage Domain Glossary

> **Purpose:** Authoritative vocabulary reference for humans, contributors, and AI coding agents working on **Mirage**.  
> **Metaphor Principle:** Mirage unifies familiar programming-language primitives (`Pure Fn`, `Channel`) with biological systems mechanics (`Organism`, `Cell`, `Membrane`, `Scar`) where software behaves as an evolving, continuously selected living system rather than static text files.

---

## 1. Conceptual Vocabulary vs. Live Codebase Surface (`0.1.0`)

During the Phase-0 Empirical Spike Lab (`spikes/01..08`) and the initial `0.1.0` Rust kernel (`crates/mirage-*`), the compiler, CLI, and MCP schemas used hardware/construction identifiers (`brick`, `box`, `cable`, `world`). Conceptual architecture docs use the **Organism** terminology (`Pure Fn`, `Cell`, `Channel`, `Organism`).

**Phase-0 Decision:** Keep the existing `brick` / `box` / `cable` / `world` identifiers in Rust code, CLI flags, and MCP tools through Phases 0–1 so we fix soundness and runtime debt cleanly without churn. Any code-level surface rename is deferred to Phase 2 when the CLI and MCP schemas evolve for Scoped Obligations and Cross-Stack Impact.

Use this translation table whenever moving between conceptual docs and live Rust code:

| Conceptual Term | Live Code / Wire / CLI Surface (`0.1.0`) | Legacy / Codebase Symbols | Where You Will See the Code Name |
| --- | --- | --- | --- |
| **Pure Fn** | `brick` | `Pure Brick`, `Brick`, `brick` | `crates/mirage-lang` lexer/parser, `crates/mirage-ir` (`CanonicalBrick`), `docs/spec/ring0-spec.md`, `.brick` / `.mir` fixtures |
| **Cell** | `box` / `<box_id>` | `Box` | `crates/mirage-cli` (`mirage scope <box>`, `world.json` boxes), `spikes/03..08` |
| **Channel** | *(conceptual; unwired `cable.rs` removed in Phase 1)* | `Capability Cable`, `Cable` | `spikes/03, 07` (`cables.jsonl`), archived Phase-0 design notes |
| **Organism** | `world` / `organism` | `World`, `Living World` | `crates/mirage-world` (`WorldStore`, `OrganismRuntime`, `world.json`, `mirage world ...`) |
| **Property Fuzzer** | `mirage fuzz` | `mirage attack`, `Red-Team Sim` | `crates/mirage-world/src/fuzz.rs`, early Spike 08 drafts and `docs/archive/sacred-cows.md` |

---

## 2. Core Anatomy of a Mirage System

### Organism *(formerly World)*
- **Plain English:** The entire living software application—code, durable database state, event history, external API recordings, security boundaries, and immune memory—bundled as one atomic, content-addressed unit.
- **Technical Mechanics:** Identified by a single cryptographic Merkle root over active `Cell` hashes, schema definitions, persisted state snapshot (`snapshot.json`), deterministic write-ahead log (`wal.jsonl`), recorded boundary `Channels`, and permanent `Scars` (`scars.json`). Because an Organism has zero hidden globals or ambient OS state, there are no separate `dev`, `staging`, and `prod` environments—every candidate change runs against a millisecond **Shadow Clone** of the live Organism.
- **Status:** Locked Core (`Ring 0`).

### Cell *(formerly Box)*
- **Plain English:** An isolated, stateful service or actor inside an Organism (for example, `pricing`, `ledger`, `auth_rbac`, or `audit_queue`).
- **Technical Mechanics:** A Cell encapsulates (1) typed durable state, (2) a state-transition **Pure Fn** `(State, Event) -> (State, OutEvents)` (or stateless request handler `Req -> Resp`), (3) cell-level invariants and optional `@archetype` laws, and (4) explicit **Membrane** and **Channel** declarations. Agents edit one Cell at a time using compiler-pushed local scope without reading the rest of the Organism.
- **Status:** Locked Core (`Ring 0`).

### Pure Fn *(code keyword: `brick`)*
- **Plain English:** A pure, deterministic, total function stored by cryptographic content hash rather than by filename.
- **Technical Mechanics:** Authored on the wire using zero-sugar Rust-subset syntax (`brick name(x: Int) -> Int requires ... ensures ... { ... }`), then lowered into canonical **Alpha-Equivalent Merkle IR**. A Pure Fn has **zero ambient authority** (it cannot open sockets, read wall clocks, touch disk, or mutate globals), carries bounded loop fuel (`for ... with`) so termination is guaranteed, and can only call pure builtins or an acyclic DAG of other Pure Fns by their SHA-256 Merkle hash.
- **Status:** Locked Core (`Ring 0`; live parser uses `brick`, with any rename to `fn` deferred until Phase 2).

### Channel *(formerly Capability Cable / Cable)*
- **Plain English:** An explicit, typed pipe through which a Cell communicates with another Cell or with the outside world (HTTP APIs, LLM providers, clocks, storage).
- **Technical Mechanics:** Side effects never occur inside a Pure Fn; instead, Pure Fns emit typed values over declared Channels at the Organism boundary. External Channels record request/response journals, enabling **zero-network deterministic replay** during shadow cloning, fuzzing, red-teaming, and live state migrations.
- **Status:** Locked Core (`Ring 0`).

---

## 3. Ontological Substrate vs. Epistemic Projections

### Ontological Substrate
- **Plain English:** What the program *actually is* on disk and in memory—independent of how humans or AI models view or edit it.
- **Technical Mechanics:** The content-addressed Merkle graph of canonical typed IR blobs, Cell topologies, durable WAL/state snapshots, Channel journals, formal contracts, and permanent Scars.

### Epistemic Projection ("A Mirage")
- **Plain English:** A temporary, lossless view of part of the Organism rendered for whatever intelligence (AI model or human) is interacting with it right now.
- **Technical Mechanics:** Rather than treating `.rs` or `.py` text files as the source of truth, Mirage projects canonical IR out as `R4-E2` text when a GitHub-pretrained LLM edits a Cell, and can project the exact same graph as human audit views (**Mirage Lenses**) or grammar-constrained IR tokens without changing the underlying Merkle hash.

### `R4-E2` Wire Projection
- **Plain English:** The minimal, zero-sugar, Rust-like expression syntax AI agents use to author Pure Fns with near-zero syntax errors.
- **Technical Mechanics:** Empirically selected in Spike 01 (`24/24` first-shot pass across frontier and compact models, `4.8×` smaller than JSON ASTs). `R4` denotes minimal explicit expression text (no macros, no operator overloading, no implicit coercions, zero whitespace/formatting rules); `E2` denotes **boundary typing** (types required on function parameters and return signatures, while local `let` types are inferred and materialized by the compiler into 100%-explicit `E1` canonical storage).
- **Status:** Locked Core (`Ring 0`).

### Alpha-Equivalent Merkle IR
- **Plain English:** The canonical binary/tree representation of a Pure Fn where human variable names and helper function names are erased before hashing—so renaming variables never changes a function's cryptographic hash.
- **Technical Mechanics:** Local bindings and parameters are replaced by **de Bruijn indices** (`0` = innermost binder), every expression node carries its resolved canonical `Ty`, and calls to helper Pure Fns embed the callee's 32-byte SHA-256 Merkle digest rather than its human name (`H3`, Spike 05).
- **Status:** Locked Core (`Ring 0`).

### Compiler-Pushed Scope (`mirage scope`)
- **Plain English:** Instead of an AI agent grepping a 50-file repository and filling its context window with irrelevant code, the compiler computes and hands the agent *only* the exact types and signatures reachable by one target Cell.
- **Technical Mechanics:** Traverses the transitive closure of `Record` and `Enum` types referenced by a Cell's entry Pure Fn parameters and return type (`Schema::minimal_scope`), cutting schema prompt tokens by `83.8%–89.8%` (Spikes 02 & 08).
- **Status:** Locked Core (`Ring 0`).

### Typed Hole (`?hole`)
- **Plain English:** A named placeholder (`?todo_fee`) placed inside an incomplete expression so the compiler can check the surrounding function and tell the agent the exact expected type and local variables in scope at that spot.
- **Technical Mechanics:** Falsified for greenfield top-down authoring in Spike 02 (`0/24` models used holes voluntarily), and **reframed strictly as a surgical repair and multi-fn migration protocol** (`allow_holes: true`). Hard law: solver timeouts (`Z009`) must *never* shrink valid code into a hole.
- **Status:** Locked Core (`Ring 0`).

---

## 4. Cellular Membranes: Security, Privacy & Resource Physics

### Membrane
- **Plain English:** The compile-time barrier around Pure Fns and Cells that enforces data integrity, PII confidentiality, spending limits, and termination *before* any code is allowed to execute.
- **Technical Mechanics:** Comprises Layer-1 static type/flow rules (`CaMeL`, `Pii<T>`, linear `Budget`, zero ambient capabilities, `Loop Fuel`) paired with Layer-2 Z3 range and spend proofs.

### CaMeL Integrity (`Trusted<T>` vs. `Untrusted<T>`)
- **Plain English:** A type-system firewall that prevents untrusted external inputs or LLM outputs from hijacking privileged control flow, commands, or budgets (compile-time prompt-injection defense, inspired by Google DeepMind's *CaMeL*).
- **Technical Mechanics:** External and probabilistic inputs enter as `Untrusted<T>`. Passing `Untrusted<T>`—or branching on an untrusted condition to control—a `Trusted<T>` output, privileged action, or `budget_spend` fails compilation with `S001_UNTRUSTED_CONTROL` unless explicitly validated through a deterministic sanitizer/endorser (`sanitize_alnum`, `sanitize_int_range`, `validate_alnum`, `validate_int_range`).
- **Status:** Locked Core (`Ring 0`, Spike 04).

### PII Non-Interference (`Pii<T>`)
- **Plain English:** A confidentiality wrapper around sensitive personal data (SSNs, emails, salaries, medical/FERPA fields) guaranteeing at compile time that sensitive values cannot leak into logs, public API responses, or public `if/else` branches.
- **Technical Mechanics:** Enforces information-flow non-interference (`S003_PII_LEAK`). `Pii<T>` cannot be compared or returned as plain `T` without explicit declassification/redaction (`redact_pii`), and `pii_taint` tracking blocks 1-bit implicit leaks through branching conditions.
- **Status:** Locked Core (`Ring 0`, Spike 04 + Gate-0 hardening).

### Linear `Budget` Token
- **Plain English:** A use-once economic resource token representing money, API quota, or LLM token allowance that cannot be duplicated, silently forgotten, or overspent.
- **Technical Mechanics:** Checked via linear type rules: consuming a `Budget` twice fails with `L001_BUDGET_USE_AFTER_MOVE`, forgetting to return or close a `Budget` fails with `L002_BUDGET_LEAKED`, consuming a `Budget` in only one branch of an `if`/`match` fails with `L003_BUDGET_BRANCH_MISMATCH`, and Z3 statically proves total spend stays within `spend_limit` (`Z010_SPEND_LIMIT`).
- **Status:** Locked Core (`Ring 0`, Spike 04).

### Loop Fuel (`for ... with`)
- **Plain English:** A mandatory upper cap on every loop so Pure Fns are mathematically guaranteed to finish in bounded time and can never hang or DoS the Organism.
- **Technical Mechanics:** Mirage bans unbounded `while` loops and unbounded recursion. Iteration uses functional fold loops (`for i in start..end max 256 with acc = init { step }`) capped by `LOOP_FUEL_HARD_MAX` (`1,024`), with `0 <= end - start <= fuel_max` verified both by Z3 (`Z003_LOOP_BOUNDS`) and at runtime.
- **Status:** Locked Core (`Ring 0`, Spike 04).

---

## 5. Verification, Simulation, Red-Teaming & Immune Memory

### 3-Layer Hybrid Verification Split
- **Plain English:** Mirage's division of labor across three fast verification engines so every check runs in milliseconds instead of getting stuck in multi-minute theorem-prover timeouts.
- **Technical Mechanics:**
  1. **Layer 1 (`0 ms` Static Checker):** Types, exhaustiveness, CaMeL taint, PII non-interference, linear `Budget`, and capability isolation.
  2. **Layer 2 (`~15–60 ms` Modular-Contract Z3):** SMT-LIB2 proofs of `i64` overflow (`Z001`), div-by-zero (`Z002`), loop/index bounds (`Z003`/`Z004`), spend ceilings (`Z010`), and `requires`/`ensures` contracts—**never inlining callee bodies**.
  3. **Layer 3 (`~15–50 ms` Shadow Replay, VOPR & Scars):** Multi-cell stateful execution over `List`/`Map`/`Str` state, recorded Channels, permanent Scars, Universal Archetype Laws, and external red-team probes.
- **Status:** Locked Core (`Ring 0`, Spike 05).

### Modular-Contract Z3
- **Plain English:** Verifying each Pure Fn one at a time against the `requires`/`ensures` promises of the functions it calls, rather than pasting every helper function's code together into one giant formula.
- **Technical Mechanics:** Keeps SMT verification time linear (`19–61 ms` across 8-deep call chains in Spike 05), whereas callee inlining hits exponential solver timeouts at depth `>= 4`.

### Loose-Spec Probing (`mirage spec-probe` / `o1 != o2`)
- **Plain English:** An automated Z3 "Edge-Case Interviewer" that reads a deliberately loose translation of a messy English product brief and finds concrete corner cases where the human forgot to specify precedence—*before* any code is written.
- **Technical Mechanics:** Adapted from Harvard *Djinnlang*'s unambiguity formula: queries Z3 for `∃ inputs, o1, o2: spec(inputs, o1) ∧ spec(inputs, o2) ∧ o1 != o2`. Whenever `SAT`, emits concrete witness questions (`inputs`, `output_a` vs. `output_b`) for human/product sign-off.
- **Status:** Locked Core (`Ring 0`, Spikes 02, 06, 08).

### Dual-Translator Union (`--union` & `--signature`)
- **Plain English:** Having two fast, cheap AI models independently translate a messy English brief into Loose-Spec JSON from a shared compiler-emitted starter signature and merging their interpretations so neither model's silent assumptions slip past Z3.
- **Technical Mechanics:** `mirage spec-probe --emit-signature <dir> <box>` flattens candidate schema records, `Int[lo..=hi]` bounds, and enum legends into a canonical starter signature (`--signature <sig.json>`). During `--union`, `merge_loose_specs` allows exact matches and one-sided refinements ($I_A \subseteq I_B$ or $I_B \subseteq I_A$) while rejecting mutually divergent vocabularies with `LS005_VOCAB_MISMATCH` before running `o1 != o2`.
- **Status:** Implemented (`0.1.0`, Spike 08 + Phases 5–6).

### Anti-Gaming Rule Audit (`mirage check --audit-rules`)
- **Plain English:** Mutation testing for specifications—automatically testing whether an AI wrote a lazy, vacuous `ensures true` contract just to appease the compiler.
- **Technical Mechanics:** Synthesizes broken mutants of the Pure Fn (`M_OFF_BY_ONE`, `M_INVERT_BOOL`, `Record`/`Result` field mutations) and runs Z3 against the declared `ensures` clauses; if any mutant survives, compilation fails with `R001_WEAK_SPEC`.
- **Status:** Locked Core (`Ring 0`, Spike 06 + Gate-0 hardening).

### Shadow Clone
- **Plain English:** An instant (`< 1 ms`), isolated in-memory or ephemeral-port copy of the live Organism used to test candidate mutations and unleash lethal red-team attacks without touching real customers or real external APIs.
- **Technical Mechanics:** Clones `snapshot.json` state and binds all external **Channels** to deterministic recorded journals (`0` live outbound network hits). Replaces traditional `dev` and `staging` environments.
- **Status:** Locked Core (`Ring 0` / `Phase 0.5`).

### VOPR (`mirage fuzz`)
- **Plain English:** Deterministic, seeded chaos and property-based simulation (named in homage to TigerBeetle's *Viewstamped Operation Replicator* simulator) that hammers a Shadow Clone with thousands of interleaved requests, retries, duplicates, and HTTP failures in milliseconds.
- **Technical Mechanics:** Runs `N` (default `80`) deterministic `SplitMix64`-seeded event schedules across wired Cells, verifying every World invariant and Universal Archetype Law. Any failure delta-shrinks immediately into a **Scar**.
- **Status:** Locked Core (`Ring 0`, Spikes 05–08).

### Scar (`Counterexample Scar` & `Exploit-Receipt Scar`)
- **Plain English:** A permanent, auto-shrunk `1–6` event "immune antibody" crystallized from any past bug, fuzz failure, live rollback, or external red-team exploit—guaranteeing the Organism can never suffer that regression again, even if every Cell is regenerated from scratch.
- **Technical Mechanics:** Stored append-only in `.mirage/scars.json` and replayed in `< 1 ms` ahead of every future `mirage fuzz` and `mirage commit`. Comes in two forms:
  1. **Invariant Scar:** Minimal event sequence that violated an internal Organism invariant or `@archetype` law.
  2. **Exploit-Receipt Scar:** Minimal event/HTTP sequence paired with a machine-checkable `forbidden_assertion` (e.g., cross-tenant canary appearing in an `HTTP 200` body) captured from an external red-team PoC.
- **Status:** Locked Core (`Ring 0` + `Phase 0.5` extension).

### Per-Tick Causal Trace
- **Plain English:** Step-by-step diagnostic telemetry attached to every Scar and replay failure showing the exact input and output at every Cell along the pipeline—so even small AI models fix cross-service bugs on the first try instead of guessing.
- **Technical Mechanics:** Locked after Spike 03 proved compact models stalled (`0/1`) on bare prose test errors and went `100%` (`3/3`) given shrunk per-tick causal traces.
- **Status:** Locked Core (`Ring 0`).

### Universal Archetype Laws (`@archetype`)
- **Plain English:** Built-in mathematical safety laws attached to common Cell categories so agents don't have to remember to write tests for unspoken distributed-systems and security disasters.
- **Technical Mechanics:**
  - `@archetype(Ledger)`: Conservation of funds/credits across balances and fee/tax/reserve pools, zero negative balances/payouts, and idempotent duplicate transaction retries (`Spikes 06–08`).
  - `@archetype(Queue)`: Hard pending-queue capacity bounds across all priorities, item conservation (`pending + delivered + dead_letter == enqueued`), zero duplicate dead-lettering, and strict retry backoff enforcement (`Spikes 06–08`).
  - `@archetype(TenantIsolated)` *(Phase 0.5 Spike 11)*: **Differential Two-World Non-Interference Replay** (verifying Principal A's output and Tenant B's state stay bit-identical when ungranted Tenant B state is scrambled) + immediate revocation monotonicity.
- **Status:** Historical Spike 06–08 prototype (unwired `archetype.rs` removed in Phase 1 under YAGNI); `@archetype(TenantIsolated)` is frozen in `docs/archive/horizon.md`.

### False Green
- **Plain English:** The central failure mode of conventional AI coding: all unit tests pass (`100%` green CI), the agent confidently ships, and a real security exploit, data loss bug, or wrong spec assumption hits production.
- **Technical Mechanics:** Observed repeatedly in Phase-0 control arms—including frontier `gpt-6.2-sol` writing 10 self-confirming unit tests around a wrong pricing guess (`Spike 06 U1`) and frontier `gemini-4-neon` shipping an `fx -> pricing` multi-currency bug past `30/30` unit tests (`Spike 08 A1`).

### Treude Disposability Collapse / Regeneration Shock
- **Plain English:** When an AI regenerates or rewrites a module from specs and tests, erasing tech debt *also* silently erases undocumented production safeguards learned from past outages (Christoph Treude, `arXiv:2611.04383`, Nov 2026).
- **Technical Mechanics:** Tested explicitly in Phase 0.5 (`Spike 09`) via scheduled **Regeneration Shocks** where core stateful Cells are regenerated cold across evolutionary generations, measuring whether Mirage's permanent `Scars` + recorded `Channels` prevent escaped-exploit spikes relative to `Idiomatic Rust + proptest` (`A0`).

---

## 6. Direction A (Phase 2) Core Concepts

These primitives promote the Day-3 findings (`spikes/reservation-promises/`, `spikes/cafe-handoff/`) into first-class `mirage` CLI and MCP capabilities (see [`docs/ROADMAP.md`](ROADMAP.md)):

### Scoped Obligation (`mirage obligate`)
- **Plain English:** A durable, executable promise attached to a capability—combining a replayable causal event history with who authorized it, why it exists, which slots or tags it covers, and paired positive capability or equivalence checks.
- **Technical Mechanics:** Stored in `.mirage/obligations.json` (`crates/mirage-world/src/obligation.rs`) and executed via stateful trajectory replay (`trajectory.rs`). Carries lifecycle state (`Observed` / `Provisional` / `Authorized` / `Superseded`), required rationale, scope filters, and three executable kinds (`Forbidden`, `Capability`, `PairedEquivalence`). Only `Authorized` obligations block `mirage fuzz` / `mirage commit`, while `Observed`/`Provisional` obligations surface advisory warnings without autoimmunity. Supports schema-typed additive default backfill via `mirage obligate migrate --fill Record.field=json` (`obligation_migrate.rs`).
- **Status:** Implemented (`0.1.0`, Phases 2 & 4).

### Distinguishing History (`mirage diff-histories`)
- **Plain English:** The shortest concrete sequence of user-visible events where the currently active rule and a proposed candidate rule (or two alternative candidate proposals) disagree—surfaced to the human owner whenever intent is underspecified.
- **Technical Mechanics:** Implemented in `crates/mirage-world/src/history_diff.rs` supporting bounded BFS (`--spec`) over `(active_state, candidate_state)` pairs, in-memory two-candidate comparison (`--alt-a` / `--alt-b` for `--slot`), and stateful WAL replay (default, optional `--visible` paths), projecting declared customer-visible fields and emitting ready-to-admit `Provisional` obligation drafts.
- **Status:** Implemented (`0.1.0`, Phases 2 & 4).

### Cross-Stack Consumer Impact (`mirage impact`)
- **Plain English:** Running declarative probes against external views, databases, or services that depend on a Mirage decision rule alongside local Z3 and obligation checks—catching cases where a rule passes every local proof while breaking downstream user experience.
- **Technical Mechanics:** Implemented in `crates/mirage-world/src/impact.rs`, executing local Z3 proofs, Scoped Obligations, watched-file SHA-256 staleness verification (`--record-hashes`), and zero-dep stdlib HTTP + bounded local command consumer probes from `.mirage/impact.json` (or `--manifest`).
- **Status:** Implemented (`0.1.0`, Phase 2).

### Owner-Locked Authority Boundary (`mirage obligate lock-owner`, `review`, `approve`)
- **Plain English:** An opt-in lock separating coding agents from the human owner: agents can propose new behavioral obligations as `Provisional` drafts and migrate existing ones, while owners inspect live causal traces via `mirage obligate review` and authorize batches atomically via `mirage obligate approve`.
- **Technical Mechanics:** Stores a domain-separated SHA-256 hash (`owner_token_hash`, `None` by default for zero ambient friction) in `.mirage/world.json`. When locked, `mirage obligate add|status|approve` rejects unauthenticated `Authorized`/`Superseded` transitions with `W020_OWNER_REQUIRED` (verified in constant time via `--owner-token` / `MIRAGE_OWNER_TOKEN`), and `mirage impact` enforces `pending_owner_approval: true` -> `ship_ready: false` whenever `provisional_count > 0`.
- **Status:** Implemented (`0.1.0`, Phases 5–6).

### Candidate Schema Evolution (`mirage schema`)
- **Plain English:** Staging an updated enum/record schema alongside candidate Pure Fns so a running application can evolve types without wiping its existing obligations, scars, or WAL history.
- **Technical Mechanics:** Stages `candidate_schema_hash` in `WorldStore` (`crates/mirage-world/src/cas.rs`), letting `mirage swap`, `mirage diff-histories`, `mirage fuzz`, and `mirage impact` verify candidate rules against the candidate schema while `commit` promotes it atomically and `rollback`/`rewind` restores the prior schema.
- **Status:** Implemented (`0.1.0`, Phase 3).

---

## 7. Frozen Horizon Concepts (`docs/archive/horizon.md`)

All concepts below **remain frozen after the Phase 3 re-evaluation gate** (see [`docs/archive/horizon.md`](archive/horizon.md) and [`docs/research/phase3-daybreak-report.md`](research/phase3-daybreak-report.md)). They remain documented here solely so readers of older design notes (`docs/goat-architecture.md`, `docs/nucleus.md`, `docs/hypotheses.md`, `docs/archive/sacred-cows.md`) know what they mean:

### Liquid Hole / Liquid Cell *(Frozen Horizon)*
- **Plain English:** An intentional probabilistic AI node (live LLM call) placed inside an Organism to handle novel, messy, or not-yet-automated tasks while strictly caged by CaMeL `Untrusted<T>` and linear `Budget` membranes.
- **Technical Mechanics:** Records `(input, output, cost, latency)` trajectories on real traffic while static membranes guarantee prompt-injected inputs cannot escalate privileges or exceed spend caps (`Spike 10`, `H32`).
- **Status:** Frozen (`docs/archive/horizon.md`).

### Crystallization & Re-Liquefaction *(Frozen Horizon)*
- **Plain English:** Turning repeated, expensive runtime LLM decisions inside a Liquid Cell into `$0`, microsecond, Z3-verified deterministic Pure Fns ("solid reflexes")—and automatically falling back to the Liquid LLM only when unfamiliar out-of-domain inputs or concept drift appear.
- **Technical Mechanics:** Crystallized Pure Fns return a guarded envelope (`Solid(T) | Reliquefy`) backed by Z3 disjointness checks and asynchronous shadow-canary sampling against the Liquid oracle (`Spike 10`, `H6`/`H32`).
- **Status:** Frozen (`docs/archive/horizon.md`).

### E-Class Superposition & Multi-Model Proof Auctions *(Frozen Horizon)*
- **Plain English:** Allowing one logical Pure Fn slot in an Organism to hold *multiple* competing implementations written by different AI models—automatically proving they compute the exact same math as a simple reference version, benchmarking them on real recorded traffic, and hot-swapping the fastest winner live.
- **Technical Mechanics:** Named after equality-saturation equivalence classes (*e-graphs* / Cornell *Cedar*). Candidate Pure Fns submitted by heterogeneous models must pass Z3 equivalence (`o_ref == o_cand`, plus bounded-unroll + exhaustive replay parity for dynamic loops) before competing on deterministic IR fuel and batch replay latency (`Spike 12`, `H5`/`H7`/`H34`).
- **Status:** Frozen (`docs/archive/horizon.md`).

### Additional Parked Horizon Terms
- **Mirage Lens (`H9`):** Compiler-generated human audit views projected directly from the Merkle graph.
- **Dead-End Graveyard (`Cow 9`):** Immutable sidecar metadata recording rejected candidate hashes alongside the counterexample or benchmark failure that killed them.
- **Resumable Merkle Continuation (`H13`):** Freezing a paused multi-day workflow as a content-addressed continuation hash across upgrades.
- **Quarantined Legacy Membrane / Strangler-Fig Cell (`H23`):** Wrapping an untrusted legacy service inside OS sandboxing and typed Channels while shadowing it against synthesized Mirage rules.
- **Single-Graph Choreography & CALM Auto-Distribution (`H16`):** Authoring `@client` / `@edge` / `@server` Cells in one graph using Z3 monotonicity proofs.
- **Autophagic Self-Reforging (`H22`):** Periodically regenerating an entire Organism solely from Contracts + Scars + Channel recordings.
- **Verifiable Execution Receipt (`H24`):** Hash-chained (and optional ZK-attested) cryptographic execution proof for external compliance auditing.
