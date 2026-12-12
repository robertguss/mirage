# Mirage Hypothesis Register & Future Spike Lab

> **Current Phase: Phase 0 (`8/8`) ✅ · Gate 0/1 ✅ · Spike 09 Pilot v3 (`H31`, `k = 1`) ✅ · Step 2 Ergonomics ✅ · GOAT Pillars 1–6 Aligned (`H35`–`H46`) ✅.** See [`docs/ROADMAP.md`](ROADMAP.md) for active Waves 1B–6. All Ring-0 hypotheses carry archived empirical verdicts below; `H9` (Human Lenses) is superseded by AX-first Direct Reality tools (`H37`–`H38`) in [`docs/goat-architecture.md`](goat-architecture.md).  
> **Vocabulary:** Active and Phase-0.5+ hypotheses use Mirage's canonical Organism terminology (**`Organism`**, **`Cell`**, **`Pure Fn`**, **`Channel`**, **`Membrane`**, **`Scar`**) defined in [`docs/glossary.md`](glossary.md); archived Phase-0 verdicts retain verbatim historical filenames and CLI tokens (`.brick`, `./world`, `Box`, `Cable`) matching `spikes/01..08`.

---

See [H47–H53](#learning-from-experience) for the new research questions and the [roadmap](ROADMAP.md#learning-from-experience) for sequencing.

## Falsifiable Central Thesis (Calibrated After Phase-0 Spikes 01–08)

> Combining a **familiar zero-sugar Rust-subset wire surface (`R4-E2`) over a Content-Addressed Canonical Merkle Graph of Pure Fns + Compiler-Pushed Per-Cell Scope (`H20`) + Surgical Partial-Acceptance Repair (`H2`) + Static Membrane Safety (`Trusted`/`Untrusted`, `Pii`, Linear `Budget` — `H17`/`H18`) + Millisecond Deterministic Shadow-Clone Replay with Auto-Shrunk Causal Scars (`H4`/`H12`) + Continuous Independent External Red-Teaming (`H31`–`H33`)** yields higher verified system reliability, zero cross-Cell False Greens, and compounding regression immunity across both frontier and compact models—relative to plain-text files, isolated unit tests, and external agent harnesses.
>
> *(Updated from initial thesis: Spike 01 falsified alien post-human syntax in favor of pretraining-aligned `R4-E2`; Spike 02 narrowed typed holes from greenfield authoring to surgical repair/migration; Spikes 04–08 confirmed static security membranes, native collections, modular Z3, messy-brief Loose-Spec probing, live disk migration + HTTP Channel replay, and 10-Cell scale.)*

---

## Candidate Hypotheses to Test (and Try to Disprove)

### H1 — Wire Representation Shootout (Untrained-Model Authoring Surface) — **FALSIFIED (Alien Syntax) / LOCKED `R4`**
- **Verdict ([Spike 01](../spikes/01-wire-and-explicitness/REPORT.md), `N = 96`):** Alien/structured authoring formats lost decisively. `R4` (minimal zero-sugar Rust-subset text) swept `24/24` (`100%`) Attempt-1, `0` parse errors, `4.08×` smaller than JSON (`R3`). On compact `gpt-6-luna`, Attempt-1 collapsed from `6/6` (`R4`) → `4/6` (`R1` SSA) → `1/6` (`R2` S-expr) → `0/6` (`R3` JSON).
- **Honest caveat:** `R4` succeeded largely by riding Rust expression pretraining priors on scalar tasks, not by overcoming an unfamiliar language. **Decision:** Use `R4` as the authoring wire projection for Pure Fns; keep canonical typed IR in the Merkle store.

### H2 — Authoring Loop & Verifier Feedback Granularity — **PARTIALLY CONFIRMED / REFRAMED**
- **Verdict ([Spike 02](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md), `N = 40`):**
  - *Greenfield (`Part A`, `N = 24`):* `F1` and `F3` tied at `12/12` (`100%`), and **0 models used top-down `?hole` decomposition** (`2.83` ops in `F3` vs. `1.00` in `F1`).
  - *Compound migration (`stress1`, `N = 8`):* `4/4` tie; `F3` cut authored bytes by **`51.7%`** via `--batch` hole fills + Z3 leaf shrinking, but needed `2` turns vs. `1` because committed `let` bindings lacked `reopen`/`replace`.
  - *Large greenfield (`stress2`, `N = 8`):* `F3` **lost `3/4` vs. `4/4`** when a `5s` Z3 nonlinear-inlining timeout wiped the AST to a root hole.
- **Decision:** Keep whole-function `R4-E2` for greenfield Pure Fn writes; narrow typed holes to **surgical repair/migration** (`reopen`/`replace` + `--batch` fills; NEVER shrink solver `timeout`/`unknown`).

### H3 — Explicitness vs. Compiler Materialization (Testing Rack 2026) — **CONFIRMED (`E2` Wire → `E1` Store)**
- **Verdict ([Spike 01](../spikes/01-wire-and-explicitness/REPORT.md), `N = 96`):** `0` type-annotation errors across all 96 tasks (`E1` `40/48` vs. `E2` `41/48` Attempt-1). On `R4`, `r4_e2` tied `r4_e1` at `12/12` (`100%`) while cutting bytes `26%` (`1,051 B` vs. `1,423 B`) and compiling to the exact same canonical typed hash.
- **Decision:** Boundary types (`E2`) on the authoring wire; compiler materializes full explicit types (`E1`) into the canonical Merkle store.

### H4 — Living World Evolution vs. Traditional Unit Testing — **CONFIRMED (Spikes 03 & 05 — Randomized VOPR + Native Collections)**
- **Verdict ([Spike 03](../spikes/03-speculative-worlds/REPORT.md) + [Spike 05](../spikes/05-collections-modular-vopr/REPORT.md), `N = 32` blind runs + `12` mutants):** Traditional unit tests produced `6/6` (Spike 03) and `6/6` (Spike 05) mutant False Greens and shipped live production bugs on `gpt-6-luna` in both spikes. Mirage's `clone → swap → replay → commit` with **80-seed automated randomized VOPR** over native `List`/`Map`/`Str` Cell state (`14–15 ms`) blocked `12/12` mutants, caught live dead-letter dedup bugs missed by *both* compact models (`VOPR:seed_5`), achieved **`0/16` False Greens**, and sped up frontier PR audits **`1.64×–2.26×`** (`49 s` vs `111 s` on `gpt-6.2-sol`; `75 s` vs `123 s` on `gemini-4-neon`).

### H5 — Proof-Carrying Optimization & E-Class Superposition Pure Fns
- **Question:** Can an untrained agent replace a simple reference **Pure Fn** with a faster implementation—or propose an e-graph rewrite rule (Cornell *Cedar* style)—while Z3 + bounded replay proves behavioral equivalence (`∀ x, fast(x) == slow(x)`) so the Organism runtime can auto-dispatch across an E-Class without touching contracts or callers? *(Tested directly in Phase-0.5 Spike 12 alongside `H34`.)*
- **Variants:**
  - `O1`: Reference Pure Fn vs. agent-proposed fast Pure Fn verified equivalent by Z3 + runtime auto-dispatch benchmark.

### H6 — Live Crystallizing Holes (Probabilistic → Deterministic Solidification)
- **Question:** Can a running **Organism** safely ship with sealed-contract **Liquid Cells / Holes** (`?edge`) and automatically crystallize deterministic, Z3-proved **Pure Fns** on demand as traffic stabilizes—converting expensive `Probabilistic/LLM` paths into `$0` deterministic execution without ever risking capability escalation? *(Tested directly in Phase-0.5 Spike 10 alongside `H32`.)*

### H7 — Multiplayer Swarm Holes & Multi-Model Proof Auctions
- **Question:** Does decomposing a multi-Cell / multi-Fn specification into sealed independent typed interfaces allow `N` concurrent heterogeneous models to build and verify an Organism in parallel with zero merge conflicts—and does racing `3+` vendor models inside an E-Class (letting equivalence proofs + IR `fuel_used` select the winner) strictly beat single-model iteration? *(Tested in Phase-0.5 Spike 12 alongside `H34`.)*

### H8 — 5-Axis Semantic Type Burden vs. Safety Yield
- **Question:** When an untrained model authors Pure Fns inside a 5-axis semantic type lattice (Shape/Refinement + Privacy Taint + Epistemic `Deterministic`/`Probabilistic` Grade + Fuel Bound + Channel Capability Blast Radius), how much can the compiler infer/propagate automatically versus require explicitly—and does the epistemic boundary catch real LLM-to-deterministic firewall bugs?

### H9 — Deterministic Mirage Lenses vs. Raw Code Review for Human Auditing — **DEFERRED TO RING 1 (Minimize Human Review Loop)**
- **Status:** Intentionally deferred past Phase 0 / 0.5. Humans are slow and miss CVEs at AI authoring speeds; Mirage prioritizes autonomous machine-verifying-machine guarantees first, revisiting human lenses later strictly for sensitive / mission-critical approval gates.

---

## Experimental Protocol Laws

To prevent self-deception and ensure publishable rigor across Phase 0 and Phase 0.5:
1. **Dual-tier blind model testing + independent external red-teaming:** Every spike runs cold on **at least one frontier model and one compact/fast model**, and Phase-0.5 adversarial spikes enforce **strict builder vs. open-weight attacker separation** (`MIRAGE_ATTACKER_MODEL` + `Strix` / `Shannon` / `Promptfoo`) alongside **`A0` (`Idiomatic Rust + proptest`, `k = 5`)** controls.
2. **Diverse workloads spanning financial and non-financial domains:**
   - *Compute/Bounds:* Binary frame parser + keyed MAC or saturating token bucket.
   - *Stateful Conservation:* Multi-currency escrow ledger & bounded retry queue.
   - *Non-Financial Authorization & Agents (Phase 0.5):* Multi-tenant RBAC / capability graph, autonomous tool-routing gateway, and Liquid-to-Solid policy triage.
3. **Append-only JSONL telemetry:** Every single tool call, compile attempt, error code, token count, Z3 verdict, shrunk Scar, and red-team PoC logged verbatim without cherry-picking.
4. **Strict anti-premature-lock rule:** No hypothesis becomes a locked Mirage Pillar until its spike produces hard comparative numbers.

---

### H10 — Bidirectional / Invertible Pure Fns
- **Question:** For what subset of the Pure Kernel can Z3/inversion cleanly synthesize or verify inverse Pure Fn transforms (`serialize` from `parse`, rollback from migration, input-finding from output predicates) fast enough to be a first-class authoring primitive?

### H11 — Proof-Carrying Cross-Organism Wire Boundaries
- **Question:** What is the verification latency and byte overhead of exchanging `(payload, #type_hash, #proof_cert)` over external **Channels** between two isolated Mirage **Organisms** vs. redundant schema re-validation—and does it eliminate whole classes of boundary-parsing bugs?

### H12 — Counterexample Scars & Dead-End Graveyards — **CONFIRMED (Spikes 03 & 05 — Live Multi-Generation Proof)**
- **Verdict ([Spike 03](../spikes/03-speculative-worlds/REPORT.md) + [Spike 05](../spikes/05-collections-modular-vopr/REPORT.md)):** Newly caught VOPR/chaos bugs auto-shrink to **2–4 deterministic events** (`2.5` avg) with per-tick causal Cell/Channel traces. In Spike 05's multi-generation `v2 → v3` audit, pre-existing v2 Scars fired live on **`4/4` models (`5` `SCAR` blocks in `0 ms`)**, blocking `gpt-6-luna` from re-introducing a v2 `INV_NO_DOUBLE_DEBIT` outage that slipped past `V1`'s `16/16` unit tests (`FALSE GREEN`). Unifying per-tick causal traces across *all* replay failures lifted compact-model repair to `100%` (`4/4` models committed cleanly).

### H13 — Resumable Merkle Continuations Across Organism Upgrades
- **Question:** Can a suspended algebraic-effect continuation frozen as a Merkle hash safely migrate and resume after the owning **Cell**'s entry **Pure Fn** hash is upgraded (verified by a typed continuation migration contract)?

### H14 — Agent-Extensible Compiler Passes Under a Tiny Verified Checker
- **Question:** Given a tiny Lean-verified Kernel Checker, can an AI agent invent a domain-specific shorthand or custom optimization pass whose lowered Pure Kernel output passes automated equivalence verification (`∀ x, pass(p)(x) == p(x)`) without ever expanding the Trusted Computing Base?

### H15 — Active Ambiguity Interrogation (Z3 Edge-Case Interviewer) — **CONFIRMED WITH SPEC=IMPL CAVEAT / REFRAMED**
- **Verdict ([Spike 02](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md), `5` formal cases + `3` causal retests):** Caught `5/5` underspecified specs as `AMBIGUOUS (sat)` in `22–39 ms`, proved `5/5` pinned specs `UNAMBIGUOUS (unsat)` (+ realizability `sat`) in `21–41 ms`, and eliminated `3/3` (`100% → 0%`) silent Z3-passing hidden-test bugs on `gpt-6-luna`.
- **Critical caveat:** Achieving full `unsat` unambiguity required encoding the entire branching implementation in SMT (`ambiguity.py:95-107`). **Decision:** Keep `H15` as an **optional interactive edge-case interviewer** during spec authoring, not a mandatory `unsat` compiler gate per Pure Fn.

### H16 — Single-Graph Choreography & CALM Monotonicity
- **Question:** Can an untrained model author a single location-tagged **Organism** choreography (`@client` / `@server` / `@worker` **Cells**) with fewer protocol-mismatch and race bugs than authoring separate client and server programs—and what fraction of real application Cells can Z3 automatically classify as coordination-free monotonic?

### H17 — Compile-Time Prompt-Injection Immunity (CaMeL Control/Data Types) — **CONFIRMED (With Layered Replay Nuance)**
- **Verdict ([Spike 04](../spikes/04-sovereign-security/REPORT.md), `N = 16` + `8` exploits):** Static `Trusted<T>`/`Untrusted<T>` + `Pii<T>` membrane lattice blocked **`5/5`** prompt-injection & PII exploits at **`0 ms` compile time** (`S001`, `S002`, `S003`) where `S1` benign tests went `5/5` False Green. On Part B PR audit, compact `gpt-6-luna` shipped **2 live prompt-injection exploits** in `S1` (`15/15` green) vs. **`0`** in `S2` (`4/4` models clean, `0` False Greens).
- **Honest nuance:** Static taint stops all *unendorsed* control hijacks and *all* PII leaks, while choosing the wrong untrusted input *upstream* of a valid endorser still requires causal adversarial replay (`./secworld verify`).

### H18 — Linear Economic & Token Budgets — **CONFIRMED**
- **Verdict ([Spike 04](../spikes/04-sovereign-security/REPORT.md), `N = 16` + `8` exploits):** All `4/4` untrained frontier and compact models mastered use-once linear `Budget` tokens (`budget_left` borrow + `llm_fast`/`llm_frontier` move) on **Attempt 1 (`0` linear errors across `12/12` greenfield Pure Fns / bricks)**. Static linear checking (`L001_LINEAR_USE_AFTER_MOVE`, `0 ms`) and Z3 spend ceilings (`Z010_BUDGET_OVERRUN`, `21–31 ms`) blocked both double-spend and overrun exploits at compile time (`0%` overruns).

### H19 — Sovereign Synthesis vs. Third-Party Libraries (Self-Sufficiency & CVE Surface) — **CONFIRMED (Bounded-Loop `Bytes` Frame + Keyed MAC)**
- **Verdict ([Spike 04](../spikes/04-sovereign-security/REPORT.md), `N = 16`):** All `4/4` models synthesized a zero-dependency, zero-capability binary invoice parser + ASCII sanitizer + rolling keyed MAC using bounded pure loops (`for ... with`, `<= 256` fuel cap, `56–61` Z3 bounds/overflow obligations proved in `473–536 ms`) on Attempt 1 in `1.8–2.1 KB`. Causal red-team replay (`REDTEAM:parser_trailing_smuggle`) enabled `gpt-6-luna` to fix framing/CRLF/timestamp vulnerabilities in 1 turn.

### H20 — The Language-as-Harness Effect (Thin Wrapper vs. Fat External Harness) — **CONFIRMED (Context Push + Static Security/Budget + Causal Diagnostics)**
- **Verdict ([Spike 02](../spikes/02-magnetic-holes-and-ambiguity/REPORT.md) + [Spike 04](../spikes/04-sovereign-security/REPORT.md)):** Compiler-pushed local closure per Cell/Pure Fn cut schema context by `61–83.8%` (Spike 02) and `52.9%` (`76.9%` on `parser`, Spike 04). Embedding CaMeL taint, PII non-interference, linear budgets, and per-tick causal traces inside the language let `gpt-6-luna` complete Part B faster (`26 s` vs `43 s`) with `0` exploits vs. `2` shipped in `S1`.

### H21 — Built-In Adversarial Immune System (`mirage fuzz`, formerly `mirage attack`)
- **Question:** Does running automated symbolic Z3 + VOPR chaos + red-team probes inside an isolated **Shadow Clone** prior to commit uncover real cross-Cell bugs missed by single-Fn contract proofs alone, and do captured **Scars** permanently block re-introduction? *(Confirmed internally in Spike 08 `H29`; extended to external offensive swarms in Phase-0.5 Spikes 09 & 11.)*

### H22 — Autophagic Self-Reforging Organisms Across Model Generations (`mirage reforge`)
- **Question:** Can a stronger model regenerate cleaner, lower-fuel **Pure Fns** across an **Organism** solely from existing Contracts + permanent **Scars** + recorded **Channel** traces while passing Z3 equivalence and zero-regression Shadow Clone replay diffs?

### H23 — Sovereign Strangler-Fig Differential Replacement
- **Question:** Can a Quarantined Legacy **Cell** (e.g., an external Python/Node parser or handler isolated behind typed **Channels** and `Landlock`/`seccomp`) be shadowed against an agent-synthesized zero-dependency Mirage **Pure Fn** across thousands of real recorded events to verify parity and safely retire the legacy dependency?

### H24 — Verifiable Execution Receipts
- **Question:** What is the runtime overhead of hash-chained deterministic execution receipts linking `(organism_hash, fn_hash, proof_cert, event_hash, state_hash)` per committed **Cell** transition?

### H25 — Minimal Capability Footprint Compilation
- **Question:** Can a Mirage **Organism** statically tree-shake its entire runtime capability surface down to only the exact OS syscalls and external **Channels** wired in the Organism graph (enforced via `Landlock`/`seccomp` or minimal microVM target)?

### H26 — Messy-Prompt Spec Hardening, Anti-Gaming Rule Audit & Universal Archetype Laws — **CONFIRMED (First Frontier False-Green Separation)**
- **Question:** Given ONLY a messy plain-English product brief (zero pre-written tests or invariants), do Z3 Edge-Case Probing (`probe-spec`), anti-gaming rule mutation auditing (`audit-rules`), and built-in Universal Archetype Laws (`@archetype(Ledger)`, `@archetype(Queue)`) outperform traditional AI self-graded TDD (`U1`)?
- **Verdict ([Spike 06](../spikes/06-spec-and-invariant-gaming/REPORT.md), `N = 8` + ablations, brand-new SaaS domain):** In `U1`, **even frontier `gpt-6.2-sol` AND compact `gpt-6-luna` shipped False Greens (`2/4` pass)** by writing 6–10 self-confirming unit tests around a wrong guess (`BETA` promo vs. `5`-credit floor). Mirage `U2` hit **`4/4` (`100%`) pass (`12/12` ambiguities pinned, `0` False Greens, `120` unseen VOPR seeds clean)**, blocked **`5/5` unspoken distributed disasters** via Universal Archetype Laws with zero user-written distributed tests, rejected lazy specs (`R001_WEAK_SPEC`), and cut `gpt-6.2-sol`'s wall time by **`2.9×`** (`45 s` vs `132 s`).
- **Design note:** Keep the LLM Spec Translator deliberately loose so Z3 catches unpinned boundaries rather than silently encoding a guess.

### H27 — Autonomous Durable Live Migration, Boundary Cable Record/Replay & Instant Rewind — **CONFIRMED**
- **Question:** Can an autonomous agent safely evolve a live persisted disk Organism/World (`StateV1 → StateV2`, 200+ live accounts, WAL + recorded external HTTP boundary Channels) with zero data loss, zero live network hits during shadow testing, zero non-VIP side-effect drift, and `< 1 ms` rewind?
- **Verdict ([Spike 07](../spikes/07-live-migration-and-cable-replay/REPORT.md), `N = 16` + real HTTP/WAL/rewind + 6-bug ablation):** Real local HTTP Channel recording → `0`-network shadow replay (`44–55 ms`) + `< 1 ms` bit-for-bit rewind verified end-to-end. `6/6` production migration/wire bugs passed `14/14` `M1` unit tests (`100%` False Green) and were `6/6` blocked by `M2` (`COMPILE_Z3`, `SHADOW_MIGRATION`, `CABLE_REPLAY`). On Part B PR audit, `gpt-6-luna M1` shipped 3 live DB catastrophes (`MIGRATION_PENNY_DRIFT`, `$450` held loss, 40 `seen_orders` wiped) while `M2` went `4/4` clean (`0` False Greens) and sped up frontier audits **`2.6×–2.8×`** (`37 s` vs `96 s` on `gpt-6.2-sol`; `49 s` vs `138 s` on `gemini-4-neon`).

### H28 — 10-Service Big-App Scale & Per-Box Context Isolation — **CONFIRMED (First 10-Box Frontier `A1` Collapse)**
- **Question:** When an app scales to 10 interconnected Cells/Boxes (`30/30` passing unit tests), does normal file auditing (`A1`) fail even on frontier models, and does Mirage (`A2`: `./world scope` + `47 ms` `./world fuzz`) maintain `100%` accuracy while isolating per-Cell context?
- **Verdict ([Spike 08](../spikes/08-scale-and-redteam-immune/REPORT.md), `N = 8` + 4-bug ablation):** `4/4` cross-Cell bugs fooled `A1` (`30/30` green) and were `4/4` blocked in `A2` (`47 ms`). In blind runs, **`3/4` models in `A1` — including frontier `gemini-4-neon` (`88 s`) plus both compact models — shipped `fx -> pricing` False Greens** (`pricing.brick` untouched!), while `gpt-6.2-sol` burned **`237 s`** editing `7/10` boxes. In `A2`, **`4/4` (`100%`) passed 120 unseen chaos seeds with `0` False Greens**, **`-89.8%` schema push**, **`6.6×` speedup on `gpt-6.2-sol`** (`36 s`), and both compact models fixed the 10-Cell app while inspecting ONLY **`3/10`** services.

### H29 — Autonomous AI Property Fuzzer Replacing Human PR Code Review (`mirage fuzz`) — **CONFIRMED**
- **Question:** Can an autonomous frontier AI agent inspect a `30/30`-green 10-Cell Organism/World via `./world scope` and fire `./world probe-trace` JSON sequences to discover and crystallize permanent Scars for all cross-service invariant bugs without human review?
- **Verdict ([Spike 08](../spikes/08-scale-and-redteam-immune/REPORT.md), `N = 2`):** Both `gpt-6.2-sol` (`47 s`, `8` probes → `7` Scars) and `gemini-4-neon` (`107 s`, `7` probes → `6` Scars) autonomously broke **`6/6` (`100%`)** distinct global invariants. **Production naming lesson:** OpenAI's API `cyber_policy` blocked the literal CLI verb `attack` and words `"adversarial red-team / exploit"` on `gpt-6.2-sol`; standardizing on `mirage fuzz` / QA invariant terminology resolved it cleanly.

### H30 — Real AI Loose-Spec Translation for Automated Z3 Ambiguity Probing — **CONFIRMED**
- **Question:** Given unseen messy English product briefs, can untrained frontier and compact models author valid Loose-Spec JSONs that preserve subtle corner-case ambiguities for Z3 `o1 != o2` discovery rather than silently guessing?
- **Verdict ([Spike 08](../spikes/08-scale-and-redteam-immune/REPORT.md), `N = 4` × 2 unseen briefs):** **`8/8` (`100%`)** outputs compiled cleanly and were Z3-realizable (`24–33 ms` Z3 probe). **`21/24` (`87.5%`)** ambiguities were preserved (`gpt-6.2-sol`: **`6/6` = `100%`**; `gpt-6-luna`, `gemini-4-neon`, `gemini-4-hydrogen`: **`5/6` = `83.3%`** each; union of the two compact models = **`6/6` = `100%`**).

### H31 — The Antifragility Curve, Treude Regeneration Shocks & Rollback-to-Immunity — **PILOT v3 (`k = 1`) CONFIRMED BET #1 & LAYER-1 MEMBRANES (`k = 5` Deferred to Wave 5)**
- **Question:** Across `15` longitudinal **Organism** mutations with `3` cold-builder **Treude Regeneration Shocks (`v5, v10, v15`)** (regenerating 2 core stateful **Cells** from scratch), independent external red-teamers (`MIRAGE_ATTACKER_MODEL` every mutation + API-scoped `Strix`/`Shannon` at `v1, v5, v10, v15`) emitting `ExploitReceipt` **Scars**, and explicit live zero-day rewind triggers (canary honeytokens / async audit / WAL retro-scan), does Mirage keep post-commit escaped exploits (Curve B) near `0` while outperforming **`A0` (`Idiomatic Rust + proptest`, `k = 5`)**?
- **Pilot v3 Evidence ([`PILOT_V3_CALIBRATED_NOTES.md`](../spikes/09-antifragile-organism/results/pilot_v3_calibrated/PILOT_V3_CALIBRATED_NOTES.md), [`spike-09-pilot-v3-audit.md`](audits/spike-09-pilot-v3-audit.md), `90` mutations, `22` live `Strix 1.8.0` scans):** Even after ruthless de-confounding, Mirage suffered **`0/25`** Treude Shock regressions vs. **`13`** genuine post-fix Shock regressions (`24` raw) on `A0-RT`, and **`0/30`** CaMeL SSRF/PII/Budget escapes vs. live Rust subdomain SSRF (`scar_51fffc7e0f9f`) + `v15` Shock regression. Raw frontier `AUC_heldout` (`M | neon` `12` vs `A0-RT | neon` `2`) exposed `R4-E2` surface friction (`guard`, `..base`, `Int[LO..=HI]`, Z3 spans) subsequently resolved in Step 2 (`2ceb4ad464`); full `k = 5` statistical-power campaign is scheduled in [`docs/ROADMAP.md`](ROADMAP.md) Wave 5.

### H32 — Liquid-to-Solid Crystallizing Holes (`CrystalOut<T>` + `CompCRC` Conformal Surprise Bounds) (Spike 10 — Planned)
- **Question:** Separating NL extraction (`Untrusted<IntentRecord>` boundary **Channel**) from crystallized **Pure Fns** returning `CrystalOut { Solid | Reliquefy, value }` governed by **Compositional Conformal Risk Control (`CompCRC`)** and Hölzle-Ungar anti-deoptimization hysteresis ($10^4\text{ J} \to 10^{-9}\text{ J}$ metabolic phase transition), can a Mirage **Liquid Cell / Hole** cut latency/cost by `>= 100×` on stabilized traffic, resist independent `Promptfoo`/`PyRIT` prompt injections across CaMeL/`Budget` membranes, and cleanly return `Reliquefy` on novel out-of-domain inputs?

### H33 — Non-Financial Organisms & Differential Two-Organism Non-Interference (Spike 11 — Planned)
- **Question:** On a Multi-Tenant RBAC / Capability Graph + Autonomous Tool-Routing Gateway (stateful **Cells** + outbound tool **Channels**, zero financial conservation laws), do `< 1 ms` **Differential Two-Organism Non-Interference (`INV_TENANT_NON_INTERFERENCE`)**, **Revocation Monotonicity (`INV_REVOCATION_IMMEDIATE`)**, Loose-Spec probing (`o1 != o2`), and external `Strix`/`Shannon`/`Promptfoo` `ExploitReceipt` Scars outperform **`A0` (`Idiomatic Rust + proptest`, `k = 5`)** on IDOR, BOLA, stale-revocation, and tool-hijack exploits?

### H34 — E-Class Superposition, `DDEC` Unbounded Loop Equivalence & Multi-Model Proof Auctions (Spike 12 — Planned)
- **Question:** Using **Data-Driven Equivalence Checking (`DDEC`)** (inferring inductive loop simulation relations from `wal.jsonl`/VOPR traces and discharging unbounded equivalence in Z3) plus deterministic IR `fuel_used` + `10k`-batch benchmarking, can `3+` distinct vendor models asynchronously evolve provably equivalent faster **Pure Fns** inside a semantic Merkle E-Class and hot-swap live into a running **Organism** with zero behavioral drift?

---

## GOAT Discovery Hypotheses (`H35`–`H46`: AX-First, Local Verifier-RL, Direct Reality, Physics & Molting Scale)

### H35 — Pretraining-Prior Wire Shootout Over Pure Operation Trees (`TypeScript` vs. `Typed Python` vs. `Flat Rust v2`) (Wave 1B — Planned)
- **Question:** When source files are deleted in favor of pure canonical `IrExpr` operation-tree storage and syntax acts strictly as a disposable MCP transport packet, which pretraining-aligned wire projection—**`Strict Functional TypeScript`**, **`Strict Typed Python`**, or **`Flat Algebraic Rust v2`** (`guard`, `..base`, `hole!` + postfix `expr?`), or **polyglot per-model wire selection**—minimizes BPE decode tokens, wall-clock repair latency, and escaped logic bugs (`AUC_heldout`) across frontier and compact models on multi-mutation stateful edits?

### H36 — Edit Action-Space Granularity Shootout (`Whole-Cell` vs. `Atomic Per-Action Fn` vs. `Structured Clause Patch`) (Wave 1B — Planned)
- **Question:** Holding the canonical operation-tree store and wire syntax constant, does addressing and swapping **atomic per-action Pure Fn slots** (`Vault.transfer`, `~20` lines) or **structured clause patches** outperform **whole-Cell replacement** (`~180` lines) on decode latency, token cost, and zero sibling-action collateral regressions across longitudinal mutations?

### H37 — AX Counterfactual Repair Feedback (`mirage_why` & `mirage_why_not` Weighted MaxSMT) (Wave 2 — Planned)
- **Question:** Does automatically returning causal branch slices (`mirage_why`) plus **Z3 Weighted MaxSMT minimal counterfactual input/state flips (`mirage_why_not`)** on failed checks and Scars significantly reduce agent repair turns, token burn, and compact-model failure rates compared to standard failure logs?

### H38 — Unsupervised Collateral-Damage Detection & Z3 Frame-Proof Governance (`mirage_diff_reality`) (Wave 2 — Planned)
- **Question:** On feature tickets containing planted collateral-damage traps (e.g., `||` vs. `&&` altering non-target user cohorts without violating safety invariants), how do three governance arms compare on False-Green escape rate, Autoimmunity (false rejection) rate, and cost: **(1)** Builder Self-Diff over `50k` replayed events, **(2)** Independent Cross-Vendor Change-Scope Judge + Z3 Frame Proof ($\forall x \notin \text{ChangeScope}: f_{\text{new}}(x) == f_{\text{old}}(x)$), and **(3)** Autonomous Z3 Frame Proof + Dual-Judge Ambiguity Escalation?

### H39 — Noether Conservation Types (`conserved Quantity<Tag>`) & Nominal Tenant Symmetry (Wave 4 — Planned)
- **Question:** Generalizing linear `Budget` (`L001`–`L003`) to user-declared conserved assets (`conserved Usd`, `split`/`merge`, capability-gated `Mint`/`Burn`) plus nominal `TenantId` permutation symmetry, does Layer-1 type checking eliminate `100%` of money/dust/quota creation bugs and cross-tenant BOLA leaks in `0 ms` without degrading Attempt-1 cold authoring accuracy on compact models?

### H40 — Two-Sector Thermodynamic State & Surgical "Causal Tweezers" (`mirage excise` vs. `mirage rewind`) (Wave 3 — Planned)
- **Question:** Under simulated live attacks mixed with `10,000` concurrent benign user transactions and mid-incident credential revocations, does partitioning state into **Reversible $\mathbb{Z}$-Set HAMT Deltas (`±ΔS`)** + an **Inflationary Forward-Only Entropy/Revocation Ledger** enable `mirage excise <bad_event>` to surgically undo *only* the exploit's future causal light cone (`0` lost unrelated user transactions, `0` un-revoked credentials) compared to global snapshot `mirage rewind`?

### H41 — Danger-Gated Symbolic & Metamorphic Antibodies (Closing `P2Patch`'s `41%` Bypass Gap) (Wave 3 — Planned)
- **Question:** Requiring Matzinger algebraic tissue-damage witnesses on Scar admission (`0%` Autoimmunity Rate), checking domain **Metamorphic Relations** (e.g., split-transfer fee subadditivity), lifting concrete `1–6` step `ExploitReceipt` Scars into parameterized symbolic properties (`ICE`/`LimICE`), and probing post-patch sibling variants before commit—by how much does Mirage reduce sibling-variant exploit bypasses relative to concrete-trace Scars alone?

### H42 — Rename-Proof Structural Schema Slots & Bidirectional Edit Lenses (Wave 6 — Planned)
- **Question:** Does decoupling permanent structural record/enum slot IDs (`slot #0`, `slot #1`) from display labels (`hash.rs` `Defect L-3`) and expressing schema evolution (`v1` $\leftrightarrow$ `v2`) via bidirectional **Edit Lenses** preserve Merkle hash stability across renames and enable zero-downtime multi-version Cell coexistence?

### H43 — Perceus (`FBIP`) Native/Wasm Compilation & Exact `Decimal` Throughput (Wave 6 — Planned)
- **Question:** Compiling canonical Mirage operation trees to native machine code / deterministic Wasm with **Perceus reference-counted in-place reuse** over persistent HAMTs (and native fixed-point `Decimal`), what throughput, tail-latency, and shadow-fork cost (`O(1)` root copy) does Mirage achieve relative to the `eval.rs` tree-walker and idiomatic Rust (`Axum`)?

### H44 — Single-Graph Full-Stack Choreographies, DBSP Views & Legacy Strangler Cells (Wave 6 — Planned)
- **Question:** Can AI agents build and evolve a complete end-to-end application (`@client` + `@server` + `@worker` **Choreography** with Lean-verified endpoint projection, `[pii]`-redacting incremental **DBSP** read views, and a `Landlock`/`seccomp` **Quarantined Legacy Cell**) inside one Mirage Organism with fewer cross-layer schema/auth bugs and lower token cost than multi-file TypeScript/Rust full-stack repositories?

### H45 — Sovereign Local Mirage-RL Models (`3B–14B` GRPO Verifier-RL: Wire Skins vs. Direct Tree Opcodes vs. `2T` Cloud APIs) (Wave 1C — Planned)
- **Question:** Because Mirage isolates per-action scope to `~300` tokens, bans third-party library trivia, and scores 16 parallel candidates in `< 100 ms` via a staged anti-gaming reward ladder (Layer-1 Membranes + Layer-2 Z3 + `rule_audit.rs` mutant killing + Layer-3 VOPR/Scars + `fuel_used`), can an Apache-2.0 **`3B–14B` open-weight model** trained on Colab `A100`/`H100` GPUs (`LoRA SFT` + `TRL/Unsloth GRPO`) and quantized to consumer-laptop `GGUF`/`MLX` (`2.5–8 GB` RAM, `$0` API spend) match or beat untrained `2T` cloud frontier models on verified Cell synthesis, counterfactual repair, and E-Class optimization—and does training directly on **grammar-constrained canonical tree opcodes (`0%` parse errors)** outperform natural-language wire skins?

### H46 — Co-Evolutionary `Builder-4B` vs. `Breaker-4B` Local Adversarial Self-Play & On-Device Liquid Holes (Wave 1C / Wave 5 — Planned)
- **Question:** Training a local **`Mirage-Breaker-4B/8B`** model via GRPO (rewarded strictly when its `probe-trace` / `ExploitReceipt` sequences trigger Matzinger algebraic danger signals against `Mirage-Builder-4B/8B` inside `< 1 ms` Shadow Clones), does offline adversarial self-play monotonically reduce held-out `Strix`/`Shannon` escape rates at `$0` API spend with zero cloud `cyber_policy` refusals—and can the same local `4B` model serve Spike 10 runtime `Liquid Holes` 100% on-device until paths crystallize into `50 ns` deterministic trees?

## Learning from experience

The [roadmap](ROADMAP.md#learning-from-experience) records scope and status. The [discussion](research/what-an-application-learns.md) explains the rationale. A bounded demonstration leaves the broader hypothesis open.

### H47 — Replaying a learned case

With identical starting state and requests, chaining candidate outputs should catch the known reservation regression in both policy directions where fixed input replay missed it. A missed recurrence or rejection of an equivalent implementation falsifies the narrow claim. [B1 protocol](../spikes/reservation-promises/retention-protocol.md)

### H48 — Independent obligations

Rechecking a separately retained owner rule should detect at least one policy reversal beyond the B1 history without blocking correct replacements. Test whether keeping the original clause is sufficient. Test false refusals as well as false admissions. A later lifecycle test must allow new terms while tracking old instances to release. [B2 protocol](../spikes/reservation-promises/retention-protocol.md)

[B1/B2 evidence](../spikes/reservation-promises/retention.md) supports H47 in the two simulated decisions. H48 received partial support. An independent conditional rule caught a case outside the recorded sequence and allowed both valid controls in each policy. It also missed a wrongful refusal. Binding individual obligations across policy revisions remains open.

### H49 — Discovering a missing decision

On held-out changes, compare the same brief and implementation with and without a generated pair of disagreeing outcomes. Count correct requests for clarification, unjustified assumptions, unnecessary questions and time to resolution. Include fully specified controls. Reject the idea if more questions simply shift the work to a human.

### H50 — Research initiated by the application

Given the same budget and permitted edits, compare a baseline search with proposals informed by observations and past trials. Check hard obligations first, then report held-out benefits, overhead and prediction error separately. No benefit after costs, unreported regressions, or a change outside the authorized scope counts against the claim. Keep the evaluator independent, especially for research on Mirage itself.

### H51 — Specialization by deployment

Starting from identical images, compare specialized and common runtimes against each workload with the application held fixed, then exchange runtimes and workloads. Account for research and upkeep. If the same version dominates everywhere, the evidence favors a shared improvement.

### H52 — Dormancy with recoverable knowledge

During simulated quiet periods compare research enabled, disabled, and an execution-only baseline. Record idle cost, attempted research while disabled, retained commitments and the effort to resume a change after explicit reactivation. Any unauthorized research or lost obligation fails the operational criterion.

### H53 — Learning across applications

With permission and synthetic examples, transfer a scenario from reservations to rentals. Compare with a fresh start on time to discover the missing decision, incorrect rules adopted, and recipient-specific correctness. Include opposite correct answers. Reject transfer if importing the donor’s policy explains the apparent benefit or makes the recipient worse.
