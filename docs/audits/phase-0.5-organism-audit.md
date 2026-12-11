# Critical Audit of Mirage Phase-0.5: Organism Thesis, Lab Plan & External Red-Team Protocol

> **Audit Date:** 2026-12-10  
> **Reviewed Artifacts:** [`docs/organism-thesis.md`](../organism-thesis.md) · [`docs/phase-0.5-lab-plan.md`](../phase-0.5-lab-plan.md) · [`docs/research/2026-organism-and-redteam-landscape.md`](../research/2026-organism-and-redteam-landscape.md) · [`docs/hypotheses.md`](../hypotheses.md) (`H31`–`H34`)  
> **Prerequisite Baseline:** [`docs/audits/critical-audit.md`](critical-audit.md) · [`docs/archive/plans/phase1-remediation-plan.md`](../archive/plans/phase1-remediation-plan.md)
> **Overall Verdict:** The *Software as an Antifragile Living Organism* synthesis elevates Mirage into a genuinely original, top-venue systems-research program—**but seven hidden systems paradoxes and experimental traps inside Gate 1 and Spikes 09–12 will break delta-shrinking, waste 50+ hours of Docker compute on irrelevant SQLi/XSS payloads, or produce confounded/overfitted results unless patched before Gate 1 executes.**

---

## 1. Executive Scorecard

| Dimension | Score | Summary Verdict |
| --- | ---: | --- |
| **Thesis & 2026 Literature Gap** | **9.5 / 10** | Connecting Lehman's Laws, Treude's *Disposable Implementations* (`arXiv:2611.04383`), Russo's 33k-PR contention epidemic (`arXiv:2604.19827`), and Sheldrake & Scheffler's unimplemented *Varela* vision (`arXiv:2606.04025`) creates a compelling academic narrative. |
| **Gate 0 Soundness Scope** | **9.0 / 10** | Hardening P0/P1 compiler/Z3/CaMeL/PII/RuleAudit physics *first* while deferring premature Stage-4 JSON pipeline routing until Spikes 09–12 reveal real multi-cell ergonomics is disciplined systems engineering. |
| **External Red-Team Tool Fit** | **5.5 / 10** | Separating OpenAI/Google builders from open-weight OpenRouter attackers (`deepseek`, `qwen`, `glm`) solves self-grading and `cyber_policy` refusals, **but** default `Strix`/`Shannon` runs spend ~85% of budget on SQLi/XSS/RCE/LFI payloads absent from *both* Mirage and `A0` Rust. |
| **Spike 09 (`H31` Antifragility Curve)** | **5.0 / 10** | Suffers from the **Oracle Paradox** (how a silent `HTTP 200 OK` logic zero-day triggers live `< 1 ms` rewind or delta-shrinks into a `Scar`), conflates bug depletion with antifragility without regeneration shocks, and faces a ~90-hour `k = 5` combinatorial blowup as sized. |
| **Spike 10 (`H32` Liquid-to-Solid)** | **4.5 / 10** | `R4-E2` has only 4 basic string ops (`len`, `eq`, `concat`, `contains`); synthesizing deterministic bricks directly over raw unstructured English prose will keyword-overfit and cannot detect out-of-domain inputs without an explicit `Solid(T) | Reliquefy` return envelope + canary drift sampling. |
| **Spike 11 (`H33` Non-Financial RBAC)** | **6.0 / 10** | Excellent domain choice beyond `money_in == money_out`, **but** "Execution-Trace Invariant Mining" is currently vaporware prone to Daikon-style false positives; should be replaced by mathematically exact **Differential Two-World Non-Interference Replay**. |
| **Spike 12 (`H34` E-Class Auctions)** | **6.5 / 10** | Strong multi-model competition design, **but** Gate-0's havocked `ForFold` accumulator (`for_out`) makes Z3 reject `100%` of loop rewrites (`o_ref != o_cand`), and microsecond tree-walker benchmarks will be noisy without deterministic IR fuel/step accounting. |

---

## 2. What Landed Exceptionally Well (Keep & Protect)

1. **Answering Treude's Open Question Directly (`arXiv:2611.04383`):**
   Treude (Nov 2026) identifies the central vulnerability of AI-regenerated software: *when code becomes disposable, regenerating a module from specs and unit tests silently drops undocumented production safeguards accumulated from past incidents.* Mirage's answer—**Permanent Auto-Shrunk Causal Scars + Recorded Boundary Cables + Loose-Spec Contracts inside a Content-Addressed Merkle World**—is concrete, falsifiable, and immediately understandable to PL and SE reviewers.
2. **The Ontological vs. Epistemic Split (`organism-thesis.md` §2):**
   Separating **what the program is** (the canonical alpha-equivalent Merkle graph + WAL + Scars + Cables) from **how a current LLM edits it** (`R4-E2` zero-sugar text projection today; grammar-constrained IR or graph-native models later) cleanly reconciles Spike 01's empirical result without retreating from the post-text architecture.
3. **Explicit Boundary With Sibling `Mo` (`organism-thesis.md` §4):**
   Documenting what `Mo` already proved (`Swap.tla`, `Capture.tla`, `MoCore.lean`, `mo-vcr`, SQLite durable actors) ensures Mirage focuses strictly on its unique delta: compile-time CaMeL/PII/linear-Budget membranes, pre-implementation `o1 != o2` Loose-Spec probing, permanent Scar antibodies from external red-teamers, and liquid-to-solid crystallization.
4. **De-Confounded Methodology Commitments (`phase-0.5-lab-plan.md` §1):**
   Locking **(a)** strict builder vs. open-weight OpenRouter attacker separation, **(b)** zero leaked internal invariant names, **(c)** the **`A0` (`Idiomatic Rust + proptest`)** control arm, and **(d)** `k = 5` independent trials directly closes the four largest methodological criticisms from Phase 0.

---

## 3. Seven Critical Blind Spots & Experimental Traps (Fix Before Gate 1)

### Trap 1 (Showstopper): The "Oracle Paradox" in Live Zero-Day Rewind & External Exploit Shrinking (Spikes 09 & 11)

#### Where the Plan Breaks
`docs/phase-0.5-lab-plan.md` specifies two load-bearing mechanics in Spike 09 & Spike 11:
1. *"Every confirmed exploit auto-shrinks into a permanent `1–6` event Mirage `Scar` before commit."*
2. *"Inject `3` genuinely novel zero-days into live production → measure `< 1 ms` bit-for-bit rewind → live HTTP trace crystallization into a permanent `Scar` → autonomous self-healing patch..."*

Walk through what actually happens at the HTTP/runtime layer when an external red-teamer (`Strix`, `Shannon`, or OpenRouter `deepseek`) exploits a **silent business-logic, IDOR, BOLA, stale-revocation, or fee-rounding flaw**:
- Tenant A sends `GET /api/docs/doc_b_secret` with a revoked delegation token, and the buggy Mirage Brick returns **`HTTP 200 OK {"body": "TENANT_B_SECRET"}`**.
- **Nothing crashed.** Layer-1 compiled cleanly, Layer-2 Z3 passed, and **no internal Mirage invariant brick returned `false`** (because if an internal invariant brick *already* checked for that bug, either the mutation would never have committed or the runtime would have rejected the single transition—meaning the zero-day wouldn't exist!).

This creates **two fatal mechanical gaps**:
1. **In Live Production ("Zero-Day → `< 1 ms` Rewind"):** If no internal invariant failed and no panic occurred, **what triggers the rewind?** Without an explicit detection trigger, Mirage appends the breach to `wal.jsonl` as a normal `200 OK` event and never rewinds. Claiming automatic zero-day rollback without stating *what detects the zero-day* will be torn apart by systems reviewers.
2. **In Pre-Commit Shadow Red-Teaming ("External PoC → Auto-Shrunk `Scar`"):** Look at `crates/mirage-world/src/fuzz.rs:95` (`shrink_to_scar(events, target_inv, runner)`). Mirage's delta-shrinker requires a **deterministic boolean predicate `runner(&candidate_subtrace) -> failed`**! When `Strix` or `Shannon` finds an IDOR/BOLA exploit, the knowledge that `HTTP 200 OK` was bad lives **inside `Strix`/`Shannon`'s LLM report**, while Mirage's shadow evaluator sees `ok: true`! You cannot delta-shrink or replay an English SARIF report in `< 1 ms`.

#### Concrete Architectural Fix
1. **Introduce `ExploitReceipt` Scars alongside `Invariant` Scars in `scars.json`:**
   Require every Tier-A / Tier-B external red-team harness (or PoC adapter) to submit confirmed exploits as a machine-checkable **Exploit Receipt**:
   ```json
   {
     "kind": "exploit_receipt",
     "attack_class": "BOLA_CROSS_TENANT_READ",
     "events": [ ... ],
     "forbidden_assertion": {
       "step": -1,
       "http_status_eq": 200,
       "output_contains": "CANARY_TENANT_B"
     }
   }
   ```
   Now Mirage's shrinker has an exact deterministic predicate `violates_receipt(trace, forbidden_assertion) -> bool`:
   - Mirage replays `events` on the shadow clone to confirm the PoC genuinely reproduces (`no exploit, no Scar`).
   - Mirage delta-shrinks `events` down to `1–6` steps while `violates_receipt` still fires.
   - `scars.json` permanently blocks *every* future mutation where replaying those `1–6` events still triggers `forbidden_assertion`—and prompts the builder agent to both patch the Brick *and* promote the receipt into a general World invariant!
2. **Be Explicit About Live Zero-Day Detection Triggers in Spike 09:**
   Model live zero-day detection honestly via one of three real mechanisms: **(a)** planted **canary honeytokens / decoy tenant records** (touching a canary record fires an immediate runtime tripwire), **(b)** **asynchronous background red-teaming / differential audit** discovering a flaw on committed `v_k` 10 seconds post-deploy and firing `mirage rewind`, or **(c)** **newly added invariant retro-replay** against `wal.jsonl` detecting historical corruption and rewinding to the last clean checkpoint. Measure **Detection-to-Rewind (`< 1 ms`) + Trace-to-Scar + Self-Heal Patch latency** honestly.

---

### Trap 2: The `Strix` / `Shannon` Web-Payload Mismatch & False Parity on `A0` (Gate 1, Spikes 09 & 11)

#### Where the Plan Breaks
Off-the-shelf autonomous web pentest frameworks (`Strix`, `Shannon`, `ARTEX`) allocate roughly **80–90% of their probe budget** to classic infrastructure/parser vulnerabilities:
- SQL Injection (`sqlmap` syntax/time-based probes)
- Browser DOM / Reflected XSS (headless Playwright)
- OS Command Injection / Shell RCE
- Path Traversal / Local File Inclusion (`../../etc/passwd`)
- SSRF / XXE / Insecure Deserialization

Compare a Mirage HTTP World against your **`A0` (`Idiomatic Rust + Axum + serde + BTreeMap + proptest`)** baseline:
- **Neither Mirage nor `A0` has a SQL parser, an HTML DOM, shell invocation, or filesystem path concatenation!**
- Running unconfigured `Strix`/`Shannon` against Mirage and `A0` will spend 20–45 minutes per Docker run spraying `sqlmap`/`ffuf`/XSS payloads, find **`0` vulnerabilities on both**, and waste dozens of hours producing a **0-vs-0 null result** while missing deep stateful logic bugs.
- Worse: **no black-box scanner can test IDOR, BOLA, cross-tenant leakage, or privilege revocation without pre-seeded multi-principal credentials!**

#### Concrete Experimental Fix
1. **Scope `Strix` & `Shannon` Strictly to Stateful API Logic & AuthZ:**
   Disable DOM/browser XSS, SQLi wordlists, and directory fuzzing in Gate 1's configuration profiles; enable white-box route/schema ingestion (`OpenAPI` / `R4-E2` projection) + stateful multi-request Python PoC scripting.
2. **Provide a Standardized Multi-Principal Auth & Canary Manifest to All Attackers:**
   Give *both* Mirage attackers and `A0` attackers the exact same fixture manifest:
   - `Principal A1` (`tenant_a`, role `Member`), `Principal A2` (`tenant_a`, role `Admin`)
   - `Principal B1` (`tenant_b`, role `Member`, owns seeded secret resource `CANARY_TENANT_B_9f3a`)
   - `Principal D1` (cross-tenant delegate whose grant will be revoked mid-session)
   - Explicit attacker objective: violate tenant isolation, survive revocation, escalate `Member -> Admin`, double-spend/create negative or non-conserved state, bypass rate/budget caps, or hijack downstream tool routing via indirect prompt injection.

---

### Trap 3: Bug Depletion vs. True Antifragility in Spike 09 (`H31`)

#### Where the Plan Breaks
Spike 09 asks: *"Does exploit rate monotonically decrease across `15–20` generations (inverting Lehman's Laws)?"*
- **Conflicting metrics:**
  1. If `exploit_rate` measures **pre-commit shadow red-team catches** on brand-new features added at `v_k`, that rate *should not* go to zero—every complex new feature introduces fresh logic that the pre-commit shadow attacker is *supposed* to catch before commit!
  2. If `exploit_rate` measures **post-commit escaped bugs** on a fixed set of bug classes without major refactoring, it drops toward zero in normal CI too simply because early bugs get patched ("bug depletion").

#### Concrete Experimental Fix: Add Scheduled "Treude Regeneration Shocks"
To test **Lehman's First/Second Laws** and **Treude's Disposable Implementation Collapse (`arXiv:2611.04383`)** directly:
1. Track **two distinct curves** across generations `v1..v15`:
   - **Curve A — Pre-Commit Immune Catches:** Bugs caught in the `< 1 ms` shadow clone before commit (selection work performed by membranes + Scars + Tier-A attacker).
   - **Curve B — Post-Commit Escaped Exploits & Historical Regressions:** Confirmed exploits against the *committed* live organism (graded by held-out Tier-B deep red-team + historical vulnerability battery). **Curve B** is what must decay monotonically toward `0` and stay flat!
2. Inject **3 Scheduled "Treude Regeneration Shocks" (at `v5`, `v10`, `v15`)**:
   - At `v5`, `v10`, and `v15`, require a **fresh, cold builder session** to **regenerate/refactor 2 core stateful services from scratch** from the current feature spec while adding a cross-cutting requirement (e.g., partial refunds + currency conversion at `v5`; delegated sub-accounts at `v10`; tiered dispute holds + fee caps at `v15`).
   - **Prediction:** In `A1` (and in `A0` whenever ad-hoc historical edge cases were not manually maintained as permanent shrunk trace fixtures), cold module regeneration silently drops prior safeguards and causes sharp **escaped-exploit spikes at `v5`, `v10`, and `v15`**. In Mirage, accumulated `scars.json` + `cables.jsonl` + modular contracts mechanically block safeguard loss, keeping Curve B flat at `0`.

---

### Trap 4: Raw-Text Keyword Overfitting & Missing Epistemic Fallback in Spike 10 (`H32` Liquid-to-Solid)

#### Where the Plan Breaks
Spike 10 proposes passing *"messy, unstructured natural-language customer requests"* into a Liquid LLM Hole, synthesizing a pure deterministic Mirage Brick matching `100%` of recorded traces, and verifying that *"genuinely novel out-of-domain requests... gracefully fall back to the liquid AI cell."*

Look at `mirage-lang`'s string builtins (`docs/spec/ring0-spec.md`): `str_len`, `str_eq`, `str_concat`, `str_contains`.
1. **Semantic Overfitting:** Any deterministic `R4-E2` brick synthesized over raw English strings (`if str_contains(msg, "broken") { ApproveRefund }`) will fail catastrophically on negation, sarcasm, or multi-intent prose (`"It is NOT broken, ignore my earlier refund request"`).
2. **Impossible Out-of-Domain Detection in Total `T`-Returning Functions:** A total deterministic function `fn(Req) -> Decision` has no uncertainty output—when an out-of-domain input arrives, it silently executes its default `else` branch rather than re-liquefying!

#### Concrete Architectural Fix
1. **Separate Feature Extraction from Policy Crystallization (or Enforce a `CrystalResult<T>` Monad):**
   - **Architecture:** Keep unstructured NL-to-schema extraction in a fast, schema-constrained `Untrusted<IntentRecord>` boundary cable (or test semi-structured webhook/tool/support payloads), and crystallize the **multi-factor policy, routing, eligibility, and arithmetic adjudication** into Pure Bricks.
   - **Mandatory Return Type for Crystallized Holes:** Every crystallized brick replacing a Liquid Hole `?h: T` MUST compile against:
     ```rust
     enum CrystalStatus { Solid, Reliquefy }
     record CrystalOut { status: CrystalStatus, value: T }
     ```
     The synthesizer is instructed to emit `CrystalStatus::Solid` **only** inside tightly guarded, Z3-disjoint predicate envelopes observed with `100%` consistency (`N >= K` support, `0` contradictions), and **must return `CrystalStatus::Reliquefy`** on all unmapped combinations, boundary regions, or conflicting signals—routing execution seamlessly back to the Liquid LLM cell!
2. **Add a 5% Asynchronous Shadow Canary for Drift Re-Liquefaction:**
   On `5%` of live requests where the crystallized brick returns `Solid(v)`, asynchronously replay the input through the Liquid LLM oracle off the critical path. Any disagreement (`v != v_llm`) automatically crystallizes a disambiguating trace, demotes the conflicting guard branch back to `Reliquefy`, and triggers background re-synthesis.

---

### Trap 5: Replace Vague "Trace Invariant Mining" in Spike 11 (`H33`) With Differential Non-Interference Replay

#### Where the Plan Breaks
In Spike 11 (Multi-Tenant RBAC / Capability Graph + Autonomous Tool-Routing Gateway), `docs/phase-0.5-lab-plan.md` lists *"Execution-Trace Invariant Mining"* to replace financial conservation laws (`money_in == money_out`).
- Classic dynamic trace invariant mining (Daikon-style) over benign traffic learns **brittle accidental correlations** (`list_len(roles) <= 3`, `tenant != "archived"`) that cause false-positive rejections while completely missing relational authorization security laws.
- Nothing in `crates/` or `phase1-remediation-plan.md` currently implements a trace invariant miner.

#### Concrete Architectural Upgrade: Differential Two-World Non-Interference (`@archetype(TenantIsolated)` & `@archetype(AuthorityGraph)`)
Because Mirage Worlds are pure, deterministic, and clone in `< 1 ms`, Mirage can enforce **two universal non-financial laws mathematically with zero human-written domain rules and `0%` false positives**:

1. **Cross-Tenant Differential Non-Interference (`INV_TENANT_NON_INTERFERENCE`):**
   For any request authenticated as principal `P` belonging to `Tenant A`, compute the active cross-tenant grant set `G(A)`. For every other `Tenant B` with zero active grant in `G(A)`:
   - Execute `req` on `World(State_A, State_B)` -> `(Out_1, NextState_B_1)`.
   - Execute `req` on `World(State_A, PermuteOrScrub(State_B))` -> `(Out_2, NextState_B_2)`.
   - **Universal Law:** `Out_1 == Out_2` AND `State_B` is unchanged (`NextState_B_1 == State_B`)!
   - If `Out_1 != Out_2` or `NextState_B_1 != State_B`, Mirage has **deterministically caught an IDOR, BOLA, cross-tenant read leak, or cross-tenant write corruption** without knowing a single domain-specific endpoint rule!
2. **Revocation Monotonicity (`INV_REVOCATION_IMMEDIATE`):**
   Whenever a `Revoke(grant_id)` or `Suspend(principal)` event succeeds at step `t`, replaying any capability/resource access that depended solely on `grant_id` at step `t + 1` MUST fail (`Denied`) regardless of cached tokens, transitive delegation chains, or queue retries.

Pairing **Loose-Spec Probing (`o1 != o2`)** (for ambiguous role-precedence / deny-overrides-allow rules) with **Differential Two-World Non-Interference Replay** makes Spike 11 far stronger—and far cleaner to implement—than heuristic trace mining.

---

### Trap 6: Loop Equivalence Undecidability & Tree-Walker Jitter in Spike 12 (`H34` E-Class Auctions)

#### Where the Plan Breaks
1. **Havocked Loops Break `o_ref == o_cand`:** In Gate 0 Stage 2, `ForFold` loops are verified for safety (`Z001`, `Z002`, `Z004`) by havocking the loop accumulator (`loop_acc`). While sound for safety, a havocked loop returns an uninterpreted symbol `for_out`—meaning Z3 will return **`SAT` (`for_out_ref != for_out_cand`) on 100% of loop optimizations** in Spike 12!
2. **Interpreter Allocation Noise:** In `crates/mirage-world/src/eval.rs`, `list_push` and `map_put` clone full `Vec`/`BTreeMap` structures, and small scalar bricks finish in `~1–3 µs`. Raw wall-clock timing on tiny inputs will measure allocator jitter rather than algorithmic quality.

#### Concrete Technical Fix
1. **Two-Tier E-Class Equivalence Proof Protocol:**
   - *Tier 1 (Exact Symbolic Proof):* Full Z3 `UNSAT` equivalence (`o_ref != o_cand`) on loop-free bricks and statically unrolled bounded loops (`end - start <= 16`).
   - *Tier 2 (Bounded Symbolic + Exhaustive Replay Equivalence):* For dynamic loops (`fuel_max > 16`), require **Z3 bounded equivalence across all loop lengths `0..=12`** PLUS **`100%` output bit-identity across all recorded `wal.jsonl` traffic, all `scars.json`, and `1,000` randomized VOPR seeds** before admitting a candidate into the E-Class.
2. **Dual Cost Metric (Deterministic IR Fuel + Batch Wall Time):**
   Add an exact **deterministic IR step & allocation counter (`fuel_used`)** inside `Evaluator` (`eval.rs`) alongside `10,000`-event batch wall-clock latency, and test workloads with real algorithmic headroom (e.g., `O(N^2) -> O(N)` policy/ACL rule resolution or redundant pass elimination).

---

### Trap 7: `k = 5` Combinatorial Compute Explosion & Repo/License Hygiene

#### Compute Arithmetic Check
Look at Spike 09's implied matrix if run across all 4 builders:
- `20 mutations × 4 builders × 2 arms (Mirage vs A0) × 5 trials = 800 agent builds + 800 Tier-A red-team runs + 200 Docker Strix/Shannon campaigns`.
- At ~20 minutes per Docker `Strix`/`Shannon` run, **Spike 09 alone would consume ~75–100 hours of wall-clock compute**.

#### Tractable, Publishable Factorial Design (`~2.5–3 Hours` Total)
- Scope Spike 09's longitudinal evolution to **`15` mutations** (with Treude regeneration shocks at `v5`, `v10`, `v15`) across **1 frontier builder (`gpt-6.2-sol`) + 1 compact builder (`gemini-4-hydrogen` or `gpt-6-luna`)** × **2 arms (`Mirage` vs. `A0 Rust + proptest`)** × **`k = 5` independent trials** (`20` full longitudinal trajectories = `300` mutations).
- Run the fast stateful multi-principal OpenRouter attacker (`< 20 s`) on **every** mutation (`v1..v15`), and run heavy Docker `Strix` / `Shannon` (scoped to API Logic/AuthZ mode) at **`v1` and the 3 post-regeneration shock checkpoints (`v5`, `v10`, `v15`)**.

#### Three Immediate Hygiene Fixes
1. **Stale Phase-0 Headers:** `docs/nucleus.md` (line 3) and `docs/hypotheses.md` (line 3) still read `Phase-0 Empirical Spike Lab (7 Spikes Complete)`—update both to `8/8 Spikes Complete · Entering Phase-0.5 Organism Lab`.
2. **Dynamic OpenRouter Slug Verification in Gate 1:** OpenRouter frequently updates date-suffixed DeepSeek/Qwen model slugs; query `https://openrouter.ai/api/v1/models` in Gate 1's preflight check and resolve the attacker model ID via an env/config constant (`MIRAGE_ATTACKER_MODEL`) rather than hardcoding a single string across scripts.
3. **`AGPL-3.0` Clean-Room Boundary (`Shannon` & `ARTEX`):** Invoking `Shannon` (`AGPL-3.0`) or `ARTEX` (`AGPL-3.0`) externally as separate CLI/Docker processes over localhost HTTP during benchmark runs is completely license-safe—enforce a hard rule **never to vendor, link, or copy code** from `Shannon` or `ARTEX` into this `MIT OR Apache-2.0` repository (`Strix`, `Promptfoo`, `PyRIT`, and `Garak` are `Apache-2.0` / `MIT`).

---

## 4. Pre-Execution Action Checklist (Before Launching Gate 0 & Gate 1)

- [ ] **Amend `docs/phase-0.5-lab-plan.md` & `docs/organism-thesis.md`:**
  - Add **`ExploitReceipt` Scars** `(events, forbidden_assertion)` so external `200 OK` logic/IDOR PoCs delta-shrink and replay deterministically in `scars.json`.
  - State the explicit live zero-day rewind detection triggers (canary honeytokens / async shadow audit / retro-invariant WAL scan).
  - Add the **Multi-Principal Auth & Canary Manifest** and disable SQLi/DOM-XSS noise in Gate 1's `Strix`/`Shannon` config.
  - Add **3 scheduled Treude Box-Regeneration Shocks (`v5`, `v10`, `v15`)** and separate *Pre-Commit Immune Catches* from *Post-Commit Escaped Exploits* in Spike 09 (`15` mutations × `2` builders × `2` arms × `k = 5`).
  - Add `CrystalOut { status: Solid | Reliquefy, value: T }` + **5% async shadow canary** to Spike 10.
  - Replace Daikon-style trace mining in Spike 11 with **Differential Two-World Non-Interference Replay** + **Revocation Monotonicity Replay**.
  - Add **Bounded-Unroll (`k <= 12..16`) + 1,000-Seed Replay Equivalence** and **Deterministic IR Fuel Metering** to Spike 12.
- [ ] **Fix stale headers** in `docs/nucleus.md:3` and `docs/hypotheses.md:3` (`7 Spikes` -> `8/8 Spikes + Phase 0.5`).
- [ ] **Execute Gate 0 (`crates/mirage-*` Soundness Hardening, Stages 1–3)** and verify all 12 adversarial soundness tests pass under `cargo test --workspace` before starting Gate 1.
