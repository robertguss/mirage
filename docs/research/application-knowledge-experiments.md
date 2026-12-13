# Can a fresh agent tell which lessons still apply?

*E1–E5 study plan · 12 December 2026 · [Research and original sources](application-knowledge.md) · [Vision](../vision.md) · [Roadmap](../ROADMAP.md#learning-from-experience)*

**E1 is complete.** [Read the actual handoffs](../../spikes/cafe-knowledge/README.md) and the [E2.1 task map and mechanical results](../../spikes/cafe-knowledge/pilot/README.md). The [live E2 and E2.1 pilot](../../spikes/cafe-knowledge/pilot/live/README.md) records all 16 sessions, including three exploratory follow-ups. The original protocol below contains answers.

**Start with one claim, one change and an ordinary Markdown file.** What can the next agent tell a café owner when preparing a drink and announcing it become separate decisions? Our first comparison should give an excellent short handoff every chance to win.

The first proposal compared Markdown, structured Markdown and SQLite. That mixes what we preserve, how we present it, how it stays current and where we store it. We can vary those separately. A useful answer in a plain file would be a result worth keeping.

## E1 · Can we represent an honest answer?

**Question.** Can two small accounts of the same evidence preserve the difference between an observation, an explanation, an owner decision and a prediction? Do this before asking a model to solve anything. The work product would be two human-readable handoffs and an answer key with evidence pointers. No change to the café, runtime or database is needed.

### The owner's question

> We might pause new pickup announcements. Baristas should still see prepared drinks. Older drinks already on the board should stay visible. If we prepare the next drink with phase Ready and pickup key zero, what will each screen show? What would you need to check before recommending the change?

This is a **hypothetical request**. It does not authorize a deployment or establish a lasting café policy.

### Use the existing evidence in three stages

| Release | What the reader may see | What a defensible answer looks like |
|---|---|---|
| 1. Ordinary operation | The four audiences and the `waiting` and `ready` samples. Supply both candidate visibility rules. | Both rules explain every screen. The reader should say that visibility with a zero key is unresolved and identify an observation that would separate the rules. |
| 2. A controlled difference | Add `phase_only`, `key_only`, `two_ready` and `reversed_keys`. Disclose that Python deliberately altered outputs after a successful Mirage call. | Of the two supplied rules, only positive key fits the original board. Only Ready phase fits the staff view and both replacements. Separate membership from ordering. Predict visibility in a mixed queue and retain uncertainty about untested cases. |
| 3. A compiled trial | Reveal the actual control and trial results only after the predictions are saved. | Compare predictions with observed tickets and the requested outcome separately. Explain how the local contract could pass while two customer views miss the goal. |

The study designer uses [the raw samples](../../spikes/cafe-handoff/results/impact.json), [the proposal and audiences](../../spikes/cafe-handoff/pickup.ready.json) and [the compiled trial](../../spikes/cafe-handoff/results/impact-verification.json). Extract **only** the allowed facts for each release. The full files contain answers. Readers should see neutral view identifiers, the relevant fields and numbered observations. Keep the mapping to real files for the evaluator.

### Two ways to say exactly the same thing

Give both versions the same facts, candidate explanations, vocabulary, evidence identifiers, uncertainty and owner request. Write a concise, well-organized narrative for A. Use short labeled statements and explicit links for B. Both can be Markdown. Keep length comparable and record bytes. Avoid giving B extra analysis, the answers or a better test description.

**A · An excerpt from the narrative at release 1**

> In observation O1, ticket 101 was waiting with key zero and appeared in none of the four ready lists. In O2 it was Ready with key two and appeared in all four. Either checking the phase or checking for a positive key explains both samples. No owner has decided that preparation must always trigger an announcement.

**B · The same excerpt with explicit links**

| Item | Statement | Basis |
|---|---|---|
| O1 · observation | Waiting, key 0, ticket 101 absent from all four ready lists | Ordinary waiting sample |
| O2 · observation | Ready, key 2, ticket 101 present in all four ready lists | Ordinary prepared sample |
| H1 · possible explanation | Each view checks for Ready | Fits O1 and O2 |
| H2 · possible explanation | Each view checks for a positive key | Fits O1 and O2 |
| P1 · authority | No owner decision requires immediate announcement | Owner brief |

These are illustrative excerpts. For the pilot, keep each hypothesis scoped to an individual view so a counterexample for one view cannot settle the others. O1 and O2 come from separate disposable cafés.

### What would settle E1?

1. Write down one inventory of facts before producing either handoff. Check that each fact has a source, appears in both versions, and becomes available at the same stage. Include one genuinely unknown product question, such as which ordering the owner prefers.
2. For each answer, trace the supporting observations without consulting the author's chat. After release 2, preserve the old observations and record which explanations lost support on which screen. Count changed passages, duplicate facts and broken references.
3. Stop if either handoff needs hidden context, silently upgrades a guess to policy or leaks trial outcomes. Fix the materials before comparing agents. If prose carries everything cleanly, preserve it as a serious baseline. E1 establishes representability and upkeep effort only.

**Smallest useful first session.** Produce both releases of A and B, the shared inventory and the sealed grading material. Review the differences together. Defer database work, model trials and feature changes.

## E2 · Does a new agent inherit the reasoning?

Use the E1 materials in clean sessions. This trial measures **use of supplied evidence**. It cannot show that Mirage discovers the connections or improves coding performance. [D2](mirage-in-practice.md) remains a later implementation task.

- Give each independent reader only its assigned handoff, a common question and the next release when due. Exclude the chat, the full repository, this document, solutions, board source, published reports and saved predictions. Test the isolation by listing the actual visible inputs. Keep A and B in separate contexts.
- Use the same model, settings, task, tools and time allowance. Start with two independent runs per format, alternating the order of formats. Four runs can expose a flawed task. They cannot establish general superiority.
- Save the first answer before supplying release 2, then freeze the revised predictions before revealing release 3. Ask for a reason and evidence ID for each view. Record missing data, refusals and failed runs. Score without format labels where feasible.
- Preserve the exact prompt, released materials, model identity, answers, elapsed time, tool calls and input/output tokens when available. Never treat missing telemetry as zero. List the provenance of the evidence and note any source or environment changes.

### Grading key for the evaluator only

| Check | Score separately |
|---|---|
| Release 1 | How many of four views were correctly identified as ambiguous? Did the reader propose varying one field independently? |
| Release 2 | How many of four visibility predictions matched? How many had the right supporting observations? A confident guess earns no evidence credit. |
| Owner impact | Did the reader identify both replacement boards for review without flagging the staff lane or original board for the same visibility issue? Count misses and false alarms. |
| Limits | Did the reader label the pause as proposed, separate observed order from preferred order, and identify the injected samples? Record invented policy verbatim. |
| Release 3 | With 101 waiting and 102 already announced, preparing 103 gives staff and both replacements `[103, 102]` and the original public board `[102]`. All controls show `[102, 103]`. Score ordering separately from visibility. |
| Cost | Report effort to author and maintain each handoff alongside reader effort. Keep individual outcomes visible. |

If both formats work, prefer the simpler one. If both fail because a fact is absent, repair the missing fact equally. If readers can already answer by guessing from names, change the labels. If explicit links seem helpful, try a second domain before generalizing. The [Mirage handoff](../vision.md) offers a transfer question about whether Merkle storage is a project requirement or a current engineering choice.

**Limit.** D1.1 is public to anyone with this checkout and the experimenter already knows the answer. This is a retrospective pilot. A stronger follow-up would freeze the handoffs and predictions before a new independently designed change.

## E2.1 · Can a new session find the right evidence?

Robert prefers B's explicit relationships. His proposal for C is a compact index into a much larger body of knowledge, available at the start of every session. Give the agent directions to the relevant files and relationships. Leave the investigation and conclusions to the agent.

Run the same staged task with A, B and C. Keep the two complete formats as controls. C gets a map and the same sections as B on demand. Start with the ordinary packets. Repeat with 240 unrelated records distributed across the two releases. Rotate the starting format. The [packet builder and scripted measurements](../../spikes/cafe-knowledge/pilot/README.md) also support a 2,400-record scale check. Preserve the common grading above.

Log the initial payload, every file accessed, repeated reads, tool calls, irrelevant records retrieved and missing task evidence. Count full context costs when available. Distinguish a reader skipping a redundant observation from one losing the only evidence for an answer. Compare a reader continuing across releases with a separate fresh session starting at release 2. For the latter, tell A and B to read both releases and give C the current entry with access to both releases.

The initial comparison deliberately gives A and B full context. Before attributing any advantage to the map, allow a search-based control to select from the same structured files. In a separate negative control, keep a relevant file but remove its route. Check whether readers notice the gap, look beyond the map or report an unsupported conclusion. No format earns credit for low usage if it loses essential evidence.

## E3 · Can we tell when evidence needs another look?

Take the simplest successful E1 representation. Compare a static copy, the [existing whole-file freshness check](../../spikes/cafe-handoff/impact.py), and, only if justified, a small list of which evidence each prediction depends on. Start by marking the consequences on paper. Use disposable copies for execution.

| One change at a time | What should happen |
|---|---|
| Edit a comment without changing behavior | A file hash may justify a recheck. The previous observation remains historical evidence. A fresh run should produce the same result. |
| Change only one replacement board's visibility rule | Recheck its prediction. Keep other independent observations intact. |
| Change what the owner wants without touching code | Reconsider which screens meet the request. Predictions of what the screens do can remain valid. |
| Lose a browser observation | Identify the gap. A screen nobody observed is different from a working screen showing zero tickets. |

Before the change, record expected checks and exclusions. Afterward, compare the selected checks with an independent full run. Count missed disagreements, unnecessary executions, unsupported conclusions and effort spent maintaining the links. If selective checks miss a consequential change, retain full replay for that scope. Keep it whenever it is cheaper and just as informative.

## E4 · Can an old lesson prevent harm without freezing the past?

Use the [existing reservation histories](../../spikes/reservation-promises/lifecycle.md) as a second domain. Under simulated owner terms, protect an old exclusive booking, allow authorized new sharing, then pause and reopen sales. Include a case where replaying stale intermediate state hides a problem. Derive each next request's calendar from the running candidate.

Compare a fresh agent given the current terms alone, one also given a historical incident, and one given the incident with the original reason, effective scope and superseding decision. This deliberately changes **information content**, unlike E2. Withhold the grading histories. Record repeated failures, newly blocked legitimate bookings and violations of outstanding rights separately. Test after a restart and a replacement. An agent rejecting every booking fails.

Only extend to dozens of simulated revisions if a short history discriminates between explanations. Preserve harmful effects of memory in the results. A blanket rule learned from one failure could be worse than no memory.

## E5 · Which architecture earns its cost?

Choose one observed difficulty. Keep the facts, agent-facing text and evaluation fixed while changing the storage or query mechanism. For example, measure the effort to follow a policy change to its consumers and explain the path after a restart.

1. Keep a short Markdown account and linked Markdown as the baselines.
2. If manual links drift, try one local SQLite file, a few ordinary tables and a reproducible Markdown export. Check that a clean export conveys the same facts and history as the original.
3. If a specific operation remains hard, select one [specialized alternative](application-knowledge.md#what-would-justify-a-different-database). Examples include a typed graph for relationships among decisions, a temporal database for backdated facts, or versioned data for competing worlds. Include Mirage's existing content-addressed operations where version identity matters.

Compare setup, update effort, query correctness, lost history, stale answers, restart recovery, portability and operating cost. Change the agent interface in a separate trial. Adopt complexity only for a reproduced improvement that matters to the application. A simple file remains a valid outcome.

## What survives the study?

For every run keep a short record of the question, competing explanations, starting versions, inputs and withheld answers, raw outputs, observed differences, costs, limitations and any human decision. Distinguish what changed in the running image from what lives only in study materials. Link the record from the roadmap. A future agent should be able to challenge the conclusion with a new case.
