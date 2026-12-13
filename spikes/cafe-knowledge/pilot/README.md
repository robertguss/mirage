# A map for a new session

**Task** — A café owner wants to pause pickup announcements. A new reader has no memory of the café and needs to find the relevant evidence. Can we give them a short, useful starting point without deciding the answer for them?

**Follow-up** — [See what 16 fresh readers actually opened](live/README.md), including one reader who recovered an omitted file before forecasting and one who found it afterward. The scripted comparison below is the baseline.

## Try the map

Start with the [queue and forecast question](../linked/02.md#your-forecast). Open only what you need.

| To check | Follow |
|---|---|
| What the owner proposed and what is undecided | [P1](../linked/01.md#p1) |
| Who uses each screen and how it was observed | [Views](../linked/01.md#views) |
| Which rules are in contention | [H1 and H2](../linked/01.md#possible-explanations) → [O1](../linked/01.md#o1) and [O2](../linked/01.md#o2) |
| What happened when one field changed | [One drink](../linked/02.md#one-drink) → [O3](../linked/02.md#o3) and [O4](../linked/02.md#o4) |
| What happened with two drinks | [Two drinks](../linked/02.md#two-drinks) → [O5](../linked/02.md#o5) and [O6](../linked/02.md#o6) |

This table opens the original sections for human inspection. The [packet builder](packets.py) gives a reader separate Markdown files so it can fetch one section without loading its neighbors. The pickup routes are hand-authored. The experimenter picked the task and chose what belongs on the map. Mirage has no automatic way yet to derive these relationships from a request or an implementation.

## What we tested

**E2.1, mechanical checks.** We tested the same task at three history sizes. A receives the [complete narrative](../narrative/01.md). B receives the [complete structured account](../linked/01.md). C receives the owner request, a map and access to the exact sections of B. In the larger cases, each release adds a synthetic café equipment log to A and B and links to the identical log in C. The log includes observations, proposed work and maintenance decisions. These records were deliberately unrelated to pickup.

For C, a [scripted reader](measure.py) starts with just the name of the current file, `02.md`. It follows file references recursively, skips the route labeled equipment log and counts each read once. This visits the prior map and all five detail files, including every observation from O1 to O6. Both initial questions and all relevant details count. The compiled reveal is withheld equally.

| Synthetic records across both releases | A, full | B, full | C, both entry files alone | C, entries plus pickup details | C, everything |
|---:|---:|---:|---:|---:|---:|
| 0 | 629 | 698 | 294 | 781 | 781 |
| 240 | 4,471 | 4,540 | 312 | 799 | 4,641 |
| 2,400 | 38,968 | 39,037 | 312 | 799 | 39,138 |

These are document token counts under `o200k_base`, measured per file. An entry alone is insufficient. A and B require two file reads in this protocol. C visits seven files for pickup and nine if it reads both logs. Tool calls can batch files. No wall time, tool overhead, model input, output or accuracy is implied.

**The small case favors A on size.** In the larger cases we saved context by avoiding two irrelevant files. The 799 stays constant because we grew the contents of the same two logs. Adding more topics or more relevant evidence could grow the map and the reading cost. An agent allowed to search A or B by heading could also skip the logs. This comparison cannot establish that a map beats search, or that readers will choose well.

## A working link can still leave a gap

We ran two negative controls on disposable copies. Removing the file `pair.md` left a reference that failed on read. Removing just the route to `pair.md` left every remaining link valid. The walk still reached the proposal, views, hypotheses and O1–O4. It missed O5 and O6, the only pair observations. The file was still there.

We detected this because the evaluator independently knew which observations belonged to this task. A reader with only the map lacks that knowledge. This is a useful tension for Mirage. A map should help the reader find evidence and give the reader a way to investigate what the map may have missed. The [live omission trials](live/README.md) tested whether a fresh reader noticed the gap.

## Reproduce

Run from this directory. The packet builder, byte counts and tests use Python 3.10+ and its standard library. The last command uses an optional tokenizer in an isolated environment.

```sh
python3 test_packets.py
python3 measure.py
python3 packets.py C 2 --history 120
uv run --python 3.12 --no-project --with tiktoken==0.12.0 python measure.py --tokens
```

To inspect a new reader directory containing two releases, run the following commands. Pick A, B or C. The history argument counts entries **per release**.

```sh
dir="$(mktemp -d)/reader"
python3 packets.py C 1 "$dir" --history 120
python3 packets.py C 2 "$dir" --history 120
ls "$dir"
cat "$dir/02.md"
```

For live trials, issue release 1 alone, save the reader's answer elsewhere, issue release 2, freeze the prediction, then issue release 3 with the same arguments. The builder checks earlier packet contents and refuses to overwrite them. It cannot check whether answers have been saved or prevent access to a shared checkout. The [reader protocol](../../../docs/research/application-knowledge-experiments.md) specifies the isolation and grading requirements. Keep the evaluator files and this document out of the reader context.
