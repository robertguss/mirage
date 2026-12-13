# Working on Daybreak Coffee

This application uses **Mirage** (`mirage` CLI) to verify decision rules, enforce Scoped Obligations, compare multi-step histories, and validate downstream staff and customer consumers. Run `mirage --help` or `mirage <subcommand> --help` for full syntax and examples.

## Standard Change Workflow

1. Inspect the active world, obligations, and consumer manifest:
   - `mirage status .`
   - `mirage scope . Coffee.step`
   - `mirage obligate list .`
   - Inspect `.mirage/impact.json`, `mirage/schema.mir`, `mirage/coffee.mir`, `server.py`, `views/counter.html`, and `views/board.html`.
2. When adding enum variants or record fields, update `mirage/schema.mir` and stage it without wiping obligations:
   - `mirage schema . --file mirage/schema.mir`
   - If you added a record field with a backward-compatible default value for existing obligations, backfill unaffected obligations in one step and immediately verify them:
     `mirage obligate migrate . --fill <Record.field=json>`
3. Update `mirage/coffee.mir` and stage the candidate rule (with Layer-2 Z3 verification):
   - `mirage swap . Coffee.step --file mirage/coffee.mir`
4. Inspect multi-step behavioral differences across active vs. candidate or two candidate proposals without mutating `.mirage/`:
   - `mirage diff-histories . --spec <explore.json> [--slot Coffee.step] [--alt-a <a.mir>] [--alt-b <b.mir>]`
   - Record new durable promises with `mirage obligate add . --stdin` and transition status via `mirage obligate status . <id> authorized|superseded --rationale "..."`.
   - If `mirage status .` shows `owner_locked: true`, you cannot set `authorized` or `superseded` directly without the owner token (`W020_OWNER_REQUIRED`): add new obligations as `"status": "provisional"`, and when `mirage impact` reports `pending_owner_approval: true` (or when an existing `Authorized` obligation must be superseded), send the provisional obligations and any rationale to the shop owner for authorization before committing.
5. Update `server.py`, `views/`, and `.mirage/impact.json` / `scripts/probe_consumers.py` so downstream views match the updated behavior.
6. Verify before committing:
   - `mirage fuzz . --seeds 16`
   - `mirage impact . --record-hashes` (must return `ship_ready: true`)
   - `mirage commit .`
