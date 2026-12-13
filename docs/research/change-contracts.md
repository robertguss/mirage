# What should survive a rewrite?

*Research note, 12 December 2026. Based on Mirage `f978002`, the archived Pilot v3 run and [a new executable experiment](../../spikes/change-contracts/README.md). The recommendations here are proposals. [ROADMAP.md](../ROADMAP.md) remains the execution plan.*

Mirage treats [software as an organism](../organism-thesis.md), including the machinery that changes the software. This note tests one part of that idea. Can a new agent tell which commitments survive a change? The [living image experiment](../../spikes/living-image/README.md) asks a complementary question. Which **choices** must stay open so the organism can adapt?

A job scheduler makes this concrete. Give each project two fresh builds and let it retry the last one for free. A candidate starts that retry successfully. Its types check. Its contracts hold. Every ordinary request produces the old answer when compared from identical state. Then a customer tries to start their **second** fresh build and gets turned away.

The retry was supposed to change. The next build was supposed to stay possible. The interesting object for a language to represent is the relationship between those two events.

## 1. A design premise we can test

Assume an engineer will never read the implementation of a particular change. What must survive for the next agent to modify it responsibly? That question stands even in teams that still review every diff. A [longitudinal study of 400 reviewers](https://arxiv.org/abs/2606.22721) found higher approval rates and fewer inline comments with experience reviewing agent work. Those observations tell us little about how many people read a specific patch. Mirage can be useful without betting on a universal end to human authorship.

For this experiment, one useful measure would be **the number of requested changes delivered correctly under a fixed time and compute budget, including the changes made by the next agent**. A system that rejects all edits scores zero. A system that ships quickly and loses prior behavior at the next edit pays for the loss. Report unresolved policy decisions, false rejections, latency and costs separately so a single score cannot hide them.

There is a hard information limit here. Two policies can agree on every observed trace and disagree on the next one. An agent that has only those traces cannot determine which outcome the owner intended. More inference can propose a sensible default. It cannot recover a missing decision. The best experience is to turn the distinction into a short question, record the answer once, and make it survive model replacement.

## 2. Where the implementation is ahead and where it stops

I ran the workspace tests, queried MCP discovery, exercised the core CLI on a new one-function world, and ran the separate four-Cell host on the checked-in reference. The 30 tests at baseline passed. The two new regression tests pass with the accompanying change. See the [reproduction commands](#8-reproduction).

| Boundary | Observation | Consequence for an agent |
|---|---|---|
| Identity | [Hashing](../../crates/mirage-ir/src/hash.rs) removes binder names and incorporates callees by digest. Schema labels and bounds participate in a separate hash. [Persistence](../../crates/mirage-world/src/cas.rs) still keeps source strings in manifests and the CLI writes source-bearing CAS blobs. | An agent can cite a particular definition. An approval needs to bind the schema, dependencies, obligations and execution context as well. Alpha equivalence covers renaming. Two different algorithms with the same behavior can have different hashes. |
| Working context | [Scope](../../crates/mirage-cli/src/commands.rs) starts from entry parameter and result types and returns the Cell source. [The checker](../../crates/mirage-lang/src/checker.rs) knows a hole's locals and span. The CLI serializes just its name and expected type. All seven [MCP tool schemas](../../crates/mirage-cli/src/mcp.rs) advertise only an object. | A fresh agent cannot discover required arguments from the schemas. Give it callable signatures, nearby examples, affected promises and the smallest known failure for its proposed operation. Test whether it can finish using only that response. |
| Meaning of success | Concatenating the [reference schema and four Cells](../../spikes/09-antifragile-organism/spec/ref_mirage_v15/) and running `check --z3` gave 126 obligations across 17 functions. Only `calc_fee` has explicit `ensures` clauses. Four functions generated zero obligations. | A green check can certify arithmetic and bounds while leaving the ticket unanswered. Report the properties checked, their assumptions, and obligations with no coverage. External tests and host invariants are separate evidence. |
| Release | [Swap](../../crates/mirage-cli/src/commands.rs) clears the candidate's verification mark. [Commit](../../crates/mirage-world/src/cas.rs) requires it. The [CLI](../../crates/mirage-cli/src/main.rs) rejected `fuzz` with `CLI001_USAGE`, then rejected commit with `W004_UNVERIFIED_COMMIT`. The [integration test](../../crates/mirage-cli/tests/ring0_integration.rs) sets the mark itself. | The documented core edit loop stops after staging. Closing it requires an executable world definition with state, event generation, observations and replay. A command that simply sets the mark would be misleading. |
| Pilot host | [Host compilation](../../spikes/09-antifragile-organism/mirage-host/src/state.rs) names four specific entry points. [Shadow verification](../../spikes/09-antifragile-organism/mirage-host/src/shadow.rs) supplies a domain-specific generator and runner to the core library. My reference run completed 80 seeds, 423 events and **zero saved Scars**. | This demonstrates a working application harness. To generalize it, make the application-specific parts declarative or typed. An independent second app should need no edits to the host's Rust dispatch. |

### A problem fixed during this investigation

The previous [Loose-Spec probe](../../crates/mirage-z3/src/loose_spec.rs) asked whether **some** input had an answer and whether **any** input had two answers. Both tests looked good for the rules “always decline” and “if owed, start.” When nothing was owed there was one answer. When a retry was owed there were none.

The probe now looks for an admitted input with no permitted output, checks the domain is nonempty and then searches for ambiguity. Both CLI and MCP report `conflicting_input = {"owed":true}` for this example. Solver uncertainty is surfaced as an error. [The tests](../../crates/mirage-cli/tests/ring0_integration.rs) cover preconditions, empty domains, contradictions and multiple answers. The JSON semantics are documented in the [Ring 0 spec](../spec/ring0-spec.md). This is still an optional interviewer over a restricted expression language. A unique answer can still be the wrong policy.

## 3. Reading the pilots as experiments

The [recount](../../spikes/change-contracts/recount.py) checks the archived numbers against [90 mutation records](../../spikes/09-antifragile-organism/results/pilot_v3_calibrated/telemetry.jsonl) and the [published summary in the repository](../../spikes/09-antifragile-organism/results/pilot_v3_calibrated/summary.json). This was one trial per builder and arm on one application before the Step 2 changes. Each trajectory contains 15 dependent versions. The archived snapshots are excluded from Git, so I could recount events but could not independently replay every historical implementation.

- **Keep the familiar surface for now.** [Spike 01](../../spikes/01-wire-and-explicitness/REPORT.md) got 24/24 first attempts across R4, split equally between E1 and E2. R4-E2 alone was 12/12, four models on three tasks. The 4.8× comparison with JSON E2 is final **bytes**. [Spike 08](../../spikes/08-scale-and-redteam-immune/REPORT.md) measured a reduction from 2,032 to 206.8 average schema bytes per Cell. Neither measurement tells us total inference cost per delivered change.
- **Keep mechanical memory.** A regeneration shock replaces core implementations at versions 5, 10 and 15. Applying the [existing audit's exclusions](../audits/spike-09-pilot-v3-audit.md#21-what-pilot-v3-honestly-proves-about-permanent-scars-bet-1) to the archived shock records leaves 13 recurrence events across 10 distinct case IDs on four of six committed Rust A0-RT shocks. Mirage recorded zero across five committed shocks. A sixth Mirage shock did not ship. Repeated case IDs are correlated, and the two arms accumulated different cases.
- **Generalization is open.** Prior recorded cases and held-out checks tell different stories. A memory mechanism can enforce the examples it possesses while failing the next, slightly different requirement.

| Pilot v3, both builders | Mirage | Rust A0 | Rust A0-RT |
|---|---:|---:|---:|
| Changes committed out of 30 | 21 | 26 | 21 |
| Versions graded `clean_shipped` | 7 | 4 | 12 |
| Held-out failure occurrences across all version rows | 19 | 30 | 9 |
| Same count restricted to committed rows | 14 | 30 | 6 |
| Recorded prior-case hits at committed shocks, raw → filtered | 0 → 0 | Unmeasured | 24 → 13 |

**A useful surprise in the grading code.** [The grader](../../spikes/09-antifragile-organism/harness/grader.py) requires a commit, smoke success, zero held-out failures and zero recorded scan findings for `clean_shipped`. It treats an absent scan as zero and omits prior-case recurrences. All seven Mirage and 11 of 12 A0-RT “clean” versions lacked a scan that round. Eight of those 12 A0-RT versions had at least one raw recurrence. Requiring zero raw recurrences changes the clean counts from 7 vs 12 to **7 vs 4**. Removing the five IDs disputed in the shock audit across *all* versions yields **7 vs 9**. Extending the exclusions beyond shocks is a sensitivity analysis. Neither alternative was preregistered. The ordering depends on adjudication.

The raw result also varies by builder. On Neon, Mirage had four clean versions and A0-RT had ten. On Hydrogen those counts were three and two. These results justify a stronger experiment. They do not establish a language advantage or a general reliability curve.

## 4. The experiment I would build on

[Run the build quota experiment](../../spikes/change-contracts/README.md). The [Mirage scheduler](../../spikes/change-contracts/quota.mir) exposes a single typed hole. A separate [Mirage monitor](../../spikes/change-contracts/promise.mir) tracks whether a retry is owed using the event history and old decisions. The monitor cannot read the replacement's state. I wrote both and chose the four candidate edits. This is a constructive example, independent of the model benchmark.

All four implementations passed their original Z3 checks, killed three of three generated mutants and matched the prior implementation on every ordinary transition from equal state. Three were wrong.

| Implementation | Shortest observed failure | What the agent needs to learn |
|---|---|---|
| Leave it unchanged | Fresh → Retry | A preservation check alone rewards doing nothing. Require an example of the new behavior. |
| Start a retry and debit an available credit | Fresh → Retry → Fresh | The first difference is intentional. The later refusal breaks a different promise. |
| Require that at least one credit has been spent | Retry on an imported account | All finite histories from a clean start pass. A supported import with full credits and a pending right fails immediately. |
| Honor the retry while keeping credits | No failure from either initial state | Exhaustive for this deterministic model and its chosen observations. |

H38 proposes proving that actions outside a change's scope behave identically on equal inputs. Keep that check. **After an intentional change the two states can differ.** The next comparison must follow each version forward from its own state.

For an event `e`, a version maps `(state, e)` to `(next_state, observation)`. Track the old state, the new state and any outstanding obligations together. Start from each supported pair of initial states, including migrated ones. For every allowed event require a permitted pair of observations and pass the resulting states and updated obligations into the next step. A finite graph can be explored to closure. For a larger system, use an inductive relation where possible and explicitly label any bounded checks or sampled replays.

### A small piece of the specification can come from the old program

The [harness](../../spikes/change-contracts/run.py) partitions the six old states by what a caller can learn from future Fresh and Reset decisions. Zero, one and two credits are distinguishable. Retry eligibility is invisible through these two events. The harness searches for an exact description of the resulting equivalence classes using field equalities. It derives a Mirage postcondition and submits it to Z3.

```text
ensures e != Event::Retry || result.remaining == q.remaining
```

This rejects the charged retry. A second, manually supplied clause links the outstanding right to the required decision and consumes it. Together the two rules reject all three bad edits. The good version's paired graph closes after 15 transitions from a new window and 21 from the imported account.

The inference depends on a selected observable, protected event set, finite state space, fixed ordinary transitions and simple equality vocabulary. A general compiler should abstain when those assumptions fail. Here a person could easily write both clauses. The open question is how often Mirage can recover a non-obvious obligation **before a new agent breaks it**.

## 5. A proposed agent workflow

I would make a **change contract** a durable, independently addressable part of the program. It records the baseline, what must change, what may change, what must stay true, and when prior obligations stop applying. Each resulting decision should be usable by the next agent without replaying the conversation that produced it.

| Stage | What the agent gets | What the system records |
|---|---|---|
| Request | A small set of cases where plausible readings differ. For example, “After restoring two credits, should an outstanding retry still start?” | The chosen answer, who could decide it, applicable version and an executable witness. Only escalate genuine policy choices that existing rules cannot answer. |
| Plan | The affected actions, callers, contract assumptions, state variants, Channel effects, unresolved questions and one legal example. | A baseline root and an explicit list of behavior the agent may change. The implementation author may propose an amendment, but cannot silently discard a failing obligation. |
| Edit | An operation addressed by stable identity with an expected prior hash and a typed hole. | A candidate hash, dependency closure and a stale-base check. Recheck interacting changes even when they touch disjoint functions. |
| Verify | Either a shortest known distinguishing history with old, required and proposed outcomes, or evidence for each claim. | Separate statuses for proof, finite enumeration, bounded check, sample, contradiction and unknown. Include model bounds, observer, build and solver versions. A re-runnable solver query is useful even without a proof certificate. |
| Release | An explanation of affected accounts, outstanding obligations, proposed effects and remaining uncertainty. | Bind candidate, schema, checker, assumptions, policy revision, replay frontier and effect plan in one versioned receipt. Revalidate intervening events before the state transition. A stale receipt cannot approve a different root. |
| Operate | Evidence of what actually ran and which effects were acknowledged. | Relate production deviations back to the change. Preserve the original event forever only where retention permits. Version the policy judgment separately so a legitimate rule change can supersede a Scar without losing the rationale. |

The highest-value idea here is a promise **with an instance and a lifetime**. A particular build can be owed a retry under policy v1 while new jobs follow v2. The old bytes are disposable only when outstanding work, old schemas, reproducibility obligations and historical observers have a defined successor. An incident report can remain true historically after its old pass/fail rule expires.

For parallel agents, test the merged behavior. One agent may alter retry eligibility and another may change when credits reset. Both changes can pass separately and disagree when a reset falls between a failure and its retry. A hash detects stale inputs. Only a check of the composed transitions answers the behavioral question.

### How the siblings can make this hard to beat

These are design comparisons from the sibling projects' documentation. I did not rerun their performance or proof suites.

| Existing project | Capability worth using immediately | Test for Mirage |
|---|---|---|
| [Mo, agent guide](https://github.com/robertguss/mo/blob/71fe7e7951e6b0f61786a41bded6077905f2c880/docs/agent-guide.md) | `mo diff` carries the old program's promises and examples into the new version. Service recovery checks exercise restart behavior. | Use Mo as a strong baseline. Can Mirage discover an obligation absent from the old promise suite and preserve it across a migration? |
| [Dana, charter](https://github.com/robertguss/dana/blob/f08bf5b85f183eb1b12c9fcd6bbebee8824d78a7/docs/CHARTER.md) | Typed column provenance and plan inspection. | Produce a grouped explanation of changed decisions using projected data. Record which observations were removed or distorted by scrubbing. |
| [Rain, reference](https://github.com/robertguss/rain/blob/bb8afffac2f3bf96f82a8d52b867403ec2440794/docs/REFERENCE.md) | Deterministic simulation of clocks, scheduling and I/O. | Replay a deadline, cancellation and worker completion in different orders. Return the shortest order that changes an outcome. |
| [trusted-ts, runtime](https://github.com/robertguss/trusted-ts/blob/cc30ef919481b7288f17e2976ad066f6dfb96099/README.md) | A durable actor host with write-before-effect handling, replay and proof reporting. | Compare the same policy in an established host. Confirm whether integrating the proof and state transition in Mirage buys measurable reliability or lower agent effort. |

### Three places I would push back

- **Deleting source is a storage decision.** Stable action identities, exact round trips, reproducible exports and dependency-aware edits are valuable even if a repository remains a convenient distribution format. Test H36 using one existing syntax and the same model before building three new parsers. Keep a portable recovery path for a corrupt store or obsolete compiler.
- **Evidence gets more important as models get cheaper.** Train a small model only after a frozen evaluator can distinguish vacuous, over-restrictive and genuinely useful changes. First compare against an untrained local model with identical scope and grammar constraints. Split by application and change family. Giving the same monitor to training and evaluation measures adaptation to that monitor.
- **Measure the physical constraint directly.** The 50,000-event, 100 ms target allows two microseconds of elapsed time per event on average across the system. State the CPU count, cache warmth, input sizes and tails. Record inference energy per accepted change if energy is the claim. [Landauer's bound](https://www.nature.com/articles/nature10872) concerns physical information erasure. It gives no recovery semantics for a worker that has already started a job. Log the intent, distinguish a missing acknowledgment from a failed start, and reconcile by job identity before retrying. A code rewind cannot recall an observed effect.

## 6. What prior work rules out as a novelty claim

I used Exa to find adjacent systems and checked the linked primary sources. This focused review leaves questions of priority open.

| Existing work | What a Mirage paper must add |
|---|---|
| [Unison](https://www.unison-lang.org/docs/the-big-idea/) already identifies definitions by hashed syntax trees with positional binders and hashed dependencies. [Truss](https://github.com/finiteloop/truss) organizes agent-written packages around contracts and verified providers. | Explain how the identity of the *change* carries obligations tied to live state, independent of provider identity. |
| [Software Change Contracts](https://abhikrc.com/pdf/TOSEM15.pdf), [dynamic inference](https://doi.org/10.1109/ICSME.2014.72) and [SymDiff](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/paper-44.pdf) already describe, infer or check relationships between versions. | Measure how an agent uses evidence to choose an edit, ask fewer questions and retain prior decisions across later rewrites. |
| [Client-oriented update specifications](https://www.cs.cornell.edu/~jnfoster/papers/dsu-correct-vstte12.pdf), [trace refinement](https://arxiv.org/abs/1903.07213) and [SafeMerge](https://arxiv.org/abs/1802.06551) address live updates, relationships over time and semantic conflicts. | Test the combination with outstanding obligations, constrained edits and fresh agents. Report where the abstraction fails or requires a manual relation. |
| [Interactive synthesis](https://arxiv.org/abs/1703.03539) and [question selection](https://xiongyingfei.github.io/papers/PLDI20.pdf) use examples to disambiguate intent. [Intent Formalization](https://arxiv.org/abs/2603.17150) articulates the problem for coding agents. | Compare single-input questions with short histories chosen from reachable states. Count decisions the owner has to make twice. |
| [CodeStruct](https://aclanthology.org/2026.acl-long.607/) edits named program entities. [Trellis](https://arxiv.org/abs/2605.15238) integrates compiler feedback into repair. | Give the comparison agents structured tools too. Isolate the effect of prior behavior, scope size and the witness format. |
| [Spec-Harness](https://arxiv.org/abs/2604.00280) studies behavioral adequacy. [A Dafny RL study](https://arxiv.org/abs/2605.30914) describes rising verifier reward alongside specification gaming. [SpecRL](https://arxiv.org/abs/2604.05820) adds a completeness signal. | Keep the evaluation oracle independently owned. Test negative cases and positive service availability even when proofs succeed. |
| [SWE-CI](https://arxiv.org/abs/2603.03823) and [SWE-EVO](https://arxiv.org/abs/2512.18470) evaluate sustained software change. | Add real state across releases, deliberately changed requirements, imported obligations and effects that outlive a rollback. |

I would retire “inverting Lehman's laws” as the paper's main claim. [Lehman explicitly allows work to control complexity](https://gwern.net/doc/cs/1996-lehman.pdf). Verification, contract maintenance and replay are such work. The exciting possibility is that agents can do this work cheaply enough for the **marginal cost of preserving an additional promise** to fall. Measure that cost as the history grows. A declining count of repeated failures cannot establish that claim on its own.

## 7. A small follow-up if the scheduler is useful

Simulate a worker restart between admission and completion. Give the worker a lease, advance a virtual clock until the lease expires, assign the job to another worker and deliver the old completion late. Vary the event order on either side of expiry. Can the existing monitor tell which completion should count? If the answer depends on a rule the scheduler never specified, preserve the two outcomes and flag the decision for the application owner.

For a later agent study, pair changes from identical starting states. Give each system the same clock, event adapter, regression cases and compute budget. Compare recorded examples, same-state checks and paired histories. Hold out event orders, give agents no access to the scorer and count both rejected valid changes and accepted invalid ones. Track the human work of specifying the rules. The independent observation is a complete trajectory, since changes in one trajectory share history.

## 8. Reproduction

Run from the repository root with Python 3.10+, Cargo and `z3` on `PATH`. The [example README](../../spikes/change-contracts/README.md) gives a pinned `uv` alternative. I used Rust 1.100.0 and tested the workspace and example with Z3 5.5.0 and 4.15.4.

```sh
cargo test --workspace --locked
python3 spikes/change-contracts/recount.py
python3 spikes/change-contracts/run.py

pilot=spikes/09-antifragile-organism
ref="$pilot/spec/ref_mirage_v15"
cargo run --locked --manifest-path "$pilot/mirage-host/Cargo.toml" -- \
  check-stage --world-dir "$ref" --seeds 80
lab=$(mktemp -d)
cat "$ref/schema.mir" "$ref/auth.mir" "$ref/grant.mir" "$ref/vault.mir" "$ref/audit.mir" > "$lab/reference.mir"
target/debug/mirage check "$lab/reference.mir" --z3
```

To see the core release gap at the reviewed revision, the last two commands below are expected to return `CLI001_USAGE` and `W004_UNVERIFIED_COMMIT`. The edit changes representation and preserves the boolean answer.

```sh
printf '%s\n' 'record Worker { busy: Bool }' > "$lab/schema.mir"
printf '%s\n' 'brick admit(w: Worker) -> Bool { !w.busy }' > "$lab/old.mir"
target/debug/mirage init "$lab/world" "$lab/schema.mir" "admit=$lab/old.mir"
target/debug/mirage scope "$lab/world" admit
printf '%s\n' 'brick admit(w: Worker) -> Bool { if (w.busy) { false } else { true } }' |
  target/debug/mirage swap "$lab/world" admit --stdin
target/debug/mirage fuzz "$lab/world" --seeds 80
target/debug/mirage commit "$lab/world"
```
