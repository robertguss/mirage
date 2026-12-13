# B2.2 · Remembering a cancellation through a policy change

*12 December 2026 · [Protocol](lifecycle-protocol.md) · [Driver](lifecycle.py) · [Recorded results](results/lifecycle.json) · [Prior incident](capabilities.md)*

**The cancellation bug was observable even while second-seat sales were suspended.** The original regression case alone gave the same result on a correct and a faulty implementation during the pause. Both refused the booking. The difference emerged when we let the customer make a different choice.

## What happened to Alice

Bob holds a shareable ticket at hour 2. Alice once held an exclusive booking at hour 1. She cancels. We run the same service from a second calendar where Alice never had that ticket. Bob’s booking is identical.

| What Alice tries during the pause | After cancellation with the fault | Without the old ticket |
| --- | --- | --- |
| Buy the second seat alongside Bob | Refused | Refused |
| Instead, book the now-empty hour 1 | Accepted | Accepted |
| Move that new booking alongside Bob | Refused | Accepted |

The last two requests form a separate continuation from the first. The business still allows moves. The faulty service carried the old issue day into a **new** reservation, effectively making it exclusive. We could see the consequence before sales resumed.

There are two questions here. *May anyone buy a second seat today?* depends on the owner’s current policy. *Should a canceled reservation affect a new one?* can remain meaningful across several policies. We supplied that interpretation by hand.

## What each strategy would have stopped

The observers scored the same changes independently. An objection never prevented a later measurement. Each cell counts versions or branches, regardless of how many individual requests differed. The final two challenges are separate from the first two columns.

| Observer | Legitimate changes blocked out of 3 | Recurrences missed out of 3 | Caught blanket ban | Objected to approved wait |
| --- | ---: | ---: | --- | --- |
| Freeze Alice’s repaired example | 2 | 1 | Yes | Yes |
| Delete it when sales stop | 0 | 3 | No check | No check |
| Compare all paired histories | 0 | 0 | No | Yes |
| Control · freeze all repaired examples | 2 | 0 | Yes | Yes |
| Control · compare only Alice’s original pair | 0 | 2 | No | Yes |
| Control · compare all direct bookings | 0 | 1 | No | Yes |

- **Legitimate changes** were the pause, a rewrite during the pause and restoration. The frozen example objected to the first two for exactly the same reason. These are related observations. A frozen failure on the faulty paused branch also gives no new signal since it already failed on the healthy branch.
- **Recurrences** were the stale date while paused, the same error after reopening, and a version affecting only Cy canceling at hour 2. Rotating guests and hours exposed the Cy case. Following a new booking with a move exposed the paused case. The control with all examples frozen caught all three as well. The distinguishing benefit of comparing histories was tolerating the changed sales policy.
- **Deletion** removes the sole expectation for that strategy. It acquires no new evidence on reopening. An absent check is recorded as `null`. We did not evaluate a strategy that suspends and later reactivates it.

## Two ways the comparison failed

**Both histories can be equally wrong.** A blanket ban under open sales violated the Python policy on all 48 histories. The paired comparison found zero differences. An independent positive example that a new customer can join a shared booking still earns its place.

**A difference can be intentional.** Under a separately authorized wait for the remainder of day 2, all 48 histories agreed with the policy. All 24 pairs differed. The old cancellation claim would block the change. The generalization needs a stated scope and a way for a person to revise it. Deciding to pause sales alone gives no reason to discard the cancellation claim.

A useful review could present the two histories and ask which fact is allowed to explain their different outcomes. That is a proposal for agent interaction. This experiment provides the examples and no automatic policy inference.

## What ran

From the repository root with Python 3.10+, Cargo and Z3 available, run the first command. The second supplies the Z3 version used here through uv.

```sh
python3 spikes/reservation-promises/lifecycle.py
uv run --no-project --with z3-solver==5.5.0.0 python spikes/reservation-promises/lifecycle.py
```

1. Reproduce the archived B2.1 case against a local Mirage daemon. Swap in the repair. Save the inputs, the calendars without the old booking and the repaired public observations in a temporary JSON file. The comparison logic lives in the driver. The three observers share measurements but use separate expectations.
2. Stop new sales. Cancel Alice’s reservation, shut down the daemon, reopen the same image and verify its active hashes and stored room. Complete the interrupted booking attempt. It is refused. Change the order of a predicate in the sales check and verify that the request hash changes. Reopen sales on the healthy path. Fork the remaining trials from quiet copies of the appropriate image.
3. At each of nine measured versions or branches, run 24 pairs of stateful histories. The three guests give six ordered pairs, with two choices of starting hour and two continuations. Reset only the starting calendar of each history. Compare acceptance and all three booked hours after each step. Check that cancellation succeeds and clears the booking. Compare each history independently with [Python booking rules](histories.py), the [paused policy](capabilities.py) or the fixed-day waiting rule. The results retain counts and first disagreements.
4. The driver swaps only `Room.request` with Z3 disabled for those swaps. It runs the existing 16-seed check with zero native Scars and commits only in disposable worlds. This isolates the external observers. The experiment does not establish what production enforcement would allow. The state is real across the restart, but every paired test deliberately starts with a newly supplied calendar.

Two complete runs produced byte-identical JSON on the workspace based on `277eea8`. B2.1 also reproduced byte for byte. The terms, examples, faulty implementations and simulated approvals were designed for this question. This is a bounded sequential experiment with two hours and a fixed day. It gives no estimate of detection rates on other applications.

## What if the bad state already exists?

Keep two rooms. In one, Alice really owns an exclusive ticket. In the other, she canceled it and booked the same hour again while the faulty implementation was running. Both rooms could now store exactly the same ticket. The customers would be owed different behavior.

Proposed B2.3 would preserve both rooms through a code repair and restart, then compare what can be recovered from the current image, the recorded requests and the policy in effect at the time. Withhold part of one history. A useful outcome includes identifying when the evidence is insufficient to safely change a real booking. No repair of stored data was attempted in B2.2.
