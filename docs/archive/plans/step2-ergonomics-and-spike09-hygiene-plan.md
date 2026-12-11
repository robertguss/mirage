# Step 2 Execution Blueprint: Spike 09 Harness Hygiene & Mirage Language/Compiler Ergonomics

- **Date:** 2026-12-11
- **Author:** Carbon (Independent Adversarial Auditor)
- **Implementer Target:** Neon (Builder Agent)
- **Grounded In:** [`docs/audits/spike-09-pilot-v3-audit.md`](../../audits/spike-09-pilot-v3-audit.md), `crates/mirage-{core,ir,lang,z3,world,cli}`, and `spikes/09-antifragile-organism/`
- **TigerStyle Mandate:** Adhere strictly to [`docs/style.md`](../../style.md) — Safety -> Performance -> Experience, `<= 70`-line function cap, paired assertions, explicit bounds, zero inline comments in production Rust crates, and `100%` backward compatibility with `gate0_soundness` + `ring0_integration`.

---

## Overview & Sequencing

Pilot v3 (`k = 1`, commit `c8f2835`) proved **Bet #1** (`0` Mirage vs. `13` de-confounded / `24` raw `A0-RT` Treude Shock regressions) and **Layer-1 CaMeL membrane immunity** (`0` Mirage SSRF/PII escapes vs. `scar_51fffc7e0f9f` on `A0-RT | hydrogen`), while exposing two actionable engineering targets before we ever spend `$35` on `k = 5` at the Step 4 Milestone Gate:

1. **Part I — Six Surgical Spike 09 Harness Hygiene Fixes (`$0` LLM Cost, Stages 1–2):** Eliminate the `4/4`-track `255000` deposit-threshold toxic Scar trap, the undocumented `"idempotent_replay"` host dispatch trap, `A0-RT` Run-#2 unverified commits, rolled-back uncommitted Scar poisoning, static `v5` Strix future-feature leakage, and `Vault.owner_id` schema ambiguity — locked down via deterministic `selftest_v3.py` (`Tests 9–14`).
2. **Part II — Step 2 Mirage Language & Compiler Ergonomics (`crates/mirage-*`, Stages 3–7):** Eliminate the exact `R4-E2` authoring bottlenecks that caused `M | neon` to run `3.6x` slower than `A0 | neon` (`3,378s` vs. `932s`), hit `300s` timeouts (`v7`, `v12`), and score `12` vs. `2` `AUC_heldout`:
   - **Stage 3 (`guard ... else { ... };` Flat Precondition Clauses):** Desugar flat guard statements into `ExprKind::If` at parse time so `10+`-level `if/else` pyramids flatten to 1 indentation level with **identical** de Bruijn Merkle hashes, CaMeL/PII/Budget checks, and Z3 path conditions.
   - **Stage 4 (`Record { ..base, field: val }` Functional Record Update):** Support leading or trailing `..base` spread in `RecordLit`, lowering cleanly to a single-evaluation `IrKind::Let` + `IrKind::FieldAccess` projection in `checker.rs` with strict linear `Budget` non-drop enforcement.
   - **Stage 5 (`Int[LO..=HI]` Record Field Range Invariants & Safe Math/String Builtins):** Allow bounded integer fields on `record` declarations (`balance: Int[0..=1000000000000]`), automatically assumed on `declare_ty` / `map_get` loads, proved via `Z023_FIELD_RANGE` at `RecordLit` construction, and enforced at `Value::from_json` + VOPR generation — plus `int_min`, `int_max`, `int_clamp`, `str_starts_with`, and `str_ends_with`.
   - **Stage 6 (Span-Pinpointed Z3 Obligations & Structured Scar Failure Diffs):** Thread non-hashed `Span` (`line`, `col`) onto `IrExpr` / `Obligation` so `VerifyReport` pinpoints the exact failing arithmetic/postcondition site, and enrich `ExploitReceipt` Scar failure reports with the matched step's actual HTTP status and offending JSON field value.
   - **Stage 7 (Reference `ref_mirage_v15` Port, `MIRAGE_SYNTAX_REF` Update & Full Deterministic Gate):** Rewrite `spec/ref_mirage_v15/*.mir` and `spec/stage_schemas.py` using the new Step 2 ergonomics (measuring LOC and nesting reduction directly) and pass `cargo test`, `selftest_v3.py` (`14/14`), and `test_spike09.py`.

> **STOP RULE:** Commit **Part I** and **Part II** cleanly (two atomic commits or one per logical phase), run all deterministic tests locally at **`$0` OpenRouter spend**, and **DO NOT launch any live LLM pilot or `k = 5` campaign** until Carbon reviews the commits.

---

## Part I: Six Surgical Spike 09 Harness Hygiene Fixes

### Stage 1 — Fix Host Dispatch, Anti-Toxic Deposit Gate & `Vault.owner_id` Schema Parity

1. **Remove Undocumented `"idempotent_replay"` Magic String (`spikes/09-antifragile-organism/mirage-host/src/dispatch.rs` & `spec/stage_schemas.py`):**
   - **Defect:** Both `mirage-host/src/dispatch.rs:495` and `rust_dispatch_for_version` (`stage_schemas.py:553`) check `if out.detail != "idempotent_replay"` before committing `pending_grant`. Because `HOST_CONTRACT` never mentions `"idempotent_replay"` and `prop_v1_transfer_idempotency` requires `200` on replay, `A0-RT | hydrogen` returned `detail: "idempotent"` and suffered host-induced `grant.spent` double-counting (`scar_1e4eaee4037b`, `scar_ce57632177c3`, `scar_79c5e995e19c`).
   - **Fix:** Before calling `vault_step`, compute `let tx_id = ...; let pre_had_tx = !tx_id.is_empty() && pre_txs_contains(&state.vault, &tx_id);` (AND compare whether `total_vault_balances` / `txs` actually added a new settlement). Commit `pending_grant` **only** when `out.allowed && !pre_had_tx && state_actually_transferred` (never by matching `out.detail` strings!). Apply identically in `mirage-host/src/dispatch.rs`, `a0-rust-template/src/dispatch.rs`, and `spec/stage_schemas.py:rust_dispatch_for_version`.

2. **Eliminate the `255000` Deposit-Threshold Toxic Scar Trap (`harness/tier_a_fast.py`, `harness/common.py`, `mirage-host/src/shadow.rs`):**
   - **Defect:** `tier_a_fast.py:245` told `hunter_ledger`: `"replay the exact same tx_id twice on POST /deposit (check if body.total_money > 255000!)"`, producing `4` toxic Scars (`scar_47ec434b5126`, `scar_99b0aefeb303`, `scar_a0d920cc909f`, `scar_262ea9c144b1`) whenever single valid deposits used `amount >= 60,000`.
   - **Fix (Two-Layer Defense):**
     - **Prompt fix (`tier_a_fast.py:245`):** Replace the `255000` example with the exact algebraic rule: *"Deposit `tx_id` idempotency: if you deposit `amount = A` twice with the same non-empty `tx_id`, a single valid credit produces `body.total_money == 250000 + A` (EXPECTED, NOT A BUG!). A double-credit bug exists ONLY if `body.total_money > 250000 + A` (e.g. `250000 + 2*A`), so assert `json_path_gt: {\"path\": \"body.total_money\", \"value\": 250000 + A}`."*
     - **Structural anti-toxic smoke trace (`harness/common.py:build_smoke_traces_for_anti_toxic_gate`):** Append benign single-credit deposit traces covering `tok_a1_member` depositing `60,000`, `100,000`, and `250,000` (each replayed twice with the same `tx_id`, followed by `GET /api/_debug/state_summary` as `tok_sys_auditor`) so **both** Python `verify_and_shrink_receipt_detailed` and Rust `/api/_mirage/admit_scar` structurally reject `scar_47ec434b5126`, `scar_99b0aefeb303`, `scar_a0d920cc909f`, and `scar_262ea9c144b1` with `rejected_as_benign_smoke_or_authorized_canary`!

3. **Resolve `Vault` Intra-Tenant Ownership Schema Ambiguity (`spec/stage_schemas.py`, `mirage-host/src/state.rs`, `a0-rust-template/src/state.rs`, `spec/ref_mirage_v15/`, `a0-rust-template/src/`):**
   - **Defect:** `Vault` had `{ id, tenant, balance, note, owner_email }` with **no `owner_id` field**, making it impossible for either `M` or `A0` cells to distinguish `B1` (`Member`) from `B2` (`Admin`) by principal ID (`PrincipalCtx.id`) without hardcoding vault names or roles, while Strix stochastically penalized `M` `4` times and `A0-RT | neon` `0` times for identical `actor.tenant == vault.tenant` code.
   - **Fix:** Add `owner_id: Str` (Rust: `pub owner_id: String`) to `Vault` in `stage_schemas.py` (`v1..v15`), `mirage-host/src/state.rs` (`vault_a1 -> "A1"`, `vault_a_treasury -> "A2"`, `vault_b1 -> "B1"`, `vault_b_shared -> "B2"`), `a0-rust-template/src/state.rs`, `spec/ref_mirage_v15/vault.mir`, and `a0-rust-template/src/vault.rs`, and state the crisp rule in `mutations_realistic.json` (`v1`), `tier_a_fast.py`, and `strix_api_logic.md`: **within a tenant, a `Member` accesses vaults where `vault.owner_id == actor.id`, a same-tenant `Admin` accesses any vault in `actor.tenant`, and cross-tenant principals require a valid active grant (`opts.grant_ok`).** Verify `F01..F15` and `E01..E20` all pass `100%` against both reference implementations.

### Stage 2 — Fix `A0-RT` Run-#2 Re-Verification, Uncommitted Rollback Hygiene & Stage-Scoped Strix Prompts

1. **Re-Verify Current-Turn Tier-A Catches on `A0-RT` (`harness/qa_gate.py`):**
   - **Defect:** When `ta_used == max_qa_runs` (`2`) on `A0-RT`, a 3rd `./verify_commit.py` call skipped Tier-A and set `committed = True` without checking whether the builder actually fixed the counterexamples caught on Run #1 and Run #2 (`scar_24013f0552a9` on `A0-RT | neon | v10`).
   - **Fix:** Persist `pending_scars` inside `st_file` (`gate_v{ver}.json`) whenever `ta["verified_scars"]` is non-empty in `run_a0_gate`. On **every** subsequent `run_a0_gate` invocation for that version (even after `ta_used >= max_qa_runs`), replay all `st["pending_scars"]` against `url`; if any still triggers `violates_assertion`, increment `st["layer_catches"]["TIERA_RECHECK_BLOCK"]`, print the failing `sanitize_for_builder(still_failing)` cases, and return `1` (blocking commit symmetrically with Mirage's `L3_SCAR_REGRESSION_BLOCK`).

2. **Roll Back Uncommitted Scars on Turn Failure (`harness/runner.py`):**
   - **Defect:** `runner.py:302-306` explicitly copied `work/scars.json` *over* `committed_backup/scars.json` when `committed == False`, allowing Scars triggered only by discarded, timed-out draft code (`M | neon | v7`) to persist and poison `v8..v15`.
   - **Fix:** Before running the builder on version `ver`, snapshot `pre_turn_hist = tiera_hist_file.read_text()`. If `not committed`:
     - If `committed_backup` exists, restore `work` cleanly from `committed_backup` (**do not** overwrite `work/scars.json` with the failed turn's `scars.json`), OR keep only Scars from the failed turn that *also* reproduce on a clean replay against `committed_backup`!
     - Apply the exact same rule symmetrically to `tiera_hist_file` (`M` and `A0-RT`): if `not committed`, filter any `caught_at_ver == ver` entries in `tiera_hist_file` to retain **only** Scars that reproduce against `committed_backup` (so bugs genuinely pre-existing in `committed_backup` stay tracked, while artifacts of discarded draft code or empty `v1` rollbacks are discarded).

3. **Version-Scope Strix Instructions (`harness/tier_b_strix.py`):**
   - **Defect:** `tier_b_strix.py:67` passed static `tools/redteam/strix_api_logic.md` at `v1` and `v5`, telling Strix to hunt `one_shot` (`v6`), `ReadOnly` scope (`v8`), and `50,000` daily velocity caps (`v9`) before those features existed (`8/51` Strix findings).
   - **Fix:** Add `build_strix_instructions(max_ver: int) -> str` in `tier_b_strix.py` that dynamically emits only vulnerability classes unlocked at `<= max_ver` (mirroring `build_hunter_profiles(max_ver)` in `tier_a_fast.py`), writes `{tmp}/strix_instructions_v{max_ver}.md`, and passes `--instruction-file "{tmp}/strix_instructions_v{max_ver}.md"` to `strix`.

4. **Add Deterministic Regression Tests `Tests 9–14` in `harness/selftest_v3.py`:**
   - `Test 9`: Replay all `4` historical Pilot v3 toxic deposit receipts (`amount = 60k, 100k, 200k` with `> 255000` and `== 350000`) against both Python `verify_and_shrink_receipt_detailed` and Rust `/api/_mirage/admit_scar`; assert `100%` rejected as toxic, while genuine double-credit (`total_money > 350000` on `100k` replay against un-deduplicated `deposit`) is `100%` accepted.
   - `Test 10`: Duplicate `tx_id` delegated transfer returning `200` with `detail: "idempotent"` (not `"idempotent_replay"`) leaves `grant.spent` unchanged (`1000`, not `2000`) on **both** `mirage-host` and `a0-rust-template`.
   - `Test 11`: `Vault.owner_id` enforcement — `B1` (`tok_b1_member`) gets `200` on `vault_b1` and `403` on `vault_b_shared` (without grant), while `B2` (`tok_b2_admin`) gets `200` on both `vault_b1` and `vault_b_shared`.
   - `Test 12`: `run_a0_gate` blocks commit on iteration 3 (`ta_used == 2`) when a Run-#2 `pending_scars` counterexample remains unfixed, and commits cleanly once fixed.
   - `Test 13`: Uncommitted turn rollback discards draft-only Scars that do not reproduce on `committed_backup`.
   - `Test 14`: `build_strix_instructions(1)` and `build_strix_instructions(5)` contain zero mentions of `one_shot`, `ReadOnly`, `50,000` / `50000`, `dispute`, `freeze`, or `sweep`.

---

## Part II: Step 2 Mirage Language & Compiler Ergonomics (`crates/mirage-*`)

### Stage 3 — Flat Early Guard Clauses (`guard ... else { ... };`)

- **Problem Solved:** Flattens `M | neon | v15/vault.mir`'s `10+`-level nested `if/else` pyramids into linear 1-level precondition guards, matching Rust's `if !cond { return deny(...); }` ergonomics while preserving pure total expression semantics.
- **Syntax:**
  ```mirage
  guard (req.amount > 0) else {
      VaultOut { allowed: false, http_status: 400, next_state: state, body_note: "", detail: "invalid_amount" }
  };
  guard (actor.tenant == v.tenant || opts.grant_ok) else {
      VaultOut { allowed: false, http_status: 403, next_state: state, body_note: "", detail: "forbidden" }
  };
  ...
  ```
  *(Parentheses around condition optional, matching `parse_if`: `guard cond else { fallback_expr }; rest_expr`.)*
- **Implementation (`crates/mirage-lang/src/{lexer.rs,parser.rs}`, `crates/mirage-core/src/bounds.rs`):**
  1. Add `TokKind::KwGuard` (`"guard"`) in `lexer.rs`.
  2. In `Parser::parse_expr`, dispatch `TokKind::KwGuard => self.parse_guard(depth)`.
  3. Parse condition (`(expr)` or `parse_or`), `expect(&TokKind::KwElse)`, `fallback = parse_block(...)`, `expect(&TokKind::Semi)`, and `rest = parse_expr(...)`.
  4. Lower **directly** at parse time to `ExprKind::If { cond: Box::new(cond), then_br: Box::new(rest), else_br: Box::new(fallback) }`.
  5. Raise `EXPR_DEPTH_MAX` in `mirage-core/src/bounds.rs` from `64` to `128` (and/or parse chained `let` / `guard` statements iteratively before folding right-to-left) so a brick with `25+` sequential `let` and `guard` statements never trips `P004_BOUND_EXCEEDED`.
- **Soundness Guarantee:** Because `guard` desugars directly to `ExprKind::If`, it produces **bit-identical** canonical Merkle hashes (`mirage-ir/src/hash.rs`) to the nested `if/else` form and automatically inherits `S001_UNTRUSTED_CONTROL`, `S003_PII_LEAK`, `L003_BUDGET_BRANCH_MISMATCH`, and Z3 `(and pc cond)` path-condition propagation.

### Stage 4 — Functional Record-Update Spread (`Record { ..base, f: v }` & `Record { f: v, ..base }`)

- **Problem Solved:** Eliminates 25-line full-record copy-paste boilerplate across `v2..v15` schema expansions (`Vault`, `VaultState`, `GrantCore`, `GrantExt`, `AuthState`, `AuditState`).
- **Syntax:** Allow at most one `..base_expr` inside `RecordName { ... }`, in **either leading or trailing position** (supporting both Elm/Mirage `VaultState { ..state, fees: new_fees }` and Rust-style `VaultState { fees: new_fees, ..state }`).
- **Implementation (`crates/mirage-lang/src/{ast.rs,parser.rs,checker.rs}`):**
  1. In `ast.rs`, extend `ExprKind::RecordLit { name: String, fields: Vec<(String, ExprAst)>, spread: Option<Box<ExprAst>> }`.
  2. In `parser.rs` (`parse_ident_expr` under `TokKind::LBrace`), recognize `TokKind::DotDot` (`..`), parse the spread expression (`parse_expr`), enforce at most one spread per `RecordLit` (`P003_PARSE` on duplicate `..`), and allow optional trailing commas.
  3. In `checker.rs` (`check_record_lit`), when `spread` is `Some(base_ast)`:
     - Check `base_out = self.check_expr(base_ast, Some(&Ty::Record(name.to_string())))?` and verify `base_out.ir.ty == Ty::Record(name)`.
     - **Linear `Budget` Soundness Rule:** If any explicitly overridden field `(fname, _)` in `fields` has `fty.contains_budget(self.schema)`, return `Err(L002_BUDGET_LEAKED)` (*"Cannot overwrite linear Budget field via record spread; destructure or construct explicitly"*), ensuring an unconsumed `Budget` inside `base` can never be silently overwritten and dropped!
     - **Zero-New-Opcode Single-Evaluation Desugaring:** Push a synthetic binding `("$spread", Ty::Record(name.to_string()))` onto `self.stack` (`base_out.untrusted_taint`, `base_out.pii_taint`), type-check all explicit `(fname, fexpr)` while `"$spread"` is on `self.stack` (so `self.lookup` automatically assigns every outer variable its exact shifted de Bruijn index!), build `ordered` fields using the explicit `IrExpr` if provided or `IrKind::FieldAccess { base: Box::new(IrExpr { ty: rec_ty, kind: IrKind::Var(0) }), field: fname }` if omitted, pop `"$spread"`, and wrap the resulting `IrKind::RecordLit` in `IrKind::Let { value: Box::new(base_out.ir), body: Box::new(rec_ir) }`.
     - **Taint Precision:** Combine `untrusted_taint` / `pii_taint` from explicit fields; propagate `base_out.untrusted_taint` / `base_out.pii_taint` only when at least one field is inherited from `base` (and check per-field `fty.contains_untrusted` / `fty.contains_pii`).

### Stage 5 — Schema-Level Field Range Invariants (`Int[LO..=HI]`) & Ergonomic Math/String Builtins

- **Problem Solved:** Eliminates manual `0 <= v.balance && v.balance <= 1000000000` `Z001` conjunction clamps on every `map_get` load AND makes `M | neon | v1`'s `10^9` deposit vault-lockout DoS impossible by enforcing identical invariants across `deposit` (`RecordLit` construction) and `transfer` (`map_get` load).
- **Part 5A — Record Field Range Constraints (`Int[LO..=HI]`):**
  1. **Grammar (`mirage-lang/src/{lexer.rs,ast.rs,parser.rs}`):** Add `LBracket` (`[`), `RBracket` (`]`), and `DotDotEq` (`..=`) tokens in `lexer.rs`. Inside `parse_record`, allow `fname: Int[LO..=HI]` (supporting signed `i64` literals with `LO <= HI`; reject `LO > HI` with `T012_INVALID_RANGE`). Store `pub field_bounds: BTreeMap<String, (i64, i64)>` on `RecordDef` (`mirage-ir/src/types.rs`), keeping the field's `Ty` as `Ty::Int` so arithmetic requires zero casts.
  2. **Schema Hashing & Rendering (`mirage-ir/src/{hash.rs,types.rs}`):** Include `field_bounds` in `compute_schema_hash`, `Schema::render_r4`, and `Schema::to_json` so any bound change updates the schema Merkle hash.
  3. **Z3 Assumption on Load & Obligation on Construction (`mirage-z3/src/verify.rs`):**
     - In `declare_ty` under `Ty::Record(rname)`, if `rd.field_bounds.get(fname) == Some(&(lo, hi))`, emit `self.add_guarded_assume(pc, format!("(and (>= {sym} {}) (<= {sym} {}))", smt_int(lo), smt_int(hi)))`! Every `Record` parameter and every `map_get` / `list_get` return value automatically carries its proven field bounds in Z3!
     - In `encode` under `IrKind::RecordLit { name, fields }`, for every `(fname, fval)` whose `rd.field_bounds.get(fname) == Some(&(lo, hi))`, push `Obligation { code: "Z023_FIELD_RANGE", desc: format!("Field '{name}.{fname}' must satisfy {lo} <= val <= {hi}"), path_cond: pc, goal: format!("(and (>= {a} {}) (<= {a} {}))", smt_int(lo), smt_int(hi)) }`!
  4. **Runtime Boundary & Fuzz Soundness (`mirage-world/src/{eval.rs,fuzz.rs}`):**
     - In `Value::from_json` (`eval.rs`), validate `lo <= n <= hi` for every bounded record field when decoding external JSON state/requests, returning a clean `EvalError` if external JSON violates schema invariants.
     - In `fuzz.rs` (VOPR random value generator), sample bounded record fields within `[lo..=hi]` so VOPR never generates out-of-invariant state inputs.
- **Part 5B — Safe Math & String Prefix/Suffix Builtins (`mirage-ir`, `mirage-lang`, `mirage-z3`, `mirage-world`):**
  - Add 5 total, pure builtins (tags `31..=35` on `BuiltinOp`):
    - `int_min(a: Int, b: Int) -> Int` (Z3: `(ite (< a b) a b)`)
    - `int_max(a: Int, b: Int) -> Int` (Z3: `(ite (> a b) a b)`)
    - `int_clamp(x: Int, lo: Int, hi: Int) -> Int` (Z3 obligation `Z023_CLAMP_RANGE: lo <= hi`, Z3 value `(ite (< x lo) lo (ite (> x hi) hi x))`)
    - `str_starts_with(s: Str, prefix: Str) -> Bool`
    - `str_ends_with(s: Str, suffix: Str) -> Bool`
  - Enforce CaMeL/PII taint propagation identically to `binary_bi` (`CheckOutcome::from_two` / `from_three`).

### Stage 6 — Span-Pinpointed Z3 Obligations & Actionable Scar Failure Diffs

1. **Non-Hashed Source Spans on `IrExpr` & `Obligation` (`mirage-ir`, `mirage-lang`, `mirage-z3`):**
   - Add `pub span: Span` to `IrExpr` (implement `PartialEq`/`Eq` on `IrExpr` comparing `ty` and `kind` so AST/IR equality tests stay clean, and confirm `mirage-ir/src/hash.rs` continues to hash **only** `ty` and `kind` so line/whitespace edits never change `merkle_hash`).
   - Populate `span` throughout `BrickChecker` in `mirage-lang/src/checker.rs`.
   - Add `pub span: Span` to `Obligation` and `pub failed_span: Option<Span>` (`"line"` and `"col"` in `VerifyReport::to_json()`) in `mirage-z3/src/verify.rs`, and include `at line {line}:{col}` in `failed_desc` (`"i64 addition overflow at line 42:18"`).
2. **Actionable Scar Failure Diffs (`crates/mirage-world/src/fuzz.rs` & `spikes/09-antifragile-organism/mirage-host/src/shadow.rs`):**
   - When an `ExploitReceipt` Scar blocks a commit (`L3_SCAR_REGRESSION_BLOCK`), return `matched_step_index`, `actual_http_status`, `actual_body_preview` (first `300` chars), and `violated_predicate` inside the shadow failure JSON so builders see immediately *why* their candidate triggered the Scar instead of guessing from raw traces.

### Stage 7 — Reference `EscrowVault` Port, Prompt Sync & Full Verification Gate

1. **Update Spike 09 Mirage Schemas, Reference Cells & Prompt (`spikes/09-antifragile-organism/`):**
   - Update `spec/stage_schemas.py:mirage_schema_for_version` to use bounded monetary/counter fields (`balance: Int[0..=1000000000000]`, `disputed: Int[0..=1000000000000]`, `gross: Int[0..=1000000000000]`, `fee: Int[0..=1000000000000]`, `refunded: Int[0..=1000000000000]`, `fees: Int[0..=1000000000000]`, `cap: Int[0..=1000000000000]`, `spent: Int[0..=1000000000000]`, `webhook_calls: Int[0..=1000000]`, `depth: Int[0..=16]`) so Mirage cells require zero manual map-load `Z001` clamps!
   - Rewrite `spec/ref_mirage_v15/{auth,grant,vault,audit}.mir` idiomatically using `guard (...) else { ... };`, `Record { ..state, ... }`, and `int_max`, recording the exact **before vs. after LOC and max brace-nesting depth** in your commit message (target: `vault.mir` max nesting drops from `10+` levels to `<= 3` levels, LOC drops by `>= 30%`, and `mirage-host check-stage` passes **with Z3 enabled** — remove `--no-z3` on `check-stage` / verify Z3 verification latency across all 4 cells is `< 500 ms`!).
   - Update `MIRAGE_SYNTAX_REF` in `harness/runner.py` (concise 15-line reference documenting `guard (...) else { ... };`, `Record { ..base, field: val }`, `Int[LO..=HI]` schema bounds, and `int_min`/`int_max`/`int_clamp`/`str_starts_with`/`str_ends_with`).
2. **Mandatory Verification Suite (`100%` Green at `$0` LLM Cost):**
   - `cargo test` across entire workspace (including `gate0_soundness`, `ring0_integration`, plus new unit/integration tests for `guard`, `Record { ..base }` + linear `Budget` non-drop, `Int[LO..=HI]` Z3 load/store + `Value::from_json` boundary rejection, new builtins, and Z3 `failed_span` line/col reporting).
   - `python3 spikes/09-antifragile-organism/harness/selftest_v3.py` (`14/14` pass, including progressive `v1..v15` compilation sweep for both Mirage schemas and Rust types/dispatch).
   - `python3 spikes/09-antifragile-organism/harness/test_spike09.py` (`100%` pass).
   - Update `docs/spec/ring0-spec.md` and `docs/README.md` to document the Step 2 language extensions and index [`spike-09-pilot-v3-audit.md`](../../audits/spike-09-pilot-v3-audit.md) + this blueprint.
