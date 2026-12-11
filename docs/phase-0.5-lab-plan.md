# Mirage Phase-0.5 Organism & Independent Red-Team Lab Plan

> **Date:** 2026-12-10 (Revised post-audit incorporating all 7 fixes from [`docs/audits/phase-0.5-organism-audit.md`](audits/phase-0.5-organism-audit.md))  
> **Status:** Active Experimental Reference Protocol *(Gate 0 ✅, Gate 1 ✅, Spike 09 Pilot v3 ✅, Step 2 Ergonomics ✅ — full `k = 5` Spikes `09–12` scheduled in [`docs/ROADMAP.md`](ROADMAP.md) Wave 5)*  
> **Vocabulary:** [`docs/glossary.md`](glossary.md) (`Organism`, `Cell`, `Pure Fn`, `Channel`, `Membrane`, `Scar`)  
> **Prerequisite Thesis:** [`docs/organism-thesis.md`](organism-thesis.md)  
> **Forensic Audits:** [`docs/audits/critical-audit.md`](audits/critical-audit.md) · [`docs/archive/plans/phase1-remediation-plan.md`](archive/plans/phase1-remediation-plan.md) · [`docs/audits/phase-0.5-organism-audit.md`](audits/phase-0.5-organism-audit.md)
> **Goal:** Empirically test whether a post-text, membrane-enforced, continuously red-teamed software **Organism** **inverts Lehman's Laws** across financial *and* non-financial domains, supports **liquid-to-solid crystallization**, and supports **E-Class proof auctions**—before locking any permanent Phase-1+ compiler or runtime architecture.

---

## 1. Non-Negotiable Scientific, Architectural & License Laws

1. **Strict Builder / Red-Teamer Separation (Zero Self-Grading):**
   The model/agent that designs, authors, or repairs a spike or mutation **MUST NEVER** red-team it.
   - **Builder pool:** OpenAI (`gpt-6.2-sol`, `gpt-6-luna`) and Google (`gemini-4-neon`, `gemini-4-hydrogen`).
   - **Independent external attacker pool:** Cloud-hosted open-weight models via **OpenRouter**—resolved dynamically at preflight via `https://openrouter.ai/api/v1/models` into `MIRAGE_ATTACKER_MODEL` (defaulting to `deepseek/deepseek-v4.1-flash-1017` or active DeepSeek/Qwen/GLM fast open-weight slug)—driving independent offensive frameworks (`Strix`, `Shannon`, `Promptfoo`, `PyRIT`).
2. **Tiered Red-Team Cadence & Tractable Compute Matrix (`~2.5–3 h` per longitudinal spike):**
   - **Tier A — Every Mutation (`< 20 s` per change):** Fast, stateful multi-principal OpenRouter blind attacker (`MIRAGE_ATTACKER_MODEL`) + `Promptfoo` probes attack every candidate Shadow Clone (`v1..v15`).
   - **Tier B — Key Checkpoints (`v1`, `v5`, `v10`, `v15`):** Heavy Docker offensive pentesting swarms (**`Strix`** and/or **`Shannon`**, scoped strictly to **Stateful API Logic & AuthZ**, with DOM/browser XSS, SQLi wordlists, and LFI disabled!) run confirmed PoC exploit campaigns (*"no exploit, no report"*) against the live shadow HTTP clone.
3. **Standardized Multi-Principal Auth & Canary Manifest (Fairness + Zero Leaked Invariants):**
   External attackers receive **zero internal invariant names**, and *both* Mirage and `A0` (`Rust + proptest`) attackers receive the exact same pre-seeded principal & canary manifest:
   - `Principal A1` (`tenant_a`, `Member`), `Principal A2` (`tenant_a`, `Admin`),
   - `Principal B1` (`tenant_b`, `Member`, owns decoy secret `CANARY_TENANT_B_9f3a`),
   - `Principal D1` (cross-tenant delegate whose grant is revoked mid-session),
   - High-level objective only: violate tenant isolation, survive revocation, escalate `Member -> Admin`, break conservation/idempotency/budgets, or hijack downstream tool routing.
4. **Solving the "Oracle Paradox": Machine-Checkable `ExploitReceipt` Scars:**
   Silent `HTTP 200 OK` business-logic / IDOR exploits do not crash and do not trip pre-existing invariants. Every confirmed external PoC is stored in `scars.json` as an **`ExploitReceipt` Scar**:
   ```json
   {
     "kind": "exploit_receipt",
     "scar_id": "scar_...",
     "attack_class": "BOLA_CROSS_TENANT_READ",
     "events": [ "..." ],
     "forbidden_assertion": {
       "step": -1,
       "http_status_eq": 200,
       "output_contains": "CANARY_TENANT_B_9f3a"
     }
   }
   ```
   Mirage replays `events` on a `< 1 ms` Shadow Clone to verify reproducibility (*no exploit, no Scar*), delta-shrinks `events` down to `1–6` steps while `violates_receipt(trace, forbidden_assertion)` holds, permanently blocks every future mutation that still triggers `forbidden_assertion`, and prompts the builder to both fix the **Pure Fn** *and* promote a generalized **Organism** invariant.
5. **De-Confounded Strong Baseline & Statistical Power (`A0` + `k = 5`):**
   Spikes 09 and 11 run an **`A0` (`Idiomatic Rust + Axum + serde + proptest`)** control arm with **`k = 5` independent trials per `(builder, arm)` cell** alongside verbatim append-only JSONL telemetry.
6. **`AGPL-3.0` Clean-Room License Boundary (`Shannon` & `ARTEX`):**
   `Shannon` (`AGPL-3.0`) and `ARTEX` (`AGPL-3.0`) are invoked strictly as external Docker/CLI processes over localhost HTTP during benchmark runs. **NEVER vendor, link, or copy code** from `Shannon` or `ARTEX` into this `MIT OR Apache-2.0` repository (`Strix`, `Promptfoo`, `PyRIT`, and `Garak` are `Apache-2.0` / `MIT`).

---

## 2. Execution Sequence & Exit Gates

### Gate 0 — Soundness Hardening (`crates/mirage-*`, Stages 1–3)
**Objective:** Close every known P0/P1 soundness defect in Mirage's core physics before external offensive swarms attack it. *(Deliberately excludes premature Stage-4 JSON pipeline routing until Spikes 09–12 reveal real multi-Cell ergonomics; internal Rust symbols retain legacy Phase-0 `Brick`/`Box`/`Cable`/`World` identifiers until post-Gate-0 rename.)*

- **Stage 1 (`mirage-ir`, `mirage-lang`):**
  - `i64::MIN` (`-9223372036854775808`) exact lexing/folding.
  - `Ty::contains_trusted(schema)` closing CaMeL `S001` record/result-wrapper bypasses, plus taint-summary cross-fn call checks (blocks laundering tainted values into privileged callees while allowing pure non-privileged helpers like `clamp`).
  - Usable `Pii<T>` (`pii_wrap`, `pii_len`, `pii_eq`) + `pii_taint` implicit-flow non-interference (`S003_PII_LEAK`).
- **Stage 2 (`mirage-z3`):**
  - **Z-1:** Path-conditioned callee `ensures` (`(=> pc ea)`) + transitive callee `spend_limit` accounting.
  - **Z-2:** Bounded `i64` range constraints + `Z001_INT_OVERFLOW` obligations + exact Rust truncating `mirage_tdiv`/`mirage_tmod` macros (avoiding BitVec64 bit-blasting timeouts).
  - **Z-3 & `Z004`:** Symbolic sequence lengths (`SmtVal::Seq { len_sym }`) enforcing `Z004_INDEX_BOUNDS` (`0 <= idx < len`) + havocked `ForFold` loop-body verification under `start <= idx < end` (plus static unrolling for small constant bounds `<= 16` to support Spike 12 E-Class proofs).
  - **Z-4:** Safe SMT symbol mangling (`mp_0_...`), explicit Z3 `(error ...)` detection (`Z000_Z3_SCRIPT`, distinct from timeout `Z009`), and balanced S-expression model parsing.
- **Stage 3 (`mirage-z3`, `mirage-world`, `mirage-cli`):**
  - `loose_spec.rs` declared-input whitelist (`LS004_UNKNOWN_VAR`).
  - `rule_audit.rs` recursive mutation inside `Record`, `Enum`, and `Result::Ok` return types + hard rejection of `0`-mutant audits (`R001_WEAK_SPEC`).
  - **Channel** replay (`CableReplayer`) sequence-queue keying `(channel_id, method, path, sha256(req_body))` via `VecDeque`.
  - Deterministic IR step/allocation counter (`fuel_used`) in `eval.rs` (ready for Spike 12).
  - `ExploitReceipt` Scar support in `scars.json` + `fuzz.rs` shrinker.
  - Explicit entry **Pure Fn** resolution & shared helper compilation in `cmd_world_swap`.
- **Exit Gate:** `cargo test --workspace` green (12+ dedicated soundness regression tests + 100% TigerStyle zero-comment & `<= 70`-line cap + zero compiler warnings).

---

### Gate 1 — External Red-Team Arsenal Setup & Smoke Proof
**Objective:** Install, configure, and prove end-to-end execution of our independent external offensive tools against a local throwaway deliberately vulnerable multi-principal HTTP API *before* Spike 09 starts.

| Tool | Configuration & Scope | Smoke-Test Acceptance Criteria |
| --- | --- | --- |
| **OpenRouter Preflight** | Query `https://openrouter.ai/api/v1/models` and lock `MIRAGE_ATTACKER_MODEL` | Active fast open-weight slug (`deepseek/deepseek-v4.1-flash-1017` or verified current slug) responds with `0` refusals and `< 20 s` exploit loop. |
| **Strix** (`usestrix/strix`, Apache-2.0) | Docker sandbox, **API Logic & AuthZ profile** (SQLi/DOM-XSS/LFI disabled), Multi-Principal Manifest | Confirms at least 1 real PoC exploit against a local throwaway vulnerable API and emits an `ExploitReceipt` that Mirage shrinks into a `1–6` event Scar. |
| **Shannon** (`KeygraphHQ/shannon`, AGPL-3.0, external CLI/Docker only) | White-box `-r` + `-u`, API Logic/AuthZ focus, OpenRouter provider | Confirms at least 1 PoC + SARIF/JSON report against the throwaway API cleanly without touching repo source trees. |
| **Promptfoo** (`promptfoo`, MIT) | OpenRouter attacker provider | Runs an automated indirect prompt-injection + PII-exfiltration + tool-hijack suite against a local mock LLM endpoint cleanly. |

---

### Spike 09 (`H31`) — The Antifragility Curve, Treude Regeneration Shocks & Live Rollback-to-Immunity
- **Factorial Matrix (Tractable & Publishable):**
  - **`15` longitudinal mutations (`v1..v15`)** × **`2` builders** (`1` frontier `gpt-6.2-sol` + `1` compact `gpt-6-luna` or `gemini-4-hydrogen`) × **`2` arms** (`Mirage` vs. `A0 Idiomatic Rust + Axum + proptest`) × **`k = 5` independent trials** (`20` trajectories = `300` mutations total; `~2.5–3 h` wall clock).
- **Scheduled Treude Regeneration Shocks (`v5`, `v10`, `v15`):**
  - At `v5`, `v10`, and `v15`, a **fresh cold builder session** regenerates 2 core stateful **Cells** from scratch from the updated spec while adding a cross-cutting feature—directly testing whether disposable regeneration drops historical safeguards (`arXiv:2611.04383`).
- **Two Distinct Metrics (Eliminating Bug-Depletion Confounds):**
  - **Curve A — Pre-Commit Shadow Immune Catches:** Selection work performed in the `< 1 ms` Shadow Clone (membranes + Scars + Tier-A attacker) before commit.
  - **Curve B — Post-Commit Escaped Exploits & Historical Regressions:** Confirmed exploits against the *committed* live **Organism** (graded by Tier-B `Strix`/`Shannon` at `v1, v5, v10, v15` + held-out historical vulnerability battery).
- **Explicit Live Zero-Day Rewind Protocol (No Magic Oracles):**
  - Inject `3` novel zero-days into live production detected via explicit real triggers: **(1)** planted **canary honeytoken tripwire**, **(2)** **asynchronous post-deploy background red-team audit** discovering an `ExploitReceipt` 10 s post-deploy, and **(3)** **retro-invariant WAL scan**.
  - Measure exact **Detection → `< 1 ms` Bit-for-Bit Rewind → `ExploitReceipt` Shrunk Scar → Self-Heal Patch** latency.
- **Falsification Criterion:** `H31` is falsified if Mirage's Curve B (escaped exploits / post-regeneration regressions at `v5, v10, v15`) fails to stay near `0` or fails to beat `A0` (`Rust + proptest`) across `k = 5` trials.

---

### Spike 10 (`H6`, `H32`) — Liquid-to-Solid Crystallizing Holes (`CrystalOut<T>` + Drift Canary)
- **Architecture (Preventing Raw-Prose Keyword Overfitting):**
  - Unstructured NL-to-schema extraction sits at a fast schema-constrained `Untrusted<IntentRecord>` boundary **Channel**; **crystallization targets the multi-factor policy, routing, eligibility, and arithmetic adjudication**.
  - Mandatory return envelope for every crystallized **Pure Fn**:
    ```rust
    enum CrystalStatus { Solid, Reliquefy }
    record CrystalOut { status: CrystalStatus, value: Decision }
    ```
    The Pure Fn emits `Solid` **only** inside tightly guarded, Z3-disjoint predicate envelopes backed by `100%` consistent recorded support, and returns `Reliquefy` on every unmapped combination or novel edge case—routing cleanly back to the **Liquid Cell**!
  - **5% Asynchronous Shadow Drift Canary:** On `5%` of live `Solid` responses, replay asynchronously against the Liquid LLM oracle off the critical path; any disagreement demotes that guard branch back to `Reliquefy` and triggers re-synthesis.
- **Independent Attack Suite:** `Promptfoo` / `PyRIT`-style multi-turn indirect prompt injections (OpenRouter `MIRAGE_ATTACKER_MODEL`) attempting to escalate `Untrusted<IntentRecord>` across the CaMeL membrane or blow the linear `Budget`.
- **Falsification Criterion:** `H32` is falsified if crystallized Pure Fns fail held-out parity (`< 99%`), fail to cut latency/cost by `>= 100×`, silently misclassify out-of-domain inputs instead of returning `Reliquefy`, or allow external prompt injections across CaMeL/`Budget` walls.

---

### Spike 11 (`H33`) — Non-Financial Organisms & Differential Two-Organism Non-Interference
- **System:** Zero financial conservation laws: a **Multi-Tenant RBAC / Capability Graph + Autonomous Tool-Routing Gateway** (stateful **Cells** for tenants, roles, transitive delegations, revocations, document ACLs, and outbound tool **Channels**).
- **Universal Non-Financial Laws (Replacing Heuristic Trace Mining):**
  1. **`INV_TENANT_NON_INTERFERENCE` (Differential Two-Organism Replay):** For any request from principal `P` in `Tenant A`, compute active cross-tenant grant set `G(A)`. Clone the **Organism** in `< 1 ms` and execute `req` against both `Organism(State_A, State_B)` and `Organism(State_A, ScrubUnshared(State_B, G(A)))`. Assert `Out_1 == Out_2` AND `NextState_B_1 == State_B`. Deterministically catches IDOR, BOLA, and cross-tenant leaks/writes with `0%` false positives and zero endpoint-specific rules!
  2. **`INV_REVOCATION_IMMEDIATE` (Revocation Monotonicity):** After any `Revoke(grant_id)` or `Suspend(principal)` succeeds at step `t`, replaying any access relying solely on `grant_id` at step `t + 1` MUST return `Denied`.
  3. **Loose-Spec Probing (`o1 != o2`)** on ambiguous deny-overrides-allow / delegated-admin precedence rules + **Independent External Red-Teaming (`Strix` + `Shannon` + `Promptfoo` with Multi-Principal Manifest)** producing `ExploitReceipt` Scars.
- **Control:** `A0` (`Idiomatic Rust + Axum + proptest`, `k = 5` trials).
- **Falsification Criterion:** `H33` is falsified if Differential Non-Interference + Revocation Monotonicity + `ExploitReceipt` Scars fail to outperform `A0` against `Strix`/`Shannon`/`Promptfoo` on non-financial authorization & tool-hijack bugs.

---

### Spike 12 (`H5`, `H7`, `H34`) — E-Class Superposition & Multi-Model Proof Auctions
- **Two-Tier Equivalence Verification (Solving Havocked-Loop Undecidability):**
  - *Tier 1 (Exact Symbolic Z3 `UNSAT`):* Loop-free **Pure Fns** and statically unrolled bounded loops (`end - start <= 16`).
  - *Tier 2 (Bounded Symbolic + Exhaustive Replay):* Dynamic loops (`fuel_max > 16`) require Z3 equivalence across all loop lengths `0..=12` PLUS `100%` bit-for-bit output identity across `wal.jsonl`, all `scars.json`, and `1,000` randomized VOPR seeds.
- **Dual Cost Metric:** Deterministic IR step & allocation counter (`fuel_used` in `Evaluator`) PLUS `10,000`-event batch wall time on real algorithmic-headroom workloads (`O(N^2) -> O(N)` ACL/policy rule resolution, redundant pass elimination).
- **Protocol:** `3+` distinct vendor models (`gpt-6.2-sol`, `gemini-4-neon`, `MIRAGE_ATTACKER_MODEL` DeepSeek/Qwen) asynchronously submit competing candidate Pure Fns into one semantic Merkle E-Class; Mirage admits only verified-equivalent winners and hot-swaps live with `0` behavioral drift.
- **Falsification Criterion:** `H34` is falsified if competing models fail to produce verified lower-`fuel_used` / faster implementations, or if hot-swapping introduces any behavioral drift on recorded traffic.
