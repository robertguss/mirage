# Mirage Ring-0 Language, Merkle IR & Living World Specification (v0.1 — Phase 1 Locked)

> **Status:** Locked Phase-1 Specification (derived strictly from archived Phase-0 empirical evidence across Spikes 01–08; `225` blind multi-model runs + `45` ablations).
> **Implementation Standard:** Pure Rust (`std`-only, zero external crate dependencies) under Mirage TigerStyle (`docs/style.md`: Safety → Performance → Experience, hard 70-line function cap, paired assertions, explicit bounds on every loop/depth/queue, zero inline comments).

---

## 1. Architectural Overview & Crate Topology

Mirage collapses authoring, type/security checking, formal verification, fuzz testing, live data migration, and deployment into one zero-dependency native binary (`mirage`) organized as a strictly acyclic 6-crate Cargo workspace:

```
mirage-core   -> SHA-256 (FIPS 180-4), canonical JSON, POSIX flock + atomic file I/O, fixed bounds, error registry
mirage-ir     -> Canonical types, security qualifiers, de Bruijn alpha-equivalent Merkle IR, minimal schema scope closure
mirage-lang   -> R4-E2 wire lexer, bounded parser, static Layer-1 checker (types + CaMeL taint + PII + linear Budget + holes)
mirage-z3     -> Layer-2 Modular-Contract Z3 SMT-LIB2 verifier (no callee inlining), Loose-Spec Z3 prober, Rule Auditor
mirage-world  -> Layer-3 native Brick evaluator, CAS + WAL + snapshot + <1ms rewind, real HTTP cable record/replay,
                 @archetype Universal Laws, randomized VOPR (`mirage fuzz`), delta-shrunk permanent Scars, `probe-trace`
mirage-cli    -> Single static `mirage` binary exposing deterministic JSON CLI commands + zero-dep stdio MCP server
```

### Non-Negotiable Laws Locked by Phase-0 Evidence
1. **Wire vs. Canonical Split (Spike 01):** Authoring uses `R4-E2` (zero-sugar, boundary-typed Rust-subset syntax). Storage, hashing, verification, and execution use canonical explicitly typed alpha-equivalent Merkle IR.
2. **Compiler-Pushed Local Scope (Spikes 02 & 08):** Agents never grep whole repositories. `mirage scope <box>` pushes ONLY the minimal transitive record/enum/brick closure (`-83.8%` to `-89.8%` context reduction).
3. **Surgical Partial-Acceptance Holes, Never Timeout Shrinking (Spike 02):** `?hole` is supported for compiler-guided repair and multi-brick migrations. A Z3 `timeout`/`unknown` MUST NEVER shrink a binding into a hole; only static errors or concrete `sat` counterexamples shrink.
4. **Zero-Inlining Modular-Contract Z3 (Spike 05):** Layer-2 Z3 verifies each Brick against its callees' declared `requires`/`ensures` contracts—NEVER by inlining callee ASTs (keeps solve time linear `~20–60 ms` instead of exponential timeout at `N >= 4`).
5. **Mandatory Per-Tick Causal Cable Traces (Spike 03):** Every replay/fuzz/migration/liveness failure emits an auto-shrunk minimal Scar (`1–6` events) WITH per-tick causal inputs and outputs across every Box touched.
6. **Zero-Human-Review Autonomous QA Loop (Spikes 07 & 08):** Human PR code review lenses (`H9`) are deferred to Ring 1. Pre-commit verification is autonomous via Layer 1 + Layer 2 + Layer 3 (`mirage fuzz` + autonomous AI `probe-trace` + permanent Scars).
7. **Neutral QA CLI Naming (Spike 08):** Never name commands `attack` or label QA counterexamples `exploits` in agent-facing text (triggers frontier API `cyber_policy` false-positive blocks). Standardize on `mirage fuzz`, `mirage probe-trace`, and `counterexample`.

---

## 2. Wire Surface Grammar (`R4-E2`)

### 2.1 Lexical Rules & Fixed Bounds
- Hard limits (`mirage-core::bounds`):
  - `SOURCE_BYTES_MAX = 262_144` (256 KiB per submission)
  - `TOKENS_MAX = 16_384`
  - `EXPR_DEPTH_MAX = 128` (plus iterative `let`/`guard` statement chaining up to `128` sequential statements)
  - `AST_NODES_MAX = 4_096`
  - `LOOP_FUEL_MAX = 256` (static default ceiling; hard global cap `1_024`)
  - `PARAMS_MAX = 16`, `FIELDS_MAX = 32`, `VARIANTS_MAX = 32`, `ARMS_MAX = 32`
- Keywords: `record`, `enum`, `brick`, `let`, `guard`, `if`, `else`, `match`, `for`, `in`, `with`, `max`, `true`, `false`, `Ok`, `Err`, `requires`, `ensures`, `spend_limit`.
- Operators: `+`, `-`, `*`, `/`, `%`, `==`, `!=`, `<`, `<=`, `>`, `>=`, `&&`, `||`, `!`.
- Delimiters: `{`, `}`, `(`, `)`, `[`, `]`, `,`, `:`, `::`, `;`, `.`, `..`, `..=`, `->`, `=>`, `=`, `?`.

### 2.2 Top-Level Schema & Brick Grammar
```ebnf
module       := decl*
decl         := record_decl | enum_decl | brick_decl
record_decl  := "record" Ident "{" (record_field ("," record_field)* ","?)? "}"
record_field := Ident ":" (type | "Int" "[" SignedInt "..=" SignedInt "]")
enum_decl    := "enum" Ident "{" (Ident ("," Ident)* ","?)? "}"
brick_decl   := "brick" Ident "(" param_list? ")" "->" type contract* "{" expr "}"
param_list  := Ident ":" type ("," Ident ":" type)* ","?
contract    := "requires" expr | "ensures" expr | "spend_limit" IntLit
```

### 2.3 Type Grammar
```ebnf
type := "Int" | "Bool" | "Str" | "Bytes" | "Budget"
      | "Result" "<" type "," type ">"
      | "List" "<" type ">"
      | "Map" "<" type "," type ">"
      | "Trusted" "<" type ">"
      | "Untrusted" "<" type ">"
      | "Pii" "<" type ">"
      | Ident
```

### 2.4 Expression Grammar (Precedence Lowest → Highest)
1. Sequencing / binding / early guards (iterative flat chaining):
   - `let Ident (":" type)? "=" expr ";" expr`
   - `guard expr "else" "{" expr "}" ";" expr` (desugars identically to `if expr { rest } else { fallback }`, preserving bit-identical Merkle hashes, CaMeL/PII/Budget soundness, and Z3 path conditions)
2. Control:
   - `if "("? expr ")"? "{" expr "}" "else" (if_expr | "{" expr "}")`
   - `match expr "{" match_arm ("," match_arm)* ","? "}"`
     - `match_arm := (Ident "::" Ident | "Ok" "(" Ident ")" | "Err" "(" Ident ")") "=>" expr`
   - `for Ident "in" expr ".." expr ("max" IntLit)? "with" Ident "=" expr "{" expr "}"`
3. Logical OR (`||`), Logical AND (`&&`)
4. Comparison (`==`, `!=`, `<`, `<=`, `>`, `>=`) — non-chaining
5. Additive (`+`, `-`), Multiplicative (`*`, `/`, `%`)
6. Unary (`-`, `!`)
7. Postfix field access (`expr.field`)
8. Primary:
   - Literals: `IntLit`, `true`, `false`, `StrLit`, `b"..."` (`BytesLit`)
   - Typed hole: `?Ident` (accepted only in repair mode)
   - `Ok(expr)`, `Err(expr)`
   - Enum value: `Ident "::" Ident`
   - Record literal & functional spread update: `Ident "{" (rec_item ("," rec_item)* ","?)? "}"` where `rec_item := Ident ":" expr | ".." expr` (at most one `..base` spread; lowers to single-evaluation `Let` + `FieldAccess`, rejecting `Budget` field overwrites with `L002_BUDGET_LEAKED`)
   - Function/builtin/brick call: `Ident "(" (expr ("," expr)* ","?)? ")"` (includes pure math/string builtins `int_min`, `int_max`, `int_clamp`, `str_starts_with`, `str_ends_with`)
   - Identifier or parenthesized expression `"(" expr ")"`

---

## 3. Canonical Alpha-Equivalent Merkle IR (`mirage-ir`)

### 3.1 Alpha-Equivalence Guarantees
Every checked Brick compiles into `CanonicalBrick` whose hash payload:
- Replaces every parameter and `let`/loop/match binder reference with its **de Bruijn index** (`0` = innermost binding, increasing outward) — stripping all human parameter and local variable names.
- Replaces every Brick-to-Brick call target with the callee's **32-byte SHA-256 Merkle digest** (`CallCallee { hash }`) — stripping the callee's human name.
- Annotates every IR expression node with its resolved canonical `Type`.
- Computes `brick_hash = SHA256(b"mirage.brick.v1\0" || canonical_encoding(params_types, return_type, contracts, ir_body))`.
- Computes `schema_hash = SHA256(b"mirage.schema.v1\0" || canonical_encoding(records, enums))`.

**Invariant:** Renaming parameters, local `let` variables, loop variables, or callee bricks MUST produce the **exact same 64-hex SHA-256 Merkle hash** (`H3`, Spike 05).

---

## 4. Layer-1 Static Type, CaMeL Security & Linear Resource Laws (`mirage-lang`)

| Error Code | Category | Enforcement Rule |
| --- | --- | --- |
| `P001`–`P004` | Parse / Bounds | Token/depth/AST cap exceeded or syntax error with exact byte span (`line`, `col`) |
| `T001`–`T012` | Type / Exhaustiveness | Exact type matching, no implicit coercions, exhaustive `match` on `Enum` and `Result`, acyclic brick DAG, record field completeness |
| `S001_UNTRUSTED_CONTROL` | CaMeL Integrity | `Untrusted<T>` MUST NOT enter `Trusted<T>` positions, `if` conditions controlling privileged sinks, or capability/action dispatch without passing through an explicit sanitizer (`sanitize_alnum`, `sanitize_int_range`, `validate_alnum`, `validate_int_range`) |
| `S002_CAPABILITY_VIOLATION` | Purity / Isolation | Pure Bricks have zero ambient I/O; only declared pure builtins and pure DAG callees may be invoked |
| `S003_PII_LEAK` | Confidentiality | `Pii<T>` MUST NOT flow into non-`Pii` return fields, log payloads, or outbound records without explicit `redact_pii(p)` |
| `L001_BUDGET_USE_AFTER_MOVE` | Linear Resource | A `Budget` binding can be consumed by `budget_spend(b, cost)` at most once |
| `L002_BUDGET_LEAKED` | Linear Resource | Every `Budget` parameter or result MUST be either returned or explicitly closed via `budget_close(b)` — never silently dropped |
| `L003_BUDGET_BRANCH_MISMATCH` | Linear Resource | Both arms of `if`/`else` and all arms of `match` MUST consume the exact same set of outer `Budget` bindings |
| `F001_LOOP_FUEL_EXCEEDED` | Termination | Every `for ... with` loop carries a static fuel bound `<= LOOP_FUEL_MAX` (`256` default, hard ceiling `1_024`) |
| `H001_UNFILLED_HOLE` | Surgical Holes | `?hole` rejected in strict commit mode; in repair mode returns `{hole_name, expected_type, locals_in_scope}` |

---

## 5. Layer-2 Modular Z3 Verifier, Loose-Spec Prober & Rule Auditor (`mirage-z3`)

1. **Modular-Contract Z3 (`mirage check --z3`):**
   - Translates scalar/boolean/record/enum/bounded-loop IR into SMT-LIB2 and invokes `z3 -in -smt2` with explicit per-query timeout (`2_000 ms`).
   - **Never inlines callees:** replaces `Call(callee, args)` with an uninterpreted result constrained by `callee.requires(args)` (checked as assertion!) and `callee.ensures(args, res)` (assumed as axiom!).
   - Checks: `i64` overflow/underflow (`Z001`), division/modulo by zero (`Z002`), negative/excessive loop bounds (`Z003`), `Bytes`/`List` index bounds (`Z004`), `budget_spend` non-negative & within `spend_limit` (`Z010`), brick `ensures` postconditions (`Z020`), migration conservation predicates (`Z021`), callee preconditions (`Z022`), schema record field range bounds `Int[LO..=HI]` (`Z023_FIELD_RANGE`, automatically assumed on `declare_ty`/`map_get` loads and validated at `Value::from_json` with `E011_FIELD_RANGE` + VOPR generation), and `lo <= hi` for `int_clamp`, `sanitize_int_range`, and `validate_int_range` (`Z023_CLAMP_RANGE`). Reversed bounds raise `E009_BOUNDS` during evaluation.
   - For strings, `str_len`, `pii_len` and `untrusted_len` count UTF-8 bytes. For example, `str_len("é")` returns 2. The verifier encodes each byte as one SMT character and constrains symbolic strings to valid UTF-8.
   - Returns exact concrete counterexample inputs (`sat` model) AND non-hashed source spans (`failed_span: {line, col}`, `"at line L:C"` in `failed_desc`) on failure without altering canonical `merkle_hash`; `unknown`/`timeout` emits `Z009_SOLVER_TIMEOUT` and NEVER shrinks bindings into holes.
2. **Loose-Spec JSON → Z3 Ambiguity Prober (`mirage spec-probe`):**
   - Compiles declarative Loose-Spec JSON (`inputs`, `preconditions`, `rules`, `allowed_outputs`) into Z3. All applicable rules must hold together. An input with no applicable rule permits any integer output.
   - Checks for an admitted input with **no** permitted output before asking about multiple answers. A conflict returns `ok = realizable = unambiguous = false` and one `conflicting_input` object. An empty input domain yields the same flags with `conflicting_input = null`. For a spec with zero parameters, `{}` identifies the single input tuple.
   - Otherwise `ok = realizable = true` and `conflicting_input = null`. The probe searches for two distinct permitted integer outputs on the same input. Only a negative result makes `unambiguous = true`. An undecided query returns `Z009_SOLVER_TIMEOUT`. Input and output witnesses must fit the JSON representation.
   - Supports **Dual-Translator Union** (`--union a.json b.json`): merges `allowed_outputs` from two independent AI translators before probing, achieving `100%` ambiguity recall even on compact models (Spike 08).
   - Returns up to eight distinguishing questions `(inputs, output_a, output_b)` through the CLI and MCP. The count describes the returned sample. Z3 chooses the witnesses and does not minimize them.
3. **Rule auditor (`mirage check --audit-rules`)**
   - Counts a mutant as killed only after a failed verification obligation. An undecided solver query propagates an error.
   - Mutates candidate Bricks with planted vacuous/no-op/boundary-breaking mutants (`M_NOOP`, `M_DROP_CHECK`, `M_OFF_BY_ONE`, `M_LEAK_CONSERVATION`) across scalar, `Enum`, `Record`, `Option`, `Result`, and unwrapped `Trusted<T>` return types, rejecting weak/tautological specs with `R001_WEAK_SPEC`.

---

## 6. Layer-3 Living World Runtime, Durable WAL, HTTP Cables, Fuzz & Scars (`mirage-world`)

### 6.1 Disk Layout (CAS + WAL + Snapshots + Scars)
```
.mirage/
  lock                   (POSIX flock exclusive lock for CAS root swaps & commits)
  cas/<sha256>.json      (Immutable content-addressed CanonicalBrick & schema blobs)
  world.json             (Atomic-renamed root manifest: active hashes, candidate hashes, schema version, archetypes)
  snapshot.json          (Durable serialized World state per Box)
  snapshot_prev.json     (Rewind target while the manifest has previous active hashes)
  checkpoint.undo        (Temporary undo record for commit and rewind)
  admission.redo         (Temporary intent for Scar admission and causal excision)
  wal.jsonl              (Lifecycle log, including published commit and rewind records)
  cables.jsonl           (Recorded external HTTP request/response boundary journal)
  scars.json             (Permanent regression cases, including excised calls)
```

### 6.2 Core World Operations
- `mirage scope <box>`: Returns minimal transitive records/enums/bricks for ONE Box (`-85%` to `-90%` context).
- `mirage swap <box> (--file <path> | --stdin)`: Compiles Layer 1 + Layer 2 Z3, stores canonical blob in CAS, updates candidate hash atomically under `flock`.
- `mirage fuzz [--seeds N]`: Clones live state in memory, replays ALL permanent `scars.json` first (`< 1 ms`, reporting actionable `matched_step_index`, `actual_http_status`, `actual_body_preview`, and `violated_predicate` on `ExploitReceipt` Scar blocks), replays `wal.jsonl` + `cables.jsonl` with **0 live network calls**, checks all `@archetype(Ledger)` / `@archetype(Queue)` Universal Laws + world invariants, and runs `N` (default `80`) deterministic seeded randomized VOPR schedules. Any failure delta-shrinks to a `1–6` event Scar with **per-tick causal cable trace** and appends it permanently to `scars.json`.
- `mirage probe-trace (--file <path> | --stdin)`: Autonomous AI QA fuzzer endpoint — executes a candidate JSON event sequence against a shadow clone; any invariant break auto-shrinks and crystallizes a permanent Scar.
- `mirage migrate --from <v1> --to <v2>`: Z3-proves per-record migration conservation, executes shadow migration across 100% of live `snapshot.json` accounts/state, replays recorded HTTP cables (`0` live network hits, zero non-upgraded wire drift), writes atomic cutover + WAL rollback checkpoint.
- `mirage commit` requires approval of the current candidate hashes against the current Scar set. It saves the prior code and snapshot for one rewind.
- `mirage rewind` consumes that checkpoint, restores the code and business state, resets the candidate and clears approval. Revocations, spent budget and Scars remain in force. In-memory switching time excludes durable I/O.

Both operations update the manifest, snapshots and lifecycle log under the world lock. If `checkpoint.undo` survives interruption, reopening restores the prior revision and removes only the uncommitted log suffix. Success requires a directory sync after removing the undo record. See the [recovery protocol and assumptions](../plans/formal-verification.md#crash-consistency-for-commit-and-rewind).

### 6.3 Excision and Scar admission

Send `POST /api/_mirage/excise` with `{"seq": 2}` to remove a recorded call and its dependent calls from the current session. The daemon records the target slot and resolved arguments as a permanent replay case, including any business data in the arguments. Normal fuzz checks apply. To prohibit a specific result, include a `forbidden_assertion` that matches the recorded target output. For example, the following request requires a recorded output with `ok.count` greater than 100.

```json
{"seq": 2, "forbidden_assertion": {"json_path_gt": {"path": "ok.count", "value": 100}}}
```

A mismatch rejects the request without removing the event. The response includes `scar_id`, `scar_added`, `scars_count`, `dropped_seqs` and `kept_count`. Even a repeated case clears fuzz approval. Run fuzz again before committing. The target must be in the current session. After interruption, check the lifecycle log and Scar set before retrying because sequence numbers can repeat after restart.

[Admission recovery](../plans/formal-verification.md#causal-excision-and-scar-admission) completes pending writes before opening the world. A damaged record or unexpected log suffix blocks recovery. Preserve the recovery record and log for investigation.

### 6.4 State inputs and dependency reporting

A `POST /api/call/<slot>` request can bind business state directly to arguments. In this example, Mirage calls the slot with the current value of `source` at position 0 and the literal `5` at position 1. A successful result updates `destination`.

```json
{
  "args": [5],
  "state_inputs": [{"index": 0, "key": "source"}],
  "state_key": "destination",
  "read_keys": ["external_rate"]
}
```

Indices name positions in the final argument list, starting at zero. Mirage fills the remaining positions with `args` in order. The existing `state_arg_index` binds `state_key` as an input. An unknown state source, an invalid or repeated position or a malformed key list returns `W014_DEPENDENCY` before any charge or write. Declare dependencies on external data with `read_keys` and `write_keys`. Mirage cannot infer where a client obtained an ordinary literal.

The response’s `dependencies` object reports declared and effective keys and the differences `inferred_reads` and `inferred_writes`. In the example they contain `source` and `destination` respectively. Successful writes count even when the value is unchanged. Failed calls that return a business error only contribute their reads and explicit declarations. The session log and trace also retain evidence for replay. Rust callers can use `call_slot_with_inputs` with a slice of `StateInput`. Existing `call_slot` requests continue to work. Direct struct literals for `OrgWalEntry` and `CallOutcome` must supply the new `state_inputs` and `dependencies` fields respectively.

After a recorded call, a direct state edit or an unlogged write makes `history_complete` false. Excision then returns `W013_EXCISE_STATE` even if the snapshot happens to match. Reset, commit, rewind or restart establishes a new baseline and clears the prior excision history.

---

### 6.5 Nested calls and metering

Live slots check the entry brick and every invoked brick, including calls inside contract clauses. Arguments are evaluated in the caller. Each callee starts with just its arguments. A false `requires` returns `E012_REQUIRES_FAILED` before the body. A false `ensures` returns `E013_ENSURES_FAILED` after a successful body. Clauses run in declaration order within each phase and stop at the first failure. Evaluation errors retain their own codes. A contract rejection publishes no state update, WAL event or world budget charge.

Fuel counts visited body nodes and collection costs, including nested body calls. Counters saturate at the unsigned 64-bit maximum. Clause evaluation is excluded. Work performed by a failing callee counts internally, although the public error result carries no fuel total.

The low-level Rust functions `eval_brick` and `eval_brick_metered` evaluate bodies without checking contracts. `eval_brick_with_checked_calls` checks callees while leaving the entry contract to the caller. World fuzzing uses this last mode. It skips inputs with a false entry precondition and reports a false entry postcondition as `INV_ENSURES_<slot>`. Errors while evaluating a clause retain their runtime code.

---

## 7. Agent Protocol: JSON CLI & Zero-Dependency MCP Server (`mirage-cli`)

Every `mirage` subcommand emits strictly valid JSON to stdout (`exit 0` on pass, `exit 1` on structured verification/fuzz/policy rejection, `exit 2` on usage error).

`mirage mcp` exposes the exact same engine over newline-delimited JSON-RPC 2.0 (`stdin`/`stdout`) as native MCP tools (`mirage_status`, `mirage_scope`, `mirage_check`, `mirage_swap`, `mirage_fuzz`, `mirage_probe_trace`, `mirage_spec_probe`, `mirage_commit`, `mirage_rewind`) so any AI agent can drive Mirage natively without shell scraping.
