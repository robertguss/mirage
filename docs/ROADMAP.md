# Mirage Roadmap (Single Source of Truth)

> **Last Updated:** 2026-12-11  
> **Current State:** **Phase 0 (`8/8` Spikes) ✅ · Gate 0 Soundness ✅ · Gate 1 Red-Team Arsenal ✅ · Spike 09 Pilot v3 (`k = 1`) ✅ · Step 2 / Wave 1 Core Ergonomics ✅**  
> **Active Next Step:** Finish Wave 1 decision (`hole!(name)` + postfix `?`) and review Pillars 1–5 of [`docs/goat-architecture.md`](goat-architecture.md), then execute **Wave 2 (Direct Reality Programming & Unified Living Organism Runtime)** before spending OpenRouter budget on **Wave 5 (`k = 5` Milestone Red-Team Gate across Spikes `09–12`)**.

This roadmap consolidates the earlier Phase-0.5 protocol ([`phase-0.5-lab-plan.md`](phase-0.5-lab-plan.md)), our 4-step post-Pilot-v3 sequence, the completed Step 2 blueprint ([`archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md`](archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md)), and the 5-wave architecture manifesto ([`goat-architecture.md`](goat-architecture.md)).

---

## 1. Completed Milestones Ledger

| Milestone | Scope & Key Proof | Commit / Artifact |
| --- | --- | --- |
| **Phase-0 Spike Lab (`Spikes 01–08`)** | `225` blind multi-model runs + `45` ablations locking `R4-E2` wire surface → alpha-equivalent de Bruijn Merkle IR, `-83.8%` to `-89.8%` compiler-pushed scope, surgical holes, CaMeL/PII/linear `Budget` membranes, modular Z3 (`19–61 ms`), 80-seed VOPR, real HTTP Channel replay (`45 ms`), `< 1 ms` rewind, and 10-Cell scale. | [`docs/nucleus.md`](nucleus.md), [`spikes/01..08`](../spikes/) |
| **Gate 0 — Soundness Hardening** | Closed all P0/P1 Z3, CaMeL, PII, Rule-Auditor, Channel-replay, and `i64::MIN` defects in `crates/mirage-*` (`16/16` `gate0_soundness` + `8/8` `ring0_integration` tests, strict TigerStyle). | [`docs/archive/plans/phase1-remediation-plan.md`](archive/plans/phase1-remediation-plan.md), `crates/mirage-*` |
| **Gate 1 — Independent Red-Team Arsenal** | Installed and proved live end-to-end execution of OpenRouter `deepseek/deepseek-v4.1-flash-1017`, `Promptfoo`, and Docker `Strix 1.8.0` under strict builder/attacker separation. | [`docs/audits/gate1-redteam-smoke-report.md`](audits/gate1-redteam-smoke-report.md) |
| **Spike 09 Pilot v3 (`k = 1`, Calibrated)** | `90` longitudinal mutations + `22` live Docker `Strix 1.8.0` scans (`$6.44` OpenRouter spend, `0` timeouts, `0` cyber-policy refusals). Proved **Bet #1**: **`0` Mirage vs. `13` de-confounded (`24` raw) `A0-RT` Treude Shock regressions**, plus **`0/30` CaMeL SSRF/PII/Budget escapes** vs. live Rust subdomain SSRF (`scar_51fffc7e0f9f`) + `v15` Shock regression. Exposed `R4-E2` surface friction on frontier models (`M \| neon` `3.6×` slower than `A0`). | `c8f2835`, [`PILOT_V3_CALIBRATED_NOTES.md`](../spikes/09-antifragile-organism/results/pilot_v3_calibrated/PILOT_V3_CALIBRATED_NOTES.md), [`docs/audits/spike-09-pilot-v3-audit.md`](audits/spike-09-pilot-v3-audit.md) |
| **Spike 09 Harness Hygiene (6 Surgical Fixes)** | Removed undocumented `"idempotent_replay"` magic string, eliminated the `255000` deposit-threshold toxic Scar trap, added `Vault.owner_id`, added `A0-RT` `pending_scars` recheck, rolled back uncommitted draft-only Scars, and version-scoped `Strix` prompts (`selftest_v3.py` `14/14` pass). | `bb15ea0c1f`, [`docs/archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md`](archive/plans/step2-ergonomics-and-spike09-hygiene-plan.md) |
| **Step 2 / Wave 1 Core — Language & Compiler Ergonomics** | Shipped flat `guard (cond) else { ... };` (iterative chaining, bit-identical Merkle hashes), leading/trailing `Record { ..base, f: v }` spread (`L002` Budget non-overwrite), schema `Int[LO..=HI]` bounds (`Z023_FIELD_RANGE` + `E011_FIELD_RANGE` + VOPR sampling), `int_min`/`int_max`/`int_clamp`/`str_starts_with`/`str_ends_with`, span-pinpointed Z3 obligations, sound batched Z3 fast-path (`397 ms` median across all 4 `ref_mirage_v15` cells), and actionable `ExploitReceipt` Scar diffs. Ported `ref_mirage_v15` from `460 -> 366 LOC` (`26.4%` shorter than `a0-rust-template`'s `497 LOC`). | `2ceb4ad464`, [`docs/spec/ring0-spec.md`](spec/ring0-spec.md) |

---

## 2. Active Execution Roadmap (Waves 1–5)

We intentionally defer spending `~$35` on the full `k = 5` OpenRouter red-team campaign until **Wave 5** so we benchmark an ergonomically mature language and unified living-organism runtime **once**.

### Wave 1 — Language & Compiler Ergonomics (`~90%` Complete, `$0` LLM Spend)
- [x] Flat early guard clauses (`guard ... else { ... };`, `EXPR_DEPTH_MAX = 128`, iterative chaining) — `2ceb4ad464`
- [x] Functional record-update spread (`Record { ..base, f: v }` & `{ f: v, ..base }`) with `L002` linear Budget safety — `2ceb4ad464`
- [x] Schema field bounds `Int[LO..=HI]` (`Z023_FIELD_RANGE`, `E011_FIELD_RANGE`, VOPR generation) + `int_min`/`int_max`/`int_clamp`/`str_starts_with`/`str_ends_with` — `2ceb4ad464`
- [x] Span-pinpointed Z3 obligations (`failed_span`, batched solver `< 500 ms`) & actionable Scar failure diffs — `2ceb4ad464`
- [ ] **Remaining Wave 1 polish (pending Pillar 1 sign-off in [`goat-architecture.md`](goat-architecture.md)):** De-collide typed holes from Rust postfix `?` (`?hole` → `hole!(name)`) and add postfix `expr?` `Result` propagation; align surface keyword `brick` → `fn` when ready.

### Wave 2 — Direct Reality Programming & Unified Living Organism Runtime (`$0` LLM Spend)
*Reconciles our earlier "Step 3: Real Living Organism Runtime" with GOAT Pillar 2.*
- [ ] **Unified Organism Daemon (`crates/mirage-world` + `crates/mirage-cli`):** Promote the durable HTTP/CAS/WAL/hot-swap/`< 1 ms` rewind runtime proven in `spikes/09-antifragile-organism/mirage-host` into the core `mirage` binary so real apps run directly on `mirage` without spike-specific hosts.
- [ ] **Counterfactual Debugging (`mirage why` & `mirage why-not`):** Add deterministic trace explanation (`mirage why <event_id>`) and Weighted MaxSMT counterfactual solving (`mirage why-not <event_id> "<desired_predicate>"`) to `mirage-z3`.
- [ ] **Reality Blast-Radius Receipts (`mirage diff-reality`):** Replay recorded production `wal.jsonl` + `cables.jsonl` (`0` live network hits, targeting `50k` events in `< 100 ms`) to show exact changed vs. unchanged historical outcomes before commit.
- [ ] **Zero-Mock Production Clones (`mirage clone prod --scrub-pii`):** Type-directed homomorphic scrubbing of `Pii<T>` fields across `snapshot.json`, `wal.jsonl`, and `cables.jsonl` preserving Z3/equality classes.

### Wave 3 — Thermodynamic Two-Sector State & Generalized Symbolic Scars (`$0` LLM Spend)
*Implements GOAT Pillars 3B & 3E to close Gaps 1–3 from [`research/architectural-gaps-and-deep-dive-agenda.md`](research/architectural-gaps-and-deep-dive-agenda.md).*
- [ ] **Two-Sector State Separation:** Split `mirage-world` into (1) Reversible $\mathbb{Z}$-set persistent HAMT business state (eliminating $O(N)$ collection clones and enabling $O(1)$ shadow forks) and (2) an inflationary, forward-only **Entropy/Revocation Ledger** (credential revocations, spent quotas, and Scars can never be retracted by rewind).
- [ ] **Causal Tweezers (`mirage excise <event_id>`):** Undo only the future causal light cone of a bad transaction (leaving independent honest transactions untouched) and attach Thermodynamic Effect Grades (`PureRead`, `Idempotent`, `Compensatable`, `Irreversible`) to external Channels.
- [ ] **Danger-Gated Symbolic Antibodies:** Upgrade `scars.json` admission with Matzinger algebraic danger witnesses (`0%` autoimmunity), Metamorphic Relations (e.g., split-transfer fee subadditivity), and ICE/LimICE symbolic Scar lifting + post-patch sibling-variant re-attack (closing `P2Patch`'s `41%` sibling-bypass gap).

### Wave 4 — Agent-Native Authoring, `conserved Quantity<Tag>` & `DDEC` (`$0` LLM Spend)
*Reconciles our earlier "Step 4a: Agent-Native Authoring" with GOAT Pillars 3A, 3D, and 4.*
- [ ] **First-Class `conserved Quantity<Tag>` Linear Types:** Generalize `Budget` (`L001`–`L003`) to user-declared conserved assets (`merge`/`split`, capability-gated `Mint`/`Burn`) + nominal `TenantId` permutation symmetry so ledger conservation & cross-tenant isolation hold in `0 ms` at Layer 1.
- [ ] **`DDEC` Inductive Loop Equivalence (`mirage-z3`):** Replace bounded `k <= 16` loop unrolling with trace-driven simulation-relation inference + Z3 inductive equivalence for Spike 12 E-Class optimizations.
- [ ] **Agent-Native MCP & Structural Lenses:** Mature `mirage mcp` for end-to-end zero-grep Cell authoring, counterfactual inspection, and structural schema-edit lenses (closing `hash.rs` ASCII field-name sensitivity).

### Wave 5 — Milestone Red-Team Gate: Full `k = 5` Empirical Campaign (`Spikes 09–12`)
*Executes [`phase-0.5-lab-plan.md`](phase-0.5-lab-plan.md) at publication power (`~$32–$35` OpenRouter budget spent once, after Waves 1–4 land).*
- [ ] **Spike 09 (`H31` — Full `k = 5`):** `Mirage` vs. `A0` (`Idiomatic Rust + proptest`) vs. `A0-RT` across `15` longitudinal mutations, `3` Treude Shocks, live `Strix 1.8.0`, and Crow-AMSAA reliability growth fit ($\hat{\beta} < 1$).
- [ ] **Spike 10 (`H6`, `H32` — Liquid-to-Solid Crystallizing Holes):** `CrystalOut { Solid | Reliquefy }` with `CompCRC` conformal risk bounds, anti-deopt hysteresis, and `Promptfoo`/`PyRIT` prompt-injection campaigns.
- [ ] **Spike 11 (`H33` — Non-Financial Organisms):** Multi-Tenant RBAC + Tool-Routing Gateway with `< 1 ms` Differential Two-Organism Non-Interference (`INV_TENANT_NON_INTERFERENCE`) and external `Strix`/`Shannon`/`Promptfoo` red-teaming.
- [ ] **Spike 12 (`H5`, `H7`, `H34` — E-Class Multi-Model Proof Auctions):** Cross-vendor proof-carrying optimization race verified by Z3 + `DDEC` and hot-swapped live with zero behavioral drift.

---

## 3. Open Architectural Decisions (Review Tracker)

Before executing Waves 2–4, review and lock each pillar in [`docs/goat-architecture.md`](goat-architecture.md):
- [ ] **Pillar 1:** Human + AI Ergonomics (`hole!(name)` + postfix `?`, `brick` → `fn`)
- [ ] **Pillar 2:** Direct Reality Programming (`mirage why` / `why-not`, `diff-reality`, `clone --scrub-pii`)
- [ ] **Pillar 3:** Physics-Grounded Core (`conserved`, Two-Sector State / Causal Tweezers, `CompCRC`, `DDEC`, Symbolic Scars)
- [ ] **Pillar 4:** `Path C` Unification with sibling projects (`Mo`, `Dana`, `Rain`, `trusted-ts`)
- [ ] **Pillar 5:** Final Wave 2–5 Milestone Sequencing & Budget Sign-Off
