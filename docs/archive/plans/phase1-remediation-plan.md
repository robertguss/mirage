# Mirage Phase-1 Remediation & Soundness Hardening Blueprint

> **Date:** 2026-12-10  
> **Prerequisite:** [`docs/audits/critical-audit.md`](../../audits/critical-audit.md)
> **Target Workspace:** `crates/mirage-{core,ir,lang,z3,world,cli}` (`std`-only Rust, zero external crates, Mirage TigerStyle `<= 70` lines per function, paired boundary assertions).  
> **Goal:** Eliminate all P0/P1 soundness defects and wire the missing Phase-1 Ring-0 World topology, CLI commands (`fuzz`, `probe-trace`, `migrate`), and MCP tools before any Ring-1 work begins.

---

## 1. Execution Order & Dependency DAG

Because the workspace is strictly acyclic (`mirage-core -> mirage-ir -> {mirage-lang, mirage-z3} -> mirage-world -> mirage-cli`), fixes execute in five gated stages where every stage compiles cleanly and adds deterministic regression tests before the next stage begins:

1. **Stage 1 (`mirage-ir` + `mirage-lang`):** Fix `i64::MIN` lexing, `Ty::contains_trusted`, CaMeL `S001` record-wrapper & cross-brick implicit-taint laundering, `Pii<T>` safe transformation/observation + `pii_taint` implicit-flow checks, and explicit Brick DAG cycle checks.
2. **Stage 2 (`mirage-z3` Solver & Core Verifier):** Sanitize SMT-LIB2 identifiers, replace the fragile 2-line model scraper with a balanced S-expression parser, fix `Z-1` (path-conditioned callee `ensures`), implement `Z001` (`i64` overflow + exact Rust truncating `div`/`mod` parity without `BitVec64` bit-blasting timeouts), implement `Z004` (`Bytes`/`List` symbolic length bounds), and verify `ForFold` loop bodies via havocked accumulator + Optional `invariant` support.
3. **Stage 3 (`mirage-z3` Rule Auditor & Loose-Spec Prober):** Validate `loose_spec.rs` symbol references against declared inputs, and extend `rule_audit.rs` (`build_mutants`) to recursively mutate scalar/boolean/enum fields inside `Record` and `Result::Ok` return expressions (rejecting `0`-mutant vacuous audits).
4. **Stage 4 (`mirage-world` Topology, Replay & Migration):** Introduce declarative `WorldTopology` (multi-box state, pipeline/event routing, invariants, and `@archetype` bindings) in `world.json`, fix `CableReplayer` sequence-queue keying, and implement shadow live state migration (`migrate`).
5. **Stage 5 (`mirage-cli` & `mcp.rs` + End-to-End Integration):** Expose `mirage fuzz`, `mirage probe-trace`, and `mirage migrate` across both CLI and stdio MCP (`mirage_fuzz`, `mirage_probe_trace`, `mirage_migrate`), fix `cmd_world_swap` explicit entry-brick resolution + shared helper bricks, and remove the `fuzz_passed_hashes` test bypass in `ring0_integration.rs`.

---

## 2. Stage 1 Blueprint — Layer-1 Lexer, Type Lattice, CaMeL & PII (`mirage-ir`, `mirage-lang`)

### 2.1 Fix `i64::MIN` Literal Overflow (`lexer.rs`, `parser.rs`)
- **Problem:** `lexer.rs:159` parses unsigned digits into `i64`, rejecting `9223372036854775808` before `parser.rs:344` applies unary `-`, making `i64::MIN` (`-9223372036854775808`) unrepresentable.
- **Design:**
  - Change `TokKind::Int(i64)` to `TokKind::Int(u64)` (rejecting literals `> 9_223_372_036_854_775_808_u64` in `lex_int`).
  - In `Parser::parse_unary` (`TokKind::Minus`), if the operand token is `TokKind::Int(9_223_372_036_854_775_808)`, fold directly into `ExprKind::IntLit(i64::MIN)`.
  - In `Parser::parse_primary`, convert `TokKind::Int(u)` via `i64::try_from(u)` (emitting `P002_INT_OVERFLOW` if `u == 9_223_372_036_854_775_808` without a leading `-`).

### 2.2 Close CaMeL `S001` Record-Wrapper & Cross-Brick Implicit-Flow Bypasses (`types.rs`, `checker.rs`)
- **Changes in `crates/mirage-ir/src/types.rs`:**
  - Add `pub fn contains_trusted(&self, schema: &Schema) -> bool` using the exact cycle-safe `BTreeSet<String>` walk pattern as `contains_untrusted` (`types.rs:95-118`).
- **Changes in `crates/mirage-lang/src/checker.rs`:**
  1. **Branch privilege check (`check_if` line 284, `check_match` line 349):**
     Replace `matches!(t.ir.ty, Ty::Trusted(_))` with `t.ir.ty.contains_trusted(self.schema)`. Any `if` or `match` with `untrusted_taint == true` on its condition/scrutinee that produces a `Trusted<T>`, a `Record` containing a `Trusted<T>` field, a `Result<Trusted<T>, E>`, or `did_spend == true` now deterministically fails with `S001_UNTRUSTED_CONTROL`.
  2. **Cross-brick implicit-flow check (`check_call` lines 556-565):**
     When checking argument `(a, pt)`, if `out.untrusted_taint && !pt.contains_untrusted(self.schema)`, return `Err(Self::err("S001_UNTRUSTED_CONTROL", "Tainted value derived from Untrusted control flow cannot pass into non-Untrusted brick parameter", a.span))`. This blocks laundering tainted plain `Int`/`Str` values across helper brick calls into `trust_literal`.
  3. **Propagate callee taint accurately:** Set `CallBrick` outcome `untrusted_taint` to `taint || brick.return_ty.contains_untrusted(self.schema)` and `did_spend` to `spent || brick.contract.spend_limit.is_some() || brick.param_types.iter().any(|t| t.contains_budget(self.schema))`.

### 2.3 Make `Pii<T>` Usable While Enforcing Strict Non-Interference (`ir.rs`, `checker.rs`, `eval.rs`)
- **Problem:** Currently `Pii<T>` only supports `redact_pii(p) -> "[REDACTED]"` and lacks `pii_taint` implicit-flow tracking.
- **Add 3 Safe Builtins (`BuiltinOp` tags `28..=30`):**
  - `pii_wrap(val: T) -> Pii<T>`: Explicitly classifies a plain value into `Pii<T>`.
  - `pii_len(val: Pii<Str | Bytes>) -> Pii<Int>`: Computes length while keeping the result inside the `Pii` confidentiality monad (preventing side-channel length leaks into public outputs).
  - `pii_eq(a: Pii<T>, b: Pii<T>) -> Pii<Bool>` (for scalar `Int`/`Str`/`Bytes`): Performs equality inside `Pii<Bool>`, usable only to produce `Pii<U>` outputs or redacted audit tags—never public branches!
- **Add `pii_taint: bool` to `CheckOutcome` & `Binding`:**
  - Any `Var`, `FieldAccess`, or expression touching `Ty::contains_pii(self.schema)` sets `pii_taint = true`.
  - In `check_if` and `check_match`: if `cond.pii_taint` (or `scrutinee.pii_taint`) is `true` and `!result_ty.contains_pii(self.schema)`, reject with `S003_PII_LEAK` (*"Pii-derived condition cannot influence non-Pii output"*).

---

## 3. Stage 2 Blueprint — Sound & Fast Layer-2 Z3 Verifier (`mirage-z3`)

### 3.1 Why Bounded SMT `Int` + Exact Truncating Macros Beats `(_ BitVec 64)`
Switching `Ty::Int` naively to SMT-LIB `(_ BitVec 64)` guarantees 64-bit overflow and division parity, **but** Z3 bit-blasts 64-bit `bvsmul` / `bvsdiv` circuits—causing `(usd * 90) / 100` and `(local * fx_rate) / 10000` (Mirage's core financial workload) to jump from `~15 ms` to multi-second timeouts (`Z009_SOLVER_TIMEOUT`).

Instead, we achieve **100% bit-for-bit `i64` arithmetic & truncating division parity inside `QF_LIA`/`QF_NIA` SMT `Int`** at `15–40 ms` solve times:

1. **Emit Standard Prelude in Every Verification Script:**
   ```smt2
   (define-const MIRAGE_I64_MIN Int (- 9223372036854775808))
   (define-const MIRAGE_I64_MAX Int 9223372036854775807)
   (define-fun mirage_in_i64 ((x Int)) Bool (and (>= x MIRAGE_I64_MIN) (<= x MIRAGE_I64_MAX)))
   (define-fun mirage_tdiv ((a Int) (b Int)) Int
     (let ((q (div (abs a) (abs b))))
       (ite (= (< a 0) (< b 0)) q (- q))))
   (define-fun mirage_tmod ((a Int) (b Int)) Int
     (- a (* b (mirage_tdiv a b))))
   ```
   *(Verification across all 4 sign quadrants: `mirage_tdiv(-7, 2) = -3`, `mirage_tmod(-7, 2) = -1`; `mirage_tdiv(7, -2) = -3`, `mirage_tmod(7, -2) = 1`; `mirage_tdiv(-7, -2) = 3`, `mirage_tmod(-7, -2) = -1` — identical to Rust `i64::checked_div` and `i64::checked_rem`.)*
2. **Range-Constrain Every Declared `Ty::Int` Symbol:**
   Whenever `declare_ty` declares an `Int` parameter, record field, or modular call return symbol `s`, push `(mirage_in_i64 s)` into `assumes` (or path-guarded `assumes` for call returns).
3. **Emit `Z001_INT_OVERFLOW` Obligations on Every Checked Arithmetic Op:**
   - `UnOp::Neg(a)`: emit `Z001_INT_OVERFLOW` goal `(not (= a MIRAGE_I64_MIN))`.
   - `BinOp::Add | Sub | Mul`: emit `Z001_INT_OVERFLOW` goal `(mirage_in_i64 (+ a b))` (or `-`, `*`).
   - `BinOp::Div | Mod`: emit `Z002_DIV_ZERO` goal `(not (= b 0))`, plus `Z001_INT_OVERFLOW` goal `(not (and (= a MIRAGE_I64_MIN) (= b (- 1))))`, and encode value using `(mirage_tdiv a b)` / `(mirage_tmod a b)`.

### 3.2 Fix Defect Z-1: Path-Conditioned Callee `ensures` & Transitive Spend (`verify.rs:350-377`)
- In `encode_modular_call`:
  - Encode each `ens` under `pc` (`let ev = self.encode(ens, pc);`) and push **path-guarded** assumption:
    ```rust
    self.assumes.push(format!("(=> {pc} {ea})"));
    ```
  - If `callee.contract.spend_limit` is `Some(callee_lim)`, push `(ite {pc} {callee_lim} 0)` onto `self.spend_terms` so caller `spend_limit` proofs cannot be bypassed by delegating spends to a callee brick!

### 3.3 Fix Defect Z-3 & Missing `Z004`: Symbolic Collection Lengths & Havocked `ForFold` Verification
- **Extend `SmtVal` with Length-Carrying Sequence Variant:**
  ```rust
  enum SmtVal {
      Atom(String),
      Seq { len_sym: String },
      Rec(BTreeMap<String, SmtVal>),
      Res { is_ok: String, ok_v: Box<SmtVal>, err_v: Box<SmtVal> },
      Opaque,
  }
  ```
  - `declare_ty` for `Ty::Bytes | Ty::Str | Ty::List(_)` declares `(declare-const {name}__len Int)` with `(and (>= {name}__len 0) (<= {name}__len MIRAGE_I64_MAX))` and returns `SmtVal::Seq { len_sym }`.
  - `StrLit(s)` / `BytesLit(bs)` / `ListEmpty` return `SmtVal::Seq { len_sym: len.to_string() }`.
  - `BytesLen` / `StrLen` / `ListLen` / `UntrustedLen` return `SmtVal::Atom(len_sym)` — **making `requires list_len(xs) <= 32` or `for i in 0..list_len(xs)` 100% visible to Z3!**
  - `ListPush(xs, _)` returns `SmtVal::Seq { len_sym: format!("(+ {len_sym} 1)") }`.
  - `BytesGet(bs, idx)` and `ListGet(xs, idx)` emit **`Z004_INDEX_BOUNDS`** obligation:
    `goal: format!("(and (>= {idx} 0) (< {idx} {len_sym}))")`!
    *(And `BytesGet` constrains its returned byte `sym` to `(and (>= {sym} 0) (<= {sym} 255))`!)*
- **Verify `ForFold` Loop Bodies Soundly (`encode_for`):**
  1. Check `Z003_LOOP_BOUNDS`: `0 <= end - start <= fuel_max` under `pc`.
  2. Encode `init` under `pc` (checking any obligations inside `init`).
  3. Create symbolic loop iteration index `idx_sym` and havocked accumulator `acc_sym = declare_ty("loop_acc", ret_ty)`.
  4. Push `idx_sym` and `acc_sym` onto `self.env` and encode `step` under path condition:
     `loop_pc = format!("(and {pc} (< {sa} {ea}) (<= {sa} {idx_sym}) (< {idx_sym} {ea}))")`.
  5. Pop `acc_sym` and `idx_sym`. Now **every** `Z001` overflow, `Z002` div-zero, `Z004` `list_get(xs, i)` / `bytes_get(buf, i)` bounds check, and `Z022` callee precondition inside the loop body is **formally proved by Z3 for all `i in start..end`**!
  6. For output encoding: if `start` and `end` are small constants (`0 <= end - start <= 8`), unroll exactly; otherwise return `ite((= sa ea), init_val, for_out_sym)`.

### 3.4 Fix Defect Z-4: Safe Symbol Mangling & S-Expression Model Parser (`solver.rs`, `verify.rs`)
- Prefix all Mirage parameter symbols in `verify.rs` as `mp_{idx}_{sanitized_name}` (mapping back to `brick.param_names[idx]` when populating `VerifyReport.counterexample`), completely eliminating collisions with SMT-LIB reserved words (`div`, `mod`, `ite`, `let`, `and`).
- In `solver.rs`:
  - Check `(error ...)` lines in Z3 stdout/stderr first and return `Err(MirageError::new("Z000_Z3_SCRIPT", ...))` instead of masking syntax bugs as `Z009_SOLVER_TIMEOUT`.
  - Replace line-indexed `parse_z3_model` with a 45-line balanced S-expression reader that tokenizes `(` / `)` / atoms across arbitrary whitespace/newlines and extracts `(define-fun <sym> () <sort> <val_sexpr>)` reliably regardless of line wrapping.

---

## 4. Stage 3 Blueprint — Rule Auditor & Loose-Spec Hardening (`mirage-z3`)

1. **`loose_spec.rs` Input Symbol Whitelist:**
   - Pass `&BTreeSet<String>` of declared input names into `compile_expr_to_smt`. Reject any string literal `s` not present in `declared_inputs` with `LS004_UNKNOWN_VAR` (closing raw SMT-LIB string injection).
2. **`rule_audit.rs` Structural Record/Result/Enum Mutation:**
   - Extend `build_mutants(brick, schema)` to inspect `&brick.return_ty`:
     - `Ty::Int` -> `M_OFF_BY_ONE` (`body + 1`), `M_CONST_NEG` (`-999_999`).
     - `Ty::Bool` -> `M_INVERT_BOOL` (`!body`).
     - `Ty::Enum(ename)` (when `variants.len() >= 2`) -> `M_CONST_ENUM_0` (`variants[0]`) and `M_CONST_ENUM_1` (`variants[1]`).
     - `Ty::Record(rname)` -> for each `Int`, `Bool`, or `Enum` field `f_i` in `RecordDef`, synthesize a wrapper `Let` binding `res_tmp = body` and reconstruct `RecordLit` with `res_tmp.f_i` mutated (`+ 1` or `!`).
     - `Ty::Result(ok_ty, _)` -> if `ok_ty` is `Int`/`Bool`/`Record`, synthesize a mutant matching `Ok(v)` and mutating `v`.
   - **Zero-mutant guard:** If `mutants.is_empty()`, return `Err(MirageError::new("R001_WEAK_SPEC", "Cannot audit rules: no mutable scalar/enum fields in return type"))` rather than vacuous `ok: true`.

---

## 5. Stage 4 Blueprint — Declarative Multi-Box World Runtime, Replay & Migration (`mirage-world`)

### 5.1 Declarative `WorldTopology` in `world.json`
Add `crates/mirage-world/src/topology.rs` defining a deterministic, JSON-serializable multi-box execution model (no hardcoded Rust closures needed to run `mirage fuzz`!):

```json
{
  "boxes": [
    {
      "id": "pricing",
      "entry_brick": "calc_price",
      "state_ty": null,
      "archetype": null
    },
    {
      "id": "ledger",
      "entry_brick": "step_ledger",
      "state_ty": "LedgerState",
      "archetype": "Ledger"
    }
  ],
  "routes": [
    {
      "event_kind": "checkout",
      "pipeline": ["fx", "pricing", "ledger", "audit_queue"]
    }
  ],
  "invariant_bricks": ["inv_world_conserved"]
}
```
- **Execution Engine (`WorldRunner` in `crates/mirage-world/src/runner.rs`):**
  - Loads all candidate (or active) bricks + `snapshot.json` state per stateful box.
  - For each event in a trace: routes inputs/state through each box in `route.pipeline` (passing matching record fields or event payload + current box state, updating `box_state = out.next_state` when `state_ty` is present), records a `TraceStep { step, box_id, input, output }`, evaluates all `invariant_bricks` (`(WorldState) -> Bool`) plus attached `@archetype(Ledger | Queue)` laws, and aborts immediately with the exact invariant ID and per-tick `causal_trace` on failure.
  - Includes a deterministic schema-driven event generator (`gen_events_from_schema(seed, event_schema)`) so `mirage fuzz` generates random `Int` (including boundary values `0, 1, -1, 5, 30, 200, 10000`), `Bool`, `Enum` variants, and short `Str` keys automatically from the event `RecordDef`!

### 5.2 Sequence-Aware `CableReplayer` (`cable.rs`)
- Change `CableReplayer.entries` from `BTreeMap<(String, String, String), CableRecord>` to:
  - Exact sequence queue: `BTreeMap<(String, String, String, String), VecDeque<CableRecord>>` keyed by `(cable_id, method, path, sha256(req_body))` (popping front on each matching call, falling back to last recorded entry if idempotent `GET`).
  - Eliminates response overwrites when a transaction fires multiple `POST /wire` calls with distinct bodies.

### 5.3 Live Shadow Migration (`crates/mirage-world/src/migrate.rs`)
- `cmd_world_migrate(dir, migration_brick_src, from_ty, to_ty, conservation_brick_opt)`:
  1. Compiles `migration_brick_src` (`(OldState) -> NewState`) + optional Z3 conservation postcondition (`Z021_MIGRATION_CONSERVATION`, e.g., `ensures result.avail_cents + result.held_cents == old.balance_cents`).
  2. Clones `snapshot.json` in memory and runs `eval_brick` across 100% of persisted box/account records (`0` disk mutation on failure).
  3. Replays recorded `wal.jsonl` / `cables.jsonl` checks with `0` live network hits.
  4. Atomically checkpoints `snapshot_prev.json` and writes migrated `snapshot.json` + updated schema under `flock`.

---

## 6. Stage 5 Blueprint — CLI, MCP & Multi-Brick Box Swaps (`mirage-cli`)

1. **Fix `cmd_world_swap` (`commands.rs:152-197`):**
   - Compile all *other* boxes' candidate sources first to populate `base_bricks` (detecting any cross-box brick call cycle with `T012_CYCLE`).
   - Resolve the target box's entry brick explicitly by `box_spec.entry_brick` (or `box_id` if matching, or the *last* topologically defined brick in `ast.bricks`—never `BTreeMap::values().next()`!).
   - Store all helper bricks included in `new_src` in CAS alongside the entry brick.
2. **Add Missing Subcommands (`main.rs`, `commands.rs`) & MCP Tools (`mcp.rs`):**
   - `mirage fuzz <dir> [--seeds N]` / MCP `mirage_fuzz`: Runs permanent `scars.json` + `N` (default `80`) deterministic VOPR seeds against candidate bricks; appends any newly shrunk Scar to `scars.json`; sets `manifest.fuzz_passed_hashes = Some(manifest.candidate_hashes.clone())` on clean pass.
   - `mirage probe-trace <dir> (--file <f> | --stdin)` / MCP `mirage_probe_trace`: Executes an agent-supplied JSON trace against a shadow clone; shrinks and permanently records any invariant break into `scars.json` with full per-tick causal trace.
   - `mirage migrate <dir> --file <mig.mirage> --box <box>` / MCP `mirage_migrate`: Executes Z3-checked shadow state migration + atomic snapshot cutover.
3. **Hard Regression Suite (`crates/mirage-cli/tests/soundness_and_world.rs`):**
   - Remove the manual `mf.fuzz_passed_hashes = ...` hack in `ring0_integration.rs:304` and replace it with a real `cmd_world_fuzz(&dir, Some(80))` call!
   - Add 12 dedicated negative-and-positive regression tests covering every audit finding (`Z-1` dead-branch callee `ensures`, `Z-2` `i64::MAX + 1` overflow & `-7 / 2` truncating division parity, `Z-3` div-by-zero & `list_get` out-of-bounds inside `for` loops, `Z-4` parameter named `div` + multiline Z3 models, `L-1` record-wrapped `Trusted<Str>` & cross-brick taint laundering, `L-2` `Pii` computation + implicit-flow block, `L-4` record-returning `audit-rules`, multi-call `POST /wire` `CableReplayer`, and `i64::MIN` lexing).

---

## 7. File-by-File Touch Estimate & TigerStyle Budget

| Crate & File | Planned Action | Est. Net LoC Delta |
| --- | --- | ---: |
| `mirage-ir/src/types.rs` | Add `contains_trusted` walk | `+25` |
| `mirage-ir/src/ir.rs` | Add `PiiWrap`, `PiiLen`, `PiiEq` to `BuiltinOp` | `+15` |
| `mirage-lang/src/lexer.rs` & `parser.rs` | `u64` raw int lexing + `-9223372036854775808` (`i64::MIN`) folding | `+20` |
| `mirage-lang/src/checker.rs` | `contains_trusted` branch gate, cross-brick taint gate, `pii_taint` + 3 `Pii` builtins | `+75` |
| `mirage-z3/src/solver.rs` | Z3 error detection + balanced S-expr `(define-fun ...)` model parser | `+45` |
| `mirage-z3/src/verify.rs` | Symbol mangling, `i64` bounds + `mirage_tdiv`/`tmod`, `(=> pc ensures)`, `SmtVal::Seq` (`Z004`), havocked `ForFold` | `+160` |
| `mirage-z3/src/loose_spec.rs` & `rule_audit.rs` | Input whitelist (`LS004`) + recursive `Record`/`Result`/`Enum` mutant builder | `+95` |
| `mirage-world/src/topology.rs` & `runner.rs` | **New:** Declarative multi-box `WorldTopology`, pipeline router, schema VOPR generator | `+290` |
| `mirage-world/src/migrate.rs` | **New:** Z3 conservation check + 100%-account shadow migration + checkpoint cutover | `+120` |
| `mirage-world/src/cable.rs` & `eval.rs` | `(cable, method, path, body_hash)` `VecDeque` replay + 3 `Pii` builtin evaluators | `+45` |
| `mirage-cli/src/{commands,main,mcp}.rs` | Wire `fuzz`, `probe-trace`, `migrate`; fix `cmd_world_swap` entry & helper resolution | `+140` |
| `mirage-cli/tests/soundness_and_world.rs` | **New:** 12 soundness & end-to-end multi-box fuzz/migration tests; remove `ring0_integration.rs:304` hack | `+260` |
