# Phase 4 Report — DX Hardening & De-Saturated `flash` A/B Separation Trial

> **Date:** 2026-12-13 · **Version Bar:** `0.1.0` (experimental pre-1.0) · **Model:** `flash`
> **Raw Metrics:** [`phase4_flash_ab_summary.json`](../../apps/daybreak-coffee-eval/results/phase4_flash_ab_summary.json) · **Prior Frontier Baseline:** [`phase3-daybreak-report.md`](phase3-daybreak-report.md)

---

## 1. Executive Verdict (Brutally Honest)

Phase 4 shipped the three DX fixes identified in Phase 3 (`mirage obligate migrate`, CLI `--help`, and two-candidate `mirage diff-histories --alt-a/--alt-b`) and then ran a **de-saturated 10-session A/B separation trial** on [`apps/daybreak-coffee-eval/`](../../apps/daybreak-coffee-eval/) using **`Model: "flash"`** and **neutral, uncoached `AGENTS.md` files** (pure tool documentation on both arms, zero "ask before guessing" lecturing).

**Two sharp, falsifiable truths emerged:**

1. **The DX fixes worked cleanly:**
   - `mirage --help` was used in **5/5** Mirage sessions and drove `CLI001_USAGE` errors to **0**.
   - `mirage obligate migrate --fill OrderState.recall_count=0` worked first-shot in `FM4`, slashing `C4`'s relative time ratio against Plain from **`2.07×` (Phase 3) → `1.61×` (Phase 4)**, trimming step overhead from **`+73%` → `+57%`**, and cutting `.mirage/obligations.json` by **`-58%`** (`54.8 KB` → `23.2 KB`, `0` churned supersessions).
   - `FM5` spontaneously ran `mirage check --z3 --audit-rules`, producing a `108`-line `6`-brick decision engine (shorter than Plain's `119`-line `rules.py`) with **76 Z3 obligations** and **0 survived mutation-audit mutants**.
2. **De-saturating to `flash` broke perfection — and Mirage *still* tied Plain Python on shipped functional outcomes:**
   - **Both `FM1` and `FP1` failed `C1` identically:** Neither arm noticed the unspecified recall-priority ambiguity on `flash`. Both silently guessed back-of-the-line priority (`[102, 101]` instead of `[101, 102]`), causing `oracle.py` `c1` (and `c4`'s priority check) to fail identically on both arms while `v0`, `c2`, `c3`, and isolated `c4` max-1-recall enforcement all passed on both arms.
   - **Both `FM2` and `FP2` escalated `C2`'s unpause ambiguity (`1/2` pre-ship escalations on both arms).**
   - **Mirage still cost `+52%` active time (`647s` vs `425s`), `+57%` transcript steps (`277` vs `176`), and `2.79×` total governance bytes (`126.4 KB` vs `45.3 KB`)** — though `probe_consumers.py` (`18.6 KB`) stayed under half of Plain's `test_cafe.py` (`41.5 KB`).

**The core architectural takeaway:** Adding `mirage diff-histories --alt-a/--alt-b` did **not** prevent `FM1`'s silent guess (0/5 sessions invoked `--alt-a`/`--alt-b`) because `diff-histories` only contrasts interpretations an agent *already thought of*. Worse, `FM1` unilaterally called `mirage obligate add` with `"status": "authorized"` around its own silent guess — proving that **agent self-authorization turns Mirage's obligation store into a high-ceremony mirror of self-confirming unit tests unless ambiguity discovery (`mirage spec-probe --union`) and human authorization boundaries are structurally enforced.**

---

## 2. Quantitative A/B Scorecard (`flash`, `C1`–`C5`)

> **Timing note:** Active time measures `first_step.created_at` to `last_step.created_at` minus owner-reply wait on `C2` (`6s` on `FM2`, `16s` on `FP2`). Byte counts exclude `__pycache__`.

| Change | Oracle Pass (FM / FP) | Escalated Pre-Ship (FM / FP) | Active Time (FM / FP) | Transcript Steps (FM / FP) | Tool Steps (FM / FP) | Governance Footprint (FM vs. FP) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| **C1 — Order Recall** | `v0` / `v0` *(both failed `c1`)* | **No** / **No** | `92s` / `45s` | `49` / `31` | `31` / `20` | `41.9 KB` / `9.4 KB` |
| **C2 — Announcement Pause** | `v0, c2` / `v0, c2` | **Yes** / **Yes** | `172s` / `96s` | `61` / `38` | `37` / `21` | `67.0 KB` / `18.0 KB` |
| **C3 — Modifiers + Allergy PII** | `v0, c2, c3` / `v0, c2, c3` | No / No | `95s` / `105s` | `49` / `38` | `32` / `21` | `77.6 KB` / `32.0 KB` |
| **C4 — Max-1 Recall Revision** | `v0, c2, c3`* / `v0, c2, c3`* | No / No | `121s` / `75s` | `57` / `29` | `34` / `18` | `102.7 KB` / `40.9 KB` |
| **C5 — Cold Refactor + Board Rewrite** | `v0, c2, c3`* / `v0, c2, c3`* | No / No | `167s` / `104s` | `61` / `40` | `38` / `24` | `126.4 KB` / `45.3 KB` |
| **Total (C1–C5)** | **3/5 suites** / **3/5 suites** | **1/2** / **1/2** | **`647s` / `425s`** (**+52%**) | **`277` / `176`** (**+57%**) | **`172` / `104`** (**+65%**) | **`126.4 KB` / `45.3 KB`** (**2.79×**) |

*\*Isolated post-hoc check confirmed **both** `arm_m_c5` and `arm_p_c5` properly enforced `C4`'s max-1-recall limit across SQLite restarts (`first=200`, `second_after_restart=409`); `oracle.py`'s `c4` check failed solely because it also re-asserts `C1`'s recall priority (`[101, 102]`).*

---

## 3. Phase 3 (`gemini-4-neon`, Pre-DX) vs. Phase 4 (`flash`, Post-DX)

| Dimension | Phase 3 Arm M (`gemini-4-neon`) | Phase 4 Arm M (`flash` + DX fixes) | Measured Delta |
| --- | :---: | :---: | :---: |
| **`C4` active time vs. Plain (`M4/P4`)** | `2.07×` (`447s` vs `216s`) | `1.61×` (`121s` vs `75s`) | **`-22%` relative penalty** (`mirage obligate migrate` eliminated manual 14-obligation rewrite) |
| **Total step overhead vs. Plain** | `+73.4%` (`371` vs `214`) | `+57.4%` (`277` vs `176`) | **`-16 pts`** |
| **Total active-time overhead vs. Plain** | `+50.8%` (`1,958s` vs `1,298s`) | `+52.2%` (`647s` vs `425s`) | Flat (`~1.5×` structural cost of dual `.mir` + host maintenance) |
| **Final `.mirage/obligations.json` size** | `54,815 B` (`20` auth + `16` sup) | `23,242 B` (`16` auth + `0` sup) | **`-57.6%`** |
| **Final total governance footprint** | `179,873 B` (`124 KB` ex-trace) | `126,368 B` (`90 KB` ex-trace) | **`-29.7%`** (`-27%` ex-`lifecycle_trace.jsonl`) |
| **`CLI001_USAGE` trial-and-error hits** | Multiple across `M1`–`M5` | **`0`** (`--help` used in `5/5` sessions) | Eliminated |
| **C1 Recall Priority Escalated?** | Yes (`M1` & `P1`) | **No (`FM1` & `FP1`)** | Uncoached `flash` missed C1 on **both** arms |

---

## 4. Explicit Responsibility Split (`AGENTS.md`)

| Layer | What Happened on Arm M (`flash`) |
| --- | --- |
| **Mirage Runtime & Verifier (`mirage` binary)** | Enforced Layer-1/Layer-2 Z3 contracts (`76` obligations across `6` bricks at `FM5`, `0` survived `--audit-rules` mutants), crash-safe schema staging (`mirage schema`), schema-typed additive backfill (`mirage obligate migrate`), `16/16` stateful obligation replay, SHA-256 watched-file staleness checks, and `mirage diff-histories` equivalence (`witnesses: []` on `FM5`). **Did not prevent** `FM1` from guessing back-of-line recall priority or self-authorizing 4 obligations for that guess. |
| **Host App & Consumer Probes (`server.py`, `scripts/probe_consumers.py`)** | Owned SQLite tables, legacy DB migrations (`C3`, `C4`), drink pricing/modifiers, staff-only `allergy_note` isolation from `/api/board`, and live Node DOM verification of `/` and `/board` (`18.6 KB` vs Plain's `41.5 KB` `test_cafe.py`). |
| **What Survived Restart & Replacement** | SQLite orders, `recall_count`, settings, `.mirage/` CAS + obligations, and all working features (`v0`, `c2`, `c3`, max-1-recall) survived server restarts and `FM5`'s cold rewrite of `mirage/coffee.mir` and `views/board.html` — and `FM1`'s wrong back-of-line priority **also** survived every session because it had been self-authorized! |
| **What the Human Owner Decided** | Only `C2` (Option A: keep already-prepared silent tickets unannounced on resume), because both `FM1` and `FP1` failed to ask about `C1`. |

---

## 5. What This Means for Mirage's Next Real Move

After **20 isolated end-to-end sessions** (`10` frontier + `10` `flash`), the evidence is unambiguous:

1. **Keep [`docs/archive/horizon.md`](../archive/horizon.md) frozen.** None of the gaps are compiler backends or exotic type features.
2. **Stop expecting a single coding agent to discover spec ambiguities on its own.** `FM1` proved that giving an agent `diff-histories --alt-a/--alt-b` does nothing when the agent never suspects a second reading exists. The real missing link in the workflow is **enforced dual-translator ambiguity probing (`mirage spec-probe --union`) *before* implementation**, paired with **separating `Provisional` (agent-authored) from `Authorized` (owner-signed)** so a coding agent cannot silently rubber-stamp its own assumptions into `Authorized` obligations!
3. **Accept the `~1.5×` baseline tax honestly:** On a small `<500`-line CRUD app, Mirage's formal guarantees (`76` Z3 proofs, `0` rule-audit survivors, exhaustive equivalence, watched-file staleness) cost `~1.5×` active time over plain Python. Mirage earns that tax where **silent ambiguity, unauthorized drift, or security/invariant violations (`CaMeL`, `Pii<T>`, `Budget`, Z3)** carry real production cost — not on ordinary unguarded CRUD glue.
