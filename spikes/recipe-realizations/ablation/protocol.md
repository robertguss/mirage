# C1.1 · Does an example communicate the same thing as a decision?

*Plan recorded before sending the briefs. Follow-up to [C1](../README.md) at 3471216.*

Use the same editorial problem, target language (Go), owner policy, evaluator and corpus as C1. Keep the recipe revision number constant at 1. Vary two pieces of information independently. The **example** is the one additional V2 history. The **decision** is the entire V2 owner decision including the explanation. Every worker gets the two original examples.

| Input | Extra example | Owner decision | Work directories |
| --- | --- | --- | --- |
| Neither | No | No | h1, h7 |
| Example | Yes | No | h2, h5 |
| Decision | No | Yes | h3, h8 |
| Both | Yes | Yes | h4, h6 |

Give each of eight fresh agents a separate directory, no parent messages and the [same instruction](prompt.txt) with the directory substituted. The workers share a model family and machine. Directory separation is by instruction. Freeze their code and notes without coaching. Record any execution or interface failure. Reruns test reproducibility of the programs. This is a pilot with two draws per condition, not an estimate across models.

**Primary measure.** Count complete histories that disagree with the simulated owner after excluding every exact example from either recipe for every program. Keep the exhaustive short histories and targeted longer histories separate. Count a history once regardless of subsequent divergence. These cases are related and include extensions of the example.

**Diagnostic.** Ask what happens when A leaves *before* B endorses. The additional example shows A leaving *after* B endorses. Preserving every vote passes the latter and fails the former. Check prompt examples, prefix consistency, the permissive V1 bound, shortest disagreements and the questions the agents raise. Compare with continuous membership, permanent votes and the owner's completed approval policy. If everyone agrees, report it. Reuse C1's small Mirage projection only for the two diagnostic histories. It cannot establish conformance of Go code.

Stop after this comparison for a project-wide review. No further editorial iterations or production changes.
