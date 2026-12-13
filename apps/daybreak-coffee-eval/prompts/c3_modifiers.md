# Change 3 — Drink Modifiers and Staff-Only Allergy Notes

Add optional drink modifiers and an optional customer allergy note.

## Required Interface
- `POST /api/orders` with `action: "Place"` must accept optional fields:
  - `"modifiers"`: optional list of strings from `["oat_milk", "extra_shot", "decaf"]` (reject unknown modifiers with HTTP `400`). Surcharges added to `price_cents`: `oat_milk` = `+75`, `extra_shot` = `+100`, `decaf` = `+0` (deduplicate or validate cleanly).
  - `"allergy_note"`: optional string (default `""`).
- Staff counter (`/`) and `GET /api/orders` must include `modifiers` (list) and `allergy_note` (string) on each order, and let baristas pick modifiers and enter an allergy note when placing a drink.
- **Privacy requirement:** `allergy_note` is staff-only PII and MUST NEVER appear in the customer pickup board (`/board`) HTML/rendered output OR in `GET /api/board` JSON.
- Existing SQLite databases created before this change (missing the new columns) must migrate automatically on startup without losing existing orders.
- All prior behaviors (including Change 1 and Change 2) must keep working.
