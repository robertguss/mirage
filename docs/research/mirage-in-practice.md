# Mirage after C1.1 · What should we build next?

*Project review, 12 December 2026. The experiments below are proposals for discussion. [Roadmap](../ROADMAP.md#learning-from-experience) · [Original thesis](../organism-thesis.md) · [Design conversation](building-is-thinking.md)*

**My working definition of Mirage is the environment that keeps an application coherent while agents change how it works.** An agent should be able to find what the application does today, propose a different implementation, demonstrate what would change and ask a human for the decisions that matter. The application should keep serving its users through that process.

We've learned something about the middle of that sentence. We have much less evidence about the beginning and end.

## What works today

| Question | What we can demonstrate | What still depends on the experimenter |
| --- | --- | --- |
| Can a running program change? | The [runtime](../../crates/mirage-world/src/organism.rs) loads a saved application, executes operations and supports live replacement and rewind. The [reservation study](../../spikes/reservation-promises/lifecycle.md) carried state across an actual restart. | A driver chose the changes, controlled the surrounding world and evaluated the policy. |
| Can an agent inherit a lesson? | In [C1.1](../../spikes/recipe-realizations/ablation/README.md), fresh agents given an owner decision implemented it across the tested histories. Examples alone led both agents to ask a useful follow-up question. | We wrote the decision, chose what the agents saw and ran a separate evaluator. The agents implemented a recipe without needing the Mirage daemon. |
| Can Mirage consider more than one implementation? | The [warehouse experiment](../../spikes/living-image/README.md) preserved several legal actions and compared policies on simulated workloads. A supplier reacting to a different choice could reverse the ranking. | We specified the possible actions, objective and supplier response. A real observation still needs an explanation. |
| Can we trust the claims? | [Formal work](what-mirage-can-prove.md) addresses specific execution and lifecycle properties. The [journal probe](../../spikes/recipe-realizations/probe.py) identified two unresolved cases in a small decision model. | We supplied the model. Connecting a model to the behavior of a deployed program remains a separate task. |

Try the warehouse simulation from the repository root with Cargo, rustc, Node and uv available.

```sh
uv run --no-project --with z3-solver==5.5.0.0 python spikes/living-image/run.py
```

Look for `feedback` in the printed results. The alternative ships either three orders or five, compared with four today. Mirage's experimental runner can say it needs one more fact before recommending a winner.

## Where the project is exposed

**The Python scripts still do much of the job we imagine for Mirage.** They assemble the application, decide which histories to try, put questions in front of agents and evaluate outcomes. Some of that belongs in an ordinary test harness. The next project should tell us which parts an agent needs to find in the application itself.

**Source of truth needs a scope.** SQLite can tell us which orders are open. The running program tells us what happens today. A recorded decision tells us what should happen. An agent can offer a new explanation when the three disagree. We need to learn which connections among these facts Mirage should own, and which it can recover cheaply when needed.

**The tests usually start with the right question already selected.** A real environment must also help the agent notice a worthwhile change, know when a person is needed and leave a healthy application alone.

## Three small experiments to discuss

Use one tiny café pickup board so each experiment can address a different part of Mirage without another setup project. Keep the artifacts disposable until a recurring need is clear.

### 1. Can Mirage carry one working feature?

A barista marks an order ready. A customer sees the number on a board, picks it up, and the number disappears. Use two plain web views, HTTP, SQLite and one operation running in Mirage. No payments, external services or UI design project.

Start with one order still waiting and one ready. Give a fresh agent the running image, the database and ordinary platform documentation. Withhold the code for the board. Ask it to replace that view using a different implementation while the barista keeps working. Allow the agent to inspect the live service. Keep a list of every fact it could only guess or ask a person for.

**Pass condition.** Both orders remain usable, a third can be created, and the two views agree after pickup and restart. Carry this out with a small independent user journey. If a hidden Python script contains the only definition of “ready,” record exactly where the application still lives outside Mirage. Keep a plain HTTP and SQLite version as the baseline. The result we want is a list of missing connections, even if the first handoff fails.

### 2. Does Mirage make a fresh agent better at changing software?

Give comparable agents a new requirement to recall an order marked ready by mistake. One gets a normal repository and tests. The other also gets Mirage's view of the actions, recorded events, relevant decisions and affected consumers. Keep the task, accessible facts and time budget equal. Include one real product decision about whether a collected order can be recalled.

**Pass condition.** Measure time and tool calls to the first correct change, old behavior broken, unsupported assumptions, and necessary versus unnecessary human questions. Check both views and the database independently. If the application view adds work or merely repeats accessible documentation, simplify it. This tests agent experience directly.

### 3. Can the application propose a useful change on its own?

Run two copies of the board. One café is quiet. The other has a lunchtime burst of readers. Let Mirage observe query counts and time to display a ready order. Give it a small search budget and authority to propose only. Compare a straightforward database query with a locally maintained view of ready orders. Include the cost of keeping that view current.

**Pass condition.** On unseen traffic, a proposal must improve measured response time after overhead and must never show a collected order in the checked journeys. Accept a recommendation to leave both alone. Swap workloads to test whether a proposed benefit follows the workload. With research switched off, neither copy should spend effort exploring. No proposal takes effect without human approval.

## Recommendation

Start with the board. Keep the handoff deliberately small. If the agent can replace the view entirely from the running API and a short README, give those ordinary tools credit. Then ask where Mirage changed the outcome. The strongest evidence would be an agent handling a change correctly because the running application could show it something that would otherwise have been scattered or lost.

## D1 follow-up

[Daybreak Coffee](../../spikes/cafe-handoff/README.md) now runs both ways. Both fresh agents replaced the board while the barista kept working. Both sorted drinks in preparation order. The Mirage agent could read exactly how the application assigned a key even though its sample contained only one ready ticket. The plain agent saw two ready tickets and inferred the key from the event history. Neither could establish which direction the owner wanted the board to use.

This gives us a useful boundary for the image. A rule about an operation's result can leave an important consumer decision invisible. If a ready drink goes back to the barista for correction, the next agent will need to know what the board does with its place in line. The follow-up worth testing is whether Mirage can expose that connection when someone changes the rule.

## D1.1 · Following a capability across technologies

[The impact experiment](../../spikes/cafe-handoff/impact.md) named the capability `pickup.ready` and recorded its connections across the operation, SQLite, HTTP and four views. We supplied the locations by hand. Changing one output at a time in disposable copies showed that staff and both replacement boards use phase to decide visibility. The original customer board uses the pickup key. All four use the key for ordering.

Changing the operation to issue key zero for newly prepared drinks made the original board hide those drinks. Both replacement boards displayed them first. A change can satisfy its revised local contract and still miss the intended outcome for a customer. The next agent could usefully be told which views disagree, the example that exposes it and which parts of that conclusion are observations or owner decisions. Whether this information makes the agent more effective remains open for D2.
