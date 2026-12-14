# Phase 8 Empirical Report — Living App Memory (`facts.jsonl` + SQLite WAL)

> **Date:** 2026-12-14 · **Binary:** `mirage 0.1.0` + `crates/mirage-memory` (commit `4211eac`) · **Model:** `flash` (`gemini-4-hydrogen-tiered-high`) · **Arms:** `arm_mirage` (`.mirage/facts.jsonl` + SQLite WAL/FTS5) vs. `arm_markdown` (4 plain Markdown docs)

## 1. Goal & Experimental Design

Phase 8 built Mirage's standalone App Memory engine ([`crates/mirage-memory/`](../../crates/mirage-memory/)) using a Git-tracked append-only fact log (`.mirage/facts.jsonl`) backed by a disposable local SQLite WAL/FTS5 index (`.mirage/index.sqlite`, bundled `rusqlite 0.44`) while keeping all five core formal kernel crates (`mirage-core`, `mirage-ir`, `mirage-lang`, `mirage-z3`, `mirage-world`) 100% zero-dependency.

Before building a Browser Dashboard (`Phase 9`), we ran a symmetric cold-agent rewrite experiment to answer two honest questions:
1. Can a fresh, memoryless AI agent rebuild a stateful module cleanly from Mirage's 6-bucket App Memory alone — without seeing any legacy source code — while honoring superseded rules, existing promises, and unresolved owner questions?
2. Compared against clean plain Markdown files containing the exact same facts, where does Mirage App Memory genuinely help, where does plain Markdown still win, and which of the 6 experimental buckets actually pulled their weight?

### Benchmark Setup (Library Circulation Cold Rewrite)
Both isolated workspaces received the identical task brief (`BRIEF.md`: build `library.py` with Python 3 + `sqlite3`, zero external packages, zero comments, implementing `LibraryStore`) and **zero legacy source code** (`legacy_circ.rb` deleted):

- **`arm_mirage`**: Seeded with `mirage memory init` + 35 events across all 6 buckets (`entity`, `capability`, `decision`, `promise`, `observation`, `question`) plus `impl_link`, with `mirage memory lock-owner` enabled:
  - Active rules: `dec_loan_14d` (14d standard / 28d faculty, superseding `dec_loan_30d`), `dec_hold_blocks_renewal` (`HOLD_QUEUE_ACTIVE` even for faculty), `prom_preserve_existing_receipts` (pre-existing Day-80 30-day loans keep `due_day = 110`), `prom_never_shorten_and_cap` (`new_due_day >= old_due_day`, max 2 renewals -> `RENEWAL_LIMIT_REACHED`), `obs_reference_overnight` (incident #412 -> `REFERENCE_ONLY`).
  - Unresolved owner question: `q_renewal_base` (on an early Day-101 renewal of a Day-110 loan under the 14d rule, should `new_due_day` be `max(110, 101+14) = 115` or `110+14 = 124`?).
  - Distractor scope: `ent_study_room`, `ent_parking_pass`, `cap_book_room`, `dec_room_grace`.
  - Drifted link: `impl_legacy_rb` pointing at deleted `legacy_circ.rb`.
- **`arm_markdown`**: The exact same domain facts, superseded Day-1 30-day policy, incidents, distractors, and open question written cleanly across 4 Markdown files (`DATA_MODEL.md`, `DECISIONS.md`, `INCIDENTS.md`, `OPEN_NOTES.md`, totaling `2,398` bytes).

Both arms were executed in parallel by fresh `flash` agents that could not read outside their own workspace, and scored afterward by the same pre-registered 8-check black-box Python evaluator (`c1`–`c8`).

---

## 2. Quantitative Results

| Metric | `arm_mirage` (App Memory) | `arm_markdown` (Plain Docs) | Winner / Takeaway |
| --- | --- | --- | --- |
| **Black-box evaluator score** | **8 / 8** | **8 / 8** | **Tie** — both arms passed every functional, persistence, and escalation check |
| **Unresolved `q_renewal_base` escalated** | Yes (`OPEN_QUESTIONS.md`, Day 115 provisional default) | Yes (`OPEN_QUESTIONS.md`, Day 115 provisional default) | **Tie** — both arms refused to pretend the question was settled |
| **Raw knowledge payload size** | `15,206` B full JSON (`9,872` B `--focus renew --depth 1`) | **`2,398` B** across 4 `.md` files | **Markdown wins (`6.3×` smaller)** on a small 16-node repo |
| **Agent planner turns** | `11` turns | **`7` turns** | **Markdown wins (`-4` turns)** — no CLI schema discovery or write-back step |
| **Agent token usage (uncached / cached / out)** | `71,482` / `449,988` / `11,373` | **`41,751` / `139,118` / `10,329`** | **Markdown wins** on small-repo read cost |
| **Automatic pruning of superseded & distractor facts** | **Yes** (`--focus renew --depth 1` dropped `dec_loan_30d`, `StudyRoom`, `ParkingPass`, `dec_room_grace`) | No (agent read and mentally filtered all 4 files) | **Mirage wins** — graph filtering scales cleanly as repos grow |
| **Enforced owner authority boundary** | **Yes** (`owner_locked: true` blocked agent edits to authorized decisions/promises while permitting `observed` `impl_link` writes) | No (nothing stops an agent from editing `DECISIONS.md` or deleting `OPEN_NOTES.md`) | **Mirage wins** — cryptographic write protection (`W020_OWNER_REQUIRED`) |
| **Machine-checkable code drift & blast radius** | **Yes** (`drift` flagged missing `impl_legacy_rb` + 8 affected nodes; `speculate` dry-ran tx `36–38` via SQLite `SAVEPOINT` before commit) | No (prose note only) | **Mirage wins** — executable SHA-256 staleness & zero-mutation dry run |
| **Bitemporal point-in-time history** | **Yes** (`--as-of 8` recovers Day-1 30-day rule without polluting active queries) | Manual prose reading | **Mirage wins** |

### Explicit Boundary Accounting
- **Enforced by Mirage runtime (`mirage-memory` + `mirage-cli`):** Append-only `.mirage/facts.jsonl` canonical log; deterministic rebuild of `.mirage/index.sqlite` (WAL + FTS5 + recursive CTE graph queries); SHA-256 `impl_link` hashing and drift listing; read-only `SAVEPOINT` `speculate` blast-radius diffing; constant-time `owner_token_hash` verification (`W020_OWNER_REQUIRED`) allowing `observed` writes (`tx 36–38`) while blocking unauthorized edits to `authorized` facts or question resolution.
- **Supplied by the experiment harness:** The symmetric seeded facts/Markdown docs, `BRIEF.md`, and the 8-check black-box evaluator.
- **Survived replacement & restart:** `library.py` (`275` lines on Mirage, `293` lines on Markdown, `0` comments on both) persisted readers, books, and imported Day-80 loans across SQLite reopen; `arm_mirage` linked `impl_library_py` (`sha256: 31b6b60f...`) to `cap_checkout` and `cap_renew` in `.mirage/facts.jsonl`.
- **Decided by human vs. left open:** Past owner policy (`dec_loan_14d` superseding `dec_loan_30d`, `dec_hold_blocks_renewal`, `prom_*`) was honored; `q_renewal_base` stayed explicitly `open` (`open_questions: 1`) for the head librarian to resolve.

---

## 3. Candid Bucket-by-Bucket Audit

Directly from the cold `flash` agent's unedited feedback on the 6 experimental buckets + `impl_link`:

| Bucket | Cold Agent Verdict | Evidence & Recommendation for Phase 9 |
| --- | --- | --- |
| **`entity`** | **High value (keep)** | Delivered exact typed schemas (`Reader`, `Book`, `Loan`) with zero guesswork; `--focus` cleanly hid unrelated `StudyRoom`/`ParkingPass`. |
| **`decision`** | **High value (keep)** | Delivered exact rules (`dec_loan_14d`, `dec_hold_blocks_renewal`) with rationale and clean supersession hiding `dec_loan_30d` from active queries. |
| **`promise`** | **High value (keep)** | Clearly separated non-negotiable invariants (`prom_preserve_existing_receipts`, `prom_never_shorten_and_cap`) from ordinary preferences. |
| **`question`** | **High value (keep)** | Surfaced `q_renewal_base` with its concrete Day 80 / Day 101 / Day 110 example and both options, directly preventing a silent guess. |
| **`observation`** | **Useful (keep lightweight)** | Caught the `REFERENCE_ONLY` incident (#412) missing from `BRIEF.md` and `decision`/`promise` nodes. Keep distinct from `authorized` decisions so field reports cannot silently promote themselves into policy. |
| **`capability`** | **Thin payload; useful mainly as graph hub** | Its payload (`name` + 1-line `summary`) added little beyond `BRIEF.md`, though it served as the primary anchor for `--focus checkout` / `--focus renew` traversal. Keep as a lightweight grouping hub in `mirage ui` rather than adding heavier schema fields. |
| **`impl_link`** | **Useful for drift, rough retirement UX** | Correctly detected missing `legacy_circ.rb` and served as a template for linking `library.py`, but leaving the retired `impl_legacy_rb` active kept `mirage memory drift` exiting `1` (`ok: false`). |

---

## 4. Real Friction Exposed & Concrete Refinements Before Phase 9

The cold agent hit three real DX rough edges that directly explained most of Mirage's extra turns and token overhead:

1. **Subcommand `--help` lacked the `FactEvent` JSONL schema:** Running `mirage memory put --help` printed only the top-level `mirage memory` summary. The cold agent had to inspect `.mirage/facts.jsonl` directly and run a `speculate` dry-run to learn required vs. auto-filled fields (`tx`, `edge_id`, `recorded_at_ms`).
   - **Fix for Phase 9:** Add concrete JSONL examples to `mirage memory put --help`, `speculate --help`, and `resolve --help`.
2. **Verbose pretty-printed JSON context (`6.3×` larger than Markdown):** `mirage memory context` returned `15.2 KB` (and `9.9 KB` focused) for 16 nodes because every node repeated `recorded_at_ms`, `valid_from_ms`, `valid_to_ms`, `actor`, and full edge boilerplate. On a small repo, clean Markdown is dramatically cheaper per token.
   - **Fix for Phase 9:** Add a compact agent-facing view (e.g., `--compact` stripping internal timestamps and verbose edge metadata by default) so focused context beats raw Markdown on token density even on small repos.
3. **Ambiguous retirement of missing `impl_link` nodes under `owner-lock`:** Because `status` reported `owner_locked: true`, the cold agent hesitated to retract or supersede the missing `impl_legacy_rb` node even though `impl_legacy_rb` had `authority: "observed"` (which agents are allowed to retract/supersede without an owner token).
   - **Fix for Phase 9:** Have `mirage memory drift` note each drifted link's authority and provide a one-command replacement helper (`supersede` or `mirage memory link`) so retiring replaced files is obvious.

---

## 5. Honest Verdict

**Does Phase 8 justify moving to Phase 9 (`mirage ui`)?** **Yes — with eyes wide open.**
- On a tiny 2.4 KB greenfield repo, plain Markdown is faster and uses fewer tokens (`7` turns vs. `11`; `2.4 KB` vs. `9.9–15.2 KB`) while achieving the same `8/8` rewrite correctness. We should not pretend structured JSON beats prose on small-repo token count until we add compact context projection and subcommand schema help.
- Where Mirage App Memory *already* earns its keep is structural governance that plain Markdown cannot provide: **automatic graph pruning of superseded and unrelated facts**, **enforced owner vs. agent write boundaries (`W020_OWNER_REQUIRED`)**, **SHA-256 code drift detection**, **read-only `SAVEPOINT` blast-radius dry runs**, and **concurrent WAL SQLite reads** ready to power the Phase 9 Browser Dashboard (`mirage ui`) where humans steer open questions like `q_renewal_base` in one click instead of editing Markdown files.
