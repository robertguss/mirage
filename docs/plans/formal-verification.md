# Formal verification implementation plan

The [audit](../audits/formal-verification.md) records the baseline at `13ccd03` on 12 December 2026. This page records the follow-up implementation and the remaining proof boundaries.

## Completed fixes

Run [the complete suite](../../specs/check.sh) from the repository root with Cargo, Python 3, Lean 4.36.0 via Lake, Kani, Java and Z3 on PATH. The TLC script checks the jar checksum. On this VM the run used the following Java limits.

```sh
JAVA_TOOL_OPTIONS="-Xmx5g -XX:ActiveProcessorCount=4" bash specs/check.sh
```

| Evidence | Result on the updated tree |
| --- | --- |
| [Rust workspace](../../crates/mirage-cli/tests/verification_regressions.rs) and [gateway](../../spikes/11-multitenant-rbac-gateway/test_spike11.py) | 86 tests and 7 gateway stages passed with Z3 5.5.0 and 4.15.4. |
| [Lean](../../specs/lean/check.sh) | Clean build. Checked 77 required declarations and the dependencies of 2,484 imported MirageCore theorems, including generated lemmas. 1,454 core comparisons and 1,402 decoded call executions agreed with Rust. All 115 contract checks passed on each Z3 version. |
| [TLA+](../../specs/tla/check.sh) | Six positive configurations and seventeen expected failures. Twenty independent trace mutations rejected. |
| Kani | Twelve codec harnesses and twenty runtime harnesses passed. All 55 cover properties were reached. The build warns of unsupported constructs outside the verified paths. |

### 1. Restore the same checkpoint everywhere — P0

[Live runtime](../../crates/mirage-world/src/organism.rs#L391) · [Persistent store](../../crates/mirage-world/src/cas.rs#L401) · [Rewind model](../../specs/tla/OrganismLifecycle.tla#L431)

- [x] Add the audit's two rewind scenarios to Rust integration tests. Compare the live slot hash, manifest, actual return value, in-memory state and persisted snapshot. Reopen a second time to verify durability. Keep the same-process case as a control.
- [x] Make the committed checkpoint authoritative across process boundaries. Restore both active brick maps and the business snapshot from the same revision when caches are missing. Prevent stale memory from overwriting restored data. Handle a failed store operation before publishing changes in memory.
- [x] Check failed commit, rewind without a checkpoint, and restart between commit and rewind. Confirm that Scars, revocations and spent budget survive. Record the live program identity separately from the manifest in test observations.

**Observed.** A separate three-process HTTP run served 2 with state 20 before restart, then 1 with state 10 after rewind and again after a second restart. The in-memory state and file agreed at each step. The daemon now prepares the restored program, dependencies and snapshot under the store lock. The three public runtime cache fields `prev_active_bricks`, `prev_all_active_bricks` and `prev_biz_snap` were removed. External Rust callers that accessed them must migrate. Opening a missing or invalid business snapshot returns an error. The tests cover clean restarts, rejected operations and missing checkpoint files. For interrupted operations, see [crash consistency](#crash-consistency-for-commit-and-rewind).

### 2. Align executable operations with SMT — P0

[SMT encoding](../../crates/mirage-z3/src/verify.rs#L568) · [Rust evaluator](../../crates/mirage-world/src/eval.rs#L476) · [Lean evaluator](../../specs/lean/MirageCore/Eval.lean#L79)

- [x] Preserve the UTF-8 byte semantics shared by the evaluators. Encode byte length exactly where supported. If the input domain or operation cannot be represented faithfully, return an explicit unsupported result for the affected claim. Cover concatenation, symbolic strings, `pii_len` and `untrusted_len` as well as `str_len`.
- [x] Match the Lean bounds error for reversed `sanitize_int_range` limits in Rust and add the matching SMT ordering obligation. Exercise below, inside and above the range, equal limits, reversed limits and dynamic bounds.
- [x] Add a three-way regression suite. Evaluate concrete inputs in both oracles and compare with the corresponding postcondition verdict. Keep expected errors per stage so that rejecting every input cannot pass.

**Observed.** The original 1,000 comparisons plus [19 targeted cases and 33 contract checks](../../specs/lean/diff_fuzz.py#L468) passed. Z3 now rejects 1 for the audited `é` example and proves 2. Each character in an SMT string represents one UTF-8 byte. The [domain constraint](../../crates/mirage-z3/src/utf8.smt2) restricts symbolic strings to valid encodings, and model decoding reconstructs the original string. Unused payloads of absent options and inactive result variants need no validity constraints. This keeps the Spike 11 frame query within the existing timeout.

## Expanded proof coverage

### 3. Frame equivalence and loose specifications

- [x] [Frame comparisons](../../crates/mirage-z3/src/frame_proof.rs) now mean symmetric equivalence. For different hashes with matching signatures, check precondition definedness, old-domain satisfiability, then the exclusive OR of both domains. Either narrowing or widening yields `DOMAIN_CHANGED`. An empty old domain yields `EMPTY_OLD_DOMAIN`. Before certifying equal output terms, check each version’s verifier obligations independently. Identical hashes retain their separate identity result.
- [x] Sequence length alone yields `UNSUPPORTED_OPAQUE` for changed list and byte outputs, including nested outputs. [CLI and MCP](../../crates/mirage-cli/src/commands.rs) replay proposed differences against the selected versions. Incomplete models, evaluation failures or unreproduced differences yield `UNCONFIRMED_WITNESS`. The lower-level SMT API returns solver witnesses before replay.
- [x] Ported the [loose-specification fix](../../crates/mirage-z3/src/loose_spec.rs), [two tests](../../crates/mirage-cli/tests/ring0_integration.rs) and [specification changes](../spec/ring0-spec.md) from the earlier checkout. Check for an empty domain first, then an admitted input with no output, then ambiguity. The audit example now reports `owed=true` as a conflicting input.
- [x] The [mutant auditor](../../crates/mirage-z3/src/rule_audit.rs) requires a failed verification obligation. A deterministic solver returning `unknown` makes both probing and rule auditing report `Z009_SOLVER_TIMEOUT` through the CLI and MCP.

**Boundary.** The proof still depends on supported SMT operations, modular callee contracts and loop abstractions. Full sequence contents, asymmetric backward compatibility and general loop equivalence remain open.

### 4. Require all Lean modules

- [x] [MirageCore](../../specs/lean/MirageCore.lean) imports the soundness results. [The audit](../../specs/lean/Audit.lean) checks required declarations and inspects all imported MirageCore theorems, including generated lemmas. The only permitted dependencies are `propext`, `Classical.choice` and `Quot.sound`. The [runner](../../specs/lean/check.sh) checks every source under the library directory against Lean’s actual imports.
- [x] An isolated build passed. Temporary negative fixtures each failed for the expected reason when a declaration was missing, a module was omitted, an axiom was introduced or a proof used a placeholder.

### 5. Prove the executable Lean checker’s guarantees

- [x] [Type safety](../../specs/lean/MirageCore/TypeSafety.lean) derives stack preservation and typed evaluation directly from successful checking. The induction covers 20 expression forms and 39 builtins. It handles [pattern exhaustiveness](../../specs/lean/MirageCore/MatchSafety.lean), [record order and spread](../../specs/lean/MirageCore/RecordSafety.lean), [loops and bindings](../../specs/lean/MirageCore/ControlSafety.lean) and parameter reversal.
- [x] [Two-run agreement](../../specs/lean/MirageCore/Noninterference.lean) derives public-output PII noninterference and sanitizer-free trusted-output CaMeL integrity from the checker. Both runs must succeed. Inputs must agree on all arguments classified low by the selected policy. The whole argument is classified using the existing depth-16 containment predicates. No independent typing derivation for the generated IR is required.

The schema must have distinct field names in each record. Type safety requires [well-typed inputs](../../specs/lean/MirageCore/Soundness.lean). The expression result holds for arbitrary checker and evaluator fuel. Brick evaluation uses 2,048 units. Overflow, division by zero, bounds, fuel and budget errors are allowed. Runtime type, missing-field and failed-match errors are excluded. Inspect the public results directly with `lake env lean Audit.lean` from `specs/lean` after building.

- [ ] Relate depth-limited classification to an independently specified schema depth bound. Specify intentional sanitizer behavior, error observability and timing separately.
- [ ] Prove whole-program budget conservation through branches, matches, loops and returns. Individual arithmetic operations are covered. The Lean results apply to the Lean core. Differential testing samples agreement with Rust.

### 6. Connect recovery to observed execution

[Recovery model](../../specs/tla/Recovery.tla) · [Shared rules](../../specs/tla/RecoveryRules.tla) · [Trace checker](../../specs/tla/validate_trace.py) · [Runtime observations](../../crates/mirage-world/src/organism.rs#L582)

- [x] The [TLC runner](../../specs/tla/check.sh) uses automatic worker selection for the six positive configurations and one worker for the seventeen negative controls. The runner checks the first reported invariant by name. With parallel workers, the Forget fault could report `CompleteOnOpen` before `LessonPrecedesRemoval`. All three admission controls reported their intended violations on five consecutive single-worker runs each. No invariant was removed.
- [x] TLC explored 15,804 distinct recovery states with three program identities, two business-state values, up to two commits, restarts and rewind. Fault configurations violate `LiveAgreement` for stale live code and `CheckpointRestored` for a stale overwrite even when memory and disk agree.
- [x] `bash specs/tla/check.sh --rust` checks same-process and reopened traces with 11 and 12 observations respectively. Another 12 observations cover excision, restart and repair. An 11-observation run covers dependencies across distinct state keys. Spike 11 checks 21 observations. The trace self-test first accepts its positive control, then rejects twenty mutations against named invariants.

| Observed event | Checked relation |
| --- | --- |
| Every observation | The loaded slot hashes equal the active manifest. Domain-separated hashes of live business state and the independently read snapshot agree. Checkpoint evidence matches the presence flag. |
| INIT and RESTART | Start each session at sequence 1 with an empty in-memory log. Restart retains the prior program, checkpoint, snapshot, candidate, approval, version and Sector 2 ledger. Other records advance the session sequence by one. |
| STAGE, FUZZ_PASS, ROLLBACK_DRAFT, ADMIT_SCAR | Check candidate and approval changes while preserving active code and business state. |
| COMMIT | Require prior approval. Save the previous program and snapshot, promote the candidate, retain approval, increment the version and clear the live log. |
| REWIND | Restore the saved pair, reset the candidate, consume the checkpoint, clear approval and the live log, and advance the version. Commit and rewind preserve Scars, revocations and spending. |
| SET_STATE, RESET_STATE, TX, EXCISE, REVOKE | Allow recorded business-state changes only on the first four. Check the budget and ledger constraints. Excision must drop exactly the independently derived dependency set, preserve survivor order and match the replayed state and Scar evidence. |

The runtime now maintains a private per-session observation counter. Construct it through `OrganismRuntime::open`. Trace write failures are surfaced to callers and can follow an already persisted action. Check the store before retrying. Use a fresh trace path when upgrading from traces that lack transaction dependency evidence, per-key state digests, replay case IDs or the session counter. The first observation establishes a baseline. A continuous trace assumes one writer and no out-of-band store changes. These checks do not prove interrupted-write atomicity, trace completeness across lost sessions, the dependency closure of every slot or refinement of every [lifecycle action](../../specs/tla/OrganismLifecycle.tla).

#### Crash consistency for commit and rewind

[Transaction and recovery](../../crates/mirage-world/src/checkpoint.rs) · [Process tests](../../crates/mirage-world/src/checkpoint/tests.rs) · [TLC model](../../specs/tla/CrashConsistency.tla)

A successful operation must survive a restart. After an interruption, reopening must yield either the complete prior revision or the complete new one. The revision includes the previous rewind target, candidate and approval metadata, business snapshot and lifecycle log. Scars, revocations and spent budget remain outside the rollback set.

1. The store holds the world lock and checks for an unfinished operation. Live commit and rewind load the target code and dependencies before changing disk or memory.
2. The store syncs a checksummed `checkpoint.undo` containing the exact prior manifest, both snapshot files when present and the byte length of `wal.jsonl`. Each atomic replacement syncs the file before rename and the directory afterward.
3. The store writes the snapshots and manifest, appends and syncs the lifecycle entry, unlinks the undo record and syncs the directory before returning success. The runtime installs its prepared program after publication.
4. If the undo record is present, recovery verifies its checksum and the newline at the saved log boundary before writing. It restores the files, truncates and syncs the log, then removes the record and syncs the directory. Interruption can repeat this procedure. An unverifiable record or missing log prefix blocks open. A lifecycle request that encounters `W012_RECOVERY` returns HTTP 503 and stops the daemon. Reopen and check the version before retrying an operation with an uncertain outcome.

| Interruption | Expected result on reopen |
| --- | --- |
| Before the undo record is removed | Original files and log prefix, including the prior rewind target or its absence |
| Between unlink and directory sync | A process exit retains the new revision. Power loss may expose either complete revision depending on whether the unlink persisted. |
| After the directory sync, including after a success response | New revision and exactly one matching lifecycle entry |
| During rollback | Repeat restoration until the original revision is complete |

- [x] TLC explored 178 distinct states for one offline first commit, replacement commit or rewind, including torn appends and repeated interruptions during recovery. Removing the undo record early and skipping the saved snapshot each violate `CheckpointAtomic`. Skipping truncation violates `LogMatchesCheckpoint`. A premature acknowledgement violates `AcknowledgedSurvives`. `PublicationOrder` also checks the allowed outcome on each side of publication.
- [x] Run `cargo test --locked -p mirage-world checkpoint::tests` for 28 single-interruption cases and 15 cases with a second exit during recovery. The test worker exits without unwinding. Torn appends are simulated by retaining seven bytes of the new entry. Each case reopens twice, checks loaded code, state, version, lifecycle log and ledger, then exercises the remaining rewind right. Additional tests cover invalid recovery data, an injected write error, a missing candidate brick and version exhaustion.

**Gateway timing.** One run exceeded the 1,000 µs in-memory rewind threshold at 1,038 µs. Five consecutive repeats passed at 52–64 µs with the same threshold. Their durable rewinds took 6.6–7.1 ms. These samples do not establish a latency guarantee.

**Limits.** This assumes one writer, a valid starting world, atomic same-directory rename and a filesystem that honors file and directory sync. TLC models power loss. Rust tests use process exits on a running filesystem. The checks do not cover media damage, arbitrary log-prefix corruption or concurrent out-of-band changes. The undo record temporarily duplicates the manifest and snapshots. Initialization, staging, fuzz approval and ordinary calls have no multi-file transaction. Scar admission and excision use the separate protocol below. A crash after publication can omit a diagnostic trace event. The trace checker still rejects an unexplained version change.

- [ ] Reconcile the abstract retained log with the daemon’s session-local log. The durable lifecycle log, call history in `runtime_wal.jsonl` and diagnostic trace have separate roles. Restart clears the in-memory excision history.

#### Causal excision and Scar admission

[Runtime](../../crates/mirage-world/src/organism.rs#L473) · [Store](../../crates/mirage-world/src/cas.rs#L337) · [Recovery](../../crates/mirage-world/src/checkpoint.rs) · [Admission model](../../specs/tla/Admission.tla) · [Regression](../../crates/mirage-cli/tests/verification_regressions.rs#L401)

**Decision.** Every successful excision must leave a durable regression case for its target and clear fuzz approval, including when the same case already exists. An operator selects the target. The runtime cannot infer a forbidden business outcome from a sequence number alone. With only `seq`, the Scar replays the recorded slot and resolved inputs under normal fuzz checks. A matching `forbidden_assertion` also blocks recurrence of that output predicate. See the [request format](../spec/ring0-spec.md#63-excision-and-scar-admission).

**Recovery order.** Under the world lock, the store prepares a checksummed `admission.redo` with the new Scar set, cleared manifest, optional replacement snapshot, lifecycle entry and log offset. A crash before the intent is durable may leave the original world. Once durable, recovery finishes the operation even if the caller received no response. Scars become durable first. Recovery then writes the manifest, appends only the missing suffix of the exact log entry, syncs the log, replaces the snapshot and removes the intent. Standalone admission skips snapshot replacement. Reopening rejects conflicting recovery records, bad checksums and unexpected log suffixes. Recovery never rolls back a published Scar. As with commit, assume one writer, atomic rename and working file and directory sync.

**Replay.** Each removed event taints its declared writes and any business key it actually wrote. Later reads, writes or state updates touching those keys propagate the dependency. Surviving recorded state effects apply in order to the session baseline, without calling external services or charging budget again. If the full log cannot reproduce current business state, or disk and live state disagree, excision returns `W013_EXCISE_STATE` before writing. This preserves untracked changes. A restart resets the in-memory history. The original call history stays intact for audit.

- [x] The [trace checker](../../specs/tla/validate_trace.py) computes forward dependencies from prior transaction observations. It reconstructs the expected state from per-key snapshot digests. TLC checks exact drop order, survivors, count, state, target Scar, approval, revocations and spending. Five new trace mutations test missing or excess drops, a wrong field digest, missing Scar and stale approval.
- [x] TLC explored 61 distinct admission states covering new and repeated cases, standalone admission, partial log append and repeated recovery. The three faulty configurations violate `LessonPrecedesRemoval`, `ApprovalCleared` and `SingleAppend`. `CompleteOnOpen` checks the recovered files as a unit.
- [x] [Rust tests](../../crates/mirage-world/src/checkpoint/tests.rs) exercise 17 interruption scenarios, including a torn log followed by repeated recovery exits. They check a transitive dependency, an independent survivor, unchanged budget and revocations, exactly one lifecycle entry, rejection of invalid recovery evidence and retention through rewind. A separate integration test rejects an unmatched assertion, reopens, blocks the original result and admits a repaired candidate after fuzzing.

**Limits.** The runtime relies on declared external dependencies and deterministic recorded effects. The checker cannot recover an omitted diagnostic event after a crash. The Scar retains resolved arguments, which can include business data. Deduplication uses the canonical replay event and any supplied predicate. The admission model abstracts each file write and represents the log by its prefix and suffix. Physical power loss and simultaneous writers remain outside the process tests.

#### Dependency completeness for managed state

[Runtime and proof](../../crates/mirage-world/src/organism/dependencies.rs) · [Request format](../spec/ring0-spec.md#64-state-inputs-and-dependency-reporting) · [Trace checker](../../specs/tla/validate_trace.py) · [Regression tests](../../crates/mirage-cli/tests/verification_regressions.rs#L458)

The runtime follows each state value it inserts into a slot argument, including the original `state_arg_index` shorthand. Each successful state write counts even if the value stays the same. A returned error can read state without writing it. Mirage combines these observed keys with the caller’s declared keys and reports omissions. It rejects an invalid binding before charging budget or changing state.

- [x] Kani checks the production forward scan against reachability in a directed graph for four events, eight possible keys represented by bit masks, every target index and unwind bound six. A cover assertion reaches a transitive dependency that skips an independent event. The proof abstracts string sets and argument resolution.
- [x] A separate Rust test compares the concrete string-key implementation against transitive closure for all 4,096 four-call histories from eight selected event profiles and all four targets. The 16,384 comparisons include failed writes and combinations of declared and observed keys.
- [x] For each transaction, the checker compares bound argument digests with the preceding snapshot and the result effect with the following snapshot. TLC checks the union of observed and declared dependencies, the exact inferred differences and snapshot agreement in `DependencyComplete`. Seven added mutations cover missing reads, writes or omission reports, a missing external declaration in the effective set, bad input or output digests and an unexplained state change.
- [x] The gateway omits both key lists on the target and two dependent calls. It must drop exactly events 2, 4, 5 and 6, preserve the independent tenant and retain forward-only spending and revocations. Runtime replay checks bound arguments against reconstructed state before publishing any excision. A same-value unlogged write also blocks excision across that gap.

**Boundary.** Mirage can establish the provenance of state inputs it resolves. A client can copy a value out, transform it and send it back as an ordinary argument. Its origin remains unknown unless the client declares that dependency. The trace checks assume truthful observations and cannot recover an omitted observation. The local Rust tests and Kani bounds above do not establish correctness for all possible programs or external services.

## Extend coverage

### 7. Verify more of production Rust — P1

[Codec entry points](../../crates/mirage-ir/src/codec.rs#L581) · [Evaluator](../../crates/mirage-world/src/eval.rs) · [Differential generator](../../specs/lean/diff_fuzz.py#L267)

- [x] The first five runtime harnesses exercise production helpers. [Range and budget](../../crates/mirage-world/src/eval.rs) checks cover all signed 64-bit operands. UTF-8 covers one arbitrary Unicode scalar with unwind 5. [Quota charging](../../crates/mirage-world/src/organism.rs) checks the result against a wider sum and rejects overflow at maximum quota. [Rewind](../../crates/mirage-world/src/cas.rs) checks the generic manifest transition with two symbolic byte-sized slot identities, optional approvals and checkpoint, one symbolic Scar token and any signed 64-bit version. It checks unchanged fields on failure. It excludes allocation, serialization, locking and filesystem operations.

#### Bounded expression round trips

[Codec proofs](../../crates/mirage-ir/src/codec/roundtrip.rs) · [Evaluator proofs](../../crates/mirage-world/src/eval.rs#L751) · [End-to-end Rust tests](../../crates/mirage-world/src/eval/roundtrip.rs)

The first direct Kani runs on heap-allocated recursive types and expressions exceeded a 100-second limit. The passing harnesses use fixed tuples for the tree shape and call the same binary and Boolean payload functions as the production codec. They use the runtime’s short-circuit function. The full enum dispatch, recursive allocation, type decoding and fuel counter are exercised separately by Rust tests.

| Kani harness | Property and bounds |
| --- | --- |
| `reverse_operation_tags` | Every binary, unary and built-in operation decodes from its own tag. This complements the existing check starting from arbitrary bytes. |
| `binary_tree_roundtrip` | A balanced depth-two tree with three independent binary operations and four Boolean leaves preserves all fields and re-encodes identically. Each of the two buffers has capacity 21 bytes. Unwind 22 covers byte comparison. This checks representation even for ill-typed operators. |
| `binary_tree_framing` | For the same fixed node headers, arbitrary operation and leaf bytes, a spare byte and lengths 0 through 22, acceptance requires exactly 21 bytes, operation tags 1 through 13 and leaf bytes 0 or 1. Uses a stack array. |
| `nested_logic_short_circuits` | Two independent AND/OR choices, three Boolean operands and a possible error on the last operand. Checks the truth table, error propagation and the number of right operands visited. |
| `serialized_logic_preserves_execution` | Three AND/OR nodes and four Boolean leaves. One symbolic byte selects a failing leaf or no failure. Before and after serialization, the result or failing index and the set of visited leaves agree. Covers failure, skipping a failing leaf and visiting all leaves. One 21-byte buffer, unwind 3. |
| `loop_range_matches_integer_span` | Every signed 64-bit start, end and fuel limit. Compares checked subtraction against a signed 128-bit span and both fuel caps. Covers a full-width rejected span and acceptance at the hard cap. |

Harnesses without a stated unwind use the default checks and have no input-dependent loops. Only the two harnesses that write bytes allocate buffers. No unwind or panic checks were disabled.

**Negative controls.** In a temporary source copy, swapping the encoder’s left and right children broke structural equality and execution preservation. Forcing the right operand of a false AND broke the visit count. Replacing the checked difference with wrapping subtraction and the old ordering test broke agreement with the 128-bit span. The unmodified harnesses satisfied all twelve new cover properties.

**Runtime fix.** The [fold evaluator](../../crates/mirage-world/src/eval.rs#L444) previously computed a signed difference that could overflow before checking fuel. Oversized spans now return `E008_FUEL_EXCEEDED` before evaluating the initializer or step. [Four additional Lean/Rust cases](../../specs/lean/diff_fuzz.py#L338) cover both directions between the signed extremes and one-step loops at each end.

**Full Rust path.** The debug and release tests enumerate all 1,024 balanced depth-two Boolean programs over AND, OR, equality and inequality. They check wire layout, structure, canonical re-encoding, truth-table results and fuel. Additional cases exercise overflow, skipped division by zero, bindings, conditionals, folds and a metered brick call with contracts and external labels. Source spans are discarded. The expression tests reject every strict prefix and an extra byte. [Codec tests](../../crates/mirage-ir/src/codec.rs#L800) check types at depths 2 through 33 and expressions at depths 128 and 129, including rejection one level beyond each limit.

#### Arithmetic, bindings and canonical data

[Arithmetic and execution proofs](../../crates/mirage-world/src/eval/scoped.rs) · [Brick and schema checks](../../crates/mirage-ir/src/codec/scoped.rs) · [Runtime integration test](../../crates/mirage-world/src/eval/roundtrip.rs#L247)

**What the proof executes.** A brick takes one integer argument, binds one integer literal and tests one Boolean literal. Its true branch adds or subtracts two variables. Its false branch reads one variable. Each of the three references independently chooses the local or the argument. The decoder must recover every field, including the optional spend limit. The result is compared with a separate calculation using 128-bit integers. The initial argument must remain the only binding after success or overflow. Starting at any unsigned 64-bit fuel count, the final count must saturate after seven visited nodes on the true branch or five on the false branch.

| Kani harness | Property and bounds |
| --- | --- |
| `add_sub_wide` | All signed 64-bit operand pairs. Compare values and overflow against signed 128-bit arithmetic. |
| `multiply_wide` | All signed 64-bit operand pairs. Check the signed 128-bit product and both directions of overflow. |
| `full_width_division_and_remainder` | All signed 64-bit pairs for division and remainder, checked against Rust operators using Z3. A zero divisor and the minimum integer paired with −1 have distinct errors. All other pairs succeed. |
| `division_and_remainder` | Signed 8-bit pairs plus the minimum signed 64-bit dividend. Verify reconstruction from quotient and remainder, remainder magnitude and sign, and both errors. |
| `scoped_execution_with_limit` and `scoped_execution_without_limit` | Arbitrary signed 64-bit argument, literal and present limit. The fixed brick has no requires or ensures clauses. Its two encodings use 61 and 53 bytes in a buffer of capacity 61. Two integer binding slots, unwind 4. A combined variable-length run exceeded 100 seconds, so both cases run separately. |
| `optional_field_bound` | Absent or arbitrary signed 64-bit endpoints and either integer or noninteger field type. Only ordered bounds on an integer field succeed. Buffer capacity 17, unwind 4. |
| `optional_payload_framing` | Arbitrary input of length 0 through 18 in a stack array. Check accepted tags, payloads, lengths and full consumption for a standalone spend limit or field bound. |
| `bounded_schema` | One record named R, one integer field named x and a present bound with arbitrary signed 64-bit endpoints. Check names, counts, type, range validity and full consumption. A 40-byte buffer, two decoded one-byte strings and unwind 4. |

**Proof boundary.** The fixed shapes use production payload readers and writers, arithmetic, binding scope, branch selection and fuel addition. The proof driver supplies the node order and charge sites. The production recursive dispatcher, full collection construction, hash and label handling are covered by tests. The spend limit is serialized metadata. The fuel check concerns metering and does not establish enforcement of a spend limit. The arithmetic and framing harnesses without explicit unwind limits use default checks. Two experiments checking full-width division and remainder values timed out after 95 seconds with a widened calculation and 85 seconds with an unsigned magnitude calculation. Those experiments provide no verdict. The subsequent [full-width checks](#full-width-division-and-remainder) use Rust operators and an independent Lean specification.

**Full Rust path.** The tests compare the fixed brick layout with the full codec across 64 combinations of references, branch, operation and limit presence. They reject every strict prefix and a trailing byte. A separate test encodes and decodes 800 labeled bricks covering five operations, five local values and 32 combinations of references, branch and limit presence. Five argument values and two initial fuel levels produce 8,000 evaluations. Each checks the independent expected result or error, restored environment and fuel. Schema tests check absent and present bounds, enum and record ordering, canonical re-encoding and malformed inputs.

**Negative controls.** At revision `7cde719`, the nine new harnesses reached all 23 cover properties. In a temporary copy, reversing the variable lookup order caused the serialized execution proof to fail. Rejecting equal field endpoints caused the schema proof to fail. The Rust regression also reproduced silent replacement of a duplicate record before the decoder fix.

**Compatibility.** The [schema decoder](../../crates/mirage-ir/src/codec.rs#L667) formerly accepted duplicate record names and silently kept the last definition. It now returns `C010_CODEC_DECODE` for duplicate or unsorted names within the enum or record table and conflicting bounds on repeated fields. The encoder already emits each table in strict name order. The wire format is unchanged. This check leaves field and variant order intact and does not enforce all the source language’s well-formedness conditions.

#### Nested calls, contracts and fuel

[Evaluator](../../crates/mirage-world/src/eval.rs#L246) · [Kani checks](../../crates/mirage-world/src/eval/calls.rs) · [Source and world tests](../../crates/mirage-cli/tests/call_verification.rs) · [Runtime contract](../spec/ring0-spec.md#65-nested-calls-and-metering)

**Observed bug.** A slot calling an intermediate brick that called a leaf requiring a nonnegative argument returned −10 for −1. Only the outer contract ran. A second example failed at runtime after the fix but still passed world fuzzing. The fuzzer now checks nested calls while retaining its separate treatment of the entry contract. An ordinary false entry precondition filters the input. An error evaluating a clause now reports its own code instead of dropping the input or reporting a generic postcondition failure. The regression verifies rejection before charging the world budget, logging an event or changing stored state, including after reopening the world.

**Production checks.** Kani uses integer environments and symbolic clause outcomes. The three harnesses below use unwind 4 and reach all ten cover properties. They exercise production control flow after argument evaluation and callee resolution.

| Harness | Inputs and result |
| --- | --- |
| `nested_scope_restoration` | An argument, two new bindings and a choice of any of the three valid indices. Lookup selects the newest binding first. Both scopes restore the previous environment on success and failure. |
| `nested_call_fuel_and_isolation` | Three single-argument frames with any signed 64-bit values. Both checked entry modes enforce callee contracts. Arbitrary unsigned 64-bit initial, prefix, child and suffix costs agree with a 128-bit sum capped at the unsigned 64-bit maximum. A failed child contributes its cost and skips the suffix. |
| `contract_order_and_result_binding` | Two preconditions, a body and two postconditions. Independent truth and failure bits determine the first stopping point. Only postconditions see the result at index zero. Clause charges do not affect body fuel. The result binding is removed even on a failed postcondition. |

[Lean fuel theorem](../../specs/lean/MirageCore/CallFuel.lean). For every finite trace of work, sequencing and nested calls, starting a fresh meter for each call and adding the child cost on return gives the same status and count as summing executed work without bounds and capping once. The proof includes early failure. This is an abstract accounting model. The [Rust regression](../../crates/mirage-world/src/eval/roundtrip.rs#L258) checks actual charge sites across three frames, including an initial count near saturation. The integration tests also compile repeated shadowing, run 201 inputs and check skipped branches and calls inside clauses.

**Boundary.** The proof assumes a finite execution trace. The [decoded call checks](#decoded-calls-and-execution-traces) now construct traces for a subset of programs and compare them with Rust. The slot API still returns an error without a fuel total on failure. The internal counter includes the work performed. Body fuel, world budget and static spend limits are separate quantities.

#### Full-width division and remainder

- [x] [Lean](../../specs/lean/MirageCore/Division.lean) proves both error cases and agreement with signed 64-bit division and remainder on all other inputs. The successful pair is characterized by dividend reconstruction, remainder sign and strict magnitude bounds. Lean also proves the sign-adjusted magnitude formula used by the [SMT encoding](../../crates/mirage-z3/src/verify.rs#L13).
- [x] [Kani](../../crates/mirage-world/src/eval/scoped.rs#L35) uses Z3 for this harness. It checks both operations for every signed 64-bit pair against Rust’s division and remainder operators where defined, including exact error classification elsewhere. A separate reconstruction harness checks smaller operands independently.
- [x] [Differential checks](../../specs/lean/diff_fuzz.py#L511) compare both operations on 14 input pairs. The 28 new cases include mixed signs, extreme operands and both errors. Z3 must accept correct results, reject contradictory postconditions and report the expected arithmetic failures. Both Z3 versions passed all 52 additional queries.
- [x] Negative controls in a temporary copy reversed lookup order, dropped child fuel, skipped postconditions and replaced remainder with division. The corresponding four Kani harnesses failed.

**Boundary.** Lean proves the mathematical property and Kani checks the Rust implementation against language primitives. The Lean formula mirrors the SMT definitions by hand. The differential checks exercise the generated queries. There is no machine-checked translation between those systems. Independent full-width Kani comparisons using widened and unsigned magnitude calculations still timed out, even with the Z3 backend.

#### Decoded calls and execution traces

[Lean semantics and proofs](../../specs/lean/MirageCore/Calls.lean) · [Rust cases](../../crates/mirage-world/src/eval/call_cases.rs) · [Comparison](../../specs/lean/CheckCalls.lean) · [Production dispatch](../../crates/mirage-world/src/eval.rs#L370) · [Kani](../../crates/mirage-world/src/eval/calls.rs)

- [x] **Lean.** Each modeled evaluation returns a result and a trace whose success flag agrees with it. `meter_agrees` applies the saturation theorem at any initial count. `arguments_stop` makes the suffix after a failing argument irrelevant. `argument_failure` preserves the argument error and trace through dispatch. After successful arguments, `missing_callee` adds zero body cost and `resolved_callee` adds precisely the invoked body's cost, including failures. The call expression itself costs one unit before dispatch. Preconditions and postconditions can fail without adding fuel.
- [x] **Kani.** `argument_order_and_resolution` exercises the [shared call helper](../../crates/mirage-world/src/eval.rs#L231) with three symbolic integer arguments, independent failure bits and two possible successful resolutions. A step counter detects skipped, reordered or extra operations. `mixed_call_bindings` checks a Boolean and an integer in a child frame, a shadowing Boolean and the caller's restored integer. Both harnesses use unwind 4 and reach all eight cover properties. The resolver is symbolic. The mixed harness borrows scalar Rust values and omits destruction. The owned recursive value experiment exceeded 100 seconds. In temporary Rust copies, the two harnesses caught reversed argument evaluation and reversed binding lookup respectively.
- [x] **Rust and Lean.** The Rust test compiles source, encodes and decodes the bricks with their label sidecars, runs the checked evaluator and exports its decoded expressions and observed outcomes. Lean independently executes those expressions, using the core evaluator for variables, binary operations and builtin primitives. The runner compares the exact value or first error and the body fuel, including failed calls. It rejects unsupported syntax, an empty corpus and model depth exhaustion.

| Program group | Executions | What distinguishes the cases |
| --- | ---: | --- |
| Ordered, different label, wrong arity, missing | 80 | Two nested argument calls can fail independently. Relinking keeps the original label while the hash selects reversed subtraction or a single-argument brick. Removing the target tests a missing hash. |
| Mixed bindings | 54 | Integers, Booleans and strings, including a Unicode tag, shadowing, short-circuit logic, conditional calls, preconditions and result-dependent postconditions. |
| Fold | 88 | Zero-argument initializer, zero through eight iterations, invalid ranges, repeated child calls and errors in a later iteration. |
| Nested results and matching | 32 | Return `Ok(Some(n))`, `Ok(None)` or `Err("offline")` directly, then match the same values in another entry point. Check shadowing, restoration after a match and skipped failures in unselected arms. |
| Enum matching | 6 | Three checked executions and three with an arm removed from the IR after checking. The test recalculates the hash and round-trips the altered brick through the codec. Two executions reach the missing arm. |
| Calls inside clauses | 24 | Both clauses can call a helper that calls a second brick with its own contract. Check short-circuiting, nested failures, division by zero and result binding. Rust independently checks zero or three units of body fuel on each input. |
| Nested records and unary operators | 28 | Return a packet containing a detail record and an optional second detail, then project through both levels. Check Boolean negation, signed negation, minimum integer overflow and failures inside field expressions. |
| Field order and invalid projections | 27 | Evaluate the same two fields with a valid projection, an unknown field and a non-record base. The latter two variants modify the checked IR before encoding and decoding. |
| Strings and data labels | 84 | Twelve string pairs across seven programs, including an argument supplied by another brick. Compare UTF-8 lengths, concatenation, equality, substring and prefix or suffix tests, sanitizing, trusted values, PII equality and redaction. |
| Integer bounds | 70 | Seven signed values and five intervals, including both extrema, singleton and reversed intervals. Check min, max, clamp and range sanitizing. |
| Calls in builtin arguments | 18 | Divide, negate and increment in order as arguments to a clamp. Earlier errors mask later errors. |
| Lists and options | 127 | Empty construction and length, push, contains, direct and optional indexing, presence and eager fallback evaluation. Three list lengths and seven indices include both signed extrema. |
| Budgets | 24 | Compare remaining and closing balances after spending across four initial balances and six costs, including negative costs and overspending. |
| Byte arguments and results | 108 | Six sequences including empty input, NUL, two invalid UTF-8 bytes and an emoji. Check identity, plain and labeled length, all pairs for equality and eight indices through a nested call. |
| Raw byte literal | 258 | Replace a checked literal with all 256 byte values, recompute its hash and pass it through the canonical codec. Read indices −1 through 256 and check each result independently. |
| Integer and string keys | 374 | 187 executions per key type. Empty construction, length and ordered keys, membership, lookup, eager fallback, insertion, replacement and keys after a write. Include empty and Unicode keys and exercise both hits and misses. |

All 1,098 values and 304 errors matched. The `CALL_OUTCOMES` report separates successful result shapes, including eight `Err(Str)` values, from evaluator errors. The latter comprised 98 divisions by zero, 86 bounds errors, 41 overflows, 16 loop limit failures, 13 budget failures, 12 missing callees, 12 arity failures, nine runtime type errors, seven rejected preconditions, four missing fields, four rejected postconditions and two missing match arms. For `delta(divide(0), increment(i64::MAX))` with a missing target, both evaluators stopped at division by zero after six units. In temporary copies, the comparison rejected independent changes to fuel, output, target hash, argument order, postconditions and fold cap.

#### Agreement between the Lean evaluators

[Agreement proofs](../../specs/lean/MirageCore/CallAgreement.lean) · [Core evaluation](../../specs/lean/MirageCore/Eval.lean) · [Call evaluation and cost](../../specs/lean/MirageCore/Calls.lean) · [Required declarations](../../specs/lean/Audit.lean)

- [x] `eval_agrees` proves equal values or error codes for any environment and brick table when the two syntax trees satisfy `Shared`. This relation preserves operators, binders and ordered match arms. Its depth index must cover every syntax path, including unselected branches. The induction handles arbitrary fold iterations and arm lists, including a failed match. The theorem compares results. The core evaluator has no additive fuel meter.
- [x] [`embed`](../../specs/lean/MirageCore/Embed.lean) translates every Lean core `IrExpr` to a call-model term and constructs the `Shared` proof for any depth at least the computed height. `embed_agrees` therefore needs only a depth bound. The height counts one level per node and takes the maximum across siblings. The audit checks a nested match, projection, record and clamp at depth five and observes depth exhaustion at four.
- [x] `embed_entry_agrees` applies the translation to a brick body. `entry_agrees` specializes the result to the core brick runner at depth 2,048 and a matching-arity entry with empty contracts. Both evaluators reverse the argument list before evaluating the body.
- [x] `invoke_success` proves that a successful invocation returns exactly its body's value. Even when clauses call other bricks, `invoke_typed`, `invoke_pii_noninterference` and `invoke_camel_integrity` transfer the [core type](../../specs/lean/MirageCore/TypeSafety.lean#L133) and [two-run](../../specs/lean/MirageCore/Noninterference.lean#L124) guarantees to successful invocations with a checked, shared body at depth 2,048. The type result requires typed arguments. The two-run results require two successes, the corresponding input agreement and output conditions, and the CaMeL theorem retains the restriction on sanitizers.
- [x] `clauses_free` and `invoke_cost` prove that evaluating clauses contributes zero body fuel even when a clause calls another brick. An arity or precondition failure consumes zero. Once the body starts, its executed work counts even if it or a postcondition fails. In the nested clause fixture, division by zero in the precondition costs zero at input 0 and the same error in the postcondition costs three at input 2.

| Feature | Lean agreement proof | Decoded Rust comparison |
| --- | --- | --- |
| Integer, Boolean, string and enum literals, variables, binary operators, lets and branches | All related terms, including short-circuit logic | Selected inputs and branches |
| Options, results and matches | Both constructors of each type and all five pattern forms | Nested returned values, shadowing, enum branches and a missing arm |
| Folds | Initializer, range limit, iteration and accumulator bindings | Repeated calls and invalid spans |
| Calls and contracts | Dispatch and cost theorems, plus [type safety for acyclic calls](#type-safety-for-acyclic-calls) in a separate Lean checker. | Hash resolution, error order, preconditions, postconditions and exact body fuel |
| Unary operators | Negation and Boolean complement | Signed minimum, successful negation and Boolean fields |
| Record construction and access | Ordered fields, arbitrary nested expressions, projections and errors | Nested calls, options, record names, first error and exact costs |
| Builtins | All 39 Lean operators, arbitrary argument lists and first errors | Each operator occurs on a successful path. Tests compare values, first errors and fuel. |
| Other map key types and field bounds | Outside the shared fragment | Outside this comparison |

**Negative controls.** In temporary copies, Lean rejected wrapping a value in `Ok` in place of `Some`, omitting the payload binding, charging for clauses and replacing the body value with zero after a successful postcondition. The decoded comparison independently rejected six changes to a nested result, a binder index, an enum pattern, a precondition, a postcondition and a failed call's fuel.

**Boundary.** The 1,402 executions use scalar, byte sequence, scalar-list, map and budget entry arguments, a hand-written translation of decoded Rust IR, supplied hashes and a Lean recursion limit of 128. The runner rejects depth exhaustion. The proof does not verify this translation, the Rust dispatcher or hash computation. The two-run guarantees require a body without calls. The separate type theorem below allows calls inside the body. They do not establish that two runs both succeed, fail identically or consume equal fuel. Contract rejection can depend on inputs. Cyclic call graphs remain outside these checks.

#### Type safety for acyclic calls

- [x] The [Lean checker](../../specs/lean/MirageCore/CallSafety.lean#L314) checks declarations in dependency order. Calls can appear in arguments, typed lets, branches, folds, preconditions and postconditions. Each core block goes through `checkExpr`. The checker requires the exact parameter types, argument count and result type. It rejects duplicate keys, forward references and cycles, even in unselected branches.
- [x] [`checkProgram_safe`](../../specs/lean/MirageCore/CallSafety.lean#L366) proves that **every input declaration** resolves in the final table with its original parameter and return types. Given distinct field names in each record schema, typed inputs and at least the computed depth, invocation returns a value of the declared type, a core trap (overflow, division by zero, loop limit, bounds or budget) or a contract rejection. This excludes missing callees, arity errors, runtime type errors, missing fields, failed matches and model depth exhaustion. The depth bound takes the maximum across siblings and includes callee bodies and clauses. Body fuel remains a separate count.
- [x] [`iterations_safe`](../../specs/lean/MirageCore/CallSafety.lean#L111) proves that every successful step preserves the accumulator type. Iterations reuse the same call depth. Calls can supply either range bound, the initializer or the step. The checker rejects invalid static caps and accumulator types flagged by `containsBudget`.
- [x] The [audit](../../specs/lean/Audit.lean#L110) checks that two nested increments return 42 at depth four and exhaust the model at three. Fourteen negative cases cover duplicate keys, unresolved references, too many or too few arguments, wrong argument and result types, non-Boolean clauses, invalid loop caps and an ill-typed step.
- [x] The [comparison](../../specs/lean/CheckCalls.lean#L155) independently rebuilds three Rust fixtures through the checker. All 20 ordered argument runs, 24 nested contract runs and 88 fold runs matched Rust at the computed depth, including first errors and body fuel. These 132 runs are a subset of the 1,402 decoded cases. Temporary changes to subtraction order, a postcondition and the order of step arguments broke the comparison. Omitting the callee depth broke the Lean proof.

**Boundary.** This is a type-only composition checker for Lean. It accepts calls at the positions above. Other operators and matches can appear inside a core block, which contains no calls. The three fixtures use symbolic keys and hand-written source expressions. Cross-call privacy, trust and linear budget use, Rust compilation and hash computation remain outside the proof.

#### Record order and input decoding

[Lean agreement](../../specs/lean/MirageCore/CallAgreement.lean#L111) · [Metering](../../specs/lean/MirageCore/Calls.lean#L299) · [Rust cases](../../crates/mirage-world/src/eval/call_cases.rs#L306) · [Core input reader](../../specs/lean/Main.lean#L121) · [Source regressions](../../specs/lean/diff_fuzz.py#L673)

- [x] **Expression order.** The [Rust checker](../../crates/mirage-lang/src/checker.rs#L614) emits record fields in declaration order. The decoded comparison preserves this order using an array. For `record Pair { z: Int, a: Int }`, the literal `Pair { a: -x, z: 12 / y }` evaluates `z` first. With the minimum signed integer and zero, both evaluators stop at division by zero after eight fuel units. With a nonzero divisor the unused field can still overflow after ten units. A missing projection reports `E004_FIELD` only after its base succeeds.
- [x] **Lean proofs.** `SharedFields` relates field names and bodies in order. The agreement theorem now includes nested records and both unary operators. `fields_stop` proves that the suffix after a failing field changes neither result nor trace. `fields_complete` preserves the sequence of names and sums field costs on success. `record_cost`, `unary_cost` and `field_access_cost` each account for one additional node, including on failure.
- [x] **Input correction.** The Lean source oracle previously compared record arguments in transport order. Reordering equal fields or supplying an extra field changed equality to false. A missing field could also return false instead of a decoding error. The reader now uses the declared schema recursively after checking. It ignores extras and reports `E002_JSON_DECODE` for missing or mistyped fields, matching [Rust](../../crates/mirage-world/src/eval.rs#L137). Sixteen fixed cases check expected values, failure stages and codes independently of the comparison. They include an option containing a record and a checker failure with an incomplete input. Replaying these cases against the earlier reader at `f8737fd` produced six mismatches. All sixteen pass with the updated reader.
- [x] **Negative controls.** In temporary copies, Lean rejected reversing field evaluation, skipping unary operations and charging twice for a projection. The decoded comparison rejected changes to a record name, field name, field order, projection and fuel. It also rejected a duplicate field before evaluation.

**Boundary.** Both source checkers reject duplicate fields. For unchecked duplicate keys the Rust map keeps the last value while Lean lookup finds the first. The decoded comparison excludes such records explicitly. Record outputs include their names and all nested values. The proof covers the Lean evaluators. Schema-based input decoding and Rust agreement have executable regression coverage.

#### Builtin agreement and fuel

[Lean evaluator](../../specs/lean/MirageCore/Calls.lean) · [Builtin names](../../specs/lean/MirageCore/BuiltinNames.lean) · [Decoded fixtures](../../crates/mirage-world/src/eval/call_cases/builtins.rs) · [Rust evaluator](../../crates/mirage-world/src/eval.rs#L457)

- [x] **Agreement.** Both Lean evaluators use the same primitive implementation. The proof covers the order and results of argument evaluation, including the first error. The two Lean runners share a table of wire names. Lean proves that each name and operator occurs once. The runner compares the name table with every Rust builtin tag that decodes across all 256 byte values. Added, repeated and omitted names each failed comparison. The decoded runner requires a successful entry for every builtin and counts only unconditional positions in builtin arguments, lets and record fields.
- [x] **Metering.** `builtin_argument_failure` preserves the first error and charges one unit plus the visited arguments. `builtin_cost` adds work only for successful list and map operations. For lists, empty, length, get and optional get add one unit. Push and contains add one plus the original length, including an early match. A failed direct get costs three units in the fixture and an out-of-range optional get costs four.
- [x] **Independent expectations.** Rust checks the fuel and error code of all 323 new runs and computes expected concatenated byte lengths directly from inputs. Cases include an embedded NUL, a multibyte emoji and composed and decomposed accents. For the nested clamp, failure in the first, second or third argument costs 6, 10 or 15 units respectively. An invalid interval also costs 15. The option fallback divides by zero at index zero even when the lookup found a value.
- [x] **Negative controls.** Lean rejected both a translation that swapped binary operands and an extra charge on primitive failure. Temporary changes to a UTF-8 byte count, argument order, failed lookup fuel and budget error each failed comparison. The coverage check flagged `list_empty` and `list_len` when their program was removed, when the body moved to an untaken branch and when the entry failed after both operations.

**Boundary.** The translation proof starts from Lean IR. The Rust codec, wire names and primitive implementations have sampled comparisons. The agreement theorem covers all 39 operators with the type restrictions below.

#### Byte operations

[Lean proofs](../../specs/lean/MirageCore/ByteOps.lean) · [Decoded tests](../../crates/mirage-world/src/eval/call_cases/bytes.rs) · [Source cases](../../specs/lean/diff_fuzz.py#L554) · [Z3 indexing](../../crates/mirage-z3/src/verify.rs#L691)

- [x] **Lean.** Bytes are lists of unsigned octets. Length counts octets and equality compares the entire sequence. For any integer index, `bytes_get_bounds` characterizes exactly when indexing returns `E009_BOUNDS`. Valid indices return the selected octet as an integer in [0, 255]. The checker, type safety, two-run and evaluator agreement proofs include byte literals and the three byte operations. The labeled length and PII equality rules also accept bytes.
- [x] **Executable comparisons.** The source path uses UTF-8 for literals and JSON strings. The decoded path uses tagged numeric arrays so arbitrary binary values survive round trips. There are 82 fixed source cases, 19 source cases with contracts and 366 decoded cases. Mutating an unsigned result, a returned sequence, equality or failed-index fuel broke comparison. The reader also rejected a byte value of 256.
- [x] **Z3.** Both versions passed 30 new checks on four byte literals. Correct lengths and unsigned result ranges hold. Contradictory postconditions and both negative and past-end indices produce the expected failures. The solver abstracts an element as an integer in [0, 255]. It does not prove a specific element value.

#### Map keys and return privacy

[Map proofs](../../specs/lean/MirageCore/MapOps.lean) · [Key proofs](../../specs/lean/MirageCore/MapKeys.lean) · [Evaluator theorems](../../specs/lean/MirageCore/Theorems.lean#L593) · [Source comparisons](../../specs/lean/diff_fuzz.py#L594) · [Decoded cases](../../crates/mirage-world/src/eval/call_cases/maps.rs)

- [x] **Lean.** A well-typed map has keys of a single declared kind, strictly ordered by their stored text, and values of its declared type. The checker and both evaluators cover empty construction, length, keys, membership, optional lookup, insertion and lookup with a default. Insertion preserves order, changes the selected value and leaves every other lookup unchanged. Size increases by one only for a fresh key. Three theorems apply those laws directly to `evalBuiltin`.
- [x] **Rust and Lean.** The 286 source cases include nested maps, duplicate inputs, composed and decomposed accents, missing keys, failing fallback expressions and data labels. In the 374 decoded cases, empty construction and length add one unit, membership and both lookups add two, and insertion and key enumeration add the input size plus one. A failing fallback stops before the lookup charge even on a hit. The runner rejected changed key order, a wrong replacement value, incorrect fuel after replacement, a fabricated hit and a skipped fallback error.
- [x] **Return privacy.** Before the fix, Rust accepted `map_len(m)` as a public integer for `m: Map<Str, Pii<Int>>`. The [Rust checker](../../crates/mirage-lang/src/checker.rs#L1394) now enforces Lean's return rule after type assignment for every brick. A PII-derived result whose declared return type contains no PII is rejected with `S003_PII_LEAK`. [Regression cases](../../crates/mirage-cli/tests/wave1b_core.rs#L399) cover direct and indirect returns, an explicitly private result, an ordinary map and an unused private intermediate.
- [x] **Key enumeration.** The [Rust evaluator](../../crates/mirage-world/src/eval.rs#L574) now returns `List<Int>` for `Map<Int, V>` and `List<Str>` for `Map<Str, V>`. Both use the existing text order. Keys `2`, `-2`, `10`, `-10` and `0` enumerate as `[-10, -2, 0, 10, 2]` for integer maps and `["-10", "-2", "0", "10", "2"]` for string maps. The [regression](../../crates/mirage-cli/tests/wave1b_core.rs#L415) that previously failed with `E001_RUNTIME_TYPE` now adds one to the enumerated key 42 and returns 43.
- [x] **JSON compatibility.** Map objects keep their string field names. The [decoder](../../crates/mirage-world/src/eval.rs#L96) requires integer keys to be canonical signed 64-bit decimal strings. Alternate spellings such as `"01"`, `"+1"` and `"-0"`, whitespace and out-of-range keys now produce `E002_JSON_DECODE`. This change prevents enumeration from producing a key that cannot retrieve its value. These same strings remain valid in string maps. [Tests](../../crates/mirage-cli/tests/wave1b_core.rs#L443) exercise both limits and both key types.
- [x] **Key proofs.** `map_keys_typed_order` proves that enumeration preserves the declared kind and exact stored order. `map_keys_lookup` proves that every emitted key yields a successful lookup on the same map. `decode_int_key` proves that every accepted integer key fits the signed range and converts back to the original text. The decoded comparison rejected numeric reordering, integer keys returned as strings, altered replacement keys, incorrect fuel, reversed string order and a noncanonical integer key.

**Boundary.** The Lean proofs cover `Int` and `Str` keys. Input decoding is checked against Rust by examples. The proofs do not verify Rust's decimal parser, tree implementation or canonical codec.

#### Remaining verification work

- [ ] **Kani.** Extend the fixed layouts to variable tree shapes and owned mixed values. Connect the proofs to full type and expression dispatch, multiple records, contracts, hash checks and label restoration.
- [x] **Evaluator.** Proved [type safety for acyclic calls](#type-safety-for-acyclic-calls), including nested arguments and contracts.
- [ ] **Matches.** Allow calls in match scrutinees and arms. Prove that payload bindings have the expected types and replay the option, result and enum fixtures at the computed depth.
- [ ] **Correspondence.** Extend the feature matrix to resource limits. Add nested structured entry arguments to the decoded call suite, boundary depths and multiple deterministic seeds. Save minimized discrepancies with the seed and both oracle outputs.

**Done when** each new property has a named passing harness or an explicit open limitation, and the differential report lists observed constructor and error coverage. Keep counts of proofs, bounded checks and sampled programs separate.

### 8. Keep verification reproducible — start now, maintain throughout

- [x] Added the [repository command](../../specs/check.sh).
- [x] Isolated each [trace validator](../../specs/tla/validate_trace.py#L266) JVM's temporary files in the directory of its trace. During overlapping gateway runs, one TLC process reported that `Integers.tla` had disappeared. After isolation, the trace self-test and the gateway ran concurrently and both rejected all 20 trace mutations.
- [ ] Add CI jobs for the [baseline commands](../audits/formal-verification.md#reproduce-the-baseline). Build the Rust oracle before differential testing, provision the checksum-pinned TLC jar before Spike 11, and report unavailable tools as missing evidence. Record the commit, tool versions, configurations, bounds, seeds and results.
- [ ] Link each roadmap claim to a concrete check and its assumptions. Reconcile the Ring 0 migration and auditing commands with the CLI. Keep the previous change-contract experiment as a candidate history-based fixture. Defer claims about general inductive loop equivalence until there is an actual induction check.

**Decisions to record before expanding the claims.** Choose whether recovery may serve an older version that fails a known Scar and whether a separate backward-compatibility mode is needed. The current frame verdict requires symmetric equivalence.
