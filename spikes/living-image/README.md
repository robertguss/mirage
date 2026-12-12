# Can Mirage carry a living application image?

An order arrives. Both warehouses have stock. The contract says to ship one unit. **Which warehouse should ship it?** Keeping that choice open turns out to matter even in a nine-state system.

This is a small experiment in [software as an organism](../../docs/organism-thesis.md). It uses the current Mirage CLI and a separate Python runner. It leaves the compiler and production storage format alone.

## Run it

From the repository root, use Python 3.10+, Node.js, Cargo, rustc and Z3. If Z3 is already on `PATH`, use `python3` in place of the `uv run … python` prefix.

```sh
mkdir -p tmp/living-image
uv run --no-project --with z3-solver==5.5.0.0 python spikes/living-image/run.py \
  --save tmp/living-image/day-5.json > tmp/living-image/results.json
cat tmp/living-image/results.json
```

Try a different sixth day using only Python, the [runner](engine.py) and the image. Each inner array holds one day. The runner writes the new image to standard output.

```sh
printf '%s\n' '[["Order","RestockEast","Order"]]' |
  python3 spikes/living-image/engine.py tmp/living-image/day-5.json > tmp/living-image/day-6.json
python3 -c 'import json,sys; print(json.load(sys.stdin)["last_day"])' < tmp/living-image/day-6.json
```

## 1. How much is missing from perfectly recorded behavior?

The [warehouse rule](warehouse.mir) answers a question about a **proposed action**. Given stock and an event, is this action legal and where does it lead? An order must ship from a stocked warehouse or be declined if both are empty. A delivery fills its destination to two units.

[Build the image](build.py) by checking the Mirage contracts with Z3 and evaluating all 9 stock states × 3 events × 4 actions. There are 31 legal transitions for 27 inputs. Four inputs each have two valid answers. That leaves **16 deterministic policies** that use current stock and event alone.

* [Python](west.py) prefers west. [JavaScript](east.mjs) prefers east. Each process answers every input once. We check and store its answers as a table. During simulation the runner applies the selected action through the image's rules.
* If we keep exactly the Python answers, we can replay **all** its decisions. We also erase four legal transitions. With one unit at each warehouse we would now reject an east shipment that leaves one unit in the west.
* The image carries two small regression checks. One protects that east shipment. The other forbids declining an order with both warehouses full. The [experiment](run.py) deliberately breaks each rule in a copy and checks that reopening it fails for the expected reason.

For the reverse direction, [generate Rust](project.py) with just the allowed transitions. The test passes the generator a file containing only `rules`. It compiles a mixed policy and checks its action **and** destination on all 27 inputs. It differs from both supplied implementations. This is finite table generation. The choice of policy index 5 is arbitrary.

```sh
python3 spikes/living-image/project.py tmp/living-image/day-5.json > tmp/living-image/dispatch.rs
rustc --edition=2021 tmp/living-image/dispatch.rs -o tmp/living-image/dispatch
printf '4 Order\n' | tmp/living-image/dispatch
```

State 4 has one unit at each warehouse. The result `ShipEast 3` leaves one unit in the west.

## 2. Can we change how the system adapts?

The [selector](select.mir) is a second state machine written in Mirage. Both versions begin with Python. Each day the runner commits the previously chosen policy's actions and simulates the other policy from the same opening stock. The higher shipment count determines the day's winner. Tomorrow's choice can use only completed days.

* **Follow** picks today's winner for tomorrow and stays put on a tie.
* **Revised** starts with Follow. After day five the harness installs a different selector table, preserving the live state. Both tables track whether consecutive winners repeat. A counter starts at two, rises on repeats and falls on changes, bounded from zero to four. A tie breaks the pair. Below two the revised selector picks the opposite of today's winner. It keeps the current policy on ties. The first new vote is at the end of day six.

There are 30 days of 100 events per run. Each event has a 55% chance of being an order. Deliveries favor one warehouse 90% of the time. The favored warehouse changes midway, alternates daily, or is drawn independently each day. The schedule is external to the policies. Every arm sees the same events from full initial stock. The score counts shipments and ignores switching costs.

| Supply pattern | Follow | Revised | Best fixed in hindsight | Revised beat all 16 |
| --- | ---: | ---: | ---: | ---: |
| One shift | 1,277.00 | 1,277.00 | 1,249.78 | 32/32 |
| Daily alternation | 1,224.38 | 1,266.56 | 1,253.25 | 30/32 |
| Random daily | 1,248.25 | 1,248.94 | 1,254.50 | 9/32 |

Numbers are mean shipments over seeds 32–63. For each run we give the fixed baseline the best of all 16 policies **after** seeing the entire run. The adaptive policies have extra history. The comparison tests the value of that history under these schedules. It says nothing about Mirage outperforming another language.

The revised rule was designed after a preliminary simulation on seeds 0–31 exposed the alternating failure. It beat Follow on every alternating run and tied it on every single-shift run. On random supply it won 10, tied 4 and lost 18. A small positive mean concealed more losses than wins.

For seed 32 with alternating supply, we save a day-five checkpoint containing the rules, both policy tables, the revised selector and live state, the last day's inputs and outcomes, two regression checks and the simulation below. A fresh Python process with just the runner and checkpoint in its working directory consumes the remaining 25 days. Its final image equals the uninterrupted run's. We supplied the selector revision and installation time. The system did not invent the new rule or modify its compiler.

## 3. When does the simulation lie?

Start with two units west and one east. Take one order. The supplier refills **whichever warehouse shipped**. Then take four more orders.

| Run | First shipment | Where the delivery goes | Orders shipped |
| --- | --- | --- | ---: |
| Original Python policy | West | West | 4 |
| JavaScript with the recorded delivery | East | West, already full | 3 |
| JavaScript with the supplier responding | East | East | 5 |

Replaying the recorded delivery reverses the ranking. The four later orders can be reused. The delivery depends on the candidate's action and must be recomputed. The 30-day runs above deliberately use independent deliveries.

We removed the supplier rule and kept the single observed interaction, `ShipWest → RestockWest`. The image contains that case and both possible replies. The runner tries each and returns `winner: undetermined` with the missing action `ShipEast` and both scores. The test then supplies each of the two rules in turn and checks that they pick opposite winners. An agent can ask one concrete question. **After an east shipment, which warehouse gets the delivery?**

The fixture explicitly identifies the response that could change. Discovering that dependency from a real Channel remains open.

## Limits

The builder enumerates an explicit finite domain. Z3 checks the specified Mirage obligations. The Python runner, the objective, the chosen inputs and the supplier model are assumptions of this experiment. We check the answer tables obtained from one invocation of each provider. This gives no guarantee about arbitrary callbacks, external side effects, concurrent processes, unbounded state or the quality of an agent's edits. The generated files under `tmp/` are disposable.
