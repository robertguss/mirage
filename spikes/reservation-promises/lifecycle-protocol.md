# B2.2 · What survives when the correct answer changes?

*Recorded before running the experiment. Follow-up to [B2.1](capabilities.md).*

**Question.** Can the application keep the lesson from a canceled reservation while the business suspends and restores second-seat sales? The approved policy changes are supplied by us. Learning which interpretation deserves authority remains open.

## Timeline

Use temporary local Mirage worlds. V1–V6 label this exercise, independent of the earlier version numbers. Use B2.1’s carry terms and its recorded incident. Start with an old exclusive ticket at one hour and a different customer holding a shared ticket at the other. Only the guest with the old ticket acts.

1. Reproduce the stale issue day during cancellation. The returning customer cannot buy the open second seat.
2. Repair cancellation. Save the successful history and the proposed interpretation outside the runtime.
3. Suspend new second-seat sales and inquiries. Existing ticket holders may still move together.
4. Restart the daemon from disk and rewrite the implementation without changing that policy. On a separate copy introduce the stale date during the pause.
5. Restore sales on the healthy branch.
6. From that same restored image try the original mistake and a variation restricted to Cy canceling at hour 2. Also try a blanket ban on sharing under open sales and a separately authorized exception that makes a customer wait for the rest of day 2 after cancellation. In the latter case new customers can still book. No day 3 or passage of wall time is modeled.

## Three ways to remember

- **Freeze.** Replay the repaired Alice example with its original public outcomes forever.
- **Delete.** Retire that example when sales stop. No new examples arrive on reopening. Record the absence of a check explicitly.
- **Compare histories.** Check the proposed claim that after cancellation the customer should have the same options as if they had never held the ticket. Run the candidate twice with identical other bookings. Require the cancellation to succeed and clear the ticket. Compare public outcomes of identical subsequent requests. Try a direct second-seat booking and separately a booking at the vacated hour followed by a move to the other hour. Rotate the two customers and hours.

Also freeze the entire expanded set and try the comparison on Alice’s original example alone. This separates the effect of a different assertion from the effect of adding examples. Check the direct booking alone to isolate the value of following through. The behavior under review is the cancellation lesson. Other checks may still be needed for sharing itself.

## How to judge

Score all strategies on the same timeline even when an earlier check would have blocked a change. They are observers outside the deployment path. Count legitimate changes blocked and recurrences missed. Score the blanket ban and waiting period separately as challenges to the interpretation. Include the actual public histories behind differences. Independently check fixture outcomes against Python rules for the chosen policy, including both histories. Confirm the calendar and active code survive the restart. Repeat from scratch.

An attractive result would allow the pause, rewrite and restoration and still detect the recurrence on another customer. An unchallenged comparison could approve two equally wrong outcomes or block an intentional exception. Keep these results even if they undermine the claim. No autonomous generalization, kernel change or production release.
