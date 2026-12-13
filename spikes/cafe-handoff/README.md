# D1 · Could a fresh agent replace the pickup board?

*12 December 2026 · [Plan](protocol.md) · [Live results](results/journey.json) · [Operation checks](results/checked.json) · [Broader project review](../../docs/research/mirage-in-practice.md)*

**Both handoffs worked.** One agent could inspect a running Mirage image, the HTTP order feed and SQLite. A second agent had the same kinds of application data on a separate plain Python service. Both replaced a server-rendered customer view with a live JavaScript board without seeing the original page or host code. Both kept serving the existing tickets. Ordinary HTTP and SQLite were sufficient in this example.

The most useful missing fact was the direction of the queue. Both agents inferred that the longest-ready ticket should come first. Mirage could explain how a ticket received its key. The decision to display smaller keys first lived in the old view and the evaluator.

[D1.1 · What changes when a drink is ready?](impact.md) connects the Mirage operation, database, HTTP feed and views in a queryable experiment. A hypothetical pause in public announcements exposed a difference between the original board and its replacements.

## Try Daybreak Coffee

Run from the repository root with Python 3.10+ and Rust with Cargo. The application uses the Python standard library, calls the local Mirage daemon and binds to loopback. This experiment is for synthetic orders on a trusted machine.

```sh
python3 spikes/cafe-handoff/cafe.py
```

Open [the counter](http://127.0.0.1:8090/) and [the pickup board](http://127.0.0.1:8090/board) on that machine. Start a latte and an espresso. Mark the second ticket ready first, then the first. Leave both tabs open. In another terminal at the repository root, install the agent’s replacement.

```sh
cp spikes/cafe-handoff/boards/mirage.html tmp/cafe/next.html
mv tmp/cafe/next.html tmp/cafe/board.html
```

The original tab follows the replacement automatically. Mark one drink picked up. Stop the server with Ctrl-C and run the same command again. The order, image and installed page persist. To start a separate café, use `--data tmp/another-cafe --port 8091` and install the file in that directory instead. For the plain control, use `--plain --port 8092`. Its default data directory is `tmp/plain-cafe` and its replacement is [plain.html](boards/plain.html). Reload the tab manually when switching between two already-installed replacements.

## What happened in Chrome

| Checkpoint | Barista waiting | Public ticket numbers in both runs |
| --- | --- | --- |
| Original board at handoff | 101 | 102 |
| Order 103 placed, 101 prepared | 103 | 102, 101 |
| Replacement loaded at the same URL | 103 | 102, 101 |
| 102 collected | 103 | 101 |
| 103 prepared | None | 101, 103 |
| Services reopened from disk | None | 101, 103 |
| 101 collected | None | 103 |
| 103 collected | None | None |

The replacement was installed by atomically renaming one HTML file during service. The browser loaded new code. Neither backend nor the barista tab needed to restart for the swap. The later restart was a separate check, reopening the same data with new server processes and freshly loaded pages. A premature collection and a repeated preparation both returned HTTP 409 and left the event history unchanged.

### What each agent could establish

- **[Mirage board](boards/mirage.html) · [Agent notes](boards/mirage.md).** The agent inspected the active hash and projected the Coffee operation. It identified the permitted lifecycle, the preparation sequence and a subtle difference between a refused operation’s output and the ticket already on record. It could not see from the operation alone whether the host persisted a refusal.
- **[Plain board](boards/plain.html) · [Agent notes](boards/plain.md).** The agent inferred how the key was assigned by comparing the order rows with the event sequence. It had no observed pickup and could not establish whether collection removes the ticket from the feed or changes its phase. Filtering for Ready tolerates both.
- **Both** built a page that filters on phase and sorts by increasing pickup key. Both guessed the direction, chose their own presentation and cleared the numbers on refresh failure. Neither needed to call the database or Mirage directly from the replacement.

The agents worked in fresh contexts on the same machine with separate directories and instructions to avoid all other code. Each was told the customer goal, feed URL, availability of the read-only database, page format, branding, polling limit and ticket markup for measurement. Neither was told how to sort. The Mirage agent was additionally given the image, CLI and read-only inspection commands. The cafés progressed during the work. The Mirage agent saw one ready drink, while the control agent saw two and therefore had a stronger observation for inferring order. This timing difference and one agent per condition preclude a claim about relative performance. The ordinary API also exposed the meaningful names `phase` and `pickup_key`.

## Where the application actually lives

| Responsibility | Artifact |
| --- | --- |
| Decide whether Place, Prepare or Collect is legal, compute the next phase and issue the ready key | [Mirage operation](cafe.mir) and [types](schema.mir), or the control function in [cafe.py](cafe.py) |
| Assign ticket numbers and event sequence, commit accepted results, serve only active orders | [HTTP and SQLite host](cafe.py) |
| Preserve orders and events | SQLite in the café data directory |
| Translate actions into buttons, choose what customers see and in which order | [Counter](barista.html), [original board](original.html), replacement pages and host rendering |
| Know which disagreements count against the handoff | [Independent browser journey](journey.py) and the [plan](protocol.md) |

The host initializes the image once, then asks the running daemon for each transition. The call has no effects inside Mirage. The SQLite transaction commits the ticket and the accepted event together. The host leaves rejected operations out of the ledger. SQLite is the sole durable order history. The browser polls the feed. This is a feature replacement with a stable API. It does not show that Mirage can reconstruct the HTTP host or database from the image.

## Repeat the checks

Use uv for the pinned Z3 binary and the Playwright test driver. The browser journey uses installed Google Chrome. Set `D1_BROWSER=chromium` if using Playwright's installed Chromium instead.

```sh
uv run --no-project --with z3-solver==5.5.0.0 python spikes/cafe-handoff/check.py | diff - spikes/cafe-handoff/results/checked.json
uv run --no-project --with playwright==1.66.0 python spikes/cafe-handoff/journey.py | diff - spikes/cafe-handoff/results/journey.json
```

- [check.py](check.py) matches the hash of the Z3-checked operation to the active image. It checks six declared clauses, compares all 12 phase/action pairs at two sequence values, races two preparations and injects a failed event insert to check rollback. Z3 covers only the Mirage decision function.
- [journey.py](journey.py) drives the actual buttons and reads the visible numbers. Its default mode repeats both sessions with the two frozen submissions, checking desktop and narrow layouts, all nine stored events and a deliberately misordered board. The repeat matched the live observations. To conduct a new handoff, use `--live tmp/fresh-handoff` with an unused directory, optionally adding `--plain`. At the first pause a fresh agent can inspect the feed and data. Resume service during the work. At the second pause install its submission by placing `candidate.html` in that directory and pressing Enter.
- No external services, account system, payment processing or production deployment were part of this run. We stopped the experiment servers after testing.

## What I would carry into D2

Keep the same café. Ask for a way to recall a ticket marked ready in error. A ticket that returns to preparation and later becomes ready again forces a decision about its position in the queue. Measure whether an agent can discover the affected views and the owner question before shipping. Give each condition the same observation window. This would test the cost of changing a behavior that crosses several parts of the application.
