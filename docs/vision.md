# Mirage is the environment in which software lives and changes

*Vision agreed with Robert Guss on 12 December 2026, after D1.1; aligned to **Direction A** on 13 December 2026. Start with [the roadmap](ROADMAP.md) for active execution (`Phase 0` – `Phase 3`) and [the Mirage philosophy](philosophy.md) for the agent's perspective.*

**An application and the process of developing it belong in the same persistent environment.** An agent should be able to arrive with no memory of earlier sessions, understand what the application does and why, propose a change, and see what that change would mean for the people using it. A human should be able to inspect the evidence and make the decisions that matter without reading the implementation.

Today an engineer often carries the connection between a customer promise, a database field, a curious branch in a function, and the incident that explains it. When the agent that made a change disappears, where does that understanding live? Mirage should keep it with the application.

## One environment, many participants

This is the agreed picture of the environment. The boxes describe responsibilities. They leave the choice of processes, languages, storage and deployment open.

```text
┌──────────────────────────────────────────────────────┐
│                       MIRAGE                         │
│                                                      │
│   ┌─────────────────┐    ┌────────────────────────┐  │
│   │     Intent      │    │       Knowledge        │  │
│   │                 │    │                        │  │
│   │ Requirements    │    │ Decisions              │  │
│   │ Business rules  │    │ Historical failures    │  │
│   │ Constraints     │    │ Discovered behavior    │  │
│   │ Objectives      │    │ Previous experiments   │  │
│   └────────┬────────┘    └───────────┬────────────┘  │
│            │                         │               │
│   ┌────────┴─────────────────────────┴────────────┐  │
│   │                                               │  │
│   │          The Application's Relationships      │  │
│   │                                               │  │
│   └────────┬─────────────────────────┬────────────┘  │
│            │                         │               │
│   ┌────────┴────────┐    ┌───────────┴────────────┐  │
│   │   Execution     │    │      Evaluation        │  │
│   │                 │    │                        │  │
│   │ Logic           │    │ Formal verification    │  │
│   │ Runtime         │    │ Simulation             │  │
│   │ State           │    │ Replay                 │  │
│   │ Storage         │    │ Regression testing     │  │
│   │ Integrations    │    │ Performance analysis   │  │
│   └─────────────────┘    └────────────────────────┘  │
│                                                      │
│         Observation · Change · Recovery              │
│                                                      │
└──────────────────────────────────────────────────────┘
              ▲                         ▲
              │                         │
           Agents                     Humans
```

PostgreSQL can remain the authority on which orders exist. A framework can serve HTTP. A compiler can turn an agent's temporary source into an executable operation. What unites them is the ability to follow a promise through all three, observe what happened, and evaluate a proposed change against that promise. Copying every order into Mirage would do little to explain why a customer was entitled to a refund.

This is what it means to bring the software development lifecycle into Mirage. The running application participates in its own development. The same knowledge that explains a production incident should help an agent reproduce it, evaluate a fix, recover if the fix fails, and recognize the regression in a future implementation.

Imagine an owner asks to allow cancellation until a barista begins preparing a drink. A new agent should be able to discover which orders are already paid, find a past duplicate refund, trace which screens would change, and replay a cancellation with a delayed payment response. The owner should be able to see what a customer would experience, what remains uncertain and which decision needs approval. This is an illustration of the goal. The café experiment below has no payment integration.

## What should outlive a change?

- **Agents investigate and implement.** Even a model that has never encountered Mirage should be able to ask for the relevant rules, state, consumers, examples and uncertainties. Familiar source text can be a useful way to communicate. Replacing a component should preserve the commitments people depend on.
- **Humans govern intent and authority.** Show the proposed change, its motivation, evidence, remaining uncertainty and observable consequences. A human can approve or decline an application-initiated proposal and turn exploratory work off. A healthy application may need no change.
- **Mirage provides continuity.** Building software teaches us what we meant to build. Preserve the difference between an observation, an inference, an approved decision and a promise already made to someone. A new policy can supersede an old one while an existing customer still has rights under the old terms.

“Software as an organism” means the application can adapt to its circumstances and recover from mistakes while retaining its purpose. The environment itself may adapt to a deployment. Two installations may eventually operate differently. Success after a failure means the next agent can find the lesson and use it to avoid repeating the failure. A saved log entry alone cannot demonstrate that.

## How we arrived here

The [original vision](archive/vision.md#2-the-unified-synthesis-content-addressed-pure-bricks-inside-live-worlds) joined two ideas. Could the operations that an unfamiliar agent constructs with compiler guidance become the logic inside the stateful components of a running world? The first design proposed identifying that whole world by a single Merkle hash covering its wiring, operations, state and position in the event history. It also envisioned [human-readable views and memory of why a rule exists](archive/sacred-cows.md) (ideas 6 and 9).

**The commitment is to a coherent, persistent world.** The current compiler uses hashes to identify operations and their dependencies. A whole-world hash, a graph database and the physical location of state are engineering choices. Agents should investigate those tradeoffs and recommend an approach. Robert has left the representation open.

## Where the evidence ends

**The Rust runtime** stores typed executable operations, including contracts and logic, by content hash. A [manifest](../crates/mirage-world/src/cas.rs) selects versions. The [runtime](../crates/mirage-world/src/organism.rs) can also maintain state and record calls. The [reservation experiment](../spikes/reservation-promises/README.md) persisted a calendar and a replayable regression case called a Scar. The driver supplied the forbidden outcome. A later replacement still passed a replay that used the old calendar for the second request. Storing history and preserving the consequences of a change are distinct accomplishments.

**The café made the missing connection visible.** In [D1](../spikes/cafe-handoff/README.md), Mirage decided whether an order could advance. Python assigned ticket numbers, SQLite kept the order history, and the views determined what customers saw. Both replacement boards worked. The agents had to infer how to order tickets.

In [D1.1](../spikes/cafe-handoff/impact.md), we asked what would happen if staff prepared a drink before announcing it. We [declared the connections by hand](../spikes/cafe-handoff/pickup.ready.json). Python compared two explanations against browser observations. A trial operation passed all six revised local checks, yet both replacement boards announced the drink too soon. The pause was a hypothetical requirement. The [evidence](../spikes/cafe-handoff/results/impact-verification.json) lives with the experiment. The café image did not acquire that lesson.

## Resume here

**13 December · Locked on Direction A (Executable Obligation & Decision Kernel for Polyglot Applications).** Rather than choosing between a pure-language rewrite of the entire web stack and Markdown-only guidance, Mirage fuses both halves:

1. **Keep polyglot reality:** PostgreSQL/SQLite can own rows and existing HTTP servers/views can serve users.
2. **Keep executable teeth:** Mirage owns the formally checked decision rules (`crates/mirage-*` + Z3 + content-addressed CAS), **scoped stateful obligations**, and **cross-stack consumer impact verification** so promises survive policy revisions and cold rewrites.

Execution proceeds strictly through `Phase 0` – `Phase 3` in [the canonical roadmap](ROADMAP.md) (each phase receiving its own `/plan` before coding): CI & debt cleanup (`Phase 0`–`Phase 1`), promoting stateful causal replay, scoped obligations, distinguishing histories, and generic consumer impact into the `mirage` CLI/MCP (`Phase 2`), and proving the loop end-to-end on one real evolving polyglot application (`Phase 3`). Standalone prose/Rails studies (`F1`, `E3`–`E5`, `D3`) and Waves 3–6 compiler/RL expansion are frozen in [`docs/archive/horizon.md`](archive/horizon.md) until Phase 3 ships.

### Lessons from the café

After D1.1 and the [research review](research/application-knowledge.md), we wrote [two E1 handoffs](../spikes/cafe-knowledge/README.md) from the same café evidence. Robert prefers explicit relationships (B). We also tested a map (C) and kept the complete narrative (A) as a serious baseline.

**A fresh session needs a place to start.** Robert wants Mirage to answer a task with a small map of what to read and how it connects. The agent chooses where to go deeper. Preserve knowledge once and measure what the agent actually needs to load. The [first map (C)](../spikes/cafe-knowledge/pilot/README.md) reuses B. A scripted walk can reach all six observations, but deleting one reference silently hides the evidence about ordering. In [16 fresh reader sessions](../spikes/cafe-knowledge/pilot/live/README.md), one reader found those observations independently before forecasting. Another discovered them too late. Preserve the ability to search outside a recommendation. These lessons directly inform Phase 2's impact/obligation retrieval surface; standalone map-only follow-ups (`E3`–`E5`, `D3`) remain frozen in [`archive/horizon.md`](archive/horizon.md).

For each subsequent result, leave an account a newcomer can use. What did Mirage know beforehand? What did the agent, host, or experiment supply? What changed for the user? What survived a restart or replacement, where is it stored, and how can the next agent retrieve it? If only the researcher learned something, say so.

For the historical design discussion behind this handoff, see [Building is thinking](research/building-is-thinking.md), [What an application learns](research/what-an-application-learns.md), [Mirage in practice](research/mirage-in-practice.md), and [What can an agent inherit?](research/what-agents-inherit.md).
