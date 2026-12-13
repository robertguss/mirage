# C1.1 · What did the example teach?

*12 December 2026 · [Plan](protocol.md) · [Agent instructions](prompt.txt) · [Measurements](results.json) · [Evaluator](../ablate.py) · [C1](../README.md)*

**The example changed the kind of mistake.** Both agents who received only the extra example corrected all 55 mistaken refusals from the original brief. They also allowed publication in 36 other histories where the simulated owner would refuse it. Both agents explicitly asked about the missing distinction in their notes.

## What changed

All eight fresh agents wrote Go from the same baseline recipe, including its two original examples. Each received one of four variations. We held out the same 54,474 histories from the examples in every condition. Entries below are per program. The two runs in each row agreed on every event in the corpus.

| Extra information | Programs and notes | Short disagreements out of 54,240 | Longer disagreements out of 234 | Behavior on the corpus |
| --- | --- | ---: | ---: | --- |
| [Neither](inputs/neither.json) | [h1](programs/h1/assumptions.md), [h7](programs/h7/assumptions.md) | 3 | 52 | A departing reviewer loses their vote, even after approval |
| [Example](inputs/example.json) | [h2](programs/h2/assumptions.md), [h5](programs/h5/assumptions.md) | 2 | 34 | Every vote survives departure |
| [Decision with rationale](inputs/decision.json) | [h3](programs/h3/assumptions.md), [h8](programs/h8/assumptions.md) | 0 | 0 | Only completed approval survives departure |
| [Both](inputs/both.json) | [h4](programs/h4/assumptions.md), [h6](programs/h6/assumptions.md) | 0 | 0 | Only completed approval survives departure |

The supplied example shows A endorsing, B endorsing, then A leaving. Approval is complete and survives. Reverse the middle two events and the votes never overlapped. That second history is the shortest disagreement for the example-only programs. The agents correctly identified the importance of event order while choosing a default the owner would have reversed.

All eight programs passed every example they received, agreed on repeated prefixes and stayed within C1’s permissive V1 bounds. Both agents in the first row asked about removal or reappointment. Both in the second row asked specifically about leaving before a second vote. All four given the decision reported no unresolved question. This is a reading of the [agents’ notes](programs/), separate from executable scoring.

**Design implication.** Preserve a reproducer with the decision and its scope. The decision guided fresh authors here. The example gives a future evaluator a cheap way to detect a reversal. Record open questions alongside provisional defaults. Our evaluator treated the owner’s answer as given. A real project may have no answer yet.

## What ran

From the repo root, with Python 3.10+ and Go installed, run the following command to repeat the scoring.

```sh
python3 spikes/recipe-realizations/ablate.py | diff - spikes/recipe-realizations/ablation/results.json
```

The script compiles the eight frozen programs in a temporary directory and checks their answers against the [C1 model](../cases.py). It verifies the recipe differences and the hash of C1’s full corpus. It reuses the two previously recorded Mirage solver inputs, finds matching histories and records the programs’ answers. No fresh solver result or formal verification of Go is implied.

The three examples in V2 run separately. Only one occurs verbatim in the 54,475-history C1 corpus. That history is excluded from the primary counts for everyone. Many other histories are related variations. The first wrong response determines the direction of a mistake. Comparing all four pairings across the first two rows confirms that the sets of mistakes are disjoint. The paired analysis was added after seeing the initial counts. The original scores were unchanged.

The agents used separate contexts and assigned directories on one machine. Prompts prohibited reading other directories. The design relied on instruction compliance. Code and notes were copied as returned. Independent scoring repeated byte for byte. Re-running the command evaluates the same programs, without sampling new agents.

Two agents per condition from the same model family and one purpose-built rule are a small pilot. The decision and its rationale traveled together, so their separate contributions remain unknown. The history counts describe the coverage of these programs. They do not estimate the likelihood that an agent will make a mistake. We found no extra accuracy benefit from including the example alongside the decision on this corpus.

**Stop here.** The [project review](../../../docs/research/mirage-in-practice.md) turns to the other parts of Mirage.
