# Building is thinking

*Design conversation between Robert Guss and Codex through 12 December 2026. Codex wrote this synthesis to preserve how our thinking changed. The [roadmap](../ROADMAP.md) still governs execution. The [companion reading of TLA+, Lean, and Rust](what-mirage-can-prove.md) covers the code at `b35213e`.*

> Building is a means of discovery and unearthing what needs to be there

Robert described finishing an application and finally understanding what he should have built. By then, the first guess about the problem was everywhere. He wanted to take what he knew at the end back to the beginning, when he still had the freedom to design around it.

A novelist starts with some characters, a few events, perhaps an ending. Writing the middle changes who the characters turn out to be. Now the author can go back and rewrite the opening. The first draft did useful work even if every sentence changes. **It made the second understanding possible.**

A running application complicates the analogy. People already have reservations, balances, and work in progress. They made decisions based on the earlier chapters.

**Could an application regain the freedom of a first draft while keeping the promises it made to people along the way?**

That is the question that brought us back to memory.

The [discussion of memory](#the-turn-back-toward-memory) is where we left off. The earlier sections explain why our answer changed.

## How we got here

### Who are we designing for?

Robert started with a premise about the whole software development lifecycle. Imagine a team in which agents write nearly every change and humans rarely read an implementation. Assume several agents can propose hundreds of changes in a day. Which parts of a language, runtime, editor, review process, deployment system, and incident response would we invent under those conditions?

This is a design premise. Its usefulness does not depend on predicting how soon every team will work this way. Robert calls the design goal *agent experience* (AX). What does another agent, arriving cold during a live change, need to make a sound decision?

A human can still be the only person who understands why the customer needs a particular outcome. We want to spend that attention on questions where the answer changes the product. A thousand diffs are a poor way to show someone that tomorrow a customer will lose a booking.

### An early disagreement about memory

My first reading emphasized durable change contracts, surviving a rewrite, and watching an application change for a month. Robert pushed back on all three. We can simulate a month quickly. Rewriting an application is one consequence worth exploring. Treating rewrites or agent memory as the destination would narrow the investigation before we understood the ideas already in Mirage.

We came back to the [organism thesis](../organism-thesis.md). Suppose the application persists as an image with state, permitted transitions, contracts, mistakes, simulations, and open choices. An agent might realize part of it in any suitable language. What would have to be in that image for this to work? How would we tell whether the result was still the same application? Could Mirage itself change underneath it?

Two small experiments came out of this part of the conversation. I moved into doing the second one before we had agreed on the question. We slowed down. Our working agreement is to discuss what we want to learn, agree on a small way to distinguish the possibilities, then act. We can learn from the existing results without letting either prototype choose the architecture for us.

### What the organism is doing

Robert’s use of biology is functional. A service can adapt to its environment while continuing to serve its purpose. We set aside the idea of a system developing independent ends or a drive to survive. We left room for both agents working on the service from outside and agents operating inside it under delegated authority. An automatic recovery rule needs neither an independent purpose nor a fresh model call.

The concrete picture was a running system receiving exceptions, logs, traces, performance signals, user feedback, and instructions from engineers. A fault can call for immediate rollback or a patch. A change in latency might send an agent to investigate. A newly understood failure should make recurrence harder even after the responsible code and the agent that wrote it are gone. A **Scar** is Mirage’s term for an admitted failure case that future candidates must face.

These activities run on different clocks. Restore service quickly. Find out what actually happened. Decide what should be prevented next time. An agent may know enough for the first step while having a poor explanation for the third. A lower latency after rollback is evidence worth keeping. It still leaves open which part of the release caused the slowdown.

We discussed stability as something actively maintained through replacement, repair, and learning. A candidate can pass in isolation while being incompatible with another agent’s simultaneous change. A retry policy and a change to when credits reset can interact even if the edits share no lines. The running service, the pending changes, and what has happened since verification all matter. This is why the question reaches beyond speeding up a pull request or a CI job.

## What Mo taught us to keep

Robert pointed us back to Mo and its Erlang and BEAM influence. The most useful detail in the [three-generation upgrade test](https://github.com/robertguss/mo/blob/fda22d810d72575bff14917e771365b9b5ae2924/crates/mo-cli/tests/hot_swap_tests.rs#L1918-L2026) is a job arriving during handoff. Either generation may accept it. The test remembers which one answered, then looks for that exact job among all 17 in the final report. **There is freedom before the answer and an obligation afterward.**

Other parts of [Mo at `fda22d8`](https://github.com/robertguss/mo/tree/fda22d810d72575bff14917e771365b9b5ae2924) fill in the picture.

- [Supervision in ordinary Mo](https://github.com/robertguss/mo/blob/fda22d810d72575bff14917e771365b9b5ae2924/lib/supervisor.mo) groups short-lived processes, chooses which siblings restart, and escalates repeated failures. Durable actors carry state across calls. A process, a job, and a service can have different lifetimes.
- The [queue example](https://github.com/robertguss/mo/blob/fda22d810d72575bff14917e771365b9b5ae2924/services/task-queue/queue-tests.mo#L142-L151) advances a simulated clock by 31 minutes. A second worker leases the job. The first worker’s late acknowledgment must fail. The job’s identity survived while the right to finish it changed.
- [Mo’s tooling](https://github.com/robertguss/mo/blob/fda22d810d72575bff14917e771365b9b5ae2924/docs/agent-guide.md) brings simulation and replay into the development loop. An agent can explore reachable behavior with `mo statechart`, compare promises with `mo diff`, rehearse a change, and push a live upgrade. [Old work needs time to drain](https://github.com/robertguss/mo/blob/fda22d810d72575bff14917e771365b9b5ae2924/docs/ROADMAP.md#L242-L257). Replacement has a cost while old work remains live.
- [Mo’s constitution](https://github.com/robertguss/mo/blob/fda22d810d72575bff14917e771365b9b5ae2924/docs/CONSTITUTION.md#L124-L129) puts deterministic checks in the language, runtime, or tools and leaves judgment to agents. Mirage inherits a difficult question about when a judgment has become precise enough to check.

Mo keeps authored source. Mirage asks how much of this continuity can survive changes in the authoring language itself. The [early audit of all four languages](../archive/vision.md) also names Dana’s formatting costs, Rain’s missing local context, and the tradeoffs of inheriting TypeScript semantics in trusted-ts. Their strengths still matter. Dana carries provenance through data pipelines, Rain offers deterministic simulation and value semantics, and trusted-ts connects familiar syntax with durable execution. The [earlier research note](change-contracts.md#how-the-siblings-can-make-this-hard-to-beat) has the project references.

## Three meanings of a program

We kept coming back to three different things that can all look like source code.

**A way to communicate.** Robert’s point about the name Mirage was that programming has always involved representations. A Python expression and the switching activity of a processor are radically different descriptions. Human authors chose abstractions they could reason about. Today’s models have learned from enormous amounts of that human work. A Python-, TypeScript-, or Rust-shaped exchange might still be the easiest way for a particular model to communicate logic to Mirage and read it back. Once Mirage has accepted the meaning, that text could be thrown away.

That proposal runs in both directions. An agent might ask for a function in a familiar notation, submit a change, receive a counterexample, and leave. A later agent could see the same operation as a mathematical relation, an example, a tree, or a question about cost. The precise semantics still belong somewhere. A Python-shaped view of integer division had better tell the agent what happens for negative operands.

[Spike 01](../../spikes/01-wire-and-explicitness/REPORT.md) favored a familiar Rust-shaped notation in its tasks. The 24 first-attempt successes span two explicitness modes, 12 in E2. The Python, TypeScript, and Rust comparison remains open. [Spike 02](../../spikes/02-magnetic-holes-and-ambiguity/REPORT.md) also caused a revision. Giving agents the scope they need helped. Forcing every new program through a sequence of tiny holes got in their way. The preferred way to start a program can differ from the best way to repair one.

**An executable choice.** The [early vision](../archive/vision.md) separated a contract, an executable kernel, and a plan for making it fast. Today [Mirage stores typed operation trees](../../crates/mirage-world/src/cas.rs#L214-L237) and can [project them back into text](../../crates/mirage-ir/src/project.rs#L229). A tree still commits to an algorithm. Letting an external Python or JavaScript program implement a policy is a different idea from using its syntax to communicate an operation. The warehouse experiment explored the former in a finite world.

**A description of what would count as right.** Robert asked whether the enduring image might contain mathematics. Consider a result that must be sorted and contain exactly the input elements with their original multiplicities. Two implementations can both satisfy that contract and disagree about the order of equal-ranked customers. If customers expect first come, first served, the missing fact is about their expectations. A stronger proof of the old statement cannot supply it.

This leaves room for precise laws, executable choices, examples, and explicitly unanswered questions to coexist. A proof can travel with its assumptions. An implementation can be replaced where another one meets the relevant obligations. An underspecified rule can stay open until it matters which answer we choose. One version of the image could store a relation describing the legal next states and a separate rule choosing one of them. A large application would need ways to express this symbolically. Enumerating a warehouse with nine states tells us little about that limit.

### Mirage itself can change

The same argument applies to the representation beneath the text. We discussed changing the projection as models change, then asking whether the operation tree, compiler, verifier, or even the way Mirage chooses a change can also change. The [architecture notes](../goat-architecture.md) call this *molting*. Long-lived source files put pressure on languages to preserve old syntax. A persistent image moves some of that pressure to the meaning of old data, contracts, and proofs. One proposal is to keep two interpretations available long enough to show where they disagree on existing obligations and live state.

The long-term possibility of training specialized local models on repairs, failed attempts, counterexamples, and proofs fits here. They might work directly on constrained operations. Success with familiar syntax today tells us little about what a future model should see. A model can also become very good at satisfying a weak evaluator. The meaning of a passing result matters before it becomes training material.

Robert wants to push these ideas all the way to physical limits. We discussed grounding that ambition in the time, energy, and computation required to deliver a correct change. How much must an agent read and generate? How many possible futures can we check before the live state moves on? Which effects in the world would require a second action to compensate for the first? Rewinding a store cannot unship a parcel.

## What the two small experiments contributed

These are earlier observations, with the limits that shaped our discussion. Neither experiment simulates the discovery of a product’s purpose.

**The [build scheduler](../../spikes/change-contracts/README.md) showed us a promise about the future.** A project has two fresh builds. Its next retry should be free. A candidate grants the retry and quietly consumes a credit. The mistake becomes visible on the last request in `Fresh → Retry → Fresh`. The customer was entitled to an opportunity that had not yet been exercised.

Protecting future fresh starts yielded a rule about preserving credits in this finite model. Whether a restored account with full credits could be owed a retry was a policy decision. The [change-contract note](change-contracts.md) records the limits, a correction to how the specification probe handled conflicting answers, and why the pilot results are sensitive to what the grader calls a clean shipment. A change contract was a proposal for carrying such decisions between agents.

**The [warehouse](../../spikes/living-image/README.md) showed us the cost of remembering too literally.** Nine stock states and three events gave 27 inputs with 31 legal transitions. Remembering every choice of one deterministic implementation erased four permitted alternatives. With both warehouses stocked the customer had been promised a shipment. The implementation happened to prefer west.

A separate selector chose between policies supplied by Python and JavaScript. We supplied a revised selector after five simulated days. A saved image resumed with the same outcome as an uninterrupted run. A Rust policy generated from just the legal transitions made different legal choices. The revised selector beat every fixed policy in hindsight on 32 of 32 runs with a single supply shift, 30 with daily alternation, and only 9 with random daily supply. We chose the revision, the scoring rule, and when to install it. Adaptation can lose.

The most useful surprise came from a supplier that refills whichever warehouse shipped. The original policy shipped four orders. Reusing its recorded delivery made a different policy ship three. Letting the supplier respond to that policy made it ship five. With the supplier rule missing, the same observation supported opposite rankings. The runner could say *undetermined* and ask which warehouse would be refilled after an east shipment. We supplied the dependency. Finding it in the world remains open.

Simulation compresses time. It also makes our assumptions about the world consequential. A month of simulated orders can tell us a great deal about a scheduler and nothing about why someone stopped using the product.

## The turn back toward memory

We had been asking what should stay the same after five years. Robert’s answer was that an actively developed application might look profoundly different by then. His reason goes deeper than the rate of code generation. We rarely know the whole problem when we start. This is the part of Agile he wants to carry forward. Shipping working software in small increments lets users teach us things we could spend six months designing without ever discovering. Building is thinking in the same way that writing is thinking.

That changes what *learning* means here. We began with the service learning from an error. Now imagine that every test passes, latency is excellent, and the service does precisely what its authors intended. **The authors can still discover that they misunderstood what people were trying to do.**

### A discovery with no incident

Imagine the scheduling example from our discussion in a little more detail. We first understand an appointment as a person reserving time with another person. Then we notice staff creating additional appointments named “Room 3” and “Projector.” They are making several separate bookings to accomplish one thing.

The discovery is that one appointment can require several resources at once. Now a meeting might need two people, a room, and equipment. Cancellation, availability, and rescheduling all look different. A database migration is only one part of the change. Even the question *what counts as a double booking?* has acquired a new meaning.

What could we give the next agent that would put it in the position of the author starting over with hindsight?

- **Observation.** Staff made linked appointments and copied the same time into each. Keep enough evidence to distinguish the observation from our explanation.
- **Interpretation.** We think people are reserving a set of resources together. Some duplicate appointments might be reminders. We can be wrong.
- **Decision.** Suppose the owner confirms that a specific class of booking should reserve all required resources together or reserve none. Record who decided, for which cases, and why.
- **Outstanding commitment.** Someone already has Room 3 at 10 a.m. Preserve that reservation through the change. Two old entries at the same time alone are insufficient evidence that they belong to one booking.
- **Open question.** If the projector becomes unavailable, can the meeting still proceed? The right answer may vary by appointment. An agent should be able to surface the affected case without silently settling it for everyone.

This is a proposal for what would be useful to remember. We have no agreed data model for it. The new understanding may even change how we classify old observations. The original records might be the only way to tell whether our reinterpretation fits. Sometimes we never recorded the distinction, and the honest answer is that we cannot reconstruct it.

The painful part of a rewrite is often figuring out which old decisions we still believe. The original model may have been an excellent way to discover the better one. A useful ambition for Mirage is to **make the cost of changing our minds depend less on how many places we encoded our first guess**. There will still be real costs where people relied on that guess.

### What deserves to keep its force?

This is where I would push back on making every lesson permanent. A regression test can preserve a misunderstanding with perfect reliability. If the first system learned “an appointment must have exactly two participants,” every future attempt to express the discovery above could be rejected as a regression.

We can remember the rule, why we adopted it, what showed its limits, and which existing commitments it still governs. We could then retire its force for new bookings. Changing that authority should be visible, especially when the agent proposing an edit also wants to relax the rule that blocks it. A record of an incident, a proposed explanation, an accepted rule, and evidence for that rule deserve different treatment. Retaining the distinction need not require retaining sensitive raw traces indefinitely.

There is an inverse risk. An implementation can make a choice for years without anyone explicitly promising it. Users can build their own workflows around that choice. Silence in the contract cannot tell us whether it is safe to remove. The question for an agent may be *who has come to depend on this?*

An especially useful question a future agent might ask is **“Did we ever actually decide that?”** Imagine getting back a short answer grounded in the history of the application.

> We decided that two parties must be able to find a time together. The first screen had space for two names. No decision about a maximum group size was recorded. The import format and three customers’ calendar integrations still assume two.

This imagined answer does two things for the author coming back with hindsight. It reopens a design choice and identifies who could be hurt by exercising it.

The [new formal work](what-mirage-can-prove.md) gives us one small, concrete instance of memory affecting what can happen next. The candidate stays identical. Mirage admits a new Scar. The evidence that previously allowed the candidate to ship is now insufficient. The old result is still an accurate statement about what was checked then.

Can a discovery about a user’s goal have a similarly precise effect on the choices Mirage presents to an agent, even when nothing failed? That is the part of memory I now find most interesting.

## Where we left the conversation

Robert reopened the word *memory*. We have yet to decide whether it names the essence of Mirage, one property of the organism, or several different mechanisms. We also left these questions open.

1. What gives an application continuity when its purpose becomes clearer, its concepts change, and very little of its first implementation survives?
2. What does an agent need to see to distinguish a promise, a habit, a provisional theory, and an accident of implementation? Which of those can Mirage discover, and which require a conversation?
3. When does an observation justify a new rule? When may a rule expire, who can decide, and how should an existing obligation outlive the rule that created it?
4. Can the same process apply to Mirage’s own language, models, and proofs without losing the ability to interpret earlier evidence?
5. Which of these ideas would help someone build and operate a real application better than they could with Mo and existing tools?

Robert wants a collaborator willing to disagree and an eventual publication if the work earns it. We want concrete software, small discriminating experiments, candid failures, and claims that another person could check. We have agreed to discuss the question and the test together before starting another experiment. This conversation chose no next experiment.

## Follow-up on 12 December 2026

Robert answered that he wanted to take all three kinds of understanding back to the beginning. He meant what he had learned about the domain, the architecture, and the problem itself. We agreed to start with B, changing the application’s understanding of its purpose. The [first reservation experiment](../../spikes/reservation-promises/README.md) asks what happens to a promise of exclusive use when a business starts selling individual seats. A customer moving a reservation turned out to be the revealing case.

[What an application learns](what-an-application-learns.md) continues the discussion after that experiment, including the decision to compare causal replay and independently retained obligations.
