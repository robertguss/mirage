# What can Mirage prove about a changing application?

*Source reading, 12 December 2026, Mirage `b35213e`. Companion to [Building is thinking](building-is-thinking.md). Run counts below come from the [Wave 1B and Wave 2 ledger](../ROADMAP.md#L28-L42). This reading did not rerun TLC, Lean, the differential checks, or Spike 11.*

The most revealing change in this pull is one where **the program stays exactly the same**. A candidate passes verification. Before it ships, Mirage admits a new failure case. The recorded pass loses its authority to release that candidate. Something the application learned has changed what an agent may do next.

## Follow one decision through the system

1. In [`FuzzCandidate`](../../specs/tla/OrganismLifecycle.tla#L264-L280), the TLA+ model checks the candidate against committed and draft Scars. It records the program and the committed Scars covered by the pass.
2. [`AdmitLiveScar`](../../specs/tla/OrganismLifecycle.tla#L343-L365) adds an eligible case and clears the pass. [`CommitCandidate`](../../specs/tla/OrganismLifecycle.tla#L281-L306) requires the checked program to match and the checked set to cover every current committed Scar. A [negative control](../../specs/tla/OrganismBadStaleScarFuzz.cfg) deliberately changes the model so TLC should find a violation of `NoScarViolatingCommit`.
3. The [Rust store](../../crates/mirage-world/src/cas.rs#L299-L373) invalidates the pass when it appends a new Scar. When recording a pass and again at commit, it compares candidate hashes and the sorted Scar IDs with the evidence under a lock. A new case arriving *during* a check matters too.
4. In the [integration scenario](../../crates/mirage-cli/tests/wave1b_core.rs#L219-L271), the stale commit must return `W004_UNVERIFIED_COMMIT`. A fresh check exposes the failing case, a replacement passes, and the Scar count must still be one after rewind.

The old result answered a precise question about what was known then. A new agent needs to see when that question has changed. This mechanism concretely supports one kind of memory. It says nothing yet about how to recognize a change in user intent.

## What “previously working” means

The model separates reversible business state from facts that must survive recovery. [`Rewind`](../../specs/tla/OrganismLifecycle.tla#L431-L456) restores a previous program and business snapshot. It keeps committed Scars, revocations, and spent budget. [`Excise`](../../specs/tla/OrganismLifecycle.tla#L457-L491) removes one event and its modeled dependents and recomputes the business state using the surviving events. A rollback cannot make an already observed external action disappear.

There is a subtlety in the request to roll back to a working version. Consider this reading of the model’s [program definitions](../../specs/tla/OrganismLifecycle.tla#L47-L64) and [initial state](../../specs/tla/OrganismLifecycle.tla#L178-L205).

- The first program, `P0`, is running. Mirage learns case `S1`, which `P0` fails.
- A replacement, `P2`, passes the known cases and becomes active.
- Rewind can restore `P0` while retaining `S1`.

This example follows from reading the action definitions. [`NoScarViolatingCommit`](../../specs/tla/OrganismLifecycle.tla#L589-L608) concerns the commit decision. A rewind is a separate transition. The [Rust store’s rewind](../../crates/mirage-world/src/cas.rs#L386-L408) likewise restores previous hashes and clears candidate approval. The [running service](../../crates/mirage-world/src/organism.rs#L352-L410) distinguishes restoring in-memory state from the durable operation.

**Remembering a failure and choosing a recovery target that avoids it are distinct guarantees.** If the latest release is down and the last available release has a known defect, what may Mirage safely keep serving? This is a product and operations question. The model makes it possible to ask precisely.

## How far the TLA+ results reach

The [main configuration](../../specs/tla/OrganismLifecycle.cfg) uses two keys, one credential, a log of at most two entries, and at most one of each bounded lifecycle action such as commit or rewind. The [transitive configuration](../../specs/tla/OrganismTransitiveExcise.cfg) uses three keys and up to three entries, with commits and rewinds disabled. The [driver](../../specs/tla/check.sh) runs three positive configurations and requires eight altered models to fail on specific invariants. The roadmap reports about 2.2 million distinct states examined. These checks give evidence about the specified finite worlds. Each negative control establishes sensitivity to its particular modeled mistake.

[Progress](../../specs/tla/OrganismLifecycle.tla#L532-L551) has separate assumptions. The model supplies `P2` as a program that already handles both relevant cases. It restricts staging and repair to that program and assumes weak fairness for staging, repair, fuzzing, and committing. [`EventuallyHardened`](../../specs/tla/OrganismProgress.cfg) asks whether `P2` eventually becomes active under those conditions. Inventing a repair and determining which observations deserve a Scar are outside that claim.

### What links the model to the daemon?

The [daemon emits snapshots of lifecycle events](../../crates/mirage-world/src/organism.rs#L536-L562). The [Python validator](../../specs/tla/validate_trace.py#L54-L236) generates a separate TLA+ module called `OrganismTraceRun`. TLC walks the supplied sequence, checking selected transition conditions and monotonicity of Scars, revocations, and spend. The [Spike 11 gateway harness](../../spikes/11-multitenant-rbac-gateway/test_spike11.py#L286-L453) drives an actual service and invokes this check.

Excision shows the boundary clearly. The [abstract model](../../specs/tla/OrganismLifecycle.tla#L137-L165) computes dependencies from keys and recomputes business values. The [Rust runtime](../../crates/mirage-world/src/organism.rs#L105-L130) follows recorded read, write, and state keys, then [replays surviving calls](../../crates/mirage-world/src/organism.rs#L411-L473). The trace checker sees sequence numbers. It checks that the target disappeared and that remaining IDs came from the old log. Those facts alone cannot establish that *exactly* the dependent events disappeared or that the reconstructed business values are correct. The gateway harness separately asserts particular outcomes.

There is also a difference in scope worth carrying forward. The modeled `Excise` includes admitting a Scar and invalidating approval. In the [daemon routes](../../crates/mirage-cli/src/serve.rs#L165-L201), excision and Scar admission are distinct requests. An individual trace check does not establish that every daemon action implements every effect of its namesake in the abstract model. This matters if an agent assumes that removing an event automatically teaches the system how to prevent a recurrence.

## What Lean adds to the image

[`MirageCore`](../../specs/lean/MirageCore.lean) brings together [syntax](../../specs/lean/MirageCore/Syntax.lean), an [executable checker](../../specs/lean/MirageCore/Checker.lean#L222), an [evaluator](../../specs/lean/MirageCore/Eval.lean#L152), and [theorems](../../specs/lean/MirageCore/Theorems.lean). We can state properties about the same Lean definitions that compute answers. Four examples illustrate the difference between a law and its scope.

- [Budget conservation](../../specs/lean/MirageCore/Theorems.lean#L127-L153) says that whenever the spend operation succeeds, `0 ≤ cost ≤ oldBalance` and `newBalance + cost = oldBalance`. Separate results cover negative charges and overspending. The choice of what ought to consume budget belongs to the application.
- [Guard expansion and checked arithmetic](../../specs/lean/MirageCore/Theorems.lean#L157-L175) pin down such details as division by zero and the minimum signed 64-bit integer divided by −1. The [definition of division](../../specs/lean/MirageCore/Eval.lean#L16-L20) uses truncation toward zero. A disposable surface has to convey that meaning faithfully.
- [The renaming result](../../specs/lean/MirageCore/Theorems.lean#L176-L190) handles a specific binding that immediately returns its bound variable, under stated hypotheses. A general claim about arbitrary source transformations would need more.
- [`pii_noninterference_tini`](../../specs/lean/MirageCore/Theorems.lean#L202-L278) considers an expression with a derivation in `CorePiiTyped` and a public result. If two environments agree on public bindings and both evaluations succeed, their values agree. [The integrity result](../../specs/lean/MirageCore/Theorems.lean#L575-L592) reuses that argument. The derivation and success assumptions matter. The statement leaves timing, failure behavior, and the connection from all accepted production programs to this judgment open.

The [Lean driver](../../specs/lean/check.sh) lists 18 declarations for axiom inspection and explicitly rejects `sorryAx`. Its grep alone does not enforce an allowlist of all axioms. The [differential harness](../../specs/lean/diff_fuzz.py#L451-L520) sends structured cases to the [Lean oracle](../../specs/lean/Main.lean) and rendered source to Rust. It compares returned values and error responses. The roadmap reports agreement on 1,000 cases. That is concrete evidence of correspondence on those inputs. A theorem relating the two implementations for all inputs would be a separate result.

## What a future agent might need to remember

Several new tools make the distinction between program, evidence, and intent practical.

**What did we mean by “the same”?** The [round-trip example](../../crates/mirage-cli/tests/wave1b_core.rs#L139-L205) serializes a typed tree, decodes it with labels, projects R4, and checks the hash after recompiling. The [slot example](../../crates/mirage-cli/tests/wave1b_core.rs#L274-L346) changes a fee, relinks its caller, and leaves a sibling alone. Now imagine `trial_period_days` and `refund_period_days` both returning 14 with identical contracts. Tomorrow only the trial period changes. Equal computations today can have different reasons to change tomorrow.

This is a question about preserving the role of each call. [Callee collection](../../crates/mirage-ir/src/ir.rs#L502-L505) maps a hash to a name, [decoding](../../crates/mirage-ir/src/codec.rs#L467-L473) recovers the name by hash, and [relinking](../../crates/mirage-ir/src/ir.rs#L603-L615) uses the name. The two-period example is an open design question inferred from those representations. We have no experimental result for it.

**Which difference could we observe?** [`why-not`](../../crates/mirage-z3/src/why_not.rs) seeks changed inputs for a target outcome. [`diff-reality`](../../crates/mirage-world/src/reality.rs#L117-L166) evaluates active and candidate operations on the recorded arguments. It answers a narrower question than following the candidate’s own state and the outside world’s responses over time. The [warehouse supplier](../../spikes/living-image/README.md#3-when-does-the-simulation-lie) shows why that distinction matters.

**Which assumptions did the proof use?** [The Z3 frame comparison](../../crates/mirage-z3/src/frame_proof.rs#L29-L109) assumes the preconditions from both versions and compares encoded outputs. For sequences the equality helper compares lengths. A claim about all previously accepted inputs or about every element of a returned sequence goes beyond those conditions. An agent deciding whether a change is safe needs the scope alongside the verdict.

What I would carry back into [our discussion](building-is-thinking.md#the-turn-back-toward-memory) is the value of remembering **which question each piece of evidence answered**. A proof about spending, a successful replay, a past reservation, and a user’s explanation of why they booked two rooms can all matter to a single change. Each can settle a different part of it.
