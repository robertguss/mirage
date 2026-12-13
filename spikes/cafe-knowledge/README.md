# E1 · What does the next agent inherit?

**The original two formats.** These four short files describe the same café in two ways. Read across a row to compare the writing. Read down one column to experience the update. [C adds a task map](pilot/README.md) over B's evidence and tests how much a new session would need to read.

| When to read | A · Narrative | B · Explicit links |
|---|---|---|
| Start with ordinary operation | [01.md](narrative/01.md) | [01.md](linked/01.md) |
| Keep 01 open and add the new evidence | [02.md](narrative/02.md) | [02.md](linked/02.md) |

Try answering the owner after the first row. When you read the second row, notice which sentences you would keep, which conclusions you would change and whether you needed anything outside those files. Do the links help you check a claim, or would the IDs alone suffice?

## What we learned by writing both

**The scope of a claim determines how long it stays useful.** “Both explanations fit O1 and O2” can stay in the record forever. “Both explanations fit” needs review each time evidence arrives. The second release adds four observations without editing either original account. The evaluator records separately which explanations still fit each view.

Both formats can express this distinction. The narrative uses observation IDs too. The linked version adds headings, bullets and navigable references. This comparison bundles those presentation choices. It cannot isolate the effect of hyperlinks or tell us yet which format an agent will use more accurately.

| Manual upkeep and size | A | B |
|---|---:|---:|
| Release 1, UTF-8 bytes | 1,395 | 1,343 |
| Release 2 addition, UTF-8 bytes | 1,420 | 1,487 |
| Cumulative bytes before reveal | 2,815 | 2,830 |
| Earlier passages edited on update | 0 | 0 |
| Observation records repeated | 0 | 0 |
| Markdown links at start + added | 0 + 0 | 4 + 3 |
| Broken links after update | 0 | 0 |

Count a duplicate when the same observation's input and result are stated in full a second time within a format. Reusing an ID, mentioning a baseline or supplying the new queue in the question counts as a reference or task input. File sizes include markup, prompts and final line breaks. Recheck with `wc -c narrative/*.md linked/*.md` here. Authoring time per format and model token costs were not measured.

**Checks performed.** Compared the prompts, audience mapping, candidate rules, status, unknowns and staging with the shared inventory. Checked the six observations against the saved decisions and all 24 browser lists, followed the two reconstructed ticket states through the procedure, resolved all reader links and checked the compiled trial's evidence digest. The café recorded only the last decision in each two-ticket run. Both handoffs disclose the reconstruction.

## Where this lives

The files are hand-written descriptions of [D1.1](../cafe-handoff/impact.md). The runtime did not produce the descriptions, update itself or store this lesson. No café, database or operation changed. The earlier experiment had already run when we designed E1. The answer was known to the author.

## Evaluator materials contain answers

- [Inventory and view mapping](evaluator/inventory.md) traces the allowed facts to their sources.
- [Grading key](evaluator/answers.md) tracks what changed after each release and separates prediction from owner intent.
- [Shared reveal](evaluator/reveal.md) gives the compiled outcome and final question.

**Reader boundary.** The [map checks](pilot/README.md) used a scripted walk. [The 16 live sessions](pilot/live/README.md) record the choices actual readers made. These folders provide organization only. Anyone with repository access can see the answers.

For a future trial, start each reader in a clean context outside this checkout. Copy only the assigned `01.md` under that neutral name. Verify the visible inputs. Save the answer. Add that format's `02.md` beside it so relative links work. Freeze the forecast. Only then supply the shared reveal as `03.md`. Keep the chat, this page, the other format, the key and the source files out of the session.
