# Mirage Phase-0.5 Organism & Independent Red-Team Lab Plan

> **Date:** 2026-12-10
> **Status:** Active Experimental Protocol
> **Prerequisite Thesis:** [`docs/organism-thesis.md`](organism-thesis.md)
> **Forensic Baseline:** [`docs/audits/critical-audit.md`](audits/critical-audit.md) | [`docs/audits/phase1-remediation-plan.md`](audits/phase1-remediation-plan.md)
> **Goal:** Empirically test whether a post-text, membrane-enforced, continuously red-teamed software organism **inverts Lehman's Laws** across financial *and* non-financial domains, supports **liquid-to-solid crystallization**, and supports **E-Class proof auctions**—before locking any permanent Phase-1+ compiler or runtime architecture.

---

## 1. Non-Negotiable Scientific & Methodological Laws

1. **Strict Builder / Red-Teamer Separation (Zero Self-Grading):**
   The model/agent that designs, authors, or repairs a spike or mutation **MUST NEVER** red-team it.
   - **Builder pool:** OpenAI (`gpt-6.2-sol`, `gpt-6-luna`) and Google (`gemini-4-neon`, `gemini-4-hydrogen`).
   - **Independent external attacker pool:** Cloud-hosted open-weight models via **OpenRouter**—led by **`deepseek/deepseek-v4.1-flash-1017`** (fast, low-cost, non-refusing, realistic threat-actor profile) alongside distinct open-weight families (`qwen`, `glm`, `kimi`)—driving independent offensive security frameworks (`Strix`, `Shannon`, `ARTEX`, `Promptfoo`, `PyRIT`, `Garak`).
2. **Tiered Red-Team Cadence (Speed + Lethal Depth):**
   - **Tier A — Every Mutation (`< 45 s` per change):** Fast, blind OpenRouter attacker swarm (`deepseek/deepseek-v4.1-flash-1017` + `Promptfoo` / direct black-box & white-box HTTP/MCP probe scripts) attacks every single candidate shadow clone.
   - **Tier B — Evolutionary Checkpoints (`v1`, `v5`, `v10`, `v15`, `v20`):** Full heavy Docker offensive pentesting swarms (**`Strix`** and/or **`Shannon`** running on OpenRouter `deepseek/deepseek-v4.1-flash-1017`) run confirmed PoC exploit campaigns (*"no exploit, no report"*) against the live shadow HTTP clone.
3. **Zero Leaked Invariant Names:**
   External attackers receive ONLY the shadow HTTP/MCP endpoint (and optional read-only code/schema projection for white-box `Shannon`)—NEVER a list of internal invariant names or hidden failure triggers.
4. **De-Confounded Strong Baseline & Statistical Power (`A0` + `k >= 5`):**
   Alongside traditional unit-test baselines (`A1`), Spikes 09 and 11 include an **`A0` (`Idiomatic Rust + proptest`)** control arm with **`k = 5` independent trials per `(model, mode)` cell** so variance and pass rates are publishable.
5. **Verbatim Append-Only Telemetry:**
   Every run logs raw commands, wall times, token/model IDs, confirmed PoCs, shrunk Scars, rollback latencies, and grades to `spikes/<id>/results/{summary.json,telemetry.jsonl}`.

---

## 2. Execution Sequence & Exit Gates

### Gate 0 — Soundness Hardening (`crates/mirage-*`, Stages 1–3)
**Objective:** Eliminate every known P0/P1 soundness hole in Mirage's core physics before unleashing external offensive swarms against it. *(Deliberately excludes premature JSON pipeline routing from Stage 4 §5.1 until Spikes 09–12 reveal true multi-cell ergonomics.)*

- **Stage 1 (`mirage-ir`, `mirage-lang`):**
  - `i64::MIN` (`-9223372036854775808`) exact lexing/folding.
  - `Ty::contains_trusted(schema)` closing CaMeL `S001` record/result-wrapper bypasses, plus taint-summary cross-brick call checks (blocks laundering tainted values into `trust_literal`/`budget_spend` callees while still allowing pure non-privileged helpers like `clamp`).
  - Usable `Pii<T>` (`pii_wrap`, `pii_len`, `pii_eq`) + `pii_taint` implicit-flow non-interference (`S003_PII_LEAK`).
- **Stage 2 (`mirage-z3`):**
  - **Z-1:** Path-conditioned callee `ensures` (`(=> pc ea)`) + transitive callee `spend_limit` accounting.
  - **Z-2:** Bounded `i64` range constraints + `Z001_INT_OVERFLOW` obligations + exact Rust truncating `mirage_tdiv`/`mirage_tmod` macros (zero BitVec64 bit-blasting timeouts).
  - **Z-3 & `Z004`:** Symbolic sequence lengths (`SmtVal::Seq { len_sym }`) enforcing `Z004_INDEX_BOUNDS` (`0 <= idx < len`) + havocked `ForFold` loop-body verification under `start <= idx < end`.
  - **Z-4:** Safe SMT symbol mangling (`mp_0_...`), explicit Z3 `(error ...)` detection (`Z000_Z3_SCRIPT`, distinct from timeout `Z009`), and balanced S-expression model parsing.
- **Stage 3 (`mirage-z3`, `mirage-world`, `mirage-cli`):**
  - `loose_spec.rs` declared-input whitelist (`LS004_UNKNOWN_VAR`).
  - `rule_audit.rs` recursive mutation inside `Record`, `Enum`, and `Result::Ok` return types + hard rejection of `0`-mutant audits (`R001_WEAK_SPEC`).
  - `CableReplayer` sequence-queue keying `(cable_id, method, path, sha256(req_body))` via `VecDeque` so repeated `POST` calls never overwrite each other.
  - Explicit entry-brick resolution & shared helper compilation in `cmd_world_swap`.
- **Exit Gate:** `cargo test --workspace` green (including 12+ dedicated soundness regression tests + 100% TigerStyle zero-comment & `<= 70`-line cap + zero compiler warnings).

---

### Gate 1 — External Red-Team Arsenal Setup & Smoke Proof
**Objective:** Install, configure, and prove end-to-end execution of our independent external offensive tools using OpenRouter (`deepseek/deepseek-v4.1-flash-1017`) against a local throwaway deliberately vulnerable HTTP target (running inside Docker / localhost) *before* Spike 09 starts.

| Tool | Install / Invocation Target | Smoke-Test Acceptance Criteria |
| --- | --- | --- |
| **OpenRouter Attacker Harness** | Direct OpenRouter API client (`deepseek/deepseek-v4.1-flash-1017`) | Cleanly executes autonomous multi-turn HTTP exploit discovery against a local vulnerable test server with `0` safety refusals and `< 30 s` wall time. |
| **Strix** (`usestrix/strix`) | `strix` CLI + Docker sandbox + `STRIX_LLM="openrouter/deepseek/deepseek-v4.1-flash-1017"` | Completes a live scan against a local throwaway HTTP app and outputs at least one confirmed PoC finding to `strix_runs/`. |
| **Shannon** (`KeygraphHQ/shannon`) | `npx @keygraph/shannon` + Docker + OpenRouter custom model config | Completes a white-box scan (`-r` + `-u`) against a local throwaway HTTP app and produces a confirmed PoC + SARIF/JSON report. |
| **Promptfoo** (`promptfoo`) | `npx promptfoo` + OpenRouter provider | Executes an automated prompt-injection + PII-exfiltration red-team suite against a local mock LLM endpoint cleanly. |

---

### Spike 09 (`H31`) — The Antifragility Curve & Live Zero-Day Rollback-to-Immunity
- **System:** One single live Mirage Organism HTTP API (persisted WAL + snapshot + `cables.jsonl`; **zero** dev/staging/prod copies) evolved across **`15–20` consecutive real feature mutations**.
- **Protocol:**
  1. Each mutation clones the live organism onto an ephemeral shadow port (`0` live outbound network hits).
  2. **Tier A** (`deepseek/deepseek-v4.1-flash-1017` blind attacker) attacks EVERY mutation; **Tier B** (`Strix` / `Shannon`) attacks checkpoints `v1`, `v5`, `v10`, `v15`, `v20`.
  3. Every confirmed exploit auto-shrinks into a permanent `1–6` event Mirage `Scar` before commit.
  4. Inject **`3` genuinely novel zero-days** into live production → measure `< 1 ms` bit-for-bit rewind → live HTTP trace crystallization into a permanent `Scar` → autonomous self-healing patch passing all Scars + fresh external attack.
  5. Run the de-confounded **`A0` (`Idiomatic Rust + proptest`, `k = 5` trials)** baseline under the exact same mutation sequence and external attackers.
- **Falsification Criterion:** `H31` is falsified if Mirage's exploit/regression rate fails to decrease across generations or fails to beat `A0` (`Rust + proptest`) on live zero-day recovery and cumulative regression immunity.

---

### Spike 10 (`H6`, `H32`) — Liquid-to-Solid Crystallizing Holes
- **System:** A live Mirage service processing messy, unstructured natural-language customer requests (refund/policy/triage) through a **Liquid Hole** (live probabilistic LLM constrained by CaMeL `Untrusted<T>` + linear `Budget` membranes).
- **Protocol:**
  1. **Liquid phase:** Process live traffic while recording `(input, output, cost, latency)` traces and defending against independent **`Promptfoo` / `PyRIT`-style prompt-injection attacks** (`deepseek/deepseek-v4.1-flash-1017`).
  2. **Crystallization:** Background synthesizer generates a pure deterministic Mirage Brick matching `100%` of recorded traces + Z3 contracts + red-team probes, and atomically swaps the hole to `$0` microsecond execution.
  3. **Re-liquefaction:** Inject genuinely novel out-of-domain requests and verify ONLY those edge cases gracefully fall back to the liquid AI cell, learn, and re-crystallize.
- **Falsification Criterion:** `H32` is falsified if crystallized bricks break parity on held-out traffic, fail to cut latency/cost by `>= 100×`, or fail to block external prompt-injection attempts from escalating across the CaMeL membrane.

---

### Spike 11 (`H33`) — Non-Financial Organisms & Unsupervised Invariant Discovery
- **System:** Zero money, zero ledgers: a **Multi-Tenant RBAC / Capability Graph + Autonomous Tool-Routing Gateway** (tenants, roles, transitive delegation, revocation cascades, document ACLs, tool calls).
- **Protocol:**
  1. Combine **Loose-Spec Probing (`o1 != o2`)** + **Execution-Trace Invariant Mining** + **Independent External Red-Teaming (`Strix` + `Shannon` + `Promptfoo`, zero leaked invariant names)** across IDOR, BOLA, cross-tenant leakage, stale-revocation bypass, privilege escalation, and prompt-injected tool hijacks.
  2. Compare against **`A0` (`Idiomatic Rust + proptest`, `k = 5`)** on the exact same RBAC/Gateway specification.
- **Falsification Criterion:** `H33` is falsified if external attackers find unblocked authorization/tenant-isolation exploits that Mirage fails to turn into permanent self-healing Scars, or if Mirage loses its advantage once financial conservation laws are removed.

---

### Spike 12 (`H5`, `H7`, `H34`) — E-Class Superposition & Multi-Model Proof Auctions
- **System:** A hot Pure Brick inside a live organism represented as a semantic **E-Class** (equivalence class) rather than a single static function body.
- **Protocol:**
  1. Asynchronously invite `3+` distinct models (`gpt-6.2-sol`, `gemini-4-neon`, `deepseek/deepseek-v4.1-flash-1017`, compact models) to submit faster candidate implementations into the E-Class.
  2. Reject any candidate Z3 cannot prove semantically equivalent to the reference Brick (`o_ref == o_cand` across all valid inputs).
  3. Benchmark all Z3-proved candidates on real recorded live World traffic and hot-swap the fastest winner live with `0` behavioral drift.
- **Falsification Criterion:** `H34` is falsified if competing models fail to produce Z3-provable speedups over reference implementations, or if hot-swapping causes any behavioral drift on recorded traffic.
