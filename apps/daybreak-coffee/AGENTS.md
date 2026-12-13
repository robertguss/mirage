# Working on Daybreak Coffee

This application uses **Mirage** (`mirage` CLI) to verify decision rules, preserve Scoped Obligations, surface distinguishing histories when policy intent is underspecified, and validate downstream staff and customer consumers.

## Standard Change Workflow

1. Inspect the active world, obligations, and consumer manifest:
   - `mirage status .`
   - `mirage scope . Coffee.step`
   - `mirage obligate list .`
   - Inspect `.mirage/impact.json`, `mirage/schema.mir`, `mirage/coffee.mir`, `server.py`, `views/counter.html`, and `views/board.html`.
2. If a requirement changes types or enum variants, update `mirage/schema.mir` and stage it without wiping obligations:
   - `mirage schema . --file mirage/schema.mir`
3. Update `mirage/coffee.mir` and stage the candidate rule (with Layer-2 Z3 verification):
   - `mirage swap . Coffee.step --file mirage/coffee.mir`
4. Whenever behavior may diverge across multi-step histories or a policy choice is underspecified, run:
   - `mirage diff-histories . --spec <explore.json>`
   - If the requirement leaves a customer-visible choice unspecified, escalate the distinguishing history to the owner before shipping and lock the approved decision with `mirage obligate add` + `mirage obligate status <dir> <id> authorized --rationale "..."`.
   - If an existing `Authorized` obligation is intentionally superseded by new terms, record the transition explicitly with `mirage obligate status <dir> <id> superseded --rationale "..."`.
5. Update `server.py`, `views/`, and `.mirage/impact.json` / `scripts/probe_consumers.py` so every downstream view honors the proposal.
6. Verify everything before committing:
   - `mirage fuzz . --seeds 16`
   - `mirage impact . --record-hashes` (must return `ship_ready: true` across Z3, obligations, watched files, and all consumers)
   - `mirage commit .`
