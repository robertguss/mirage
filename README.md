# Mirage

**Mirage (`0.2.0`, experimental pre-1.0) is a Unified Living Application Environment for polyglot software.**

Keep your existing PostgreSQL/SQLite databases, HTTP services, and UIs. Mirage puts **Living App Memory** (`mirage memory`), a calm iPhone-responsive **Browser Dashboard** (`mirage ui`), and **Polyglot Copy-and-Compare** (`mirage compare`) out front so humans steer running apps through plain-English questions and side-by-side diffs — backed on demand by a formally verified Rust/Z3/Lean/CaMeL decision & obligation kernel underneath.

[Roadmap (Phases 0–10)](docs/ROADMAP.md) · [Philosophy](docs/philosophy.md) · [Vision](docs/vision.md) · [Glossary](docs/glossary.md) · [Frozen Horizon](docs/archive/horizon.md)

---

## Install & Quickstart

Mirage is a single Rust binary (`mirage`) with a zero-dependency 5-crate formal kernel, bundled SQLite App Memory (`mirage memory`), and optional `z3` on `PATH` for formal contract checks (`--z3`, `--audit-rules`, `spec-probe`, `why-not`).

**Homebrew (macOS Apple Silicon & `x86_64` Linux, installs `z3` automatically):**
```sh
brew install robertguss/tap/mirage
mirage --version
```

**Or build from source:**
```sh
cargo build --release --bin mirage --locked
./target/release/mirage --version
```

**Scaffold a verified world in one command (`policy` or `triage`):**
```sh
mirage init --template triage my-desk
mirage impact my-desk
mirage spec-probe --emit-signature my-desk Triage.decide
```

**Or initialize standalone Living App Memory, run side-by-side copy-compare, and open the Browser Dashboard on any repo (no `.mir` or `z3` required):**
```sh
mirage memory init my-app
mirage memory context my-app --focus checkout --compact
mirage compare my-app --corpus requests.jsonl --baseline-url http://127.0.0.1:4000 --candidate-url http://127.0.0.1:4001 --ignore-path request_id --save rewrite_v1
mirage ui my-app
```

**Or inspect an existing dogfood world in this repo:**
```sh
mirage status apps/beacon-desk
mirage impact apps/beacon-desk
mirage help
```

---

## What Works Today (`0.2.0` experimental pre-1.0)

- **7-crate Rust workspace ([`crates/`](crates/) — 5 zero-dependency formal kernel crates + `mirage-memory` + `mirage-cli`):**
  - `mirage-lang`: `R4-E2` lexer/parser/checker (`guard`, `..base` record spread, `Int[LO..=HI]` bounds, `Option<T>`, `Result<T, E>`, bounded `for ... with` loops) plus Layer-1 membranes (`Trusted<T>`/`Untrusted<T>` CaMeL taint with clamping `sanitize_*` and validating `Option<Trusted<T>>` `validate_alnum`/`validate_int_range` sanitizers, `Pii<T>` non-interference, linear `Budget`, zero ambient capabilities).
  - `mirage-ir`: Canonical binary `.mirb`/`.mirs` IR with de Bruijn alpha-equivalent SHA-256 Merkle hashing.
  - `mirage-z3`: Modular-contract Z3 verifier, `o1 != o2` Loose-Spec ambiguity prober (`spec-probe`), MaxSMT counterfactual diagnostics (`why-not`), `frame_proof`, and `rule_audit` (including unwrapped `Trusted<T>` returns).
  - `mirage-memory`: Standalone Living App Memory using Git-tracked append-only `.mirage/facts.jsonl` + disposable local `.mirage/index.sqlite` (bundled `rusqlite`, WAL + FTS5 + recursive graph queries), 6 durable buckets (`entity`, `capability`, `decision`, `promise`, `observation`, `question`) + disposable `impl_link` SHA-256 drift detection, bitemporal `--as-of` queries, read-only `SAVEPOINT` `speculate` blast-radius diffing, and `W020_OWNER_REQUIRED` owner-lock parity.
  - `mirage-world` & `mirage-cli`: Crash-safe content-addressed store, candidate schema evolution (`mirage schema`), Two-Sector `mirage serve` HTTP daemon (`--admin-token` / `MIRAGE_ADMIN_TOKEN`), local calm editorial Browser Dashboard (`mirage ui <dir>`, iPhone-responsive, reading SQLite WAL concurrently), polyglot HTTP/CLI shadow copy-and-compare (`mirage compare` with shape-preserving `--ignore-path` masking, cause bucketing, latency tracking, and `reliquefy` fallback accounting), 32-tool MCP server (27 world/obligation tools + 4 App Memory tools + `mirage_compare`), CLI `--help`/`--version`, VOPR fuzzer, stateful causal trajectory replay, Scoped Obligations (`mirage obligate` + `migrate` + opt-in `lock-owner` + `review` + atomic `approve`), signature-bound `spec-probe --emit-signature`/`--signature`, distinguishing-history escalation (`mirage diff-histories` + `--alt-a`/`--alt-b`), cross-stack consumer impact manifests (`mirage impact`), and `mirage memory` (with `--compact` context, subcommand JSONL help, and append-only Undo).
  - *(Existing code/CLI identifiers currently retain `brick`, `box`, and `world`; see [`docs/glossary.md`](docs/glossary.md) for the exact code-to-concept map.)*
- **Formal artifacts ([`specs/`](specs/)):** Zero-`sorry` `MirageCore` Lean 4 proofs (`2,526` verified theorems, `1,449` decoded call checks across `41/41` builtins, `1,514`-case differential oracle + `120` Z3 contract checks against Rust), `OrganismLifecycle.tla` + crash/recovery/admission TLC models (`6` positive + `17` negative configs + Rust daemon trace validator), and `32` verified Kani harnesses (`12` in `mirage-ir`, `20` in `mirage-world`).
- **Quick local verification (requires Rust toolchain + `z3` on `PATH`):**
  ```sh
  cargo fmt --all -- --check
  cargo clippy --workspace --all-targets --locked -- -D warnings
  cargo test --workspace --locked
  ```

---

## Active Roadmap (Phases 0–10)

[`docs/ROADMAP.md`](docs/ROADMAP.md) is the single source of truth. Waves 3–6 physics/compiler expansion, local RL training, `Path C` absorption, and Rails archaeology remain frozen in [`docs/archive/horizon.md`](docs/archive/horizon.md) following the Phase 3 re-evaluation gate.

1. **Phase 0 — Identity Alignment, Repo Pruning & CI Gate (Complete):** Single-voiced Direction A docs, truthful code vocabulary mapping, green `cargo fmt` + `clippy -D warnings`, and automated `.github/workflows/ci.yml`.
2. **Phase 1 — Close Verification, Soundness & Runtime Debt (Complete):** Zero-`sorry` `specs/lean/` hygiene, `NoUncommittedScarLeak` fix, crash-safe `OrganismRuntime` WAL reload & `excise_event`, `frame_proof` / `rule_audit` / type-directed PII scrubbing fixes, YAGNI dead-code removal, and 32 Kani harnesses.
3. **Phase 2 — Executable Scoped Obligations & Cross-Stack Impact Loop (Complete):** Stateful causal trajectory replay, first-class Scoped Obligations (`mirage obligate`), bounded BFS + stateful WAL distinguishing-history escalation (`mirage diff-histories`), and declarative cross-stack consumer probes (`mirage impact`) in zero-dep Rust CLI & MCP.
4. **Phase 3 — Single Real Dogfood Application (Complete):** Added `mirage schema`, built [`apps/daybreak-coffee/`](apps/daybreak-coffee/) + plain control & black-box oracle ([`apps/daybreak-coffee-eval/`](apps/daybreak-coffee-eval/)), ran a 10-session fresh-agent A/B trial across 5 real changes, and published candid cost/proof findings + horizon verdict in [`docs/research/phase3-daybreak-report.md`](docs/research/phase3-daybreak-report.md).
5. **Phase 4 — DX Hardening & De-Saturated `flash` A/B Trial (Complete):** Added `mirage obligate migrate`, CLI `--help`, and in-memory two-candidate `mirage diff-histories --alt-a/--alt-b`, then ran a 10-session uncoached `flash` A/B trial ([`docs/research/phase4-flash-ab-report.md`](docs/research/phase4-flash-ab-report.md)).
6. **Phase 5 — Owner-Locked Authority Boundary & `flash` Outcome Separation (Complete):** Added multi-input `spec-probe --union` merge, opt-in `mirage obligate lock-owner` (`W020_OWNER_REQUIRED` + `pending_owner_approval` hard ship gate + 24th MCP tool), and achieved Mirage's first clean `flash` outcome separation (**`5/5` vs. `3/5`** Plain Python) in [`docs/research/phase5-separation-report.md`](docs/research/phase5-separation-report.md).
7. **Phase 6 — Owner-Review Ergonomics & Signature-Bound `spec-probe --union` (Complete):** Added compiler-emitted `spec-probe --emit-signature`/`--signature` + `LS005_VOCAB_MISMATCH` divergent-vocabulary guard, live causal-trace `mirage obligate review`, and atomic batch `mirage obligate approve` (27 MCP tools).
8. **Phase 7 — Security, Privacy & Budget `flash` Trial (`Beacon Desk`, Complete):** Built [`apps/beacon-desk/`](apps/beacon-desk/) + [`apps/beacon-desk-eval/`](apps/beacon-desk-eval/) exercising CaMeL, `Pii<T>`, linear `Budget`, and Phase 6 tooling; published candid 8-session A/B + 4-mutation False-Green ablation (`4/4` blocked by Mirage vs. `4/4` `13/13` False Greens on Plain) in [`docs/research/phase7-security-separation-report.md`](docs/research/phase7-security-separation-report.md), then shipped `v0.1.0` + Homebrew tap + `mirage init --template`.
9. **Phase 8 — Living App Memory (`facts.jsonl` + SQLite WAL) & Cold-Agent Experiment (Complete):** Built standalone [`crates/mirage-memory/`](crates/mirage-memory/), `mirage memory` CLI, and 4 MCP tools (31 total), and published the candid cold-agent rewrite A/B report in [`docs/research/phase8-app-memory-experiment.md`](docs/research/phase8-app-memory-experiment.md).
10. **Phase 9 — Human Browser Dashboard (`mirage ui`, Complete):** Built the embedded zero-dependency editorial web UI (`mirage ui <dir>`, desktop + iPhone responsive) reading `.mirage/index.sqlite` WAL concurrently across Overview/Open Questions (Decide + append-only Undo), interactive SVG Data Model & Drift, Decisions & Promises timeline (`as-of` history), and side-by-side `SAVEPOINT` Proposal Review — plus Phase 8 CLI DX fixes (`--compact`, subcommand JSONL `--help`, drift authority metadata).
11. **Phase 10 — Polyglot Copy-and-Compare & AI-First, Code-Later (Complete):** Added `mirage compare` (HTTP, CLI, and `--recorded-baseline` replay with shape-preserving masking, cause bucketing, `reliquefy` accounting, 32nd MCP tool `mirage_compare`, and `mirage ui` comparison review cards) and published the candid 30-ticket Crystallization experiment in [`docs/research/phase10-crystallization-report.md`](docs/research/phase10-crystallization-report.md) (`30/30` hybrid accuracy, `0/30` false-solid errors vs. `6/10` without `reliquefy`, `-73.3%` LLM calls, `66.2 µs` in-process vs. `766 ms` batched LLM).

---

## Empirical Evidence & Experiments

### Phase-0 Spike Lab & Pilot v3 (`Spikes 01–09`)

| Spike | Focus | Key Empirical Result | Report |
| --- | --- | --- | --- |
| **01** | Wire Syntax & Explicitness (`N = 96`) | `R4-E2` passed 12/12 first-shot (1,051 avg bytes vs. 5,053 for JSON E2) | [`spikes/01-wire-and-explicitness/REPORT.md`](spikes/01-wire-and-explicitness/REPORT.md) |
| **02** | Pushed Scope, Holes & Ambiguity (`N = 43`) | Compiler-pushed scope cut context `-83.8%`; falsified greenfield holes; locked `o1 != o2` prober | [`spikes/02-magnetic-holes-and-ambiguity/REPORT.md`](spikes/02-magnetic-holes-and-ambiguity/REPORT.md) |
| **03** | Speculative Shadow Clones & Scars (`N = 16`) | Unit tests gave 6/6 False Greens; 4–5 ms replay + causal Scars blocked 100% | [`spikes/03-speculative-worlds/REPORT.md`](spikes/03-speculative-worlds/REPORT.md) |
| **04** | CaMeL Taint, PII & Linear `Budget` (`N = 16`) | 12/12 cold mastery; 8/8 exploits blocked (7 compile-time) vs. 8/8 unit-test False Greens | [`spikes/04-sovereign-security/REPORT.md`](spikes/04-sovereign-security/REPORT.md) |
| **05** | Collections, Alpha-Merkle & Modular Z3 (`N = 16`) | Linear 19–61 ms modular Z3 (vs. inlining timeout at `N >= 4`); 15 ms 80-seed VOPR | [`spikes/05-collections-modular-vopr/REPORT.md`](spikes/05-collections-modular-vopr/REPORT.md) |
| **06** | Messy Briefs & Anti-Gaming (`N = 8`) | Self-TDD fooled frontier models (2/4); Z3 probing + `@archetype` laws hit 4/4 | [`spikes/06-spec-and-invariant-gaming/REPORT.md`](spikes/06-spec-and-invariant-gaming/REPORT.md) |
| **07** | Live Disk Migration & Channel Replay (`N = 16`) | Local HTTP record → 0-network replay (45 ms) + `< 1 ms` rewind; blocked 6/6 migration disasters | [`spikes/07-live-migration-and-cable-replay/REPORT.md`](spikes/07-live-migration-and-cable-replay/REPORT.md) |
| **08** | 10-Cell Scale, Fuzzer & Loose-Spec (`N = 14`) | At 10 Cells, `-89.8%` scope cut and 4/4 pass; dual-compact union preserved 6/6 ambiguities | [`spikes/08-scale-and-redteam-immune/REPORT.md`](spikes/08-scale-and-redteam-immune/REPORT.md) |
| **09 (Pilot v3)** | Regeneration Shocks (90 changes) | Prior cases recurred in 0/5 committed Mirage shocks vs. 4/6 Rust A0-RT shocks after audit exclusions | [Pilot report](spikes/09-antifragile-organism/results/pilot_v3_calibrated/PILOT_V3_CALIBRATED_NOTES.md) · [Audit](docs/audits/spike-09-pilot-v3-audit.md) |

### Stateful Obligations & Cross-Stack Experiments (Shaped Phases 2–3)

- [Reservation promises (`spikes/reservation-promises/`)](spikes/reservation-promises/README.md): Showed stateless recorded Scars miss regressions when intermediate state changes, motivating causal state-chaining replay, scoped obligations, and paired positive capability witnesses.
- [Daybreak Coffee handoff & impact (`spikes/cafe-handoff/`)](spikes/cafe-handoff/README.md): Replaced a live pickup view over SQLite + Mirage and proved local Z3 proofs can pass while downstream views violate the owner's announcement pause ([`impact.md`](spikes/cafe-handoff/impact.md)).
- [Living image (`spikes/living-image/`)](spikes/living-image/README.md) & [Build scheduler (`spikes/change-contracts/`)](spikes/change-contracts/README.md): Demonstrated multi-step capability preservation and why literal replay fails when external actors respond to candidate choices.
- [Cross-language recipes (`spikes/recipe-realizations/`)](spikes/recipe-realizations/README.md) & [Café knowledge pilot (`spikes/cafe-knowledge/`)](spikes/cafe-knowledge/README.md): Tested how owner decisions and compact task maps transfer intent to fresh, memoryless agents.

---

## Repository Map

| Path | Purpose |
| --- | --- |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | **Single Source of Truth:** Locked macro roadmap (`Phases 0–10`) and baseline ledger |
| [`docs/philosophy.md`](docs/philosophy.md) | Standalone design ethos for an agent taking responsibility for an application |
| [`docs/vision.md`](docs/vision.md) | Persistent environment model, boundaries of current evidence, and handoff |
| [`docs/glossary.md`](docs/glossary.md) | Conceptual vocabulary mapped truthfully to live Rust/CLI identifiers |
| [`docs/spec/ring0-spec.md`](docs/spec/ring0-spec.md) | Ring-0 grammar, Merkle IR, CaMeL/PII/Budget rules, Z3, runtime, and MCP spec |
| [`docs/style.md`](docs/style.md) | Mirage TigerStyle engineering laws (70-line function cap, zero code comments) |
| [`docs/archive/horizon.md`](docs/archive/horizon.md) | Frozen horizon (Waves 3–6, RL, `Path C`, Rails study) parked until Phase 3 |
| [`docs/README.md`](docs/README.md) | Full categorized documentation, audit, and research index |
| [`apps/`](apps/daybreak-coffee/README.md) | Dogfood web apps ([`daybreak-coffee`](apps/daybreak-coffee/README.md), [`beacon-desk`](apps/beacon-desk/README.md)) and A/B evaluation harnesses |
| [`crates/`](crates/) | 7-crate Rust workspace (zero-dep core `mirage-core`, `mirage-ir`, `mirage-lang`, `mirage-z3`, `mirage-world` + `mirage-memory` SQLite WAL + `mirage-cli`) |
| [`specs/`](specs/) | Lean 4 `MirageCore` proofs + differential oracle and TLA+ `OrganismLifecycle` model |
| [`spikes/`](spikes/) | Empirical harnesses, verbatim JSONL telemetry, grades, and experiment reports |

---

## Sibling Projects & License

Mirage sits alongside four sibling projects with distinct scopes—[Mo](https://github.com/robertguss/mo) (living services & BEAM actors), [Dana](https://github.com/robertguss/dana) (columnar data & PII pipelines), [Rain](https://github.com/robertguss/rain) (systems language with MVS & VOPR), and [trusted-ts](https://github.com/robertguss/trusted-ts) (formally verifiable TypeScript sandbox)—without absorbing them.

Dual-licensed under either [Apache License, Version 2.0](LICENSE-APACHE) or [MIT License](LICENSE-MIT), at your option.
