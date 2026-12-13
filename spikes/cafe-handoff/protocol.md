# D1 · A customer board changes while the café keeps working

Plan recorded before the handoffs. One café, two local runs. This is an in-memory logic service connected to durable SQLite orders, with no payments or sign-in. Only synthetic tickets are used.

## What to test

Can a fresh agent replace the customer view with only the running service, its data, ordinary platform instructions and, in one run, the Mirage image? Keep the existing barista page and service working throughout. This is a test of one feature boundary. Full application reconstruction is out of scope.

Use the same barista, server-rendered original board, SQLite schema and HTTP representation in both runs. In one, a Mirage operation decides whether an event is accepted, the next phase and the numeric key for the customer board. In the other a Python function supplies those same decisions. Give each agent a separate working directory, the same neutral instructions and read-only access to its own order data. Only the Mirage agent also has access to the running image and CLI. Do not show either agent the original board, host source, scoring rules, other implementation or this protocol. Use fresh contexts from one model family, isolated by instructions on the same machine.

## Independent journey

1. Create two orders. Make the second ready first. Verify the original board shows the second alone.
2. Begin the handoff with one waiting and one ready. Continue working through the barista view during the handoff. Create a third order and mark the first ready. The board should show the second then the first, in the order in which they became ready.
3. Install the agent's HTML and JavaScript without restarting either service. Check the two existing views and then collect the second ticket. Check that the first remains visible and the third can still be made ready.
4. Restart from the same data and installed board. Both views must agree. Finish pickups and verify that the board empties. Check that an invalid early pickup or repeated transition never mutates an order. Keep disagreements even if we subsequently repair a view.

Record the primary continuity result separately from ordering, recovery without the original implementation and the agent's account of guesses. Run a repeatable browser journey against both frozen replacements. Include a deliberate wrong ordering as a check on the evaluator. If ordinary HTTP and SQLite suffice here, say so. Do not infer a general agent advantage from one run in each condition.
