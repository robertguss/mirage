# Mirage Critical Technical, Scientific & Strategic Audit

> **Audit Date:** 2026-12-10  
> **Scope:** Complete repository audit covering Phase-0 Empirical Spike Lab (`spikes/01..08`, `docs/`) and the Phase-1 zero-dependency Rust workspace (`crates/mirage-*`, `6,337` LoC, `docs/spec/ring0-spec.md`).  
> **Overall Assessment:** High-novelty AI-era verification architecture undermined by **(1)** a confounded benchmark control arm in Phase-0 spikes, **(2)** critical Z3/type-checker soundness holes and unwired runtime commands in Phase-1 `crates/`, and **(3)** an unresolved strategic tension between building a narrow verified policy/coordination kernel vs. a deterministic Rust-to-Wasm harness.

---

## 1. Executive Scorecard

| Audit Dimension | Score | Summary Verdict |
| --- | ---: | --- |
| **Core Thesis & Architecture** | **9.0 / 10** | Compressing compiler-pushed minimal scope, modular-contract SMT, deterministic multi-box VOPR simulation, and auto-shrunk causal Scars into one commit loop is genuinely original. |
| **Phase-0 Spike Discipline** | **8.0 / 10** | Rare willingness to falsify initial sacred cows with cold multi-model runs (rejecting alien wire syntaxes, greenfield typed holes, and mandatory `unsat` spec unambiguity). |
| **Benchmark Control Fairness** | **4.5 / 10** | Control arms (`A1`/`W1`/`S1`/`M1`) pair `R4` syntax with weak static unit tests rather than idiomatic Rust/Python + property testing (`proptest`/`Hypothesis`), with `n = 1` per `(model, mode)` cell in Spikes 03–08. |
| **Layer-1 Static Checker (`mirage-lang`)** | **6.0 / 10** | Clean de Bruijn lowering and linear `Budget` tracking, but CaMeL `S001` is bypassable via record-wrapped `Trusted<T>` returns and cross-brick implicit-taint laundering, and `Pii<T>` is an unusable write-only black box. |
| **Layer-2 Formal Verifier (`mirage-z3`)** | **3.5 / 10** | Critical soundness bug globally asserting callee `ensures` outside path conditions; `Z001` (`i64` overflow) and `Z004` (index bounds) unimplemented; Euclidean SMT `div`/`mod` mismatches Rust truncating `/` and `%`; `for` loop bodies ignored. |
| **Layer-3 World Runtime & CLI (`mirage-world`, `mirage-cli`)** | **4.0 / 10** | `flock` + atomic CAS + `< 1 ms` rewind work, but `mirage fuzz`, `mirage probe-trace`, and `mirage migrate` are missing from the CLI/MCP server, multi-box cable topology does not exist in `WorldStore`, and `CableReplayer` overwrites repeated calls. |
| **General-Purpose Expressiveness** | **3.0 / 10** | Policy/transaction DSL ceiling: `i64` only (no decimals/floats), no generics/closures, `1,024` hard loop cap, `O(N)` full-clone collections in a tree-walking interpreter, and prefix `?hole` syntax that will collide with Rust's postfix `?` prior at scale. |

---

## 2. What Genuinely Works (Keep & Protect)

1. **Empirical Falsification of Post-Human Syntax Myths (Spikes 01–02):**
   - **Spike 01 (`N = 96`):** Demonstrated cleanly on compact models (`gpt-6-luna`) that alien authoring formats collapse (`0/6` Attempt-1 on JSON ASTs, `1/6` on S-expressions) while a zero-sugar, boundary-typed Rust-subset wire surface (`R4-E2`) hit `24/24` first-shot at `4.8×` smaller byte footprint and compiled to bit-for-bit identical canonical IR hashes as `R4-E1`.
   - **Spike 02 (`N = 43`):** Honestly documented that `0/24` models voluntarily used top-down `?hole` decomposition for greenfield authoring, and that shrinking a 5-second Z3 timeout wiped valid AST structure (`3/4` vs. `4/4` loss on `stress2`). Narrowing holes to surgical repair/migration—with the hard law to *never* shrink solver `timeout`/`unknown`—was the right call.
   - **Loose-Spec Edge-Case Interviewing (Spikes 02, 06, 08):** Recognizing that mandatory `unsat` unambiguity forces `spec == impl` duplication (`ambiguity.py:95-107`), and pivoting to `o1 != o2` over deliberately loose declarative rules (plus dual-compact union in Spike 08 achieving `6/6` ambiguity recall in `21 s`), is a real workflow contribution.

2. **The 3-Layer Verification Split & Permanent Causal Scars (Spikes 03–08):**
   - Combining **(1)** `0 ms` static taint/linearity/types, **(2)** `20–60 ms` modular-contract Z3 (avoiding exponential callee-inlining timeouts at `N >= 4`), and **(3)** millisecond deterministic multi-box simulation with delta-shrunk `1–6` event Scars and **per-tick causal box traces** directly addresses cross-service AI blind spots.
   - In Spike 08, compact models repaired a 10-service world while reading only `3/10` services (`-89.8%` schema push via `./world scope`), whereas `3/4` models in `A1` (including frontier `gemini-4-neon`) shipped the `fx -> pricing` JPY minimum-fee violation (`30/30` unit tests green).

3. **Operational Agent-Systems Discoveries:**
   - Using compact models as friction canaries uncovered real concurrency and platform hazards: parallel `swap` tool calls racing on unlocked `state.json` (Spike 04 `gemini-4-hydrogen`) and frontier API `cyber_policy` classifiers blocking CLI verbs named `attack` / `"exploit"` (Spike 08 `gpt-6.2-sol`, resolved by standardizing on `mirage fuzz` / `probe-trace`).

---

## 3. Forensic Audit of the Phase-1 Rust Implementation (`crates/mirage-*`)

Although `docs/spec/ring0-spec.md` describes Ring 0 as "Phase 1 Locked," a line-by-line inspection of `crates/` exposes critical soundness defects and unimplemented specification claims.

### 3.1 Critical Soundness Defects in `mirage-z3`

#### Defect Z-1: Unconditional Global Assumption of Callee Postconditions
- **Location:** `crates/mirage-z3/src/verify.rs:350-377` (`SmtCtx::encode_modular_call`)
- **Code:**
  ```rust
  self.env.push(ret_val.clone());
  for ens in &callee.contract.ensures {
      let ev = self.encode(ens, "true");
      if let Some(ea) = ev.as_atom() {
          self.assumes.push(ea.to_string());
      }
  }
  ```
- **Bug:** Callee `ensures` clauses are pushed unconditionally into top-level `self.assumes` under path condition `"true"` rather than guarded by the call site's path condition `pc` (`(=> pc ea)`).
- **Minimal Reproducer / Impact:** Suppose `callee(x)` has `requires x > 0` and `ensures result > 0 && x > 0`. If `caller(x)` executes `if (x > 0) { callee(x) } else { 100 / 0 }`, encoding the `then` branch globally asserts `(> x 0)` across the *entire* SMT script. When Z3 checks the `else` branch (`(and true (not (> x 0)))`), the global assumption `(> x 0)` makes the path condition contradictory (`UNSAT`), **silently proving division-by-zero and false postconditions safe on the `else` branch**.

#### Defect Z-2: Missing `Z001` (`i64` Overflow), Missing `Z004` (Bounds), and Verifier/Evaluator Division Mismatch
- **Location:** `crates/mirage-z3/src/verify.rs:98-100, 220-250, 319-348` vs. `crates/mirage-world/src/eval.rs:208-223, 259-283`
- **Bug:**
  1. `docs/spec/ring0-spec.md` Section 5.1 claims `mirage check --z3` verifies `i64` overflow/underflow (`Z001`) and `Bytes`/`List` index bounds (`Z004`). Neither obligation exists anywhere in `crates/mirage-z3`.
  2. `verify.rs` models `Ty::Int` as unbounded mathematical SMT `Int` (`+`, `-`, `*`, `div`, `mod`), whereas `eval.rs` executes checked 64-bit signed `i64` arithmetic (`checked_add`, `checked_mul`, `checked_div`, `checked_rem`).
  3. SMT-LIB `(div a b)` and `(mod a b)` implement **Euclidean** division (remainder is always non-negative: `(div (- 7) 2) == -4`, `(mod (- 7) 2) == 1`), whereas Rust's `checked_div` / `checked_rem` in `eval.rs` implement **truncating** division (`-7 / 2 == -3`, `-7 % 2 == -1`).
- **Impact:** Z3 proves bricks `UNSAT` (verified) that deterministically fail at runtime with `E003_OVERFLOW` (e.g., `x + 1` at `i64::MAX`, or `x * y`) or `E009_BOUNDS` (`list_get(xs, 999)`), and Z3 proves theorems about negative division/modulo that evaluate to different numbers at runtime.

#### Defect Z-3: `for ... with` Loop Bodies Are Completely Skipped by Z3
- **Location:** `crates/mirage-z3/src/verify.rs:304-317` (`SmtCtx::encode_for`)
- **Code:**
  ```rust
  IrKind::ForFold { start, end, fuel_max, init, .. } => self.encode_for(start, end, *fuel_max, init, &expr.ty, pc),
  ```
- **Bug:** `IrKind::ForFold` ignores `step` via `..`, never traverses the loop body AST, checks only `0 <= end - start <= fuel_max`, and returns an unconstrained fresh variable `for_out`.
- **Impact:** Any division-by-zero (`Z002`), budget overrun (`Z010`), or violated callee `requires` (`Z022`) *inside* a loop body is **never checked by Z3**. Conversely, any `ensures` postcondition depending on a loop's return value fails spuriously because `for_out` is unconstrained.

#### Defect Z-4: Raw SMT-LIB Identifier Interpolation & Fragile 2-Line Model Parser
- **Location:** `crates/mirage-z3/src/verify.rs:394`, `loose_spec.rs:51-53`, `solver.rs:51-89`
- **Bug:**
  - `verify.rs:394` interpolates raw Mirage parameter names directly into `(declare-const {name} Int)`. If an agent names a parameter `div`, `mod`, `and`, `or`, `ite`, or `let`, Z3 rejects the invalid SMT-LIB2 script, and `parse_z3_status` (`solver.rs:51-65`) maps any non-`sat`/`unsat` stdout to `Z3Status::Unknown` -> **`Z009_SOLVER_TIMEOUT`**!
  - `loose_spec.rs:51-53` passes any JSON string node verbatim into SMT-LIB without validating against declared input variable names.
  - `parse_z3_model` (`solver.rs:67-89`) assumes every `(define-fun ...)` spans **exact 2-line pairs** (`lines[i + 1]`). Single-line or 3+ line formatted Z3 definitions silently drop counterexample bindings.

---

### 3.2 High-Severity Soundness & Usability Defects in `mirage-lang` and `mirage-ir`

#### Defect L-1: CaMeL `S001` Bypass via Record-Wrapped `Trusted<T>` and Cross-Brick Implicit-Taint Laundering
- **Location:** `crates/mirage-lang/src/checker.rs:284-287, 349-351, 556-578`
- **Bugs:**
  1. **Record/Result wrapper bypass:** In `check_if` (`checker.rs:284`) and `check_match` (`checker.rs:349`), privileged output detection checks `matches!(t.ir.ty, Ty::Trusted(_)) || t.did_spend || e.did_spend`. If an `if` branch returns a **Record containing a `Trusted<Str>` field** (such as `record Action { cmd: Trusted<Str> }`) or `Result<Trusted<Str>, ErrCode>`, `matches!(..., Ty::Trusted(_))` evaluates to **`false`**, allowing an `Untrusted<Bool>` condition to pick between privileged commands with zero error.
  2. **Cross-brick implicit-flow laundering:** Branching on an untrusted condition sets `untrusted_taint: true` on a plain `Int` result (`let x: Int = if (untrusted_cond) { 1 } else { 2 }`), which blocks `trust_literal(x)` *locally* (`checker.rs:743`). However, passing `x` into `brick helper(y: Int) -> Trusted<Int> { trust_literal(y) }` succeeds because `check_call` (`checker.rs:559`) checks only `Ty` equality (`Int == Int`) and checks `helper` in isolation with `y.untrusted_origin = false`.

#### Defect L-2: `Pii<T>` Is an Unusable Write-Only Black Box (and Lacks Implicit-Flow Tracking)
- **Location:** `crates/mirage-lang/src/checker.rs:774-780`, `crates/mirage-world/src/eval.rs:321`
- **Bug:** The *only* builtin or operator in `mirage-lang` that accepts `Pii<T>` is `redact_pii(p)`, which discards the input and returns the literal string `"[REDACTED]"`. You cannot check the length of a `Pii<Str>`, validate an email format, compute tax brackets on a `Pii<Int>`, or transform `Pii<A> -> Pii<B>`. Meanwhile, `checker.rs` tracks `untrusted_taint` on `CheckOutcome` but has zero `pii_taint` field for implicit flows once any `Pii` observation primitive is added.

#### Defect L-3: Alpha-Equivalence Stops at Record, Field, and Enum Names
- **Location:** `crates/mirage-ir/src/hash.rs:48-55, 73-112`
- **Bug:** While parameters, locals, and callee brick names are erased via de Bruijn indices and callee SHA-256 digests, `encode_ty` and `encode_ir_compound` hash raw ASCII record names, field names, enum names, and variant names into every `CanonicalBrick` digest. Renaming a record field invalidates every downstream Merkle hash.

#### Defect L-4: Rule Auditor (`mirage audit-rules`) Silently No-Ops on Record/Enum/Result Return Types
- **Location:** `crates/mirage-z3/src/rule_audit.rs:48-84` (`build_mutants`)
- **Bug:** `build_mutants` only generates mutants when `brick.return_ty` is top-level `Ty::Int` or `Ty::Bool` (`_ => {}` returns `0` mutants!). Almost every real World Box returns a `Record` (e.g., `PriceOut`, `LedgerOut`, `AuditOut`) or `Result<T, E>`. Running `mirage check --audit-rules` on any record-returning brick with `ensures true` kills `0/0` mutants (`survived.is_empty() == true`) and **falsely reports `ok: true` instead of `R001_WEAK_SPEC`**!

---

### 3.3 Hollow Plumbing & Concurrency/Replay Defects in `mirage-world` and `mirage-cli`

1. **Missing Spec'd CLI & MCP Commands (`fuzz`, `probe-trace`, `migrate`):**
   - `docs/spec/ring0-spec.md` Sections 6.2 & 7 define `mirage fuzz`, `mirage probe-trace`, and `mirage migrate` (plus MCP tools `mirage_fuzz` and `mirage_probe_trace`).
   - None of them exist in `crates/mirage-cli/src/main.rs:21-88` or `crates/mirage-cli/src/mcp.rs:19-28`.
   - `WorldManifest` (`crates/mirage-world/src/cas.rs:9-20`) stores only flat `box_id -> hash` maps with **no box wiring topology, no state schemas per box, no event routing, and no world invariant execution**. In `crates/mirage-cli/tests/ring0_integration.rs:304`, the test suite bypasses `mirage fuzz` by manually editing `mf.fuzz_passed_hashes = Some(mf.candidate_hashes.clone())` on disk.
2. **Alphabetical Brick Selection & No Shared Helpers in `cmd_world_swap`:**
   - In `crates/mirage-cli/src/commands.rs:159-165`, `cmd_world_swap` compiles `new_src` with `base_bricks = None` (preventing calls to shared helper bricks) and selects `checked.bricks.values().next()` from a `BTreeMap<String, CanonicalBrick>`. If a box source file defines helper `brick clamp_fee(...)` above `brick pricing(...)`, `"clamp_fee"` sorts alphabetically before `"pricing"` and gets installed as the box's entry hash!
3. **`CableReplayer` Overwrites Multiple Calls to the Same Endpoint:**
   - In `crates/mirage-world/src/cable.rs:102, 123`, `CableReplayer` indexes `cables.jsonl` in a `BTreeMap<(String, String, String), CableRecord>` keyed solely by `(cable_id, method, path)`. It ignores `req_body` and overwrites sequential calls (`POST /wire` for `$5.00` followed by `POST /wire` for `$200.00` replays the `$200.00` response on *both* calls).
4. **Superficial vs. Substantive TigerStyle Enforcement:**
   - `ring0_integration.rs:395` checks zero comments and `<= 70` lines per function—inducing compressed 180-character single-line match arms in `checker.rs:655-725`—while omitting `docs/style.md`'s substantive safety requirement (**paired positive and negative assertions on load-bearing boundaries**; `crates/` averages fewer than 2 `assert!` statements per 1,000 lines) and big-endian unit naming (`elapsed_ms` vs. `latency_ms_elapsed`). In complex verification passes (`verify.rs`, `checker.rs`), zero-comment enforcement obscures subtle invariants rather than improving safety.

---

## 4. Methodological Critique of the Phase-0 Empirical Spikes (`spikes/01..08`)

Before submitting Phase-0 results to a peer-reviewed venue (PLDI / OOPSLA / POPL / NeurIPS) or relying on them for product bets, four threats to validity must be addressed:

1. **The "Oracle Property Fuzzer vs. Weak Static Unit Tests" Confound:**
   - In Spike 08 (`spikes/08-scale-and-redteam-immune/tenbox_world.py:85, 165-204`), `A2` (`./world fuzz`) runs a **human-authored Python state-machine oracle** (`check_tenbox_invariants` + `step_checkout8` checking `fee_cents > usd`) fed by a **human-authored domain generator** (`generate_tenbox_vopr_trace` explicitly sampling `currency = "JPY"` with `amt = 200`). Meanwhile, `A1` runs 30 static unit tests in `R4` without a property-testing library.
   - This design conflates **language value** with **stateful property-based testing value**. An academic reviewer will immediately ask: *"What happens if you give the control agent idiomatic Rust + `proptest` (or Python + `Hypothesis`) with the exact same Ledger/Queue invariant checks?"* You need an **`A0` (`Idiomatic Rust + proptest`)** control arm to isolate what Mirage's language/Merkle/scope design contributes above standard property-based fuzzing.
2. **`n = 1` Sample Size per `(Model, Mode)` Cell in Spikes 03–08:**
   - Headline frontier-separation results—such as `gpt-6.2-sol` failing `U1` in Spike 06 (`N = 8` total = `4` models × `2` modes × **`1` trial**) and `gemini-4-neon` failing `A1` in Spike 08 Part A (`N = 8` total = **`1` trial per cell**)—have zero variance estimates. Because LLM agent runs with thinking enabled are stochastic, publishable multi-model claims require `k >= 5` independent trials per cell.
3. **Leaked Invariant Targets in Spike 08 Part B (`probe-trace`):**
   - Spike 08 Part B shows frontier models autonomously finding `6/6` invariant bugs via `./world probe-trace`. However, `REDTEAM_ATTACKER_MD` (`guides8.py:34`) explicitly lists all 6 invariant names (`INV_10BOX_MONEY_CONSERVED`, `INV_FEE_EXCEEDS_GROSS`, etc.) in the prompt, and `tenbox_world.py` already has those exact Python checks pre-coded! On a real unseen application outside `@archetype(Ledger)` / `@archetype(Queue)`, the hardest unsolved problem is **synthesizing non-vacuous cross-service invariants without human oracle code**.
4. **Rust Pretraining Collision Traps Above 200 Lines:**
   - Across Spikes 01–08, bricks are 30–120 lines long. As bricks grow larger, `R4-E2` looks *just enough* like Rust to trigger muscle-memory hallucinations on missing Rust constructs—most dangerously **Mirage's prefix `?ident` typed hole vs. Rust's postfix `<expr>?` early-return operator** (a slip that even appears in Spike 04's own `REPORT.md` line 117: `endorse_allowlist2(...)?`!). Without `?` propagation or early `return`, multi-step `Result` handling degrades into deep `match` pyramids.

---

## 5. Strategic Crossroads & Portfolio Reality Check

Across **Mo**, **Dana**, **Rain**, **`trusted-ts`**, and **Mirage**, maintaining five separate custom compilers/runtimes as a solo builder carries massive fragmentation risk. Crucially, Mirage's own Phase-0 telemetry points toward two coherent—and mutually exclusive—paths forward:

| Dimension | Path A: Verified Policy & Coordination Kernel (Keep Custom `R4-E2`) | Path B: Deterministic Rust-to-Wasm Subset + Living World Harness |
| --- | --- | --- |
| **Core Identity** | High-assurance transactional/policy DSL (like Cedar / Move / Temporal for AI agents) governing money, auth, quotas, PII, and LLM spend budgets. | General-purpose AI software-factory substrate compiling a strict deterministic Rust subset (`#[mirage::brick]`) to sandboxed `wasm32`. |
| **Parser / Type / Speed Cost** | Must harden and maintain custom lexer/parser/checker/Z3 encoder; `<= 1,024` loop cap is acceptable for policy/ledger transitions. | Zero custom parser; Rust's borrow checker natively enforces linear `Budget` tokens; `syn` checks purity/taint; Wasm gives native speed + deterministic fuel metering + content-addressed `.wasm` hashes. |
| **LLM Pretraining Fit** | High on small pure expressions; friction grows on larger algorithms (`?`, iterators, slices, generics). | `100%` native Rust pretraining alignment (`?`, iterators, generics, slices, `cargo`, `rust-analyzer`). |
| **Formal Verification** | Custom 64-bit BitVec SMT-LIB2 encoder + Lean 4 mechanization of tiny ~12-op calculus (strong PLDI/POPL paper angle). | `Kani` / `Verus` / `Creusot` or restricted MIR/syn-to-SMT on boundary contracts + heavy reliance on Wasm VOPR + Causal Scars (strong OOPSLA / SOSP / AI-systems product angle). |
| **Synergy With Your Stack** | Clean research paper + embeddable policy engine, but remains language #5 alongside Mo/Dana/Rain/`trusted-ts`. | Plugs directly into your **24/7 autonomous AI software factory** as the verification & deployment harness for real production services. |

---

## 6. Prioritized Remediation Checklist (Before Any Ring-1 Work)

If continuing the Phase-1 Rust workspace (`crates/`), execute these fixes in strict order:

- [ ] **P0 — Fix Z3 path-condition soundness (`verify.rs:369-373`):** Guard callee `ensures` assumptions by call-site `pc` (`(=> pc ea)`) and encode `ens` under `pc`.
- [ ] **P0 — Switch `mirage-z3` scalars to `(_ BitVec 64)` (`verify.rs`):** Enforce `Z001` signed 64-bit overflow checks and align signed truncating `bvsdiv`/`bvsrem` bit-for-bit with `eval.rs`.
- [ ] **P0 — Verify `ForFold` bodies & `Z004` collection bounds (`verify.rs:304-348`):** Track symbolic lengths on `List`/`Bytes`/`Str` for `0 <= idx < len` (`Z004`), and check `ForFold.step` under symbolic `idx` (`start <= idx < end`) and havocked `acc` so internal obligations (`Z001`, `Z002`, `Z010`, `Z022`) cannot hide inside loops.
- [ ] **P0 — Sanitize SMT-LIB symbols & parse S-expression models (`solver.rs`, `verify.rs`, `loose_spec.rs`):** Prefix all user identifiers (`m_param_0`) to prevent SMT keyword collisions, validate `loose_spec` identifiers against declared inputs, distinguish Z3 errors from timeouts, and replace the 2-line model scraper with a proper S-expression tokenizer.
- [ ] **P1 — Close CaMeL `S001` & `Pii<T>` gaps (`checker.rs`, `types.rs`):** Add `Ty::contains_trusted(schema)` on branch outputs, propagate/block `untrusted_taint` across brick call arguments, add `pii_taint` implicit-flow checks, and introduce safe `Pii<T>` observation/mapping builtins (`pii_map`, `pii_eq_token`) so PII values can be processed without raw leakage.
- [ ] **P1 — Fix `rule_audit.rs` on Record/Result bricks (`rule_audit.rs:48-84`):** Mutate integer/boolean/enum fields *inside* returned `Record` and `Result::Ok` constructors (and reject `0`-mutant audits!) so `R001_WEAK_SPEC` cannot be bypassed by returning a struct.
- [ ] **P1 — Implement declarative World topology & missing CLI/MCP commands (`mirage-world`, `mirage-cli`):** Add box wiring, state schemas, and invariant bricks to `world.json`; expose `mirage fuzz`, `mirage probe-trace`, and `mirage migrate` in `main.rs` and `mcp.rs`; match target brick names explicitly in `cmd_world_swap`; key `CableReplayer` by `(cable_id, method, path, req_body_hash, call_seq)`; and delete the manual `fuzz_passed_hashes` test hack in `ring0_integration.rs:304`.
- [ ] **P2 — Run the de-confounded `A0` (`Idiomatic Rust + proptest`) benchmark (`k = 5` trials/cell):** Measure Mirage against a strong property-tested Rust baseline across both Ledger/Queue and at least one non-ledger domain (e.g., RBAC permission graph or calendar/booking scheduler).
