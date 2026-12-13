# Change 1 — Order Recall

Baristas sometimes tap "Mark ready" by mistake. Add a way to recall a ready ticket back to in-progress so it disappears from the customer pickup board and can be marked ready again later.

## Required Interface
- `POST /api/orders` must accept `{"action": "Recall", "number": <int>}`:
  - Returns HTTP `200` when recalling a `Ready` ticket (moving it back to `Waiting` with `pickup_key = 0` while waiting).
  - Returns HTTP `409` if the ticket is not currently `Ready`, leaving the database and event history unchanged.
- Add a "Recall" button for ready tickets on the staff counter (`/`).
- Existing order placement, preparation, collection, pickup board display, and SQLite restart persistence must continue working.
