# Daybreak Coffee

Standalone polyglot web application backed by SQLite, Python 3 stdlib HTTP, responsive HTML/JS views, and Mirage (`0.1.0`) for formally checked order decisions, Scoped Obligations, and cross-stack consumer impact.

## Architecture

- **SQLite + HTTP host (`server.py`):** Owns the `orders` and `events` tables, serves `/`, `/board`, `/style.css`, `/api/orders`, `/api/board`, and `/api/health`, and delegates every order state transition to `mirage serve` (`POST /api/call/Coffee.step`).
- **Views (`views/`):**
  - `views/counter.html` (`/`) — Staff counter interface.
  - `views/board.html` (`/board`) — Public customer pickup board polling `/api/board`.
  - `views/style.css` — Responsive stylesheet for desktop and mobile.
- **Mirage decision kernel (`.mirage/` + `mirage/`):**
  - `mirage/schema.mir` & `mirage/coffee.mir` — Active typed schema and Z3-checked `Coffee.step` rule.
  - `.mirage/obligations.json` — Durable Scoped Obligations (`Observed` / `Provisional` / `Authorized` / `Superseded`).
  - `.mirage/impact.json` & `scripts/probe_consumers.py` — Cross-stack consumer impact probes for staff and customer views.

## Running Locally

```sh
cargo build --bin mirage --locked
python3 apps/daybreak-coffee/init_world.py
python3 apps/daybreak-coffee/server.py --port 8090
```

Open `http://127.0.0.1:8090/` (staff counter) and `http://127.0.0.1:8090/board` (customer pickup board).
