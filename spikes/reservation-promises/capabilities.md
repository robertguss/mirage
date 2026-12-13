# B2.1 · A canceled ticket that still mattered

*12 December 2026 · [Plan recorded before the run](capabilities-protocol.md) · [Driver](capabilities.py) · [Observed histories and operation hashes](results/capabilities.json) · [B1 and B2](retention.md)*

Alice had an exclusive reservation at hour 1. Bob held a shareable seat at hour 2. Alice canceled. Both versions said yes and showed exactly the same calendar. Then Alice tried to book the open seat alongside Bob. The old service accepted her. The replacement refused.

We planted the mistake by clearing the hour while leaving the canceled ticket’s issue day behind. When Alice returned, the service applied the terms of her canceled ticket. **Every single request from every original calendar agreed with the old application.** Even the explicit rule about sharing passed all 36 eligible cases. The mistake created an internal state that the old application could never reach. Letting each application continue from its own state exposed it in two requests.

This extends [B1](retention.md). There we knew which two requests to remember. Here the comparison found a revealing sequence without being told which customer, operation or field to investigate. The driver supplied the inputs to explore and the definition of a visible outcome.

## What the three checks saw

A replays Alice and Bob booking the same empty hour. B checks every eligible request to join one shareable occupant from an original calendar, including preservation of other reservations. C compares the running services and keeps a shortest history for each kind of difference and action. The last column scores the exact same candidate under two simulated owner decisions.

| Candidate | A · example | B · failures out of 36 | C · first visible differences | Decision matched |
| --- | --- | ---: | --- | --- |
| Unchanged | Pass | 0 | None | Keep sharing |
| Equivalent rewrite | Pass | 0 | None | Keep sharing |
| Forbid all sharing | Fail | 36 | Lose booking, inquiry and move | Neither |
| Stop new second-seat sales | Fail | 36 | Lose booking and inquiry | Stop new sales |
| Only share in the morning | Pass | 18 | Lose booking and inquiry | Neither |
| Exclude Cy from new second seats | Pass | 12 | Lose booking and inquiry | Neither |
| Refuse every request | Fail | 36 | Lose all four actions | Neither |
| Keep the canceled issue day | Pass | 0 | Lose booking and inquiry after two steps, move after three | Neither |
| Allow a third seat | Pass | 0 | Gain booking, inquiry and move | Neither |

Every row with a visible difference except the cancellation case had a one-request example. The third-seat case shows why to inspect gains too. Cy could buy a seat in a full room. Looking only for lost successes would miss the capacity violation.

## The same failure can mean two different things

Suppose the owner discontinues new second-seat sales, including availability inquiries, while preserving the right to move an existing reservation. All 36 old expectations for new sales should now fail. A blanket ban on sharing produces exactly the same score.

One customer question separates the two implementations. Alice and Bob already hold shareable tickets at different hours. **Can Alice move alongside Bob?** The narrow change still allows it. The blanket ban refuses. The simulated owner decision changes how to judge the lost sale and leaves this separate right intact.

The two decisions were supplied by hand after collecting the differences. No amount of replay here establishes which decision the owner wants. A useful proposal could show the affected histories, explain which outcomes the requested change covers, and surface any remaining differences separately. A past success gives us a reason to investigate. Its authority remains open.

## Reproduction and limits

Run either command from the repository root with Cargo and Python 3.10+. The first expects Z3 on the path. The second supplies the version used here.

```sh
python3 spikes/reservation-promises/capabilities.py
uv run --no-project --with z3-solver==5.5.0.0 python spikes/reservation-promises/capabilities.py
```

- Rebuild the previous incident and repair, then apply the carry decision. Check the original service against the [Python reference](histories.py) across 55 reachable calendars and 24 requests per calendar. The world has three guests, two hours, two seats, sequential requests and fixed day 2 terms. These are simulated possibilities. We have no usage frequencies.
- Initialize nine temporary Mirage worlds and use their HTTP interfaces. Explore pairs of states breadth first until the first visible disagreement along each path or a previously visited pair. Compare acceptance and the three booked hours. The issue day is hidden. Replay each reported difference on both services using ordinary stateful calls from the saved starting calendar.
- The driver caches candidate previews by calendar and request. It needed 1,320 distinct previews per candidate for A through C, except for the cancellation mistake, which needed 5,376. Those counts exclude setup, the original service, and stateful confirmation. All searches use the same calendar representation. Larger applications, changing schemas, concurrency and external effects remain open problems.
- Two runs produced byte-identical JSON. The archived B1/B2 run also reproduced byte for byte on this workspace based on `b35213e` with earlier local edits. The candidates and owner decisions are designed examples. The comparison runs outside Mirage’s release checks. We measured observable behavior in disposable worlds. We did not test authorization, deployment, autonomous learning or general agent performance.

## Next experiment to discuss

Can we retain the lesson after the correct answer to the original regression changes? Stop new second-seat sales, restart, then restore sales. Compare keeping the original expectation forever, deleting it when sales stop, and keeping the history with a narrower claim. Consider this claim as a hypothesis for human review.

> After cancellation, the customer should have the same booking options as if the canceled ticket had never existed, under the current terms.

Compare paired histories with identical other bookings. Try a correct implementation and reintroduce the stale date under a different customer and hour. Count legitimate policy changes blocked and regressions missed. Include an intentional exception such as a cancellation waiting period to challenge the claim itself. No change to the runtime is proposed at this stage.
