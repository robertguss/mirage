# Does an exclusive booking stay exclusive when it moves?

*Experiment B, 12 December 2026. [Protocol](protocol.md) · [Feature request](request.md) · [Runnable experiment](run.py) · [Discussion](../../docs/research/building-is-thinking.md)*

Alice reserved a room for herself. The business starts selling seats in that room. Alice moves her reservation to another hour. Bob asks for a seat at the new time.

**Can Bob book it?** We found two policies that passed the same six Z3 checks and the original regression case in Mirage. They gave opposite answers. Once we specified what a move meant, Z3 could rule out the wrong one. In a later change, Mirage accepted a replacement that dropped that specification and reversed the outcome even after we added a two-call regression case.

The [B1 and B2 follow-up](retention.md) tests whether chaining the requests or checking a separately stored contract catches that regression and related changes.

[B2.1](capabilities.md) follows the missed second seat. Comparing two running versions exposed a cancellation bug that passed every check from an original calendar. A separate simulated owner decision distinguished a deliberate change to sales from a loss of existing customers’ rights.

[B2.2](lifecycle.md) brings the cancellation bug back during a sales pause and after reopening. It compares freezing a regression example, deleting it and testing paired histories across a real daemon restart.

## Run it

From the repository root with Cargo, Python 3.10+ and Z3 available, run `python3 spikes/reservation-promises/run.py`. To use the same Z3 version as the archived runs, use the following commands with uv.

```sh
uv run --no-project --with z3-solver==5.5.0.0 python spikes/reservation-promises/run.py --terms undecided
uv run --no-project --with z3-solver==5.5.0.0 python spikes/reservation-promises/run.py --terms carry
uv run --no-project --with z3-solver==5.5.0.0 python spikes/reservation-promises/run.py --terms reissue
```

Each run builds the workspace CLI, starts local daemons on ephemeral loopback ports, exercises disposable worlds, and prints JSON. Add `--save tmp/booking-demo` with a new destination to keep the images and results. Under that directory, `v2/` contains only the pre-change image and a [short brief](request.md) suitable for an agent without this conversation. Inspect it with `target/debug/mirage scope tmp/booking-demo/v2 Room.admit`. The other directories contain answers and should stay out of a blind trial.

## The application

The [schema](schema.mir) has three customers, two hours, two seats per hour and at most one booking per customer. An issue day of 1 means the confirmation predates the change. Day 2 represents the new terms. The driver supplies the day. A zero hour and issue day indicate no reservation.

The [calendar](calendar.mir) implements booking, moving, cancellation, and availability. Its `Room.request` operation calls a smaller `Room.admit` rule. That rule receives the guest’s previous issue day, the current day, and the issue days of the two other customers at the requested hour. It returns zero for refusal or the issue day of the resulting confirmation. We replace this rule through the existing daemon. The caller is relinked by Mirage.

1. [V1](v1.mir) contains a planted mistake. Alice books hour 1. Bob succeeds too. The driver turns Bob’s actual call and calendar into a Scar forbidding success, checks that V1 fails replay, and cancels Bob’s accidental reservation.
2. [V2](v2.mir) requires an empty room. It keeps Alice’s reservation and refuses Bob. Reinstating the two-seat rule indiscriminately fails the original Scar. Keeping V2 unchanged also fails the feature request because Bob and Cy cannot both reserve the otherwise empty hour 2.
3. We take quiet copies of V2. Both [carry](carry.mir) and [reissue](reissue.mir) honor an old booking in place and allow two new customers to share. Their bodies differ in one assignment. Carry preserves the original issue day during a move. Reissue uses the current day.

The [search](histories.py) starts with Alice in hour 1 and tries every request in breadth-first order, allowing the two policies to develop different internal states. It compares acceptance and booked hours. Customers cannot see the issue day in this model. Every one-request observation from that starting state agrees. The shortest difference is the two requests above. The driver supplies the wording of the question.

## An answer changes what can ship

The [undecided run](results/undecided.json) leaves the live application on V2 by a choice in the driver. We tried each possible answer separately on copies. The driver adds a seventh postcondition to **both** candidates. For the answer that preserves the promise, it is

```text
ensures x.previous != 1 || x.today != 2 || result == 0 || result == 1
```

A successful transfer of an old confirmation on day 2 must keep day 1. The other answer changes the final 1 to 2. Z3 rejected the incompatible candidate with `Z020_POSTCONDITION` in both directions. A refusal also satisfies this clause, so positive examples and the independent comparison still matter.

The selected policy went live without restarting the original daemon. After the two requests, a fresh daemon reopened the stored image. The calendar, Scar, seven clauses, and checked behavior survived. The [carry run](results/carry.json) is the default illustration. The [reissue run](results/reissue.json) gives the opposite answer. Both are simulated decisions.

## Where memory failed

We added a [follow-up](handoff.py) on a disposable copy. A later replacement submitted the opposite policy with the six common clauses. The seventh clause was absent. It passed Z3 and the original incident. We added a second Scar containing both calls, with an assertion about the outcome of Bob’s booking. It passed that too.

In the carry run, the replacement assigned day 2 when Alice moved. Yet the recorded second call still supplied Alice’s **day 1** confirmation. Bob was refused on replay. When the daemon used the state it had just produced, Bob got a seat. The reverse run flipped the error. See `recorded_inputs` and `recomputed_second_input` in the [saved evidence](results/carry.json).

The [CLI trace evaluator](../../crates/mirage-cli/src/commands.rs#L408-L474) reads the argument list on each event. The [Scar checker](../../crates/mirage-world/src/fuzz.rs#L452-L488) applies the assertion to those evaluations. The [live call path](../../crates/mirage-world/src/organism.rs#L275-L303) can instead inject the current state at each step. As a positive control, a third Scar checking Alice’s intermediate issue day caught the change. That check depends on how we happen to represent the promise today.

This leaves two distinct questions for Mirage. Who may retire the seventh clause? How can a regression case preserve the relationship between requests while letting the implementation change its representation? The earlier [warehouse example](../living-image/README.md#3-when-does-the-simulation-lie) raised a similar question about an outside supplier. Here it happens entirely inside one application.

## Evidence and limits

- We ran the local workspace at `b35213e` with pre-existing local edits, Python 3.15.2, and Z3 5.5.0. Each initial V3 verification exercised 256 generated events across 16 seeds and replayed the original incident. An early version with narrowly constrained scalar arguments exercised zero generated events. Bounded record inputs fixed that in this experiment.
- The independent Python implementation calculates capacity from the customers present. The driver compared every decision and full successor state against the running Mirage operation. V2 on day 1 reached 13 states and 312 transitions. Starting from all 13 states, each V3 interpretation reached 55 states and 1,320 transitions. Every reachable state was expanded once per policy across 24 possible requests. This covers every finite continuation in this deterministic model.
- Enumeration passes explicit states to the daemon. The incident and the two-request witness also use actual stateful calls. We made no measurements of availability under load. The experiment assumes one day boundary, accurate issue dates, and no concurrent edits. The distinction between customers who bought seats and customers who bought the room was recoverable from that date. Many real systems would lack such evidence.
- The driver supplies the failure classification, candidates, possible answers, and translation into a clause. No independent agent inferred intent. The fresh process tests persistence. The Python model checks behavior and provides no evidence about comparative engineering effort or a language advantage. No Mirage runtime changes were needed.
