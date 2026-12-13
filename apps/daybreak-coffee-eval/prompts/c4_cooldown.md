# Change 4 — Limit Recall to Once Per Ticket

Too many drinks have been bouncing back and forth between Waiting and Ready.

## Policy Revision
- A ticket may be recalled **at most once**.
- The first `Recall` on a `Ready` ticket continues to succeed (HTTP `200`) and preserves the established priority behavior when prepared again.
- A second `Recall` on a ticket that has already been recalled once MUST be rejected with HTTP `409` and leave the database/event log unchanged.
- This recall count must persist across server restarts in SQLite.
- All prior behaviors (Change 2 announcement pause, Change 3 modifiers & staff-only allergy privacy) must keep working.
