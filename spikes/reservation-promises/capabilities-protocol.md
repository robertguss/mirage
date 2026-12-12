# B2.1 · Does losing a capability mean the change is wrong?

*Plan recorded before running the comparison. Follow-up to [the missed second seat](retention.md).*

Use the carry policy from V3. An exclusive reservation stays exclusive when moved. Each of the 55 calendars reachable after the first policy change is a possible starting point for the next change. These are simulated possibilities, with no claim about frequency in production.

## Three kinds of evidence

A. Replay a single positive example. Start empty. Alice books hour 1, then Bob books hour 1. Both should be accepted and both reservations should exist.

B. Check a hand-written rule over all eligible new bookings in those starting calendars. A customer with no ticket must be able to join one shared occupant, with all other bookings preserved. This is an exhaustive finite check on those inputs. It assumes that the rule writer knows what it means to qualify.

C. Compare customer-visible behavior against the old running program, with no sharing rule. First try the same calendar once. Then explore pairs of old and replacement states using the same requests, carrying each side’s state forward until the first visible disagreement on each path. Record lost successes, new successes and any other visible change separately. The comparison should produce a short history to investigate. Its verdict on permission to change is always open.

## Cases and scoring

Use one copy of the unchanged service and an equivalent rewrite as controls. Try refusing every request, refusing all sharing, stopping only new second-seat bookings, allowing new sharing only in the morning, excluding Cy from the second seat, retaining a canceled ticket’s issue day, and admitting an extra customer above capacity. The last case tests a limit of looking for losses. Drive Mirage through its HTTP API in temporary worlds. No change to the runtime and no claim about what its release checks would permit.

Compare the same candidate behavior against two separate simulated decisions. One keeps the current rules. The other discontinues second-seat sales and their availability inquiries, while preserving existing bookings and permission to move. The owner decision is withheld from A, B and C. Use a separate Python reference to check each decision. Missing authority must remain unresolved. Passing the comparison never authorizes deployment.

Record which customer outcomes each method notices, shortest histories, the number of actual service evaluations and any objections to an intentional change. Check that an equivalent implementation is allowed. In particular, ask whether an approval to stop new sales also conceals a loss of granted rights. Report discoveries separately from the merits of any proposed policy. The fixtures are designed examples, including the ambiguity itself. No autonomous intent inference or blind agent trial.
