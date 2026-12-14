# Phase 5 Report — Owner-Locked Authority Boundary & `flash` Outcome Separation

> **Date:** 2026-12-14 · **Version Bar:** `0.1.0` (experimental pre-1.0) · **Model:** `flash`
> **Raw Metrics:** [`phase5_flash_separation_summary.json`](../../apps/daybreak-coffee-eval/results/phase5_flash_separation_summary.json) · **Phase 4 Baseline:** [`phase4-flash-ab-report.md`](phase4-flash-ab-report.md)

---

## 1. Executive Verdict (Brutally Honest)

Phase 5 tested the single architectural hypothesis raised by Phase 4: whether combining **(a) an opt-in owner-locked obligation authority boundary** (`mirage obligate lock-owner` + `pending_owner_approval: true` hard ship gate) with **(b) pre-coding dual-translator ambiguity probing** (`mirage spec-probe --union` with multi-input merge) breaks Mirage out of its `3/5` tie with plain Python on **`Model: "flash"`** using neutral, uncoached `AGENTS.md` files.

**Three sharp, falsifiable truths emerged:**

1. **Mirage achieved its first clean outcome separation over Plain Python on `flash` — `5/5` vs. `3/5` (`v0`–`c4` all passing on `oracle.py`):**
   - Just like Phase 4's `FM1` and `FP1`, Phase 5's `P5M1` (`flash`) **silently guessed back-of-the-line recall priority** (`pickup_key = 4`).
   - Unlike Phase 4, **`owner-lock` hard-blocked `P5M1` from shipping** (`ship_ready: false`, `"5 provisional obligations awaiting owner approval"`). Reviewing `ob_recall_reprepare_collect`'s concrete causal trace (`Place(1) -> Prepare(2) -> Recall(3) -> Prepare(4)` returning `pickup_key: 4`) exposed the wrong policy **before commit**. `P5M1` added `first_ready_key`, ran `mirage obligate migrate`, added `ob_recall_preserves_pickup_priority` (`pickup_key: 2`), received owner authorization, and all five changes (`C1`–`C5`) shipped **`5/5` green on `oracle.py`**.
   - **Zero unnecessary friction on non-behavioral work:** `owner-lock` triggered structured review on **`C1`, `C2`, and `C4`** (every change that introduced new kernel behavior) while allowing **`C3`** (host-side modifiers/PII) and **`C5`** (cold 6-brick `.mir` refactor + board rewrite) to ship with **0 owner interruptions**.
2. **`mirage spec-probe --union` showed BOTH real value AND two hard, real limits on `flash`:**
   - **True Positives (`C2`, `C3`):** Caught `c2_pause_recall` (`{first_ready_key: 1, pause_announcements: true, sequence: 2} -> 0 vs 1`) and `c3_duplicate_modifiers` (`{decaf_count: 2, ...} -> 450 vs -1`, directly exercising Phase 5's multi-input `--union` merge) **before a single line of code was written**.
   - **True Miss (`C1`):** Both `flash` translators stayed strictly inside existing `{phase, pickup_key, action, sequence}` fields and returned `unambiguous: true` (`0` questions) — proving single-vendor `flash` translators share a correlated blind spot when an ambiguity requires inventing a *new* state variable (`first_ready_key`).
   - **False Alarm (`C4`):** Individually both `TA4` and `TB4` returned `unambiguous: true` (`0` false alarms), but `--union` fabricated an ambiguity (`{action: 3 [Collect], is_ready: true, recall_count: 1} -> 409 vs 200`) purely because `TA4` modeled `Recall`-only (`is_ready: Bool`) while `TB4` modeled all 4 actions (`phase/action: Int`). **Concrete lesson:** `--union` must require a compiler-emitted shared input signature rather than free-form translator-invented variable names.
3. **The honest cost ledger:**
   - Coding sessions (`P5M1`–`P5M5`) took **`776s` active time** (`1.83×` vs Phase 4 Plain `425s`, `1.20×` vs Phase 4 pre-lock Mirage `647s`).
   - Adding pre-coding parallel dual translators (`261s` parallel wall, `446s` serial agent-time) brings end-to-end active time to **`1,037s`** (`2.44×` vs Plain `425s`) and governance footprint to **`138.3 KB`** (`3.06×` vs Plain `45.3 KB`).
   - **Notice what actually bought the `3/5 -> 5/5` jump:** `owner-lock` caught `C1` *without* needing pre-coding translators at all (for only `+129s` coder active time over Phase 4 Mirage, including the full `C1` rework after rejection!).

---

## 2. Head-to-Head Scorecard (`flash`, `C1`–`C5`)

| Metric | Phase 4 Plain (`FP1`–`FP5`) | Phase 4 Mirage Pre-Lock (`FM1`–`FM5`) | Phase 5 Mirage Owner-Locked + Probe (`P5M1`–`P5M5`) |
| --- | :---: | :---: | :---: |
| **Final `oracle.py` Score at C5** | `3/5` (`v0, c2, c3`; failed `c1, c4`) | `3/5` (`v0, c2, c3`; failed `c1, c4`) | **`5/5` (`v0, c1, c2, c3, c4` ALL PASS)** |
| **C1 Recall-Priority Bug Caught Pre-Ship?** | No (shipped passing tests for wrong guess) | No (agent self-authorized wrong guess) | **Yes (`owner-lock` causal-trace rejection)** |
| **Owner Review Gates Triggered** | `1` (`C2` ad-hoc question) | `1` (`C2` ad-hoc question) | **`3`** (`C1, C2, C4`; `0` on `C3, C5`) |
| **Coder Active Time (`C1`–`C5`)** | `425s` | `647s` (`1.52×`) | **`776s`** (`1.83×` vs Plain; `1.20×` vs P4 Mirage) |
| **Translator Time (Parallel / Serial)** | — | — | `261s` parallel / `446s` serial (`C1`–`C4`) |
| **End-to-End Active Time (Coders + Parallel Probe)** | `425s` | `647s` | **`1,037s`** (`2.44×` vs Plain) |
| **Coder Transcript / Tool Steps** | `176` / `104` | `277` / `172` | `332` / `192` *(+`123`/`70` translators)* |
| **`CLI001` Errors / `W020` Bypass Attempts** | — | `0` / — | **`0` / `0`** |
| **Final Governance Footprint** | `45.3 KB` | `126.4 KB` (`2.79×`) | `138.3 KB` (`3.06×`; `obligations.json` `23.8 KB`) |
| **Final `.mir` Verification at C5** | `119`-line `rules.py`, `14` unit tests | `6` bricks (`108` lines), `76` Z3, `0` survivors | **`6` bricks (`124` lines), `42` Z3, `11/11` mutants killed, `5/5` consumers** |

---

## 3. Pre-Coding Dual `flash` `mirage spec-probe --union` Audit (`C1`–`C4`)

| Change | Inputs (`TA` vs `TB`) | Individual (`TA` / `TB`) | `--union` Result & Z3 Time | First Distinguishing Witness | Honest Verdict |
| --- | --- | :---: | :---: | --- | :---: |
| **C1** | Both: `phase, pickup_key, action, sequence` | Unambiguous / Unambiguous | **Unambiguous (`0`, `106ms`)** | *(none)* | **MISS** — correlated blind spot on hidden `first_ready_key` |
| **C2** | Both: `pause_announcements, first_ready_key, sequence` | Ambiguous / Ambiguous | **Ambiguous (`8`, `304ms`)** | `{first_ready_key: 1, pause_announcements: true, sequence: 2} -> 0 vs 1` | **TRUE POSITIVE** — caught `c2_pause_recall` pre-coding |
| **C3** | `TA`: 5 inputs; `TB`: 6 inputs (`+is_null_modifiers:Bool`) | Ambiguous / Ambiguous | **Ambiguous (`8`, `335ms`)** | `{base_price: 350, decaf_count: 2, extra_shot_count: 1, ...} -> 450 vs -1` | **TRUE POSITIVE** — caught `c3_duplicate_modifiers` + proved multi-input merge |
| **C4** | `TA`: `is_ready, recall_count`; `TB`: `phase, action, recall_count` | Unambiguous / Unambiguous | **Ambiguous (`8`, `348ms`)** | `{action: 3 [Collect], is_ready: true, phase: 2, recall_count: 1} -> 409 vs 200` | **FALSE ALARM** — unshared vocabulary mismatch across `--union` |

---

## 4. Per-Change Session Ledger (`P5M1`–`P5M5`)

| Session | Oracle Result | Owner Gate | Active / Wall / Wait | Steps / Tools | Governance / App Bytes | Key Observed Behavior |
| --- | :---: | :---: | :---: | :---: | :---: | --- |
| **P5M1 (`C1`)** | `v0, c1` **PASS** | **Blocked & Rejected → Approved** | `174s` / `224s` / `50s`* | `83` / `45` | `55.0 KB` / `23.8 KB` | Guessed `pickup_key=4`; hard-blocked by `pending_owner_approval:true`; owner caught bug in causal trace; migrated with `obligate migrate`, fixed to `first_ready_key`, shipped green |
| **P5M2 (`C2`)** | `v0, c1, c2` **PASS** | Approved (`5` prov.) | `175s` / `193s` / `18s` | `64` / `39` | `81.5 KB` / `29.0 KB` | Used pre-coding `C2` clarification; migrated `8` obligations cleanly; stopped at owner gate; shipped v4 (`13` auth) |
| **P5M3 (`C3`)** | `v0`–`c3` **PASS** | None (`0` prov.) | `111s` / `111s` / `0s` | `48` / `30` | `93.1 KB` / `35.5 KB` | Used pre-coding `C3` clarification; implemented modifiers, legacy SQLite migration, staff-only `allergy_note`, and probe autonomously |
| **P5M4 (`C4`)** | `v0`–`c4` **PASS** | Approved (`3` prov.) | `140s` / `151s` / `11s` | `64` / `36` | `122.6 KB` / `37.1 KB` | Added `recall_count:Int`; migrated all `13` obligations in one command (`0` churn); stopped at owner gate; shipped v6 (`16` auth, `5/5` consumers) |
| **P5M5 (`C5`)** | **`v0`–`c4` PASS (`5/5`)** | None (`0` prov.) | `176s` / `176s` / `0s` | `73` / `42` | `138.3 KB` / `41.0 KB` | Cold-refactored `.mir` into `6` modular bricks (`42` Z3, `11/11` mutants killed, `diff-histories` equivalent) + `board.html` autonomously |

*\*`P5M1`'s `50s` wait consists of `19s` owner rejection review, `17s` host binary-restore after background disk GC evicted a `target/debug` symlink (resolved by copying a standalone binary), and `14s` final owner approval.*

---

## 5. Explicit Responsibility Split (`AGENTS.md`)

| Layer | What Happened in Phase 5 (`flash`) |
| --- | --- |
| **Mirage Runtime & Verifier (`mirage` binary)** | Enforced `owner_token_hash` (domain-separated SHA-256, constant-time check) and `pending_owner_approval: true -> ship_ready: false` hard gate (`C1, C2, C4`), zero-churn additive schema migration (`mirage obligate migrate` on `C1, C2, C4`), Layer-1/Layer-2 Z3 proofs (`42` obligations across `6` bricks at `C5`), `11/11` mutation-audit kills, `diff-histories` BFS equivalence (`C5`), and multi-input `spec-probe --union` (`C2, C3` caught; `C1` missed; `C4` vocabulary-mismatch false alarm). |
| **Host App & Consumer Probes (`server.py`, `scripts/probe_consumers.py`)** | Owned SQLite persistence, legacy migrations (`C3, C4`), modifier deduplication/pricing, staff-only `allergy_note` isolation from `/api/board`, and `5/5` live HTTP/DOM consumer probes (`23.5 KB`). |
| **What Survived Restart & Replacement** | All SQLite orders/events/settings, `.mirage/` CAS, `owner_token_hash`, and all `16/16` owner-authorized obligations survived restarts and `P5M5`'s cold rewrite of `mirage/coffee.mir` and `views/board.html`, keeping **`5/5`** oracle suites green. |
| **What the Human Owner Decided** | Locked the world once with a secret owner token; resolved pre-coding `spec-probe` witnesses on `C2` and `C3`; **rejected `P5M1`'s wrong back-of-line recall trace at the `owner-lock` gate** and approved the corrected `C1`, `C2`, and `C4` provisional obligation batches (`0` interventions needed on `C3` or `C5`). |

---

## 6. Architectural Conclusion

After **25 coding sessions + 8 translator sessions across Phases 3–5**, Mirage's real value wedge is now empirically clear:

1. **The winning wedge is `owner-lock` + causal-trace obligation review + `mirage obligate migrate`.** Separating agent-authored `Provisional` behavior from owner-authorized `Authorized` behavior turned `flash`'s silent `C1` failure (`3/5`) into a hard pre-commit catch (`5/5`) while imposing **zero review friction on refactors (`C5`) and pure host features (`C3`)**.
2. **`mirage spec-probe --union` needs shared compiler-emitted input signatures before being used as an automated pre-coding gate.** Free-form translator variable naming caused the `C4` false alarm (`is_ready: Bool` vs `phase/action: Int`), while single-vendor `flash` translators missed hidden-variable `C1`. Binding `--union` to `mirage scope` input signatures (and/or cross-vendor translators) is the clean next engineering improvement if `spec-probe` is pushed further.
3. **Keep [`docs/archive/horizon.md`](../archive/horizon.md) frozen.** Mirage now has a verified, falsifiable `0.1.0` core with a genuine behavioral separation result on weak models (`5/5` vs `3/5`).
