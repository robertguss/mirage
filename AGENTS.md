# Working on Mirage

Mirage follows the **Unified Living Application Environment** direction (`0.1.0` shipped → `0.2.0` experimental pre-1.0). Start with [`docs/ROADMAP.md`](docs/ROADMAP.md) for the active phase sequence (`Phase 0` – `Phase 10`) and frozen non-goals ([`docs/archive/horizon.md`](docs/archive/horizon.md)).

Read [`docs/philosophy.md`](docs/philosophy.md) for the agent's perspective and [`docs/vision.md`](docs/vision.md) for how App Memory and the Rust/Z3/CAS kernel fit alongside ordinary databases, HTTP services, and UIs. Use [`docs/glossary.md`](docs/glossary.md) to translate between conceptual terms (`Pure Fn`, `Cell`, `Organism`, `Channel`) and the current Rust code/CLI surface (`brick`, `box`, `world`, `cable`).

**Code and CI are truth.** The 7-crate Rust workspace lives in [`crates/`](crates/) (5 zero-dependency formal kernel crates `mirage-core`/`mirage-ir`/`mirage-lang`/`mirage-z3`/`mirage-world`, plus `mirage-memory` with bundled SQLite WAL/FTS5 and `mirage-cli`, all enforcing `cargo fmt --check`, `cargo clippy -- -D warnings`, zero code comments, and a 70-line function cap via `cargo test --workspace --locked`), with formal checks in [`specs/lean/`](specs/lean/) and [`specs/tla/`](specs/tla/) and completed empirical experiments in [`spikes/`](spikes/). Do not pull frozen horizon work from [`docs/archive/horizon.md`](docs/archive/horizon.md) into active scope unless explicitly asked.

When reporting experiments or verification, distinguish what the Mirage runtime enforced, what the host or test driver supplied, what survived restart or replacement, and what a human decided. Keep those distinctions explicit for the next session.
