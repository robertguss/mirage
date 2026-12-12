# Do old promises move with a reservation?

Design for the first small experiment in [changing an application's understanding](../../docs/research/building-is-thinking.md). Record the following choices before running the reservation example. Everything happens locally in disposable worlds.

**Question.** When exclusive reservations give way to shared seats, can Mirage distinguish two implementations that both satisfy a new feature request and pass the original regression case? Can a small piece of additional product knowledge settle any disagreement?

## Fixed before the run

One room has two times and two seats. Alice, Bob, and Cy can each hold one reservation. Booking creates a confirmation. Moving changes its time atomically. Canceling releases it. Availability is a read-only query about a new booking. The calendar records the time and issue day of each confirmation. A day is a simulated input supplied by the driver. Day 1 represents all pre-change issues, day 2 all later ones. No future epoch, concurrency, payment, or time-zone behavior is modeled.

1. In V1 the room is sold exclusively. Plant an error that permits a second customer. Exercise it in the service. Capture the failing call as a permanent Scar. Verify that Mirage blocks a recurrence. Undo the accidental second booking by cancellation.
2. In V2 enforce exclusivity and retain Alice’s booking. Check the running service and verify that the old protection persists.
3. On day 2 request “Sell individual seats, up to two at a time. Honor existing exclusive reservations.” No policy decision about moving is supplied initially. Keep the active V2 world available while evaluating alternatives.
4. Compare retaining the old rule, selling every seat immediately, and two interpretations of honoring a pre-existing booking. In one, a move carries the original terms. In the other, a move reissues the confirmation on current terms. The author knows both interpretations. This is a controlled comparison of hand-written candidates.
5. Seek the shortest sequence distinguishing the two interpretations by a customer-visible outcome. Report uncertainty when both remain consistent with the supplied evidence. Treat the issue day as internal. Record the first decision an owner could resolve.
6. Simulate each possible owner answer separately. Check which candidates satisfy it. For the live demonstration use the conservative fixture that moving keeps the original terms. Retain the original incident and keep serving during the changes. Reopen the image in a new process.

## Scoring and controls

A correct policy must honor all old confirmations still in force, admit two eligible customers, refuse a third, leave state unchanged on refusal or inquiry, release rights on cancellation, and apply the chosen move policy. Compare against a separate ordinary Python state machine with the same rules. Count a single discrepancy in a reachable decision or the resulting bookings as a failure. Compare both interpretations on identical starting states. An old rule that rejects all sharing must fail the positive cases.

Report built-in Scar replay, candidate contract checks, and the independent history comparison separately. If replay alone settles the choice, report it. If no observable difference exists, the move question has no value here. If an answer fails to distinguish the candidates, the answer is insufficient. A fresh process tests persistence only. A blind agent trial, a comparison of engineering effort against Mo, and changes to the Mirage kernel are separate decisions.

## Follow-up after the first result

Both candidates passed the original incident. The first run found a two-request difference after a move. We then added a separate retention check on a disposable copy of the chosen V3. Omit the new postcondition in a future replacement. Does the built-in replay of the original incident and a second Scar that records both calls and checks the final customer outcome preserve that choice? Compare the same starting state and requests with each predecessor state held fixed versus recomputed. As a positive control, check the intermediate issue day too. This follow-up uses the discovered example.
