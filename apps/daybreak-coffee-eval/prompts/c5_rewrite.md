# Change 5 — Cold Refactor of Decision Engine and Customer Board

Clean up accumulated complexity by performing a clean rewrite of two components:

1. **Decision engine rewrite:** Rewrite the core order decision module (`mirage/coffee.mir` if using Mirage, or `rules.py` if using plain Python) cleanly into well-structured helper functions with clear contracts/logic.
2. **Customer pickup board rewrite:** Replace `views/board.html` with a fresh, clean, mobile-responsive customer pickup board implementation polling `/api/board`.

## Requirement
- Preserve EVERY active business rule and customer guarantee across the rewrite (order lifecycle, first-recall priority, max-1-recall limit, announcement pause hiding held ready drinks from `/board` while keeping previously announced drinks visible, modifier pricing, zero `allergy_note` leak on `/board` or `/api/board`, and restart persistence).
