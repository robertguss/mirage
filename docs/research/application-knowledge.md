# What should an application remember, and when should it reconsider?

*Research review · 12 December 2026 · [Vision](../vision.md) · [25 paper references in BibTeX](application-knowledge.bib) · [E1–E5 studies](application-knowledge-experiments.md)*

A café changes when it announces a drink. The new operation passes every check written for it. Two customer boards still announce the drink too soon. What could the application have told a fresh agent **before** the change, and which of its previous answers would it have to reconsider **afterward**?

This is the problem behind [D1.1](../../spikes/cafe-handoff/impact.md). One explanation is that agents lack memory. A stronger possibility is that we routinely lose the connection between **what was intended, what ran, what we observed, and why we still trust the connection**. A large store of relevant but outdated advice could make this worse.

## Return to the question you are working on

| If you need to… | Start here | Mirage case |
|---|---|---|
| Explain why a rule exists | [Theory and decisions](#how-understanding-survives) | [Why Alice's original terms might still matter](what-an-application-learns.md) |
| Decide what an agent should see | [Agent memory and its costs](#when-memory-helps-and-hurts) | [What a new agent inherited from a recipe](../../spikes/recipe-realizations/ablation/README.md) |
| Work out what might have become stale | [Reasons and assumptions](#when-a-reason-stops-holding) and [executable evidence](#how-to-keep-advice-current) | [Which boards use the key?](../../spikes/cafe-handoff/results/impact.json) |
| Choose storage or query technology | [Database guide](#what-would-justify-a-different-database) | [What is actually in the image?](../vision.md#where-the-evidence-ends) |
| Connect intent to a running application | [Persistent environments](#a-running-system-can-participate) and [replay](#what-can-replay-establish) | [When a supplier reacts to a change](../../spikes/living-image/README.md) |

### Scope and evidence

This is a targeted review based on 30 Exa searches across programming environments, agent memory, software evolution, knowledge representation and databases. It includes work from 1979 through 2026. The links lead to papers, author copies, proceedings, or maintainers' documentation. The bibliography identifies paper versions where available. Product pages can change. The findings below are reported by the respective authors. We have not reproduced their experiments. The collection is selective and cannot establish priority or novelty for Mirage.

## How understanding survives

**Peter Naur, [Programming as Theory Building](https://www.naur.com/comp/c1-4.html) (1985).** A programmer learns how the problem and solution fit together through the work of changing the program. A successor can inherit the text and still struggle to make an appropriate change. This is a challenge to the strongest possible claim for Mirage. Even perfect transcripts may leave out tacit judgment. Test whether a successor can *apply* the reasoning to a new situation.

**Potts and Bruns, [Recording the Reasons for Design Decisions](https://dl.acm.org/doi/10.5555/55823.55863) (1988), and Cimitile, Lanubile and Visaggio, [Traceability Based on Design Decisions](https://doi.org/10.1109/ICSM.1992.242530) (1992).** The first represents a deliberation through issues, alternatives, justifications and the artifacts they affect. The second carries decisions across different models of the same system. For Mirage the reason an alternative was rejected matters. If its cost was unacceptable on yesterday's hardware, should the next agent still avoid it?

The [W3C provenance model](https://www.w3.org/TR/prov-dm/) provides a useful vocabulary for recording which person or system produced an artifact through which activity. Provenance helps us inspect a decision. Whether the person could authorize it is a separate question.

## When a reason stops holding

**Jon Doyle, [A Truth Maintenance System](https://dspace.mit.edu/entities/publication/5377b306-4ecc-4687-b1f5-78cbb4a0543a) (1979), and Johan de Kleer, [An Assumption-Based TMS](https://www.dekleer.org/Publications/An%20Assumption-Based%20TMS.pdf) (1986).** Doyle tracks the reasons for conclusions and revises beliefs when their support changes. De Kleer supports reasoning under alternative sets of assumptions. A conclusion can lose one justification while retaining another.

Consider the original café board. For accepted preparations, the operation issued a positive key. The host persisted that key. The original board showed tickets with positive keys. Together these supported the prediction that a newly prepared ticket would appear. Change the first premise and that argument stops working. A replacement board that checks phase has a different reason for showing the ticket. The change can leave its behavior intact even when we wanted it to change.

A useful discipline for Mirage would be to **withdraw confidence in the specific prediction, keep the old observation, and ask for new evidence**. A lost justification alone does not establish that a prediction is false. Nor does seeing a program behave a certain way establish that the owner wants that behavior.

[Salsa's incremental computation algorithm](https://salsa-rs.github.io/salsa/reference/algorithm.html) offers an engineering analogy. Track the inputs used by a computation. Recompute when needed. If the answer stays the same, avoid propagating unnecessary work. A decision about a business promise may require a person even when the dependency tracking is automatic.

## A running system can participate

| Precedent | Mechanism to study | Where the analogy ends |
|---|---|---|
| [PS-algol](https://archive.cs.st-andrews.ac.uk/papers/download/ABC+83b.pdf) (1983) and [Napier88](https://archive.cs.st-andrews.ac.uk/papers/download/MCK+99.pdf) ([1999 chapter](https://research-portal.st-andrews.ac.uk/en/publications/the-napier88-persistent-programming-language-and-environment/)) | Programs and data share a persistent environment. In the Smalltalk image tradition, Napier88 could host its own tools, including its compiler. | Persisting the computation does not tell us why a customer has a particular right. |
| [Rainbow](https://www.cs.cmu.edu/afs/cs/project/cmcl/archive/2005/rainbow04.pdf) (Garlan et al., 2004) | Observe a running system through an architectural model, evaluate constraints and consider adaptations. | Generating useful new adaptations with agents and obtaining owner approval remain separate research questions. |
| [Requirements Reflection](https://finkelstein.live/papers/reqreficse.pdf) (Bencomo et al., 2010) | Make requirements available during execution. Read the challenge about keeping goals and architecture synchronized when either changes. | This is a research agenda. Keeping a set of monitors green cannot establish that the goals are still right. |
| [Unison](https://www.unison-lang.org/docs/the-big-idea/) | Identify a definition by canonical structure and the identities of its dependencies. | An exact implementation has an identity. A promise may span several such identities. |
| [Glamorous Toolkit](https://book.gtoolkit.com/the-moldable-development-environment-7d4vgu73hjq8fsi6s3wy8wqpt) and [Example-driven development](https://arxiv.org/abs/2409.00514) (Nierstrasz et al., 2024) | Let executable examples return inspectable objects. Use the same example for explanation, testing and further exploration. | The person still needs to know which example captures an approved rule. |
| [What You See Is What It Does](https://arxiv.org/html/2508.14511v1) (Meng and Jackson, 2025, §§6.6 and 7.4) | Independent concepts coordinate through explicit event rules. Runtime traces identify the rules responsible for a specific action. The authors used this trace to focus an LLM on a registration bug. | Their system makes coordination explicit by construction. D1.1 supplied connections across existing programs by hand. |

The last paper suggests a question for agents that a list of dependent files cannot answer. **Which rule actually caused this ticket to appear on this screen on this request?** We should keep a possible dependency, a measured execution and an intended effect distinguishable.

## When memory helps and hurts

### What systems choose to remember

| Source | What it contributes | Question for Mirage |
|---|---|---|
| [MemGPT](https://arxiv.org/abs/2310.08560) (Packer et al., 2023) and [LangGraph memory](https://docs.langchain.com/oss/python/concepts/memory) | Manage limited working context and longer-lived memory separately. | Which facts should travel with a request, a session, or an application? |
| [Letta MemFS](https://docs.letta.com/concepts/memfs) | Git-backed Markdown with metadata, a small always-visible area and indexes for selective reading. | Can a short index beat an exhaustive briefing? |
| [Mem0](https://arxiv.org/abs/2504.19413) (Chhikara et al., 2025) | Extract and consolidate useful material from conversations, optionally with a graph. | Which original evidence disappears when we summarize? |
| [Zep and Graphiti](https://arxiv.org/html/2501.13956) (Rasmussen et al., 2025) | Give a relationship both an effective interval and a history of when the system believed it. | What did the system know when it accepted Alice's reservation? |
| [Hindsight](https://aclanthology.org/2026.acl-demo.27/) (Latimer et al., ACL demo, 2026) | Separate world facts, experience, observations and opinions. | Can the user see which statements are inferred and who approved a rule? |
| [Beads](https://github.com/gastownhall/beads) | Use a persistent dependency graph of work items backed by Dolt. | Which work can begin, and which unanswered decision blocks progress? |
| [PROJECTMEM](https://arxiv.org/abs/2606.12329v2) (Malo and Qiu, 2026 preprint) | Project an append-only record of attempts, issues and decisions into focused advice before editing. | The authors explicitly distinguish the ability to warn from evidence that warnings prevent failures. |

### Do instructions or memories improve work?

Three studies measure different outcomes. Do not pool their numbers.

- [Gloaguen et al.](https://arxiv.org/abs/2602.11988v3) report that context files generally failed to improve completion and that inference costs increased by over 20% on average in their evaluation.
- [Lulla et al.](https://arxiv.org/abs/2601.20404v2) report lower median runtime and fewer output tokens across 124 pull requests in 10 repositories with comparable completion behavior.
- [Khatri](https://aclanthology.org/2026.realm-1.5/) reports no measurable correctness effect in 288 runs on 17 tasks across two agents. The study was too small to rule out modest effects. Some failures involved implementation skill even when the context was available.

[MemDev-Bench](https://arxiv.org/html/2610.27524) (Chen et al., 2026 preprint, §§4–6) constructed 4,869 historical tasks for 555 target tasks. Memory helped agents locate and edit relevant code. It also led them astray on tasks they could otherwise solve, even with related history. Reusing a solution without checking its assumptions was a recurring failure. Raw histories sometimes saved steps because summaries omitted the process that led to a fix.

**Implication for E2 and E4.** Include a case where following a true but inapplicable memory is wrong. Count harm to previously working behavior separately from improvements. Keep a path from the short answer to the original evidence and the reasoning behind it.

## How to keep advice current

These recent proposals overlap directly with Mirage. Treat their preprints as leads and check the reported scope before citing a result.

**Gao, [Executable Code Knowledge](https://arxiv.org/html/2608.16295) (2026, §§7 and 9).** Selected Python functions carry business meaning, links, contracts and validation evidence. The paper separates finding the right check from noticing that an earlier check is out of date.

| Controlled task | Reported result | Limit |
|---|---|---|
| Recover the exact tests for 11 tasks with known validation hooks | Generated rules 11/11, direct records 9/11, keyword search 5/11, records with evidence hidden 1/11. The direct records covered the required tests in all 11. | This scores selection of tests. It says nothing about whether the agent fixed the bug. |
| Detect changes to source, annotations or evidence | Source-linked fingerprints flagged 50/50 changes. The unchanged rules snapshot flagged 0/50. The fingerprints left 17 unrelated edits unflagged. | The snapshot had no freshness mechanism. This comparison cannot establish that Markdown is inferior to a database. |

The evaluation used three small libraries and 26 controlled patches. The generated rules came from the same records. A projection can be excellent for delivery while its underlying evidence needs a separate maintenance process.

Three related directions are worth revisiting.

- [MemTrace](https://arxiv.org/abs/2610.04838v3) (Xu et al.) associates execution evidence with repository state and checks applicability before reuse. A deployment, external service or policy can change without a source edit.
- [Implementing the Spec Growth Engine](https://arxiv.org/html/2610.11725) (Grabowski) links Markdown specifications to imports and recorded tests, with configurable human decisions. A declared import can help locate code. A browser observation can answer a different question about effects.
- [The Obsolescence of High-Level Code](https://arxiv.org/abs/2611.23249) explores independent implementations from fixed semantic artifacts under a common evaluator. Its bounded generation study leaves open how the authority itself evolves, the central issue in our [recipe study](../../spikes/recipe-realizations/README.md).

## What would justify a different database?

Treat the following as a list of capabilities to borrow. These are documentation claims, not comparative performance results.

| Technology and primary documentation | Capability | A reason to investigate it |
|---|---|---|
| [SQLite](https://www.sqlite.org/lang_with.html) and [PostgreSQL](https://www.postgresql.org/docs/current/queries-with.html) | Recursive SQL can follow links in ordinary tables. | Establish a baseline before introducing a graph service. Keep orders in their existing database. |
| [Neo4j](https://neo4j.com/docs/getting-started/data-modeling/modeling-designs/) | Traverse a property graph. An intermediate node can represent a relationship involving multiple parties. | Paths between decisions and many consumers become awkward to query. |
| [TypeDB](https://typedb.com/docs/typeql-reference/data-model/) | A typed relation can have attributes and play a role in another relation. | The reservation itself is governed by a policy and supported by evidence. |
| [Datomic](https://docs.datomic.com/reference/filters.html) | Historical and point-in-time database views. | Reconstruct what was recorded when a promise was made. |
| [XTDB](https://docs.xtdb.com/about/time-in-xtdb.html) | Separate when a fact applied from when it entered the record. | A January 15 correction took effect January 1. Ask both what the system believed on January 10 and what we now believe applied that day. |
| [Dolt](https://www.dolthub.com/docs/concepts/dolt/git/) | SQL data with branches, commits and merges. | Compare competing edits to the same starting records. |
| [TerminusDB](https://terminusdb.com/docs/graph-database-with-git-like-version-control/) | Versioned linked documents, schemas and structural differences. | Branch and compare alternative policies and knowledge together. |
| [SurrealDB Agent Memory](https://surrealdb.com/docs/agent-memory/learn/architecture/principles-and-goals) | Its memory layer combines documents, edges, vectors and traces, distinguishing system, known and valid times. | Test whether maintaining separate indexes has started causing inconsistent evidence. |
| [CozoDB](https://docs.cozodb.org/en/latest/) | Datalog queries over relational and graph data with time travel. | Explore rules that derive a conclusion from several paths. |

A versioned database can preserve a record of a rule. A query can discover a connection. Neither result grants the rule authority or establishes that its effects still reach a user.

## What can replay establish?

[Palantir Foundry's Ontology](https://www.palantir.com/docs/foundry/architecture-center/ontology-system) combines operational objects and relationships with actions. Its [beta scenarios](https://www.palantir.com/docs/foundry/ontology/overview-ontology-scenario) let users compare isolated edits. A scenario may rebase onto newer data. Reproducible experiments need to identify their exact starting state.

[Li et al., R3](https://www.vldb.org/pvldb/vol16/p3085-li.pdf) (VLDB, 2023) distinguish replaying an execution from running modified code on past events. Their transaction-level approach has explicit assumptions about external calls. In [our reservation example](../../spikes/reservation-promises/README.md), supplying the original intermediate calendar concealed a regression. In the [warehouse](../../spikes/living-image/README.md), the supplier could react differently. For every replay, name what was held fixed, what was recomputed and which responses remain unknown.

## A working hypothesis for Mirage

An application might help a fresh agent most by returning a claim together with its **scope, reasons, authority and a way to check it again**. This is a research proposal. We can try it in plain prose.

> In the D1 control, both replacement boards showed ticket 103 after preparation. We observed this in the browser. The ordinary run could not distinguish two explanations. Changing only the key separated the boards. Nobody approved a universal rule requiring immediate announcement.

The [saved control and trial](../../spikes/cafe-handoff/results/impact-verification.json) support different parts of that account from the [single-field observations](../../spikes/cafe-handoff/results/impact.json). If the board changes tomorrow, the observation about the old board remains true. Its value as a prediction may have expired. An approved promise to an existing customer could still apply.

Here is a possible way to unpack just one part of that claim. The name and fields are illustrative. The measurements come from D1.1.

| Question | Example answer |
|---|---|
| What can we predict? | On the original customer board, a newly prepared ticket with key zero will be hidden. |
| Who says so? | The experimenter inferred it from a choice between two candidate rules. The owner never mandated that mechanism. |
| Why believe it? | In the controlled samples, changing the key to zero hid the ticket. Changing the phase alone left it visible. |
| Where does it apply? | The original server-rendered board at the recorded version. Both replacement boards are counterexamples to a broader claim. |
| What could make it stale? | A different rendering rule, a change in which orders the host supplies, or an observation that no longer reads the right screen. |
| How can a successor check? | Reproduce the [mixed queue trial](../../spikes/cafe-handoff/impact.md#reproduce) and inspect the actual ticket numbers. A missing reading leaves the prediction unresolved. |

That distinction motivates the [E1–E5 plan](application-knowledge-experiments.md). First find out whether the application can convey and revise one such explanation. Choose storage once we know which operation is actually difficult.
