# What Mirage has verified

12 December 2026 · Audited `main` at `13ccd039d49be5a9d4dbbe96d78fc21bd531fa45`, also the remote head at review time. [Implementation plan](../plans/formal-verification.md) · [Roadmap](../ROADMAP.md)

**Follow-up.** This audit describes the original revision. The [implementation results](../plans/formal-verification.md#expanded-proof-coverage) cover the restart and UTF-8 fixes, direct Lean soundness and two-run proofs, [agreement between the Lean evaluators and decoded Rust comparisons](../plans/formal-verification.md#agreement-between-the-lean-evaluators), TLC recovery checks and [interrupted commit and rewind tests](../plans/formal-verification.md#crash-consistency-for-commit-and-rewind), revised Z3 verdicts and 26 additional Kani harnesses covering [argument order and mixed bindings](../plans/formal-verification.md#decoded-calls-and-execution-traces), [nested calls and contracts](../plans/formal-verification.md#nested-calls-contracts-and-fuel), [arithmetic, bindings and canonical data](../plans/formal-verification.md#arithmetic-bindings-and-canonical-data), [bounded expression round trips](../plans/formal-verification.md#bounded-expression-round-trips) and a [bounded dependency check](../plans/formal-verification.md#dependency-completeness-for-managed-state). The [acyclic call proof](../plans/formal-verification.md#type-safety-for-acyclic-calls) extends type safety to nested calls and contracts. The [builtin checks](../plans/formal-verification.md#builtin-agreement-and-fuel) exercise all 39 Lean operators and compare first errors and fuel with Rust. The [map comparisons](../plans/formal-verification.md#map-keys-and-return-privacy) led to fixes for return privacy and integer key enumeration. Both key types preserve the original text order. The [record input fix](../plans/formal-verification.md#record-order-and-input-decoding) aligns the Lean oracle with Rust on reordered, extra and missing fields. The follow-up also [couples excision to durable Scar admission](../plans/formal-verification.md#causal-excision-and-scar-admission). Run `bash specs/check.sh` on the updated tree.

## What ran

| Check on main | Observed result | What the result covers |
| --- | --- | --- |
| Lean 4.36.0 default build and [check script](../../specs/lean/check.sh) | Passed. Inspected all 18 requested axiom reports. | Selected declarations in the imported modules. Only standard Lean axioms appeared. |
| Direct check of [Soundness.lean](../../specs/lean/MirageCore/Soundness.lean) | **Failed** with 17 error diagnostics. Three explicit `sorry` terms remain. | The proposed end-to-end results are unfinished and outside the normal build. |
| [Lean and Rust differential run](../../specs/lean/diff_fuzz.py#L267) | 1,000 matches, including 763 values, 157 checker errors and 80 evaluation errors across 13 error codes. | One deterministic corpus, seed 20261211. No Z3 comparison. |
| [TLA+ with TLC 2.19](../../specs/tla/check.sh) | All three positive configurations passed. All eight fault variants violated the expected invariant. | 2,198,102 distinct states summed across three finite runs. |
| [Spike 11](../../spikes/11-multitenant-rbac-gateway/test_spike11.py#L134) | Seven stages passed, including a 13-entry daemon trace. The separate bad-rewind self-test also failed as intended. | One integration scenario and selected trace conditions. |
| [Kani 0.68.0, CBMC 6.11.0](../../crates/mirage-ir/src/codec.rs#L714) | Six of six proof harnesses verified. | Specific Rust wire-format and cursor properties. |
| Rust workspace with Z3 5.5.0 on PATH | 37 tests passed. | Includes Z3 integration, runtime and regression tests. The count includes tests unrelated to Z3. |

The [Wave 1B](../ROADMAP.md#L30) commit `ed9547a` added the codec proofs and coupled Scar checks to the store. `d614103` added the executable Lean core, daemon and trace checks. `b35213e` tracked the Lake manifest. Only three Lean files changed between that revision and the audited head. The [earlier checkout](#work-outside-main) has additional unpublished work.

## 1. Recovery and the TLA+ model

### Rewind after restart can leave the wrong program running

**Reproduced in an isolated copy of the Rust workspace.** The control and restart runs differed only in whether the runtime was dropped and reopened before rewind. Both calls to `rewind_live()` returned success.

| After rewind | Active hash in manifest | Active hash in memory | Live call f(0) | Business value in memory | Value in snapshot on disk |
| --- | --- | --- | --- | --- | --- |
| Same process | Old | Old | 1 | 10 | 10 |
| Reopen first | Old | **New** | **2** | **20** | **20** |

To reproduce, initialize slot `f` with `brick f(x: Int) -> Int { 1 }` and schema `enum Color { Red }`. Open an `OrganismRuntime` with budget 50, set key `sample` to 10 and record the slot hash. Swap to a body of `2`, fuzz with eight seeds, call `commit_live`, then set `sample` to 20. Run both variants above in fresh directories. Compare `store.load_manifest().active_hashes["f"]`, `active_bricks["f"].merkle_hash`, `biz_state` and `store.load_snapshot()`. Then call slot `f` with argument 0. This was a clean reopen, without an interrupted write.

[Opening the daemon](../../crates/mirage-world/src/organism.rs#L176) loads the current program and snapshot with empty previous-state caches. [Live rewind](../../crates/mirage-world/src/organism.rs#L376) relies on those caches and reloads code only if the active map is empty. [Store rewind](../../crates/mirage-world/src/cas.rs#L404) restores the previous snapshot and hashes, then the daemon writes its still-current state back over the restored snapshot. [Trace emission](../../crates/mirage-world/src/organism.rs#L539) reads hashes from the manifest, so those hashes alone cannot show which code is serving requests.

### What TLC established

| Configuration | Distinct states | Scope |
| --- | ---: | --- |
| [Lifecycle](../../specs/tla/OrganismLifecycle.cfg) | 1,285,106 | 12 safety invariants. Two keys, one credential, two log entries, budget one, at most one commit, rewind, excision and crash each. |
| [Transitive excision](../../specs/tla/OrganismTransitiveExcise.cfg) | 898,080 | Same 12 invariants. Three keys, two credentials, three log entries. Commits and rewinds disabled. |
| [Progress](../../specs/tla/OrganismProgress.cfg) | 14,916 | Seven invariants and eventual activation of P2. No crashes or rewinds. |

[ProgressSpec](../../specs/tla/OrganismLifecycle.tla#L532) supplies an already suitable P2, restricts staging and repair to it, and assumes weak fairness for staging, repair, fuzzing and commit. It says nothing about finding a repair. The driver disables deadlock checking. The negative controls test stale approval, unjustified and toxic Scars, three rollback errors, and two mistakes in which events excision drops.

One concrete success is the fix for a stale fuzz result. The [store](../../crates/mirage-world/src/cas.rs#L317) invalidates approval on Scar admission and checks candidate hashes and Scar IDs under lock at commit. The [Rust regression](../../crates/mirage-cli/tests/wave1b_core.rs#L219) checks rejection, rechecking and retention through rewind. Its [transaction log checker](../../crates/mirage-world/src/trace.rs#L86) is separate from the daemon trace validator below.

### Where the model and implementation diverge

- **Restart.** [CrashAndRestart](../../specs/tla/OrganismLifecycle.tla#L493) retains the ordered log, reconstructs business state and clears draft approval. Opening the daemon starts with an empty in-memory log and sequence number 1, using the snapshot as the base. The trace validator accepts `INIT` as the first entry and has no restart action. Recovery across processes needs its own checked transition.
- **Excision.** The [model](../../specs/tla/OrganismLifecycle.tla#L457) removes an exploit and its dependents, recomputes state, admits a Scar and clears approval in one action. The [runtime](../../crates/mirage-world/src/organism.rs#L414) computes dependencies from read, write and state keys and replays survivors. [Scar admission and excision](../../crates/mirage-cli/src/serve.rs#L165) are separate requests. A caller cannot infer that excision taught the system a new rule.
- **Trace coverage.** [validate_trace.py](../../specs/tla/validate_trace.py#L54) generates a separate `OrganismTraceRun` module. It uses real TLC to check selected conditions, including monotonicity, prior approval and target removal. It does not execute the lifecycle model's `Next` relation or reconstruct dependency keys and business values. The success message overstates this correspondence.
- **Recovery policy.** [NoScarViolatingCommit](../../specs/tla/OrganismLifecycle.tla#L589) concerns commits. [Rewind](../../specs/tla/OrganismLifecycle.tla#L431) may correctly restore a previous version that fails a subsequently learned Scar. Whether to serve that version is a separate policy decision from restoring the intended checkpoint.

**Trace experiment.** With a synthetic initial log `[1,2,3]`, target 1 and reported drops `[1]`, TLC accepted survivors `[2,3]`, `[]` and `[3,2]`. It rejected `[1,2,3]`. The checker can detect a retained target while missing a contradictory drop list or reordered survivors. This measures the validator. Spike 11 independently checked the actual removal of events 2 and 4 in its example.

## 2. Z3 and executable behavior

[The verifier](../../crates/mirage-z3/src/verify.rs#L867) encodes preconditions, path-specific checks, spend limits and postconditions. It checks [callee preconditions and assumes callee postconditions](../../crates/mirage-z3/src/verify.rs#L746). Success depends on the callee contracts being justified for the selected versions. An individual undecided obligation returns `Z009_SOLVER_TIMEOUT`. A successful report with zero obligations does not establish a functional property.

### A checked postcondition disagrees with both evaluators

This example passed `mirage check --z3` with one obligation. The [Rust CLI evaluator](../../crates/mirage-cli/src/commands.rs#L68) and the Lean oracle each returned **2** for the body. The [daemon evaluator](../../crates/mirage-world/src/organism.rs#L604) checks the postcondition at runtime and returned `E013_ENSURES_FAILED` for this same brick.

```mirage
brick width() -> Int ensures result == 1 { str_len("é") }
```

The same happened with a parameter constrained by `requires s == "é"`. [The encoding](../../crates/mirage-z3/src/verify.rs#L99) uses SMT `str.len`, which counts one character here. [Rust](../../crates/mirage-world/src/eval.rs#L476) and [Lean](../../specs/lean/MirageCore/Eval.lean#L79) count two UTF-8 bytes. The default differential string pool is ASCII, and that harness never asks Z3. The defect is in the translation between Mirage and SMT.

**Related source finding.** The latest [Lean evaluator](../../specs/lean/MirageCore/Eval.lean#L132) returns `E009_BOUNDS` for reversed `sanitize_int_range` bounds. [Rust](../../crates/mirage-world/src/eval.rs#L484) calls `clamp` without the explicit ordering check used for `int_clamp`. [Z3](../../crates/mirage-z3/src/verify.rs#L607) passes `false` for the range obligation. The default positive generator uses 0 and 100. This discrepancy was identified by source inspection.

### Frame equivalence can be too strong

All three comparisons below returned `PROVEN_EQUIVALENT` with `proven_equivalent=true` through [diff-reality](../../crates/mirage-cli/src/commands.rs#L730). The worlds had no recorded calls. These are results from the optional SMT comparison, independent of replay.

| Old and new versions | What the verdict misses |
| --- | --- |
| `f(xs: List<Int>)` appends 1 versus 2 | On empty input the outputs are `[1]` and `[2]`. The [sequence comparison](../../crates/mirage-z3/src/frame_proof.rs#L29) compares only lengths, even in nested results. |
| `x >= 0` returning 1 versus `x < 0` returning 2 | The [query](../../crates/mirage-z3/src/frame_proof.rs#L87) assumes both preconditions. Their intersection is empty. |
| `x >= 0` versus `x > 0`, both returning `x` | Shared inputs agree, but 0 is no longer accepted. |

The frame query compares outputs without discharging the normal verifier's accumulated safety obligations. [Loops](../../crates/mirage-z3/src/verify.rs#L515) unroll for eligible literal bounds up to 16 iterations. General nonempty loops can produce a fresh symbolic result. Maps are opaque and several operations use fresh values. A precise report should identify the supported observation, domain and assumptions. A witness from an abstraction needs concrete replay.

### Loose specifications can be inconsistent for one input

For the following input, `mirage spec-probe` reported `realizable=true` and `unambiguous=true`. When `owed=true`, the output must be both 0 and 1.

```json
{"inputs":[{"name":"owed","ty":"Bool"}],"rules":[{"allowed_outputs":[0]},{"when":"owed","allowed_outputs":[1]}]}
```

[Main](../../crates/mirage-z3/src/loose_spec.rs#L245) asks whether *some* input has a legal output. Its second query checks for two legal outputs on one input. Neither rules out a missing output elsewhere. The ambiguity loop also stops on an undecided result. Separately, [rule auditing](../../crates/mirage-z3/src/rule_audit.rs#L186) counts every unsuccessful verification report as a killed mutant, including a timeout. I verified the timeout handling by inspecting the code. [Why-not](../../crates/mirage-z3/src/why_not.rs#L206) and mutation results are diagnostic evidence.

At the audited revision the [Ring 0 specification](../spec/ring0-spec.md#L127) also lists migration conservation (`Z021`) and a migration command. Neither appears in the current workspace verifier or [CLI dispatcher](../../crates/mirage-cli/src/main.rs#L122). Rule auditing is available as `check --audit-rules`.

## 3. Lean 4

**What is complete.** [MirageCore](../../specs/lean/MirageCore.lean) imports syntax, an executable checker, a fuel-indexed evaluator and [Theorems](../../specs/lean/MirageCore/Theorems.lean). Theorems contains 22 theorem declarations including helpers. The script names 18 for axiom inspection. Those reports contained only `propext`, `Classical.choice`, `Quot.sound` or no axioms. The script itself only rejects `sorryAx`. It cannot enforce the claimed custom-axiom policy.

The checked results include local assignment and control restrictions, budget use after move, unused bindings, conservation for one successful spend, specific arithmetic errors, guard expansion and a particular let-variable rename. They leave whole-program budget accounting and arbitrary renaming open.

[PII noninterference](../../specs/lean/MirageCore/Theorems.lean#L271) proves equal public results when both evaluations succeed, environments agree on public inputs and the expression has a [CorePiiTyped](../../specs/lean/MirageCore/Theorems.lean#L202) derivation. That relation omits constructs such as loops, matches and records. [Dynamic CaMeL integrity](../../specs/lean/MirageCore/Theorems.lean#L583) reuses exactly that relation and theorem. Neither derives the required judgment from arbitrary `checkBrick` success. Failure behavior, timing and other observations fall outside the statement.

**Where work stopped.** `13ccd03` factored [match and record checking](../../specs/lean/MirageCore/Checker.lean#L221), changed budget taint propagation, added return-taint checks in [checkBrick](../../specs/lean/MirageCore/Checker.lean#L791) and changed the range evaluator. `Soundness.lean` at line 300 defines a combined property for stack preservation, type safety and two-run agreement. Its header lists intended results and refers to 28 builtins. The audited revision declared 29 builtins. The [updated syntax](../../specs/lean/MirageCore/Syntax.lean#L76) declares 39. The file ends inside work on match-arm safety at line 533, with three placeholders at lines 799–800. The advertised top-level stack, type safety, PII and CaMeL theorems are absent. Diagnostics begin with unknown `List.Forall₂` at line 111 and include nested induction, arithmetic and dependent match errors. Later diagnostics may cascade from earlier failures.

**What remains after that proof.** [Lean syntax](../../specs/lean/MirageCore/Syntax.lean) models a subset of [Rust IR](../../crates/mirage-ir/src/ir.rs). Maps, bytes, cross-brick calls, contract checking and field ranges need explicit coverage decisions. The [Lean oracle](../../specs/lean/Main.lean#L185) gets structured cases and the [Rust oracle](../../crates/mirage-cli/src/commands.rs#L572) gets rendered source. Their agreement on values or error codes is empirical. The generator advertises 1,200+ cases but produced 1,000, with no `Ok` or `Err` constructors in the generated bodies. A finished Lean theorem would still require a separate argument for correspondence with production Rust.

## 4. Kani on Rust

All six [proof harnesses](../../crates/mirage-ir/src/codec.rs#L714) target the codec. Kani reported unsupported constructs in the build, with no harness failures. The bounds are material.

| Verified property | Boundary |
| --- | --- |
| Decoded binary, unary and builtin tags re-encode to the input | For recognized `u8` tags. The reverse direction for every operation is a separate property. |
| Primitive cursor reads avoid panic | Arbitrary prefixes up to 16 bytes and arbitrary slice request. |
| Integer wire round trip | One `u32` and one `i64` in a 12-byte buffer. |
| Successful length read respects cap | Four arbitrary bytes and arbitrary cap. |
| String round trip | Exactly two lowercase ASCII bytes, unwind 4. |
| String read avoids panic | Arbitrary prefixes up to eight bytes, unwind 6. |

The [integration test](../../crates/mirage-cli/tests/wave1b_core.rs#L139) exercises full persistence and projection on examples. The harnesses do not establish recursive IR, brick or schema round trips, evaluator safety, or lifecycle correctness. The [roadmap's evaluator goal](../ROADMAP.md#L84) remains open.

## Work outside main

The earlier local checkout on `t3/90eca234` was based on `b35213e`. I copied its Rust sources and manifests to a temporary directory and ran its tests separately. No changes were imported.

- **Reusable Z3 fix.** Its modified `crates/mirage-z3/src/loose_spec.rs` asks whether any admitted input lacks an output, distinguishes an empty domain, reports `conflicting_input`, and handles undecided queries explicitly. The two new tests in `crates/mirage-cli/tests/ring0_integration.rs` passed, as did all 39 workspace tests in that copy. The example above returned `realizable=false` with `owed=true` as the witness. There is a corresponding Ring 0 documentation edit.
- **Change contracts.** I reran the untracked `spikes/change-contracts/run.py` in the copy. All four alternatives passed the original checks. Three failed on at least one modeled history. Adding the inferred preservation rule and the supplied retry rule left one passing alternative. This is a useful regression fixture for stateful changes.
- **Research context.** Unpublished notes on what Mirage can prove, change contracts and application history, plus the living-image experiment and index edits, remain in that checkout. I reviewed the verification note and change-contract materials. The living-image experiment was outside the rerun. There were no pending edits there under `specs/`.

## Reproduce the baseline

Run from the repository root with Cargo, Python 3, Java, the pinned Lean toolchain, Kani and a Z3 executable on PATH. This run used a temporary environment with `z3-solver==5.5.0.0`. The TLC driver downloads and checksum-checks its jar. The differential harness expects the Rust binary under `target/debug`.

```sh
cargo build --locked -p mirage-cli
cargo test --locked --workspace
bash specs/lean/check.sh
cargo kani -p mirage-ir --output-format terse
JAVA_TOOL_OPTIONS="-Xmx5g -XX:ActiveProcessorCount=4" bash specs/tla/check.sh
python3 specs/tla/validate_trace.py --self-test
python3 spikes/11-multitenant-rbac-gateway/test_spike11.py
# Expected to exit 1 on the audited revision
(cd specs/lean && lake env lean MirageCore/Soundness.lean)
```

### Reproduce the additional comparisons

```sh
m=target/debug/mirage
d=$(mktemp -d)
echo 'brick width() -> Int ensures result == 1 { str_len("é") }' > "$d/width.mir"
"$m" check "$d/width.mir" --z3
"$m" eval "$d/width.mir" width '[]'
echo 'enum Color { Red }' > "$d/schema"
compare_frames() {
    echo "$2" > "$d/old.mir"
    echo "$3" > "$d/new.mir"
    "$m" init "$d/$1" "$d/schema" "f=$d/old.mir"
    "$m" swap "$d/$1" f --file "$d/new.mir"
    "$m" diff-reality "$d/$1" --z3-frame
}
compare_frames list 'brick f(xs: List<Int>) -> List<Int> { list_push(xs, 1) }' 'brick f(xs: List<Int>) -> List<Int> { list_push(xs, 2) }'
compare_frames domain 'brick f(x: Int) -> Int requires x >= 0 { 1 }' 'brick f(x: Int) -> Int requires x < 0 { 2 }'
compare_frames narrowed 'brick f(x: Int) -> Int requires x >= 0 { x }' 'brick f(x: Int) -> Int requires x > 0 { x }'
```

Save the JSON example above as a temporary file and pass it to `target/debug/mirage spec-probe`. For the standalone trace comparison, run this after the TLC driver.

```sh
PYTHONPATH=specs/tla python3 - <<'PY'
from validate_trace import validate_entries
for remaining in ([2, 3], [], [3, 2], [1, 2, 3]):
    valid, log = validate_entries([
        dict(action="INIT", wal_seqs=[1, 2, 3]),
        dict(action="EXCISE", wal_seqs=remaining,
             details={"target_seq": 1, "dropped_seqs": [1]}),
    ])
    print(remaining, valid, [line for line in log.splitlines() if "Error:" in line])
PY
```
