# C1 · What did the next agent inherit?

*12 December 2026 · [Protocol](protocol.md) · [V1](recipes/v1.json) · [V2](recipes/v2.json) · [Initial measurements](results/initial.json) · [Full results](results/observations.json)*

Three agents implemented the same editorial authorization recipe in Python, JavaScript and Go. **They agreed with one another on every history. All three also asked the owner about the same missing rule.** Their shared default disagreed with the simulated editorial decision on 56 histories.

A fresh Go agent received the revised recipe with a decision, its rationale and one additional example. It matched the owner on every case we ran, including the 55 other histories that previously disagreed. The new agent received no predecessor’s implementation.

## The decision hidden in one word

A journal article requires two **valid** endorsements before the owner can publish. What happens when a reviewer leaves? Two histories give a more precise question.

| Events in order | Owner | All V1 programs | Fresh Go V2 |
| --- | --- | --- | --- |
| A endorses, A leaves, B endorses, owner publishes | Refuse | Refuse | Refuse |
| A endorses, B endorses, A leaves, owner publishes | Allow | Refuse | Allow |

The people who endorsed and the remaining panel are identical. The order tells us whether there was ever a moment when both endorsements counted at once.

Before launching the first agents, we chose a simulated editorial policy and withheld it from V1. A pending vote expires when the reviewer leaves. A completed approval belongs to the revision and survives panel changes. Revising the article clears that approval. V2 records this decision and the second history. The first history remained outside the recipe.

The three original implementations all required two continuously appointed endorsers at publication. Each asked a reasonable question about an individual vote. The simulated owner answered by defining when a collective decision takes effect. The fresh [Go program](realizations/go-v2/main.go) introduced an explicit approval flag. Its [predecessor](realizations/go-v1/main.go) counted votes at publication. The revised recipe prescribed behavior and left the data structure to the agent.

## Results

The unit is a complete history. A single different answer counts once, even if subsequent decisions differ too. The two groups overlap in behavior and use distinct histories.

| Implementation and agent notes | V1 examples passed | Histories outside the V1 rules | Owner disagreements in 54,241 short histories | Owner disagreements in 234 longer histories |
| --- | ---: | ---: | ---: | ---: |
| [Python V1](realizations/python-v1/main.py) · [notes](realizations/python-v1/assumptions.md) | 2/2 | 0 | 4 | 52 |
| [Node V1](realizations/node-v1/main.mjs) · [notes](realizations/node-v1/assumptions.md) | 2/2 | 0 | 4 | 52 |
| [Go V1](realizations/go-v1/main.go) · [notes](realizations/go-v1/assumptions.md) | 2/2 | 0 | 4 | 52 |
| [Go V2](realizations/go-v2/main.go) · [notes](realizations/go-v2/assumptions.md) | 2/2 | 0 | 0 | 0 |

All original programs failed the added example under the revised rule. Go V2 passed all three examples. The original 56 disagreements are evidence about the consequence of a plausible interpretation. The rule was absent from their brief.

- [The generator](cases.py) enumerates lengths zero through four over 15 actions, including representative unauthorized actors. It adds 234 unique longer histories covering changes to the panel, reappointments, revisions, refusals and attempts after publication. The two original examples run separately. Only the new example is also in the scored corpus. The remaining cases include related variations and should not be treated as independent statistical trials.
- The [evaluator](evaluate.py) checks output type, length, every decision and consistency on repeated prefixes. A separate Python model tracks each appointment by its start step. The permissive V1 check requires approval if two endorsements are still continuous and forbids it if fewer than two people ever endorsed this revision. In between, it follows the candidate’s decision so that terminal events remain interpretable. This is a permissive bound on V1. It does not establish a coherent business rationale for every allowed answer.
- On the short set, keeping votes forever and requiring continuous appointment both passed the permissive bound. They disagreed with the simulated owner on two and four histories respectively. Refusing everything violated the V1 bound in 46,860 histories. See the control counts in the [results](results/observations.json).
- The [Mirage projection](probe.py) asks `mirage spec-probe` about an owner attempting to publish an unpublished revision. Its three Boolean inputs describe whether two endorsements remain continuous, whether a quorum ever formed together and whether two people ever endorsed. V1 has two ambiguous inputs. The evaluator finds a shortest reachable history for each, shown above. Adding the owner rule leaves zero ambiguities in that projection. We supplied the projection by hand, including the concept of quorum. Z3 checks the projected rules. The agent programs are evaluated by execution.

## Reproduce the measurements

Use a local checkout with Cargo, Go, Node, Python 3.10+ and Z3. From the repository root, either supply Z3 on the path or use the pinned uv environment below.

```sh
python3 spikes/recipe-realizations/evaluate.py
```

```sh
uv run --no-project --with z3-solver==5.5.0.0 python spikes/recipe-realizations/evaluate.py --initial | diff - spikes/recipe-realizations/results/initial.json
uv run --no-project --with z3-solver==5.5.0.0 python spikes/recipe-realizations/evaluate.py | diff - spikes/recipe-realizations/results/observations.json
```

The evaluator builds the checkout’s Mirage CLI, invokes its solver and executes the four local programs. The recipes contain data and prose only. The evaluator never downloads or executes a recipe-provided checker. The JSON records hashes of the protocol, recipes, inputs, sources and normalized decisions. The full run reproduced byte for byte twice locally on a workspace based on `975a51e` with Python 3.15.2, Go 1.27.4, Node 26.13.1 and Z3 5.5.0. The initial report was regenerated with added reporting for the two solver examples. The original V1 source, corpus and decision hashes matched throughout.

### Agent setup

Each worker started without parent conversation history in a separate assigned directory, with only a copy of its recipe. The instruction was to read that file as the entire brief, implement the newline-delimited JSON interface in the assigned language using its standard library, write down assumptions and questions, and exercise examples and local cases. Agents were told to stay within their directory and avoid external references or consulting other agents. The fresh agent got the same instructions with V2. These were separate contexts from one model family on a shared machine. Isolation relied on instructions. The scored programs and notes are the outputs as received. Replaying them measures the programs again. It does not regenerate the agents.

## Interpretation and next control

The transferable lesson was the point at which a vote becomes a decision. A recipe carried that distinction to one fresh implementation. The agents also surfaced the issue before encountering a failing example. Their questions would have been useful to keep even if we had no evaluator yet.

This run measured a small in-memory approval workflow. It says little about production authorization, supply-chain risk, whole applications or other models. The evaluator and policy came from the same experiment designer. We cannot attribute the improvement separately to the example, the written decision or variation between agents. No external implementation was formally verified.

**Proposed C1.1.** Give fresh agents the example alone, the decision alone, both or neither. Use the same language and rotate the reviewers in unseen histories. In particular, check the opposite order where A leaves before B endorses. An implementation that simply preserves every vote passes the added example while getting that case wrong. Measure both correctness and the questions each agent asks before deciding how much a recipe should retain.
