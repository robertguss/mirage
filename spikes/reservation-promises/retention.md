# The order of two requests changed what Mirage caught

*12 December 2026 · [Protocol](retention-protocol.md) · [Driver](retention.py) · [Owner rules](move-contracts.json) · [Complete results and shortest examples](results/retention.json)*

Alice has an exclusive booking. The business now sells seats. If Alice moves to another time, does she keep the whole room or get a seat under the new terms? We ran both possible owner decisions.

**B1 recovered the original regression in both directions.** We replayed Alice’s move and Bob’s subsequent booking from one initial calendar. A replacement that changed Alice’s terms now changed Bob’s result. Feeding Bob’s request the old calendar hid that difference, exactly as in the [first experiment](README.md#where-memory-failed).

**B2 exposed a different mistake when Bob booked first.** We retained the owner’s rule separately and checked it against the replacement. That helped even when the replacement omitted the rule. What the rule said turned out to matter as much as where we kept it.

## Why reversing the order matters

Suppose Bob already has one of the two seats at hour 2. Alice asks to move her original booking into that hour.

- **Carry.** Alice needs exclusive use. Approving the move would break her promise. A rule specifying the terms of a successful move caught that mistake in the presence of the common capacity constraints.
- **Reissue.** Alice needs one seat. There is one left. A candidate refused her. The conditional rule passed because the move never succeeded. We added an explicit clause for when the move must be allowed. That caught the refusal.

Both candidates gave the right answer to the original sequence with Alice moving first. That is the boundary of B1 as tested. A second example could have covered the opposite order too. We have no basis yet for claiming which representation costs less to maintain.

## Results

Each row below is a check on the same ten cases. Five hand-written candidates ran under each of two simulated decisions. The independent state machine found six cases with behavioral errors and four valid controls. A single candidate can appear under both decisions. These counts describe the fixtures. They provide no statistical estimate of future performance.

| Check | Errors caught out of 6 | Errors missed | Valid controls rejected out of 4 |
| --- | ---: | ---: | ---: |
| Existing Z3 checks and two Scars | 1 | 5 | 0 |
| Recorded calendars supplied separately | 1 | 5 | 0 |
| B1 with state carried between requests | 3 | 3 | 0 |
| B2 with the original conditional clause | 3 | 3 | 0 |
| B2 with the added eligibility clause | 5 | 1 | 0 |
| B1 and both B2 clauses together | 5 | 1 | 0 |

The two middle scores of three conceal a useful difference. B1 caught a customer being denied a second seat after a reissued move. The conditional rule missed that case and caught an unlawful move alongside an existing booking instead.

| Defect | Owner answer | Existing checks | B1 | B2 conditional | B2 both clauses |
| --- | --- | --- | --- | --- | --- |
| Reverse the move policy | Carry | Miss | Catch | Catch | Catch |
| Reverse the move policy | Reissue | Miss | Catch | Catch | Catch |
| Change only moves alongside one shared booking | Carry | Miss | Miss | Catch | Catch |
| Change only moves alongside one shared booking | Reissue | Miss | Miss | Miss | Catch |
| Prohibit all sharing | Carry | Miss | Miss | Miss | Miss |
| Prohibit all sharing | Reissue | Catch | Catch | Miss | Catch |

**The remaining miss matters.** Under carry, the candidate that forbids all sharing satisfies Alice’s promise. Start with an empty room instead. Alice buys a new seat. Bob requests the other seat and is wrongly turned away. No old reservation moved. A perfect check of the move rule cannot establish the separate promise that two new customers may share. The useful question for the next review is how to keep a positive example of the new feature alongside the old incident.

## What ran

Run from the repository root with Cargo, Python 3.10+ and Z3 on the path. The second command supplies the Z3 version used for the archived runs when needed.

```sh
python3 spikes/reservation-promises/retention.py
uv run --no-project --with z3-solver==5.5.0.0 python spikes/reservation-promises/retention.py
```

- The driver reconstructs V1’s incident, the V2 repair and each approved V3 in temporary worlds. It saves the observed case and closes the original process. Each candidate is staged on a separate copy. The two controls keep the original implementation or change its hash while preserving behavior and dropping the owner clause.
- **Protocol adjustment.** The first attempt assumed all candidates would clear the native checks. Mirage correctly rejected the ban on sharing under reissue at the second Scar. We kept that rejection. We now record the native result without committing, then measure every candidate in a fresh isolated world. The driver checks both operation hashes against the staged candidate and verifies the projected rule round-trips to the same hash.
- **B1** executes two ordinary stateful calls. Only the initial calendar, requests and expected public outcomes are needed. We compare acceptance and booked hours. The baseline injects both recorded calendars separately. Native verification checks two Scars containing three events and runs 16 seeds with 256 generated events when replay succeeds. The native rejection stops at replay.
- **B2** uses the [separate rule file](move-contracts.json) with a stable name, revision, scope and alternative owner decisions. The driver projects the candidate admission body, checks the expected signature and unrestricted domain, and asks Mirage’s Z3 checker to verify one and then two independently supplied postconditions. An unknown solver result is reported separately. None occurred. This tests a prototype outside the commit path. It relies on the current interface and the meaning of the issue day. There is no native mechanism here that stops a different client from ignoring the file.
- **Independent comparison.** Starting with all 13 reachable V2 calendars, we enumerate pairs of service and [Python reference](histories.py) states across 24 possible day 2 events. Each side advances its own state. We compare the public outcomes and keep a shortest disagreement. The ten cases required 175,200 paired transitions including repeated states across different trials. Reusing identical service answers keeps that figure distinct from HTTP call counts. The results file records both. The model assumes deterministic sequential calls, three guests, two times, two seats, and one policy change.
- **Reproduction.** Two complete runs produced byte-identical JSON locally on the workspace based on `b35213e` with earlier local changes. The earlier carry scenario also reproduced its archived output. The owner decisions and both contracts were supplied by hand. These runs establish neither automatic learning nor safe contract retirement. No core runtime changes were made.

## Review point

Keep the customer-visible history as a small explanation of the incident. Retain the reason for a rule and its scope so an agent can challenge or amend it explicitly. Before designing a native mechanism, weigh the value of a second scenario against the cost of maintaining a more general law. The [roadmap](../../docs/ROADMAP.md#learning-from-experience) leaves that choice open.
