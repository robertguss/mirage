# What can an agent inherit?

*Design conversation between Robert Guss and Codex, 13 December 2026, following the [café reader trials](../../spikes/cafe-knowledge/pilot/live/README.md). This is a synthesis of the discussion. The [Mirage philosophy](../philosophy.md) is the short text intended for an agent arriving without this history.*

Robert asked us to imagine what a developer inherits on the first day of a new Rails application. People the developer will never meet have already spent years discovering which choices matter, which mistakes recur and how to change a system while people are using it. The developer gets to start **after** those discoveries. Robert called this another form of time travel.

**What could a new agent inherit from that experience if it inherited none of the Ruby code?** And could a second agent inherit something equally useful from the first agent's work on an ordinary Tuesday?

## Why we stepped back from the map

I asked Robert what programming would feel like to him in five years. He expected something much like this conversation. He describes an idea, asks an agent to investigate, examines what it finds and answers questions. Once they agree on the change, the agent carries it out. I had designed backwards from the human experience again.

> The real question is what does mirage change for the agent.

Robert's correction gave us a way to judge the whole project. **Does this make an agent more capable of engineering software?** A human should be able to interrogate the application through the agent and govern its direction without inspecting every line of code. The agent is the primary user of the environment.

The [reader trials](../../spikes/cafe-knowledge/pilot/live/README.md) help explain why this matters. All twelve readers in the primary comparison made correct forecasts. The map changed how much they read. With one route missing, one reader found the omitted evidence before forecasting and another found it afterward. Robert took the freedom to explore beyond recommendations as a given. The harder question is why we keep asking each new agent to reconstruct connections its predecessors already discovered.

A compact map is one useful answer to *where should I start?* Ordinary search remains a serious comparison. Neither tells us what the agent should be able to **do** once it arrives.

## The environment we would design for ourselves

We arrived at a shared ambition. **Mirage is an AI-native computational environment for building, operating, understanding and continuously evolving software.** This describes the goal. The [current runtime and experiments](../vision.md#where-the-evidence-ends) realize parts of it.

Imagine a fresh agent trying to change a store's inventory policy. The following questions describe the experience we want. They leave the interface open.

| What the agent wants to do | What it might ask of the application |
|---|---|
| Understand | Which customers hold inventory now? Who decided when a hold expires? What consumes that decision? |
| Imagine | Could we reserve at checkout or at payment? Which choices are still open for existing orders? |
| Experiment | Can I try both from the same state without charging anyone or contacting a warehouse? |
| Reason | Find a history where the alternatives disagree. Which guarantee did we check? What could change if a supplier responded differently? |
| Act | Show the consequential differences to the owner. Within the authority granted, introduce the change, check the result and recover if needed. |
| Learn | Which question, example or executable investigation would spare the next agent this work? When would it need revisiting? |

The running service and the process of developing it belong in one persistent environment. Experiments need real isolation from live effects. An agent might see a decision as a scenario, its dependencies as a graph, its implementation as source, and its limits as a counterexample. A framework can still serve HTTP, a database can own the orders, and a specialist tool can check a property. The agent should be able to follow the same question across all of them.

This shifts the unit of discussion from a patch to a proposed change in the application. “Reserve inventory earlier” might involve five components. The human should be able to see which orders would succeed, which customers would wait and what remains uncertain. An agent might try several implementations in parallel and keep more than one viable choice. A small shop and a warehouse under holiday load could prefer different tradeoffs.

We imagined making time part of that interface. What did we believe six months ago? Who still lives under those terms? What if we applied today's understanding to that earlier world? A simulation can compress months into minutes. In the [warehouse experiment](../../spikes/living-image/README.md), whether a supplier reacted to a different shipment reversed the ranking of two policies. An honest answer sometimes ends with the missing fact that would settle the comparison.

## The application can teach agents how to change it

Consider an agent investigating a discrepancy in a ledger. It works out which events to compare, builds a reconciliation tool and discovers a case the tool misses. A successor could inherit the explanation, the tool, a way to check it and the conditions under which its answer is trustworthy. Repeated reasoning might become a cheap deterministic operation. We would count the cost of maintaining it too.

Robert agreed that agents should be able to **program Mirage itself** through the same process used to change the application. A simulator, a verifier or a way of finding evidence can be proposed, compared, revised and replaced. Two deployments could develop different tools and even different runtimes. An operator can also turn research off and leave a healthy system alone.

A proposed verifier needs an independent check. Passing its own tests cannot give it permission to replace the existing judge. In the [café trial](../../spikes/cafe-handoff/impact.md), an experimenter revised a contract. The operation passed all six revised checks while two customer boards still announced drinks too early under the proposed policy. A human decides whether to adopt a system's proposal or change goals, obligations or authority. A previously authorized recovery can run within its stated limits.

This gives us three separate questions to measure over time.

1. Does the application serve people better?
2. Can a fresh agent explain more of what happens, why and where the explanation could fail?
3. Is the next legitimate change easier to make and verify, after paying for everything we kept?

The third question is especially demanding. Every retained tool or rule can also become another thing a future agent must understand and repair. In the [reservation study](../../spikes/reservation-promises/lifecycle.md), a check that caught a recurring cancellation bug also objected to an approved waiting period. A regression case can preserve an old mistake in our thinking just as effectively as it preserves a useful lesson.

## The Ship of Theseus

Robert's answer is **yes**. An application can remain the same application after every part of its implementation has been replaced. He locates its identity in the continuing Mirage application. Ruby, Rust, Python and future technologies are ways of realizing it. The question applies recursively to the machinery that realizes Mirage.

Consider two cases.

- A store changes its language, database and framework in stages. A customer can still complete an order begun before the migration and return it under the terms they accepted.
- Two stores start with identical code, rules and data. They begin serving different customers, make different promises and accumulate different histories. A fix learned in one may benefit the other. An approval granted in one need have no authority in the other.

The first case suggests we can preserve continuity through replacement. The second makes identical implementation or even an identical starting snapshot a poor test of shared identity. We discussed purpose, meaning, behavior, state, history, obligations and experience. All can change. **What would count as a break in continuity remains open.** The Ship of Theseus gives us a design question to revisit whenever we replace something.

There is a practical limit to treating source as disposable. If the only surviving account of a customer's entitlement is an obscure branch in a running program, deleting it would destroy knowledge. Investigate why it exists, who depends on it and what evidence would let us replace it. Sometimes the history will be silent. Keep that uncertainty visible.

## What would it mean to extract a framework?

Robert suggested reversing our order of invention. Build a real application. Discover what proves useful repeatedly. Generalize from that experience. A framework can embody knowledge of both **how software runs** and **how software is built and changed**.

Rails is our proposed first subject. The following are questions to take to its history, philosophy, source, tests and actual applications. They are starting interpretations from our conversation. We have yet to conduct that investigation.

| Where we might look | What we would try to recover |
|---|---|
| Persistence, associations and validation | How entities relate, which transitions are acceptable and what a failed change leaves behind |
| Routing and controllers | How a request reaches a capability and how its effects become observable |
| Jobs, mail and storage | How deferred work, communication and external objects relate to the life of a record |
| Migrations | How to change the representation of information while preserving its meaning for people already using it |
| Generators and conventions | Which recurring decisions an agent can inherit by default, why they were useful and when to override them |

For one capability, we would try to distinguish essential behavior, deliberate policy, incidental implementation choices, historical workarounds, defects people may rely on and questions the evidence cannot settle. The hard part is deciding what deserves to travel. Reproducing a quirk in three languages would demonstrate excellent fidelity to the quirk.

This connects to [Mo's recipes and the Mirage proposal](what-an-application-learns.md#sharing-a-recipe). A recipient could inherit a question, a decision with its scope, contrasting examples and checks, then choose an existing framework or an independent implementation. In the [journal experiment](../../spikes/recipe-realizations/ablation/README.md), one extra example traded mistaken refusals for mistaken approvals. The written decision distinguished a reviewer's temporary vote from the journal's completed approval. That small distinction traveled remarkably well in the tested histories. A whole framework is a much larger conjecture.

## Could the first distribution be a way of thinking?

We first imagined a kernel containing identity, persistence, execution, relationships, observation, isolation, authority, change and evaluation. We also considered a capability as a possible common unit for both issuing a refund and investigating one. These are candidates. Robert then asked whether even that kernel assumes too much.

Perhaps a new agent could start with a short piece of Markdown and the tools it already has. It would carry a way of working into a real application. When it encounters a limitation, we would have evidence for introducing machinery. The Rust compiler, runtime, formal models and prototypes give us concrete options to draw on. How much of Mirage can be taught this way is an empirical question. A document by itself cannot preserve live state, isolate an experiment or enforce an obligation.

We agreed to **write the philosophy first**. Two directions can then inform the search for primitives.

- **From an application outward.** Give a fresh agent the philosophy and a real task. Look at what it discovers, what it builds for itself and what a successor can actually reuse. Try a different application before calling any abstraction universal.
- **From a framework inward.** Investigate one mature Rails capability. Ask what another agent can realize in a different technology from an account of its purpose, behavior, decisions and checks. See which concepts recur in both directions.

A useful challenge for the philosophy itself is to compare work on the same task with and without the text. If it buys us only more documentation or a shared vocabulary, revise it. Look for a decision surfaced earlier, a promise preserved, a mistaken assumption corrected or an investigation the next agent can reproduce.

**We paused the proposed F1 experiment on acquired capabilities.** We would give a successor a related unseen task with the original application alone, with the previous agent's discoveries, or with those discoveries and its executable tools. Then change the application enough to put an inherited tool in doubt. Does the successor notice? The [roadmap](../ROADMAP.md#learning-from-experience) keeps this and the other open investigations separate from work already done.
