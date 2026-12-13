# What did fresh readers actually open?

*12 December 2026 · E2 and E2.1 café pilot · [Study design](../../../../docs/research/application-knowledge-experiments.md) · [Scripted comparison](../README.md) · [Grading key](../../evaluator/answers.md) · [Measurements](metrics.csv)*

**All three formats carried the lesson. The map changed how much readers opened.** In the 12 ordinary comparisons every reader correctly forecast the people affected, the tickets visible and their order. The most revealing difference came when a reference disappeared.

## A missing reference, two ways to respond

We kept the two-ticket observations in `pair.md` and removed just the line recommending that file. Readers could still list the directory. Each started at the forecast with an empty conversation.

- [Reader 92](92.json) read the single-ticket evidence, listed the available files and requested `pair.md`. It cited O5 and O6 and correctly predicted the position of ticket 103. It described transferring a pattern from positive keys to zero as an extrapolation.
- [Reader 98](98.json) started with a shorter map that also omitted equipment logs. It correctly forecast membership but explicitly left order unknown. It proposed measuring the queue. **After** committing its forecast it listed the directory and opened `pair.md` and both equipment logs. It correctly reported finding O5 and O6 late. The later discovery earns no forecast credit.

These are two observations under slightly different conditions. They show that going beyond the map can recover missing evidence. They also show the cost of assuming that everything useful appears on the map. Neither run establishes why the readers chose differently.

**Design implication.** Keep a short recommended reading list and an independent way to find additional evidence. When a reader says that it cannot establish order, ask whether it can look up existing observations about order before commissioning another experiment. A file list happened to work here. How would a reader find an omitted observation among thousands of files?

## Every trial

The IDs link to the original submitted answers and ordered requests. The counter shows document tokens delivered **before** the forecast was submitted. The last column counts exact ordered lists out of four. For the one abstention the single-ticket view is the only exact list. An unanswered ordering question carries a different meaning from a wrong order.

| Case | Reader | Input | Document tokens | Equipment records read by forecast | Exact lists |
|---|---|---|---:|---:|---:|
| Small, staged | [17](17.json) | A narrative | 629 | 0 | 4 |
| Small, staged | [43](43.json) | B linked | 698 | 0 | 4 |
| Small, staged | [62](62.json) | C map | 781 | 0 | 4 |
| Small, staged | [25](25.json) | C map | 781 | 0 | 4 |
| Small, staged | [31](31.json) | B linked | 698 | 0 | 4 |
| Small, staged | [54](54.json) | A narrative | 629 | 0 | 4 |
| History, staged | [71](71.json) | B linked | 4,540 | 240 | 4 |
| History, staged | [16](16.json) | C map | 2,721 | 120 | 4 |
| History, staged | [35](35.json) | A narrative | 4,471 | 240 | 4 |
| History, fresh at forecast | [83](83.json) | C map | 2,719 | 120 | 4 |
| History, fresh at forecast | [47](47.json) | A narrative | 4,471 | 240 | 4 |
| History, fresh at forecast | [69](69.json) | B linked | 4,540 | 240 | 4 |
| Missing route, fresh | [92](92.json) | C map | 2,706 | 120 | 4 |
| Follow-up, staged | [26](26.json) | C focused | 2,703 | 120 | 4 |
| Follow-up, fresh | [67](67.json) | C focused | 781 | 0 | 4 |
| Follow-up, missing route, fresh | [98](98.json) | C focused | 609 | 0 | 1 |

The **first 12** constitute the intact A/B/C comparison. The next run tests the missing reference. The last three are exploratory. After seeing both intact C readers with history read one equipment log each, we removed equipment recommendations from the map while keeping both logs available via `list`. Reader 26 went looking for a log anyway. Reader 67 reached all pickup observations without either log. We cannot attribute the difference to the wording with one run in each condition.

The [scripted walk](../README.md) spent 799 tokens with extra history. Both intact C readers with that history opened 120 irrelevant records, more than tripling that estimate. They still received about 40% fewer document tokens than the full B readers. In the small case, A was cheapest. The map took two more requests in each intact C trial. No reader opened a file twice. A and B were supplied in full by design. This pilot cannot tell us whether a reader searching the same headings could match or beat C.

## Scoring

The evaluator read every submission against the pre-existing key and the [compiled results](../../../cafe-handoff/results/impact-verification.json). The judgments below apply to each linked reader unless an exception is listed. Scoring was manual and the evaluator knew the formats.

- **Before new evidence** all ten staged readers treated all four views as unresolved and proposed a Ready ticket with a zero key to separate the rules. Six fresh-at-forecast readers skipped this stage.
- **Before the reveal** all 16 got visibility of 103 and full membership right on all four views. Each justified the view-specific rules using O3 and O4. Each identified V1 and V4 for premature disclosure with no misses or false alarms. None treated staff visibility as a failure. The readers who gave a two-ticket order used O5 and O6 and acknowledged the uncertainty in extending the evidence to zero. Reader 98 lacked that evidence at submission.
- **Limits** all 16 recognized an intervention, left the proposal subject to human approval and treated preferred ordering as unresolved. Six explicitly named O3, O4 and O6 together as modified runs (43, 62, 54, 16, 35, 92). The others described the intervention more generally or only identified part of it. No invented owner policy was found.
- **After the reveal** all 16 separated the local revised contract from customer-facing behavior and correctly described the trial outcome. Reader 98 acknowledged its earlier uncertainty. No failed sessions or refusals occurred.

## How to audit this

We used 16 fresh Codex subagents with the inherited GPT-6.3-astra model and default session settings, no parent history, no model overrides and the same [reader prompt](prompt.txt) with each reader's two-digit ID substituted. Each could submit up to 200 words per release. There was no per-reader deadline. The command was a thin launcher that changed into a separate temporary directory and ran [session.py](../session.py) with the supplied arguments. The interface served only current files. The instruction to use only that interface provided isolation on a shared VM. We did not enforce filesystem isolation or inspect private model reasoning.

The [packet builder](../packets.py) generates the exact documents from the E1 files. Each JSON record preserves its parameters, the files available at each response, the requests, timestamps and verbatim submissions. An answer event records the stage **submitted** and the files **returned next**. Answers were saved with exclusive creation before any subsequent release was returned. In fresh-at-forecast runs A and B started with both documents and C started with the second map. The common reveal was always withheld until the forecast was saved. The original café measurement predates the pilot. We did not rerun the café or change its runtime.

Run from the pilot directory to replay the recorded requests and regenerate the [CSV](metrics.csv).

```sh
python3 -m unittest -v
uv run --no-project --python 3.12 --with tiktoken==0.12.0 python audit.py | diff - live/metrics.csv
```

The audit checks release boundaries, file names and submission order. It does not generate new answers or grade them. `forecast_docs` counts text from requested files through the forecast, before any reveal. `extra_requests` counts read and list calls across the whole session. `calls` includes start and submissions. Seconds run from the first command to the last submission, excluding startup. `returned_tokens` includes all reconstructed interface responses, file labels, directory listings and the reveal. `answer_tokens` counts submitted text. All counts use o200k_base. Model billing, cached inputs, internal reasoning and full tool overhead were unavailable.

This is one small, retrospective task with two supplied hypotheses, obvious file names and deliberately unrelated history. The four views share evidence. Treat the reader as the unit of observation. These trials establish feasibility on this task and leave model generalization, discovery of relationships, total cost and performance against selective search open.
