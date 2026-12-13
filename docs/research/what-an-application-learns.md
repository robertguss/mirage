# What an application learns

*Discussion between Robert Guss and Codex, 12 December 2026. This continues [Building is thinking](building-is-thinking.md) after the [reservation experiment](../../spikes/reservation-promises/README.md). The [roadmap](../ROADMAP.md#learning-from-experience) separates the next experiment from the longer-term questions.*

## The test starts after the failure

Robert corrected the premise of our investigation. We expect bugs. Recovering quickly matters. What should be different about the application tomorrow because of the incident today?

Alice moved an exclusive reservation. Bob then booked the same time. Whether Bob should succeed depends on what a move means. Before the owner answers, two reasonable implementations disagree. Once the owner answers, one outcome becomes a regression. An agent can discover the disagreement without having authority to resolve it.

In the first experiment, a restarted daemon still had the correct calendar, contract, and original Scar. A replacement could subsequently omit one clause and pass. Even recording *both* requests failed to preserve the outcome. Replay supplied Bob’s request with Alice’s old calendar. The changed implementation had produced a different one.

We had confused three kinds of continuity. A fact can survive a restart. A relationship between events can survive replay. A promise can retain its authority when the implementation changes. Each needs its own evidence.

### What might deserve an identity?

Suppose the owner decides that moving preserves exclusive use. Here is one possible account of the incident. These distinctions are design hypotheses. We have yet to decide which belong in the language.

| Thing | Example | What happens over time |
| --- | --- | --- |
| Experience | Alice moved and Bob received a confirmation | Record the observation, investigate it, and keep evidence subject to retention limits. An explanation can change. |
| Decision | A move carries the terms of the original confirmation | Record the reason, scope, authority and effective period. A later decision can supersede it. |
| Contract | A successful move preserves the relevant right | Give the rule a stable name and a revision. Bind evidence to its assumptions. An implementation may satisfy or violate it. |
| Obligation | Alice holds exclusive use for this particular booking | Arises when the booking is accepted. It can survive a policy revision, move to another time, or end on cancellation or fulfillment. |
| Scar | Move the booking, then try to book another seat | Retain a reproducible case. We may discover a better check, a broader class of failures, or circumstances under which the old expectation no longer applies. |
| Implementation | The currently active reservation function | Replace or roll it back independently of which promises remain outstanding. |

An incident can remain part of history even after its old verdict stops governing new bookings. A decision can stop applying to new customers while Alice still has a claim. A promise can outlive a change in field names. Conversely, an agent that learns “never allow two customers in a room” prevents the incident by destroying the new feature. We need positive examples of newly permitted behavior as much as examples of failure.

We discussed a possible progression from observation through reproduction, a small regression case, and a proposed general rule to a proof where feasible. Some experiences may only justify a single example. A proposed generalization should have counterexamples sought against it, including examples of behavior we actively want. The decision to enforce it belongs to an authorized human.

### Behavior-driven development as a conversation

Robert recognized the link to BDD. A behavior scenario could be one view of the same knowledge that a solver, simulator, or agent sees in a different representation. For example, an agent could render this *before* we know the answer.

> **Given** Alice already has an exclusive reservation, **when** she moves to an empty hour and Bob asks for a seat there, **then** one candidate refuses him and another accepts him. Does a move keep the old terms?

The useful output is the smallest example on which the decision matters. The answer could become executable evidence. Gherkin is a possible way to show it to a person. Nothing here commits Mirage to storing Gherkin or to deriving a complete specification from examples.

## Who initiates a change and who authorizes it?

Robert wants the application to contribute to its own development. Monitoring could surface a slowdown before anyone files a ticket. A healthy service might also investigate an opportunity during a window that its operator has explicitly enabled. Mirage could bring observation, investigation, experimental changes, verification, deployment, and follow-up into a shared environment. The point of integrating the lifecycle is to make the evidence usable from one step to the next.

**Human control is a design commitment.** A proposal from the application must be visible, explainable, and open to investigation before adoption. The following division of responsibilities is a working proposal.

- A human determines which capabilities are enabled, for which components, on what schedule or trigger, with what data and budget. Turning research off must be meaningful. A period of spare compute confers no permission.
- Within that scope, agents may observe, propose explanations, build isolated alternatives, seek counterexamples, and present evidence. An already authorized recovery action, such as a particular rollback under specified conditions, is separate from permission to introduce a new policy.
- A human can approve, reject, request a different approach, investigate, or defer. Changing goals, relaxing an obligation, retiring a protection, changing the evaluator, or deploying a proposed improvement calls for an explicit decision. The agent proposing a change cannot grant itself wider authority.
- Record rejected and deferred proposals with the reason to revisit them. If a report was due to be discontinued, declining an optimization made sense. Six months of continued use might justify asking again. Only the operator can re-enable disabled research.

Imagine monthly reports slowing down. An agent suspects repeated scans and proposes incremental aggregates. A good proposal shows the observation, diagnosis, affected customers, alternatives, cost of extra writes and storage, simulation inputs, unsupported conditions, counterexamples, and a recovery path. Test corrections to old transactions, missing acknowledgments, and workload changes. If approved, compare the predicted benefits with what actually happened. A large discrepancy teaches us something about the simulator, even if the change helped.

## Research inside the environment

[Karpathy’s autoresearch](https://github.com/karpathy/autoresearch) supplied a concrete model for our discussion. The [human-editable instructions](https://github.com/karpathy/autoresearch/blob/master/program.md) constrain changes to the [training implementation](https://github.com/karpathy/autoresearch/blob/master/train.py). A [fixed evaluator](https://github.com/karpathy/autoresearch/blob/master/prepare.py#L344) and a five-minute training budget give successive attempts a common basis for comparison. The research method itself can be revised between investigations.

For Mirage we discussed letting a person specify an objective, editable components, hard constraints, permitted data, compute and inference costs, time and trial limits, evaluation workloads, and who may promote the result. Start with a baseline. Log abandoned, failed, and successful attempts. End the investigation when the authorized window closes. A better result is a candidate for human review.

Hill climbing is attractive where progress is measurable. A service might trade lower latency against more memory or higher cost. Filter out candidates that break commitments first. When no remaining candidate wins on every measure, show the tradeoff. Greedy search can also discard a promising direction because an intermediate version performs worse. Parallel alternatives and revisiting discarded ideas belong in isolated experiments.

A particularly important case is research *on Mirage*. Could it reduce verification time, shrink counterexamples, improve simulations, or reduce the context agents need? If we change the verifier, the candidate verifier cannot be the sole judge of its own correctness. Independent specimens with known wrong answers, earlier implementations, and formal models with disclosed scope could help. What must stay independently checkable as the rest of Mirage changes is open.

## A runtime can become local to an application

Robert suggested that two deployments of the same application could intentionally develop different runtimes. A small venue and a national reservation service may honor identical promises while favoring different indexes, memory layouts, schedulers, or compilation strategies. The runtime, intermediate representation, and application might change together. The distinction between them may eventually cease to matter.

This complicates support. A discovery about a common runtime may apply to only some descendants. How can an instance establish whether it is affected, reproduce the finding locally, and accept a correction without losing useful specialization? We should distinguish evidence about Mirage in general, decisions about a particular application, and observations tied to one deployment’s hardware and workload.

**Maturity can mean doing less.** Discovery, active development, maturity, dormancy, and renewed discovery can occur at different times in different parts of a system. A stable ledger could run for years while reporting remains experimental. Observation, emergency recovery, performance research, implementation search, and runtime research should be independently controllable. We have no evidence yet about the cost of keeping the ability to change available while that work is dormant.

Robert would consider it a success if a twenty-year-old application sustained itself with almost no recognizable Mirage left. Preserving the identity of the original implementation is a poor success criterion. One question worth keeping is whether a new agent can still recover the relevant decisions and obligations, investigate a new requirement, and resume development after years of quiet.

## Open source beyond code

Robert connected this to the wish to start again with hindsight. We can bring later understanding back to an earlier design, explore possible futures in simulation, and potentially inherit useful experience from the past of an unrelated application.

A rental service and a reservation service might share a question about what happens to an agreement when it is amended. They might choose opposite answers. Both benefit if the distinction is discovered before a customer is affected. The lesson about recomputing intermediate state could travel more broadly still.

Potential contributions include minimized histories, simulations, rejected optimizations and their conditions, decision questions, proofs and their assumptions. Their provenance, permission to share, applicability, and the recipient’s independent evaluation all matter. A recipient should be free to decline a recommendation while retaining the lesson. **Cross-instance exchange is deliberately deferred.** No customer data or application history is being shared.

## What would convince us?

Track time to discovery and recovery, reproducibility, repeated failures after replacement, previously unseen variations caught, legitimate changes blocked, and cost per useful change. Also ask whether the next agent finds it easier to change the service after years of accumulated protections. Rejecting every change scores poorly. A single finite example can expose a failure mechanism. A claim about general improvement, autonomous learning, or a publishable advantage needs broader independent evidence.

We agreed to take the smallest step first. [B1 and B2](../../spikes/reservation-promises/retention-protocol.md) revisit the same failure with the same candidates. We will review the outcome together before changing the runtime or attempting automatic generalization.

**Follow-up.** The [isolated comparison](../../spikes/reservation-promises/retention.md) found that keeping a promise about old bookings can still let the application lose a feature for new customers. In [B2.1](../../spikes/reservation-promises/capabilities.md), one replacement agreed with the original on every individual request from every starting calendar. After cancellation the two diverged. A customer’s old terms survived the end of the ticket.

Robert left open whether historical use alone creates an obligation. We can study the consequences of different answers. If sales stop, a regression test that insists Alice can buy a second seat becomes wrong. Deleting it could let the same bug return when sales resume. Could we preserve the history while reconsidering which part of its explanation still applies? A cancellation waiting period would challenge even the apparently simple idea that a canceled ticket should have no influence on future bookings.

[B2.2](../../spikes/reservation-promises/lifecycle.md) compared a customer who canceled with the same customer who never held the ticket. During a sales pause both were correctly refused a second seat. Only one could move a fresh booking alongside another customer when the bug returned. This suggests a specific form of memory worth exploring. Keep a pair of histories and a claim about which differences should matter under the current terms. Keep a positive example too. The comparison alone let a blanket ban pass, and an intentional waiting period made the comparison itself obsolete for that period.

There is a further distinction between preventing recurrence and repairing damage already done. A code fix might still leave one customer with a stale ticket indistinguishable from another customer's genuine entitlement. We have yet to test what Mirage could recover in that situation.

## Sharing a recipe

Robert challenged the premise of reconstructing customer history as a research problem. A database with the right records may answer that directly. PostgreSQL, SQLite, web frameworks and libraries remain available. The question is what should remain authoritative when the agent replaces the code that ties them together. A Mirage application might carry the logic that must survive a change, let agents choose how to implement it, and retain evidence about how each version behaved.

Robert also pointed out that an agent asking about an unanticipated possibility has already contributed something. We can keep the question, investigate it in simulation, or invite an owner decision. Requiring an answer to every imaginable case before a first implementation would work against discovery. A model can make provisional choices and record them explicitly. Human control over which choices become obligations remains important.

Mo’s [Spec Recipes](https://github.com/robertguss/mo/blob/50a3d9ed9b59d9c4df7bff6cc71bd7224e04ba7c/recipes/lru-cache/recipe.toml) pair a locally written implementation with [shared checks written in Mo](https://github.com/robertguss/mo/blob/50a3d9ed9b59d9c4df7bff6cc71bd7224e04ba7c/recipes/lru-cache/spec.mo). Robert proposed sharing the behavior of a feature across languages while avoiding unnecessary third-party implementation dependencies. For Mirage we can test a data-only recipe with a separately maintained evaluator. A local agent might satisfy a recipe with existing infrastructure or generate competing implementations. We still need to judge the imported rules, the evaluator and the resulting implementation. Cost, maintenance and supply-chain effects deserve their own measurements.

[C1](../../spikes/recipe-realizations/README.md) tried an editorial authorization decision. All three agents called attention to a missing policy, yet comparing their outputs alone would have revealed no dispute. The useful knowledge was a distinction between a reviewer's temporary endorsement and the journal's lasting approval. A future agent could inherit that distinction without inheriting the previous source. We do not yet know how much of the lesson requires a written rule, an example, or both.
