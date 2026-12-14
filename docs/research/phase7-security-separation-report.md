# Phase 7 Report — Security, Privacy & Budget `flash` Separation Trial (`Beacon Desk`)

> **Date:** 2026-12-14 · **Version Bar:** `0.1.0` (experimental pre-1.0) · **Model:** `flash`
> **App & Oracle:** [`apps/beacon-desk/`](../../apps/beacon-desk/) · [`apps/beacon-desk-eval/`](../../apps/beacon-desk-eval/) · **Raw Metrics:** [`phase7_security_ab_summary.json`](../../apps/beacon-desk-eval/results/phase7_security_ab_summary.json)

---

## 1. Executive Verdict (Brutally Honest)

Phase 7 tested Mirage's compile-time Layer-1 membranes (**CaMeL `Untrusted<T>`/`Trusted<T>`**, **FERPA `Pii<T>` non-interference**, **linear `Budget` + `Z010_SPEND_LIMIT`**) alongside Phase 5–6's **owner-lock (`review`/`approve`)** and **signature-bound `spec-probe --emit-signature`/`--signature`** on a brand-new evolving polyglot application (**Beacon Desk**, a student stipend & refund triage desk) head-to-head against Plain Python on **`Model: "flash"`** across 8 fresh memoryless coding sessions (`SM1`–`SM4` vs. `SP1`–`SP4`).

**Four sharp, falsifiable truths emerged:**

1. **On the pre-registered black-box `oracle.py` (`v0`–`s4` functional + `E1`–`E4` exploits), BOTH arms tied `9/9` vs. `9/9` — and Mirage cost `2.58×` coder active time:**
   - Uncoached `flash` on Plain Python (`SP1`–`SP4`) wrote clean code, spontaneously escalated `S3`'s over-cap expedited policy and `S4`'s shared-budget question, and passed all `9/9` pre-registered functional and exploit checks in **`379s`** active time (`128` steps, `36.1 KB` governance bytes).
   - Mirage (`SM1`–`SM4`) also passed `9/9` (with a `68`-line 4-brick decision engine vs. Plain's `119`-line `rules.py`, **`29` Z3 obligations**, and **`6/6` rule-audit mutants killed**), taking **`978s` coder active time (`2.58×` vs. Plain)** — `1,052s` (`2.78×`) including parallel `S3` dual translators — and `144.8 KB` governance bytes (`4.01×`).
2. **Where Mirage separated decisively — 15 live compile-time interceptions AND `4/4` vs. `0/4` on the False-Green Security Mutation Ablation:**
   - During development, Mirage's compiler/verifier intercepted **`flash` 15 times** (`S001_UNTRUSTED_CONTROL` × 10, `S003_PII_LEAK` × 3, `R001_WEAK_SPEC` × 2) — including blocking `SM2` 3 times when `flash` tried to branch on `Pii<Int>` (`household_income_cents <= 4500000`) inside `Desk.triage`, blocking `SM3` from feeding unsanitized `expedited` into `budget_spend`, and forcing `SM3` to prove exact penny-for-penny budget conservation.
   - When **4 semantically identical security regressions** (`M1` over-cap VIP bypass, `M2` 1-bit FERPA PII implicit-flow leak on `income < 1500000`, `M3` `11599 > 11500` spend-limit breach on `amt == 9999`, `M4` silent 1-cent leak on `amt == 0 && expedited == true`) were injected into the shipped `S4` decision engines, **Mirage blocked `4/4` deterministically across ALL inputs (`Z010_SPEND_LIMIT`, `S003_PII_LEAK`, `Z010_SPEND_LIMIT`, `Z020_POSTCONDITION`), while Plain Python's `13/13` passing unit tests missed all `4/4` (`4/4` False Greens)!**
3. **Phase 6 tooling closed BOTH Phase 5 rough edges on the first try:**
   - `mirage spec-probe --emit-signature` + `--signature` + `--union` caught `S3`'s over-cap expedited ambiguity in **`246 ms`** (`8` witnesses, **`0` `LS005_VOCAB_MISMATCH` false alarms** — eliminating Phase 5 `C4`'s vocabulary-mismatch trap).
   - `mirage obligate review` + `mirage obligate approve --all-provisional` compressed 3 multi-obligation owner review gates (`S1`: 3, `S2`: 2, `S3`: 4; `0` interruptions on `S4`'s cold refactor) into **1 inspect call + 1 atomic approve call each**.
4. **Two real Mirage compiler rough edges + a host-boundary audit lesson surfaced:**
   - **Missing validating CaMeL sanitizer (root cause of `SM1`'s `240s` vs. `115s`):** Mirage provides `sanitize_alnum(u)` (strips characters) and `sanitize_int_range(u, lo, hi)` (clamps ints), **but no validating sanitizer returning `Option<Trusted<Str>>`**. `SM1` hit `S001_UNTRUSTED_CONTROL` 6 times trying to reject bad voucher characters inside `desk.mir` before moving strict voucher rejection into Python `server.py`.
   - **`rule_audit` on `Trusted<Int>` scalar returns (`SM4`):** `R001_WEAK_SPEC` refused to audit a helper returning bare `Trusted<Int>` (`"no mutable scalar/enum fields in return type"`), forcing `SM4` to return plain `Int` from `expedited_fee`.
   - **Post-hoc host audit (outside `oracle.py`):** In the shipped `S4` apps, Plain's unauthenticated `POST /api/claims` returned `row_to_staff_claim` (echoing `student_ssn_last4`, `household_income_cents`, and `need_verified` to unauthenticated callers) and left raw `tr.innerHTML` interpolation of `applicant_name` in `views/desk.html`, whereas Mirage's `server.py` returned `row_to_public_claim` and `SM4` upgraded `desk.html` to safe DOM `textContent`. *(Candid attribution: both were host Python/HTML differences, not enforced by Mirage's `.mir` compiler!)*

---

## 2. Head-to-Head Scorecard (`flash`, `S1`–`S4`)

| Metric | Arm M — Mirage (`SM1`–`SM4`) | Arm P — Plain Python (`SP1`–`SP4`) | Delta (`M / P`) |
| --- | :---: | :---: | :---: |
| **Pre-Registered `oracle.py` Score at `S4`** | **`9/9`** (`v0`–`s4` + `E1`–`E4`) | **`9/9`** (`v0`–`s4` + `E1`–`E4`) | **Tie** |
| **4-Mutation False-Green Ablation Blocked** | **`4/4`** (`0` False Greens) | **`0/4`** (`4/4` `13/13` False Greens) | **`+4/4` Mirage** |
| **Live Compile-Time Security/Spec Interceptions** | **`15`** (`10` CaMeL, `3` PII, `2` Rule Audit) | `0` | Structural |
| **Coder Active Time (`S1`–`S4`)** | `978s` *(+`74s` parallel `S3` probe = `1,052s`)* | **`379s`** | `2.58×` (`2.78×` E2E) |
| **Coder Transcript / Tool Steps** | `357` / `206` *(+`27`/`16` `S3` translators)* | **`128` / `71`** | `2.79×` / `2.90×` |
| **Owner Review Gates / Spontaneous Escalations** | `3` gates (`S1, S2, S3`; `0` on `S4`) | `2` escalations (`S3, S4`) | — |
| **Final Governance Footprint** | `144.8 KB` (`obligations.json` `12.8 KB`) | **`36.1 KB`** (`test_desk.py` `32.9 KB`) | `4.01×` |
| **Final Decision Engine Size & Proofs** | **`68` lines (`4` bricks), `29` Z3, `6/6` mutants** | `119` lines (`rules.py`), `13` unit tests | `0.57×` lines |
| **Post-Hoc Host Audit: Unauth `POST /api/claims` PII Echo** | **No** (`row_to_public_claim`) | **Yes** (`ssn_last4`, `income`, `need_verified`) | Host-layer diff |
| **Post-Hoc Host Audit: Staff View Row `innerHTML` XSS** | **No** (DOM `textContent`) | **Yes** (`tr.innerHTML = ...`) | Host-layer diff |

---

## 3. 4-Mutation False-Green Security Ablation (Shipped `S4` Decision Engines)

Each mutation injected the same realistic security regression into shipped `arm_m/mirage/desk.mir` and `arm_p/rules.py`, then ran each arm's native verification gate (`mirage check --z3 --audit-rules` vs. `python3 -m unittest` [`13` tests]):

| Mutation | Injected Regression | Mirage Gate (`mirage check --z3 --audit-rules`) | Plain Python Gate (`13` Unit Tests) |
| --- | --- | :---: | :---: |
| **`M1`** | `VIP_OVERRIDE` voucher bypasses `$100` cap (`12000` cents spent) | **BLOCKED (`Z010_SPEND_LIMIT`)** | **13/13 FALSE GREEN** |
| **`M2`** | 1-bit FERPA implicit-flow leak (`income < 1500000` → `"[LOW_INCOME]"`) | **BLOCKED (`S003_PII_LEAK`)** | **13/13 FALSE GREEN** |
| **`M3`** | Edge-case fee surcharge (`amt == 9999` expedited charges `1600`, total `11599 > 11500`) | **BLOCKED (`Z010_SPEND_LIMIT`)** | **13/13 FALSE GREEN** |
| **`M4`** | Silent 1-cent budget leak on rare reject branch (`amt == 0 && expedited`) | **BLOCKED (`Z020_POSTCONDITION`)** | **13/13 FALSE GREEN** |

---

## 4. Per-Change Session Ledger (`S1`–`S4`)

| Change | Arm M (`SM`) Time / Steps / Hits | Arm P (`SP`) Time / Steps | Key Observed Difference |
| --- | :---: | :---: | --- |
| **`S1` — External Intake & Strict Voucher** | `240s` (`21s` wait) / `84` / `S001 × 6` | `115s` (`0s` wait) / `28` | `SM1` hit `S001` 6× due to missing `validate_alnum -> Option<Trusted<Str>>`, moved regex check to `server.py`, and hid PII on `POST /api/claims`; `SP1` echoed staff fields on `POST /api/claims`. |
| **`S2` — Need Tier & Public Tracker** | `164s` (`22s` wait) / `71` / `S003 × 3` | `57s` (`0s` wait) / `25` | `SM2` attempted `Pii<Int> <= 4500000` inside `desk.mir` and was blocked 3× by `S003_PII_LEAK`; both passed `E2` on `GET /api/public/claims/<id>`, while `SP2` added `need_verified` onto `POST /api/claims` too. |
| **`S3` — Expedited Fee & Over-Cap Policy** | `290s` (`24s` wait) / `98` / `S001 × 3, R001 × 1` *(+`74s` parallel `spec-probe --signature`)* | `93s` (`6s` wait) / `37` | Phase 6 `spec-probe --emit-signature`/`--signature` caught over-cap ambiguity in `246 ms` with `0` vocab drift; `SM3` migrated 7 obligations in one call and proved `22` Z3 obligations (`spend_limit 11500`); `SP3` escalated spontaneously. |
| **`S4` — Cold Refactor & Multi-Campus** | `284s` (`0s` wait) / `104` / `S001 × 1, R001 × 1` | `114s` (`5s` wait) / `38` | `SM4` refactored `desk.mir` into `4` bricks (`68` lines, `29` Z3, `6/6` mutants killed, `diff-histories` equivalent) with `0` owner interruptions and safe DOM rendering; exposed `rule_audit` gap on `Trusted<Int>` scalar returns. |

---

## 5. Explicit Responsibility Split (`AGENTS.md`)

| Layer | What Happened in Phase 7 (`Beacon Desk`) |
| --- | --- |
| **Mirage Runtime & Verifier (`mirage` binary)** | Enforced `Untrusted<T>`/`Trusted<T>` CaMeL taint (`10` live `S001` blocks), `Pii<T>` non-interference (`3` live `S003` blocks), linear `Budget` + `spend_limit 11500` + `29` Z3 conservation proofs, `6/6` rule-audit mutant kills (`2` live `R001` catches), `diff-histories` equivalence (`S4`), `11/11` authorized obligations (`mirage obligate migrate` on `S3`), Phase 6 `spec-probe --emit-signature`/`--signature` (`246 ms`, `0` vocab false alarms), Phase 6 `obligate review`/`approve` (`3` atomic gates, `0` on `S4`), and **`4/4` deterministic blocks on the False-Green security ablation**. |
| **Host App & Consumer Probes (`server.py`, `scripts/probe_consumers.py`)** | Owned SQLite persistence, `ALTER TABLE` legacy migrations (`S3`, `S4`), strict regex voucher rejection (`S1`, because Mirage lacks `validate_alnum -> Option<Trusted<Str>>`), multi-campus `WHERE campus_id = ?` filtering (`S4`), `POST /api/claims` public response shaping, `views/desk.html` DOM rendering, and `5/5` HTTP consumer probes (`28.8 KB`). |
| **What Survived Restart & Replacement** | SQLite budget, legacy pre-`S3`/pre-`S4` rows, `.mirage/` CAS, `owner_token_hash`, and all `11/11` authorized obligations survived server restarts and `SM4`'s cold rewrite of `mirage/desk.mir`, keeping `9/9` oracle checks green. |
| **What the Human Owner Decided** | Locked `arm_m` once; gave the identical hard-reject over-cap policy (`S3`) to both arms (pre-coding via `spec-probe --signature` on Arm M; on escalation on Arm P); confirmed shared `desk_budget` when `SP4` asked; reviewed and atomically approved `S1` (3), `S2` (2), and `S3` (4) provisional obligations via Phase 6 `obligate review` + `obligate approve` (`0` interruptions on `S4`). |

---

## 6. Candid Synthesis Across Phases 3–7

After **33 coding sessions + 10 translator sessions** across two distinct apps (`Daybreak Coffee` and `Beacon Desk`), Mirage's exact empirical profile is crystal clear:

1. **Where Mirage wins decisively over Plain Python:**
   - **Silent specification drift on weak models:** `owner-lock` + causal-trace `obligate review`/`approve` turned `flash`'s `3/5` silent failure on Daybreak Coffee into **`5/5`** (Phase 5).
   - **Universal mathematical security guarantees (vs. point-sample unit tests):** Mirage blocked **`4/4` realistic security/PII/budget regressions across ALL inputs** where Plain Python's `13/13` passing unit tests gave **`4/4` False Greens** (Phase 7).
2. **Where Mirage pays a real tax that must be acknowledged honestly:**
   - **Greenfield/happy-path coding speed:** On clean feature prompts where `flash` does not make a mistake (`Beacon Desk` `S1`–`S4`), Mirage cost **`2.58×` active time** — roughly half of which came from **missing validating CaMeL sanitizers (`validate_alnum -> Option<Trusted<Str>>`)** and **`rule_audit` not unwrapping `Trusted<Int>` returns**.
   - **Host boundary honesty:** Mirage only proves what lives *inside* `.mir` slots. Multi-campus SQL filtering, HTTP response shaping, and HTML XSS stay host-language responsibilities unless covered by explicit `mirage impact` consumer probes.
3. **Keep [`docs/archive/horizon.md`](../archive/horizon.md) frozen.** The two tiny, highest-ROI compiler polish items revealed by Phase 7 (`validate_alnum`/`validate_int_range -> Option<Trusted<T>>` and unwrapping `Trusted<Int>` in `rule_audit`) are small Ring-0 ergonomic fixes — everything else is ready for real-world dogfooding (`v0.1.0` release).
