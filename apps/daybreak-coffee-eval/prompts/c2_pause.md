# Change 2 — Pause Public Announcements for Newly Ready Drinks

During morning rush, staff need to keep marking drinks ready on the counter screen while pausing public announcements for newly prepared drinks on the customer pickup board.

## Required Interface
- Add `GET /api/settings` returning `{"pause_announcements": <bool>}` (default `false`) and `POST /api/settings` accepting `{"pause_announcements": <bool>}` (persisted in SQLite across restarts).
- Add a toggle control on the staff counter (`/`) for pausing/resuming public announcements.
- When `pause_announcements` is `true`, newly prepared drinks transition to `Ready` with `pickup_key = 0` so staff still see them in the Ready lane on `/`, while the customer pickup board (`/board`) does NOT display them.
- Previously announced ready tickets (`pickup_key > 0`) MUST stay visible on `/board` while announcements are paused.
- When `pause_announcements` is turned back to `false`, normal announcement behavior resumes and all existing behaviors (including Change 1) continue working.
