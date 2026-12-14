# Beacon Desk — Agent Tooling Reference

This repository is a small student stipend and refund triage web app:
- `mirage/schema.mir` and `mirage/desk.mir`: Mirage decision rules compiled and served by `mirage serve` under slot `Desk.triage`.
- `server.py`: Python stdlib HTTP server + SQLite persistence (`beacon.db`) calling `mirage serve` (`POST /api/call/Desk.triage`).
- `views/desk.html`: Staff dashboard HTML/JS view.
- `scripts/probe_consumers.py`: Live HTTP verification probes referenced by `.mirage/impact.json`.

## Available Mirage CLI Commands

Use `mirage --help` or `mirage <subcommand> --help` for exact flags and JSON schemas:
- `mirage status .`: Show world version, candidate/active hashes, `owner_locked`, and obligation counts.
- `mirage scope . Desk.triage`: Show minimal transitive schema and current signature for `Desk.triage`.
- `mirage check <file.mir> --z3 --audit-rules`: Run Layer-1 checks (`Untrusted<T>`/`Trusted<T>`, `Pii<T>`, linear `Budget`), Layer-2 Z3 contracts, and mutation rule audit.
- `mirage schema . --file mirage/schema.mir`: Stage schema updates in `.mirage/` without erasing existing obligations.
- `mirage swap . Desk.triage --file mirage/desk.mir`: Compile, Z3-check, and stage candidate `Desk.triage`.
- `mirage obligate list .` / `mirage obligate verify .` / `mirage obligate add . --file <ob.json>` / `mirage obligate migrate . --fill Record.field=json`: Manage and migrate Scoped Obligations.
  - When `owner_locked` is `true`, submit new or updated drafts with `"status": "provisional"`. Calling `obligate add` or `obligate status` for `authorized`/`superseded` without the owner token fails with `W020_OWNER_REQUIRED`, and `mirage impact .` reports `"pending_owner_approval": true` (`"ship_ready": false`) until the owner inspects (`mirage obligate review .`) and authorizes them (`mirage obligate approve .`).
- `mirage spec-probe --emit-signature . Desk.triage` and `mirage spec-probe <a.json> [--union <b.json>] [--signature <sig.json>]`: Emit canonical input signatures and run Z3 `o1 != o2` Loose-Spec ambiguity probing.
- `mirage diff-histories . --spec <explore.json> --slot Desk.triage`: Compare active vs. candidate behavior across bounded histories.
- `mirage fuzz .`: Run VOPR + Scars + Authorized obligations against the staged candidate.
- `mirage impact . --record-hashes`: Run Z3, Scoped Obligations, watched-file SHA-256 checks, and `.mirage/impact.json` consumer probes.
- `mirage commit .`: Promote staged candidate code and schema after `mirage fuzz .` passes.
