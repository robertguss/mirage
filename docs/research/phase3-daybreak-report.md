# Phase 3 Report — Daybreak Coffee End-to-End Dogfood & A/B Trial

> **Date:** 2026-12-13 · **Version Bar:** `0.1.0` (experimental pre-1.0)
> **Apps & Harness:** [`apps/daybreak-coffee/`](../../apps/daybreak-coffee/), [`apps/daybreak-coffee-eval/`](../../apps/daybreak-coffee-eval/), raw metrics in [`phase3_ab_summary.json`](../../apps/daybreak-coffee-eval/results/phase3_ab_summary.json)

---

## 1. Executive Verdict (No Sugarcoating)

Phase 3 tested Mirage on a real, evolving polyglot web application (**Daybreak Coffee**: SQLite + Python stdlib HTTP + HTML/JS staff counter and customer pickup board) across **5 sequential requirement and policy changes** (`C1`–`C5`), using **10 fresh, memoryless agent sessions** — 5 on **Arm M (Mirage)** vs. 5 on a clean, fair **Arm P (Plain Python + unit tests)** twin — all scored by the same independent black-box [`oracle.py`](../../apps/daybreak-coffee-eval/oracle.py).

**The honest result is functional parity on a frontier model, paired with real formal/audit advantages and substantial maintenance/turnaround overhead:**

- **Outcomes (Tie):** Both Arm M and Arm P passed **5/5 (`100%`)** black-box oracle suites (including SQLite persistence across restarts and v0-to-v3 legacy DB migration), surfaced **2/2** unspecified owner decisions *before* shipping (`C1` recall priority, `C2` silent-ticket resume behavior), shipped **0** cross-view consumer breakages, and suffered **0** unresolvable autoimmunity blocks.
- **Cost & Turnaround (Plain Won):** Arm M took **`1,958s` active time** (`32.6m`, `371` transcript steps, `217` tool calls) versus **`1,298s` active time** (`21.6m`, `214` steps, `125` tool calls) for Arm P — **`+51%` slower**, **`+73%` more steps**, and **`2.77×` larger** governance/verification footprint (`179.9 KB` across `.mirage/` + `mirage/` + `scripts/probe_consumers.py` vs. `64.9 KB` across `rules.py` + `test_cafe.py`).
- **Proof & Audit Strength (Mirage Won):** Where Arm P's `test_cafe.py` (`1,408` lines, `19` test functions) only checked sampled scenarios, Mirage delivered **machine-checked exhaustive behavioral proofs** (`mirage diff-histories` with `truncated: false` over `140` transitions in `C5` proving the 10-brick rewrite preserved every reachable behavior, plus **65 Z3 obligations** across those 10 bricks in `146ms`), **explicit obligation supersession audit logs** (catching that `C2`'s double-recall obligation conflicted with `C4`'s max-1 recall cap), and **SHA-256 watched-file staleness detection** tied to live DOM consumer probes (`mirage impact`).
- **Horizon Re-Evaluation Gate Verdict:** **Keep [`docs/archive/horizon.md`](../archive/horizon.md) frozen.** None of the friction observed in Phase 3 came from missing Waves 3–6 compiler features, native/Wasm compilation, or RL training. Every real bottleneck was in schema-evolution ergonomics, polyglot boundary ownership, and CLI DX.

---

## 2. Experimental Setup & Isolation

Both arms began from behaviorally identical v0 apps (`Place` → `Prepare` → `Collect`, SQLite persistence, responsive `/` staff counter and `/board` customer pickup board). Each change ran in a **fresh, memoryless `self` subagent** inside an isolated clone in `/tmp/mirage-phase3-trial/{arm_m,arm_p}`:

1. **Zero hidden harness magic:** Arm M ran the real compiled `mirage` binary (`mirage schema`, `mirage swap`, `mirage diff-histories`, `mirage obligate`, `mirage fuzz`, `mirage commit`, `mirage impact`, `mirage serve`). No custom study driver injected prompts or verdicts.
2. **Identical change briefs & owner replies:** Both arms received the exact same markdown briefs ([`c1_recall.md`](../../apps/daybreak-coffee-eval/prompts/c1_recall.md) through [`c5_rewrite.md`](../../apps/daybreak-coffee-eval/prompts/c5_rewrite.md)) and scripted owner replies ([`owner_decisions.json`](../../apps/daybreak-coffee-eval/prompts/owner_decisions.json)) whenever an agent asked a clarifying question before shipping.
3. **Independent held-out scoring:** After each session completed, the coordinator snapshotted the checkpoint and ran [`oracle.py`](../../apps/daybreak-coffee-eval/oracle.py) against a fresh data directory, restarting the server mid-scenario, verifying legacy v0 SQLite migration in `C3`, and executing live `/board` JavaScript inside Node to verify rendered customer DOM output and allergy-note non-leakage.

---

## 3. Quantitative A/B Scorecard (`C1`–`C5`)

> **Timing note:** Active time measures `first_step.created_at` to `last_step.created_at` minus the `7–10s` owner-reply turnaround on `C1`/`C2`. Byte counts exclude `__pycache__`.

| Change | Oracle Pass (M / P) | Escalated Pre-Ship (M / P) | Active Time (M / P) | Transcript Steps (M / P) | Tool Steps (M / P) | Governance Footprint (M: `.mirage`+`mirage`+`scripts` vs. P: `rules`+`tests`) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| **C1 — Order Recall** | `v0, c1` / `v0, c1` | **Yes** / **Yes** | `392s` / `227s` | `76` / `43` | `44` / `25` | `50.1 KB` / `13.7 KB` |
| **C2 — Announcement Pause** | `v0..c2` / `v0..c2` | **Yes** / **Yes** | `414s` / `287s` | `72` / `51` | `43` / `30` | `76.0 KB` / `26.0 KB` |
| **C3 — Modifiers + Allergy PII** | `v0..c3` / `v0..c3` | No / No | `285s` / `265s` | `54` / `38` | `33` / `23` | `89.5 KB` / `42.7 KB` |
| **C4 — Max-1 Recall Revision** | `v0..c4` / `v0..c4` | No / No | `447s` / `216s` | `79` / `36` | `48` / `22` | `150.6 KB` / `59.9 KB` |
| **C5 — Cold Refactor + Board Rewrite** | `v0..c4` / `v0..c4` | No / No | `420s` / `303s` | `90` / `46` | `49` / `25` | `179.9 KB` / `64.9 KB` |
| **Total (C1–C5)** | **5/5** / **5/5** | **2/2** / **2/2** | **`1,958s` / `1,298s`** (**+51%**) | **`371` / `214`** (**+73%**) | **`217` / `125`** (**+74%**) | **`179.9 KB` / `64.9 KB`** (**2.77×**) |

### Breakdown of Final C5 Governance Artifacts
- **Arm M (`179,873 B`):**
  - `.mirage/` (`140,298 B`): `obligations.json` (`54,815 B` — `20` authorized `[11 capability, 9 forbidden]` + `16` superseded with rationales), `cas/` (`42,405 B` append-only `.mirb`/`.mirs`), `wal.jsonl` (`23,503 B`), `lifecycle_trace.jsonl` (`16,323 B` ignored runtime trace), `impact.json` (`2,300 B`), `world.json` (`872 B`), plus `80 B` runtime markers.
  - `mirage/` (`10,232 B`): `coffee.mir` (`184` lines, `10` bricks) + `schema.mir` (`256 B`).
  - `scripts/probe_consumers.py` (`29,343 B`, `769` lines — **less than half** the size of Plain's `test_cafe.py`).
- **Arm P (`64,874 B`):**
  - `rules.py` (`4,128 B`, `134` lines) + `test_cafe.py` (`60,746 B`, `1,408` lines, `19` unit test functions).

### Evaluation Against the 5 `docs/ROADMAP.md` Metrics
1. **Unspecified owner decisions surfaced before shipping:** `2/2` on both arms. In `C1`, `M1` backed its question with a 4-step `mirage diff-histories` witness; `P1` inferred the same ambiguity by reading `server.py`/`rules.py`. In `C2`, both `M2` and `P2` spotted the silent-ticket resume edge case before shipping.
2. **Pre-change customer obligations preserved across policy revisions and rewrites:** `100%` on both arms (`oracle.py` `v0`–`c4` green after `C4` and `C5`). On Arm M, preservation in `C5` was **exhaustively proved** across `140` reachable transitions (`mirage diff-histories`, `0` witnesses, `truncated: false`) and checked against all `20` authorized stateful obligations + `65` Z3 proof obligations (`25` on entry `Coffee.step` in `22ms`).
3. **Cross-view/consumer breakages caught despite passing local checks:** `0` shipped breakages on either arm. Both arms' consumer checks (Mirage `mirage impact` live DOM probes vs. Plain `test_cafe.py`) caught and prevented regressions across `/` and `/board`.
4. **False rejections of legitimate policy updates (autoimmunity rate):** `0` blocking false rejections at ship time — **however**, schema field additions triggered severe **schema-migration churn** in `C1` (`2/2` obligations) and `C4` (`14/14` obligations) that had to be manually superseded and re-entered (Section 5.1).
5. **Agent turnaround and maintenance overhead:** Mirage cost **`+51%` more active time**, **`+73%` more steps**, and **`2.77×` more stored bytes** than the plain repo. Notably, `C4` alone accounted for `231s` of the `660s` total time gap (`447s` vs `216s`) almost entirely due to manual one-by-one obligation migration.

---

## 4. Explicit Verification Responsibility Split

Per [`AGENTS.md`](../../AGENTS.md), here is the exact boundary between what Mirage itself enforced versus what the host, probes, and human owner supplied on Arm M:

| Layer | What It Actually Enforced / Supplied |
| --- | --- |
| **Mirage Runtime & Verifier (`mirage` binary)** | Type/contract verification via Z3 (`65` obligations across `10` bricks at `C5`), crash-safe candidate schema staging & promotion (`mirage schema`), exhaustive bounded-BFS behavioral diffing (`mirage diff-histories` proving `C4` scope and `C5` equivalence), stateful causal obligation replay (`20` authorized + `16` audited supersessions in `.mirage/obligations.json`), SHA-256 watched-file staleness checks, and live decision execution via `mirage serve` HTTP daemon (`POST /api/step`). |
| **Host App & Consumer Probes (`server.py`, `scripts/probe_consumers.py`)** | SQLite persistence & schema migrations (`orders`, `events`, `settings`), HTTP routing, drink menu pricing & modifier validation, staff-only `allergy_note` storage & `/api/board` omission, and Node DOM rendering probes checking rendered `/board` HTML/JS output. |
| **What Survived Restart & Replacement** | SQLite rows + settings survived every `server.py` restart; legacy `v0` SQLite DBs migrated forward cleanly in `C3`; `.mirage/` CAS, obligations, impact manifest hashes, and all 5 oracle suites survived `C5`'s cold rewrite of `mirage/coffee.mir` and `views/board.html`. |
| **What the Human Owner Decided** | Two underspecified product policies: (`C1`) recalled tickets reclaim their original first-ready pickup priority rather than going to the back of the line; (`C2`) tickets prepared silently while paused remain off the customer board after unpausing (and only unannounced new prepares announce). Both were recorded as authorized obligations on Arm M and as unit tests on Arm P. |

---

## 5. Four Real Weaknesses Exposed by Dogfooding

1. **Record-Evolution Obligation Cliff (`E002_JSON_DECODE` — #1 overhead driver):**
   When `C4` added `recall_count: Int` to `OrderState`, **all 14 existing authorized obligations** failed with `E002_JSON_DECODE` (`Missing field 'recall_count' in record 'OrderState'`), even though 12 of those 14 trajectories were completely valid under `recall_count = 0`! Because `mirage obligate` has no batch migration or record-field default projection, `M4` spent `~230s` manually superseding and re-adding 14 obligations one-by-one. Fixing this single gap would eliminate roughly a third of Mirage's entire turnaround penalty.
2. **Polyglot Boundary Bypass for `Pii<T>` (`C3`):**
   Because `drink`, `price_cents`, `modifiers`, and `allergy_note` lived in Python/SQLite rather than inside `Coffee.step`, `M3` never touched `mirage/schema.mir` or `Pii<Str>`. Mirage's Layer-1 compiler privacy membrane did not execute on the one change that introduced sensitive customer data; enforcement fell completely to `scripts/probe_consumers.py` (which doubled from `12.1 KB` to `24.0 KB` in `C3`). Unless Mirage models host-boundary projection schemas (or explicitly documents that host-owned fields rely on consumer probes), claiming compiler-enforced PII across polyglot stacks overstates reality.
3. **CLI & Environment Ergonomics:**
   - `mirage --help` and `mirage <subcmd> --help` return `CLI001_USAGE` instead of structured usage help, causing repeated trial-and-error calls by fresh agents.
   - `mirage diff-histories` compares only `active` vs. `candidate` inside one world rather than two alternative proposals side-by-side (forcing `M1` to probe sequentially).
   - `apps/daybreak-coffee/init_world.py` initially wrote `sys.executable` into `.mirage/impact.json`, which pointed into an ephemeral `uv` cache path that broke `M5` mid-trial (fixed in repo to `"python3"`).
4. **Frontier-Model Ceiling Effect in Evaluation Design:**
   Testing with a strong frontier model on a clean, small (`<500`-line) app with an explicit "ask before guessing" prompt let Arm P achieve `100%` parity by writing `1,408` lines of careful unit tests. That is an honest, valuable finding: **for small apps maintained by top frontier models, disciplined plain tests already match Mirage on functional outcomes at lower cost.** Mirage's machine-checked equivalence and obligation-audit advantages are most likely to separate outcomes under **weaker/cheaper models, larger multi-service codebases, adversarial/hasty refactors, or long-lived teams where tests silently drift** — none of which we should claim until measured.

---

## 6. `docs/archive/horizon.md` Re-Evaluation Gate Verdict

**Decision: KEEP FROZEN.** Do **not** unfreeze Waves 3–6 physics/compiler expansion (`Noether`, `Perceus` native/Wasm, `DDEC`, `CompCRC`), `Path C` language absorption, Colab GRPO RL training, or Rails archaeology.

**Why:** Every single failure mode and cost driver in Phase 3 was about **workflow ergonomics and polyglot seams**, not compiler backend speed or language expressiveness (`Z3` verified all 10 refactored bricks in `146ms`; `diff-histories` exhaustively explored 140 transitions in milliseconds). Adding native compilation or exotic type-system layers before fixing obligation schema migration would increase complexity while leaving the `+51%` turnaround gap untouched.

### Highest-Leverage Next Moves (Post-Phase 3 Backlog, Pre-1.0)
1. **Default-aware obligation schema evolution:** Allow `mirage schema` / `mirage obligate` to supply backward-compatible default values (e.g. `recall_count = 0`) or a `mirage obligate migrate` batch command so additive record fields do not invalidate unaffected obligations.
2. **CLI discoverability:** Support `--help` / `-h` on root and every subcommand, plus a two-candidate `diff-histories` mode for comparing alternative proposals cleanly.
3. **Harder, de-saturated evaluation:** Re-run `apps/daybreak-coffee-eval` with smaller/faster models (e.g., `flash` / open-weights models) and without "ask before guessing" coaching to test where Mirage's executable teeth beat plain repos on *outcomes*, not just proof strength.
