# Mirage Roadmap (Single Source of Truth)

> **Updated:** 2026-12-14 · **Version Bar:** `0.1.0` (early experimental research prototype — pre-1.0)
> **Locked Direction:** **Direction A — Executable Obligation & Decision Kernel for Polyglot Applications**
> **Execution Rule:** This document locks the macro roadmap (`Phase 0` – `Phase 3`). **Each phase receives its own deep-dive `/plan` before implementation.**

---

## 1. Locked Architectural Direction (Direction A)

Mirage fuses the two halves uncovered across its first three days of experiments:

- **Polyglot realism (keep what already works):** PostgreSQL and SQLite can own rows; existing HTTP servers and HTML/JS/Go/Python views can serve traffic. Mirage does not try to replace the entire web stack before proving its core value.
- **Executable teeth (do not retreat to Markdown-only advice):** Mirage owns the formally checked decision rules (`crates/mirage-*` + Z3 + content-addressed CAS), **scoped stateful obligations**, and **cross-stack change-impact verification** that connect human intent to running software.

### Core Architectural Decisions
1. **One center of gravity — the Change Proposal & Impact Loop:** A fresh agent inspects the active rules, obligations, and declared consumers touching a capability; proposes a candidate change; runs Layer-1 membranes, Z3, stateful causal obligation replay, and consumer probes; surfaces the smallest distinguishing history whenever intent is underspecified; and records the owner's decision as executable memory.
2. **Upgrade Scars into Executable, Scoped Obligations:** Stateless fixed-input Scars pass broken replacements when intermediate state changes (`spikes/reservation-promises`) and cause autoimmunity when policy legitimately evolves (`B2.2`). Mirage obligations must support **stateful causal replay** (recomputing state through the candidate), carry **authority & lifecycle metadata** (`Observed` / `Provisional` / `Authorized` / `Superseded` + effective scope + rationale), and pair negative regression checks with **positive capability witnesses**.
3. **Cross-boundary visibility:** Local Z3 proofs can pass while downstream views violate the owner's intent (`spikes/cafe-handoff/impact.md`). Mirage must check declared external consumers alongside local rule contracts.
4. **Code and CI are truth:** Every formal claim (`Lean 4`, `TLA+`, `Kani`, `Z3`) and CLI/daemon guarantee must match live code and pass automated CI gates. No unverified checkmarks.

### Explicit Non-Goals (Frozen in [`docs/archive/horizon.md`](archive/horizon.md))
To eliminate scope sprawl, the following remain **frozen after the Phase 3 re-evaluation gate** ([`docs/research/phase3-daybreak-report.md`](research/phase3-daybreak-report.md)):
- Waves 3–6 physics/compiler expansion (`Noether` conserved types, `Perceus` native/Wasm compilation, `DDEC`, `CompCRC` Liquid Holes, `E-Class` auctions, full `k = 5` red-team campaign).
- `Path C` absorption of sibling languages (`Mo`, `Dana`, `Rain`, `trusted-ts`).
- Colab GRPO local model training (`H45`–`H46`) and multi-syntax wire shootouts (`H35`).
- Rails framework archaeology, standalone Markdown-only distribution trials, and new hypothesis creation (`H54+`).

---

## 2. Active Phased Roadmap (`Phase 0` – `Phase 3`)

Each phase below is locked at the macro level and will be broken into a dedicated `/plan` before execution.

### Phase 0 — Identity Alignment, Repo Pruning & CI Gate
*Eliminate split-brain docs, unify repo entrypoints around Direction A, and put automated verification on every commit.*
- [x] **Unify repo entrypoints:** Aligned `README.md`, `AGENTS.md`, `docs/vision.md`, and `docs/README.md` to Direction A (preserving `docs/philosophy.md` and moving frozen horizon scope into `docs/archive/horizon.md`).
- [x] **Reconcile vocabulary & surface:** Locked Option 1 in `docs/glossary.md` — keep live `brick`/`box`/`world`/`cable` code/CLI identifiers through Phases 0–1 (avoiding churn during soundness cleanup) and map them truthfully to conceptual Organism terminology, deferring any surface rename until Phase 2 reshapes CLI/MCP schemas.
- [x] **Green formatting & lint baseline:** Resolved all `cargo fmt --all -- --check` diffs, all 55 `cargo clippy --workspace --all-targets --locked -- -D warnings` issues, and kept all 39 Rust tests (including `test_tigerstyle_zero_comments_and_70_line_cap`) passing.
- [x] **Automated CI (`.github/workflows/ci.yml`):** Added GitHub Actions CI installing `z3` and `elan` to run `cargo fmt --check`, `cargo clippy -- -D warnings`, `cargo test --workspace --locked`, `mirage-host` check, `specs/lean/check.sh`, Python harness unit tests, and relative markdown link verification on every push/PR.

### Phase 1 — Close Verification, Soundness & Runtime Debt (`crates/` & `specs/`)
*Fix every known mismatch between formal models, docs, and live Rust code before adding new primitives.*
- [x] **Lean 4 soundness hygiene (`specs/lean/`):** Completed [`MirageCore/Soundness.lean`](../specs/lean/MirageCore/Soundness.lean) + 20+ modular proof files with zero `sorry`, dynamic module-coverage & axiom audit ([`Audit.lean`](../specs/lean/Audit.lean), 2,484 theorems verified), Rust↔Lean decoded call verification ([`CheckCalls.lean`](../specs/lean/CheckCalls.lean)), and 1,454-case Z3 differential oracle in [`specs/lean/check.sh`](../specs/lean/check.sh).
- [x] **Fix live TLA+ violation (`NoUncommittedScarLeak`):** Separated draft-candidate Scars into `.mirage/draft_scars.json` in [`crates/mirage-world/src/cas.rs`](../crates/mirage-world/src/cas.rs) and [`crates/mirage-cli/src/commands.rs`](../crates/mirage-cli/src/commands.rs) (`cmd_world_fuzz`), clearing drafts on rollback/rewind and promoting atomically inside crash-safe `checkpoint.rs` commits.
- [x] **Harden `OrganismRuntime` & `mirage serve` (`crates/mirage-world/src/organism.rs`, `crates/mirage-cli/src/serve.rs`):**
  - Added crash-safe commit/rewind recovery ([`checkpoint.rs`](../crates/mirage-world/src/checkpoint.rs), `CrashConsistency.tla`, `Recovery.tla`) and reloaded `runtime_wal.jsonl`, `runtime_base_snapshot.json`, and `next_seq` cleanly on `OrganismRuntime::open` restart.
  - Replaced hardcoded arg-0 excision with explicit `StateInput` dependency bindings ([`organism/dependencies.rs`](../crates/mirage-world/src/organism/dependencies.rs)), atomic Scar admission (`admit_locked` + `Admission.tla`), post-excise `runtime_wal.jsonl` persistence, and TLC trace validation across restarts.
  - Cleared/persisted `runtime_wal.jsonl` cleanly across commit/rewind/reset checkpoints and enforced `--admin-token` / `MIRAGE_ADMIN_TOKEN` (`X-Mirage-Admin-Token`) for non-loopback binds on `/api/_mirage/*`.
- [x] **Close Z3 & privacy-scrubbing defects:**
  - Fixed [`crates/mirage-z3/src/frame_proof.rs`](../crates/mirage-z3/src/frame_proof.rs) (`SmtVal::Seq` returns `UNSUPPORTED_OPAQUE`; `compare_domains` verifies precondition equivalence via `(xor old new)` and checks both bricks' obligations).
  - Fixed [`crates/mirage-z3/src/rule_audit.rs`](../crates/mirage-z3/src/rule_audit.rs) with overflow-safe `M_OFF_BY_ONE` mutation and contract-only kill classification (blocking `Z001_INT_OVERFLOW` false-kills on vacuous `ensures true`).
  - Fixed [`crates/mirage-world/src/reality.rs`](../crates/mirage-world/src/reality.rs) `clone --scrub-pii` to be type-directed across schema `Ty` and `field_bounds` (preserving `Pii<Int>`, bounded ints, `Pii<Bool>`, and replayable WAL args).
- [x] **YAGNI wiring audit & honest Kani scope:** Deleted unwired `archetype.rs` and `cable.rs` dead modules + unused `WorldManifest.archetypes` field (zero vestigial traces), and expanded Kani proofs to 32 verified harnesses (`12` in `mirage-ir`, `20` in `mirage-world`) covering bounded `IrExpr`/schema roundtrips, decoded brick calls, and excision dependency completeness.

### Phase 2 — Executable Scoped Obligations & Cross-Stack Impact Loop
*Promote Day 3's core discoveries out of one-off Python scripts and into first-class `mirage` CLI + MCP primitives.*
- [x] **Stateful causal replay in `mirage-world`:** Added [`crates/mirage-world/src/trajectory.rs`](../crates/mirage-world/src/trajectory.rs) and upgraded [`fuzz.rs`](../crates/mirage-world/src/fuzz.rs) / [`commands.rs`](../crates/mirage-cli/src/commands.rs) Scar replay to thread candidate-produced state across multi-step event sequences (closing the `reservation-promises` fixed-input blind spot while remaining backward-compatible with legacy Scars).
- [x] **First-class Scoped Obligations:** Added [`crates/mirage-world/src/obligation.rs`](../crates/mirage-world/src/obligation.rs), `.mirage/obligations.json` persistence + `fuzz_passed_obligations` commit gating in [`cas.rs`](../crates/mirage-world/src/cas.rs), `mirage obligate add|list|status|verify` CLI subcommands, and `mirage_obligate_*` MCP tools supporting lifecycle status (`Observed` / `Provisional` / `Authorized` / `Superseded`), required rationale, scope filters, and `Forbidden`, `Capability`, and `PairedEquivalence` checks (closing the `B2.2` blanket-refusal and autoimmunity gaps).
- [x] **Distinguishing-history escalation:** Added [`crates/mirage-world/src/history_diff.rs`](../crates/mirage-world/src/history_diff.rs), `mirage diff-histories` CLI (`--spec` bounded BFS + default stateful WAL replay with optional `--visible` field projection), and `mirage_diff_histories` MCP tool emitting minimal visible witnesses plus ready-to-admit `Provisional` obligation drafts.
- [x] **Generic Cross-Stack Consumer Impact (`mirage impact` / MCP):** Added [`crates/mirage-world/src/impact.rs`](../crates/mirage-world/src/impact.rs), `mirage impact` CLI (`--manifest`, `--record-hashes`, `--no-z3`), and `mirage_impact` MCP tool executing local Z3, Scoped Obligations, watched-file SHA-256 staleness checks, and zero-dep stdlib HTTP + bounded local command consumer probes to report unified verdicts (*"Z3 green, obligations green, N downstream consumers violate proposal"*).

### Phase 3 — Single Real Dogfood Application (End-to-End Proof)
*Replace toy grids and scripted reading pilots with one real evolving polyglot application.*
- [x] **Build & evolve one real app through 5 requirement/policy changes:** Added crash-safe `mirage schema` evolution (`crates/mirage-world`, `mirage-cli`, 22nd MCP tool), built [`apps/daybreak-coffee/`](../apps/daybreak-coffee/) (SQLite + Python stdlib HTTP + HTML/JS views + `mirage serve` + obligations + live DOM consumer probes) alongside a clean plain twin and black-box oracle in [`apps/daybreak-coffee-eval/`](../apps/daybreak-coffee-eval/), and evolved both through 5 real changes (`C1`–`C5`: recall, pause, modifiers + staff-only allergy PII, max-1 recall revision, cold decision/board rewrite) across 10 isolated fresh-agent sessions.
- [x] **Zero hidden Python harness magic:** Every Z3 check (`65` obligations across `10` refactored bricks), schema evolution, obligation replay (`20` authorized + `16` superseded), distinguishing history (`140`-transition exhaustive BFS equivalence in `C5`), and cross-stack consumer impact verdict came directly from the compiled `mirage` binary.
- [x] **Falsifiable evaluation bar:** Scored both arms identically with [`apps/daybreak-coffee-eval/oracle.py`](../apps/daybreak-coffee-eval/oracle.py) and published candid results in [`docs/research/phase3-daybreak-report.md`](research/phase3-daybreak-report.md) & [`phase3_ab_summary.json`](../apps/daybreak-coffee-eval/results/phase3_ab_summary.json) (5/5 oracle parity & 2/2 pre-ship escalations on a frontier model; Mirage delivered exhaustive equivalence proofs and explicit obligation supersession audits at `+51%` active time, `+73%` steps, and `2.77×` governance footprint—exposing record-evolution obligation migration and polyglot `Pii<T>` boundaries as the top real bottlenecks).
- [x] **Re-evaluation gate:** Reviewed [`docs/archive/horizon.md`](archive/horizon.md) against Phase 3 data and ruled **KEEP FROZEN** — none of Waves 3–6, native/Wasm compilation, Colab RL, or `Path C` absorption earned their complexity ahead of obligation schema-migration ergonomics, CLI DX, and harder/smaller-model evaluations.

### Phase 4 — DX Hardening & De-Saturated `flash` A/B Separation Test
*Remove the self-inflicted UX tax exposed in Phase 3 and re-test Mirage vs. Plain Python on a compact model (`flash`) with uncoached briefs.*
- [x] **Schema-typed obligation migration (`mirage obligate migrate`):** Added [`crates/mirage-world/src/obligation_migrate.rs`](../crates/mirage-world/src/obligation_migrate.rs), `WorldStore::migrate_obligations`, CLI `mirage obligate migrate <dir> --fill Record.field=json [--dry-run]`, and 23rd MCP tool `mirage_obligate_migrate` — strictly validating fills against the candidate schema, never overwriting existing fields or weakening assertions, and immediately re-verifying all obligations.
- [x] **CLI `--help` & two-candidate `diff-histories`:** Added [`crates/mirage-cli/src/help.rs`](../crates/mirage-cli/src/help.rs) (`--help`, `-h`, `help`, subcommand help) and in-memory `--alt-a`/`--alt-b` (`alt_a_source`/`alt_b_source` on MCP) in [`history_diff.rs`](../crates/mirage-world/src/history_diff.rs).
- [x] **De-saturated 10-session `flash` A/B trial:** Published candid findings in [`docs/research/phase4-flash-ab-report.md`](research/phase4-flash-ab-report.md) & [`phase4_flash_ab_summary.json`](../apps/daybreak-coffee-eval/results/phase4_flash_ab_summary.json): `--help` eliminated `CLI001_USAGE` errors (`0`), `migrate` cut `C4`'s relative time ratio (`2.07× -> 1.61×`) and shrunk `obligations.json` by `-58%`, while uncoached `flash` still missed `C1` identically on both arms — proving that **enforced dual-translator `spec-probe --union` and separating agent `Provisional` drafts from human `Authorized` sign-off** are the true next leverage points (keeping [`docs/archive/horizon.md`](archive/horizon.md) frozen).

### Phase 5 — Owner-Locked Authority Boundary & `flash` Outcome Separation
*Enforce structural separation between agent-authored `Provisional` drafts and owner-signed `Authorized` obligations, fix multi-input `spec-probe --union` merging, and run a make-or-break `flash` outcome-separation trial.*
- [x] **Multi-input `mirage spec-probe --union` merge (`crates/mirage-z3/src/loose_spec.rs`):** Merged distinct input declarations and preconditions across `spec_a` and `spec_b` (rejecting conflicting input types with `LS003_INPUTS`).
- [x] **Opt-in Owner/Agent Authority Boundary (`mirage-world`, `mirage-cli`, MCP tool #24):** Added `WorldManifest.owner_token_hash` (domain-separated SHA-256, constant-time check, `None` by default for zero ambient friction), `mirage obligate lock-owner` + `mirage_obligate_lock_owner` (24th MCP tool), `W020_OWNER_REQUIRED` enforcement blocking agent self-authorization, and a hard `pending_owner_approval: true -> ship_ready: false` gate on `mirage impact`.
- [x] **Make-or-break `flash` separation trial:** Published candid results in [`docs/research/phase5-separation-report.md`](research/phase5-separation-report.md) & [`phase5_flash_separation_summary.json`](../apps/daybreak-coffee-eval/results/phase5_flash_separation_summary.json): achieved Mirage's first clean outcome separation on `flash` (**`5/5` oracle suites passing** vs. Phase 4's `3/5` Plain/Mirage tie) after `owner-lock` caught `P5M1`'s silent back-of-the-line recall guess before commit while imposing `0` owner interruptions on `C3` and `C5`, and documented `spec-probe --union`'s exact empirical boundaries (`C2`/`C3` true positives, `C1` hidden-variable miss, `C4` vocabulary-mismatch false alarm). Keeps [`docs/archive/horizon.md`](archive/horizon.md) frozen.

### Phase 6 — Owner-Review Ergonomics & Signature-Bound `spec-probe --union`
*Close the two exact technical rough edges exposed live during Phase 5 before testing Mirage's Layer-1 security membranes in Phase 7.*
- [x] **Vocabulary-checked & signature-bound `mirage spec-probe` (`mirage-z3`, `mirage-world`, `mirage-cli`, MCP #27):** Added `LS005_VOCAB_MISMATCH` guard rejecting mutually divergent input vocabularies during `--union` while preserving valid one-sided refinements (`C1` `+first_key`, `C3` `+is_null_modifiers`), plus compiler-emitted starter signatures (`mirage spec-probe --emit-signature <dir> <box>` / `mirage_spec_probe_signature`) and `--signature <sig.json>` (`signature_json` on MCP) injecting canonical enum legends and `Int[lo..=hi]` bounds.
- [x] **Owner review packet & atomic batch approval (`mirage-world`, `mirage-cli`, MCP #25–#26):** Added `mirage obligate review <dir>` (`mirage_obligate_review`) returning compact pending `Provisional` review packets with live step-by-step causal traces, and `mirage obligate approve <dir> (--all-provisional | --id ...)` (`mirage_obligate_approve`) atomically authorizing pending drafts in one owner-authenticated write (`W020_OWNER_REQUIRED`). Keeps [`docs/archive/horizon.md`](archive/horizon.md) frozen.

---

## 3. Completed Baseline & Research Ledger

What already exists in the repository as our verified starting baseline (see [`docs/research/what-mirage-can-prove.md`](research/what-mirage-can-prove.md) and [`docs/research/change-contracts.md`](research/change-contracts.md) for audited boundaries):

### Language, Runtime & Formal Baseline (Dec 10–12)
- [x] **Phase-0 Spike Lab (`Spikes 01–08`):** Locked `R4-E2` wire projection (falsifying alien syntax and greenfield holes), compiler-pushed minimal scope (`-83.8%` to `-89.8%`), CaMeL/PII/linear `Budget` membranes, modular Z3, randomized VOPR, and `o1 != o2` Loose-Spec probing ([`docs/nucleus.md`](nucleus.md)).
- [x] **Core 6-Crate Zero-Dep Rust Workspace (`crates/mirage-*`):** Lexer/parser/checker (`guard`, `..base` spread, `Int[LO..=HI]`, `Option<T>`), canonical binary `.mirb`/`.mirs` CAS with de Bruijn alpha-equivalence, modular Z3 verifier + `spec-probe` + `why-not` + `frame_proof`, `mirage serve` Two-Sector daemon, and 15-tool MCP server (`Ring 0` + Wave 1B/2). *(Known debt tracked in Phase 1.)*
- [x] **Spike 09 Pilot v3 + Wave 1B `k = 1` Check & Spike 11 RBAC Prototype:** Demonstrated permanent Scars preventing Treude Regeneration Shock regressions (`0` vs. `13` de-confounded on `A0-RT`) and CaMeL preventing live SSRF (`0/30`), plus non-financial RBAC gateway checks ([`docs/audits/spike-09-pilot-v3-audit.md`](audits/spike-09-pilot-v3-audit.md), [`spikes/11-multitenant-rbac-gateway/`](../spikes/11-multitenant-rbac-gateway/)).
- [x] **Initial Formal Artifacts (`specs/tla/`, `specs/lean/`):** `OrganismLifecycle.tla` (caught live `cas.rs` stale-Scar race; 3 positive + 8 negative configs + trace validator) and `MirageCore` Lean 4 core (18 theorems in `Theorems.lean`, caught 2 live `checker.rs` CaMeL bugs, 1,000-case differential oracle). *(Unfinished `Soundness.lean` and TLA+-to-CLI drift tracked in Phase 1.)*

### Learning from experience
Completed small experiments (Dec 12–13) that established the requirements for Phase 2 and Phase 3:
- [x] **Build scheduler (`spikes/change-contracts/`):** Showed a future-capability violation (`Fresh → Retry → Fresh`) invisible to single-step diffs and fixed `loose_spec.rs` realizability checking.
- [x] **Living image (`spikes/living-image/`):** Showed literal replay erases permitted alternatives and reverses policy rankings when an external supplier responds to candidate choices.
- [x] **Reservation promises (`B`, `B1`, `B2`, `B2.1`, `B2.2` — [`spikes/reservation-promises/`](../spikes/reservation-promises/README.md)):** Proved fixed-input recorded Scars miss regressions when intermediate state changes, showed causal state-chaining replay catches them, and exposed the need for paired positive capability witnesses + scoped lifecycle authority across sales pauses and rewrites.
- [x] **Cross-language recipes (`C1`, `C1.1` — [`spikes/recipe-realizations/`](../spikes/recipe-realizations/README.md)):** Proved identical V1 implementations across Python/JS/Go can share a hidden wrong assumption, and that a **written owner decision + rationale** transfers the intended distinction better than examples alone.
- [x] **Daybreak Coffee handoff & impact (`D1`, `D1.1` — [`spikes/cafe-handoff/`](../spikes/cafe-handoff/README.md)):** Proved SQLite + HTTP suffice for ordinary view replacement while exposing the cross-stack gap: a Mirage rule passed 6/6 Z3 checks while two replacement HTML boards still broke the owner's announcement pause.
- [x] **Café knowledge reader pilot (`E1`, `E2`, `E2.1` — [`spikes/cafe-knowledge/`](../spikes/cafe-knowledge/README.md)):** Tested narrative, linked Markdown, and compact task maps across 16 fresh reader sessions, showing maps trim irrelevant context while requiring fallback search when routes are omitted.

*(Paused/deferred research proposals — `D3`, `E3`–`E5`, `F1`, `B2.3`, `B3`, `H50`–`H53`, Rails archaeology, and standalone philosophy trials — are preserved in [`docs/archive/horizon.md`](archive/horizon.md).)*
