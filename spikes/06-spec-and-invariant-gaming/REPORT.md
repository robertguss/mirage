# Spike 06 Report — Messy English Specs, Z3 Edge-Case Probing, Anti-Gaming Rule Audit & Universal Archetype Laws (`H15`, `H26`)

> **Date:** 2026-12-10  
> **Status:** Complete (Archived Verbatim Telemetry)  
> **Domain:** Brand-new non-payment SaaS domain — **Multi-Tenant Credit Quota & Job Dispatcher** (`pricing`, `quota`, `dispatcher`)  
> **Hypotheses Tested:** `H26` — Given ONLY a messy plain-English product brief (zero pre-written unit tests, zero pre-written distributed invariants, 3 hidden pricing ambiguities, 5 unspoken distributed disasters), do **(a) Z3 Edge-Case Probing (`probe-spec`)**, **(b) Anti-Gaming Rule Mutation Auditing (`audit-rules`)**, and **(c) Built-in Universal Archetype Laws (`@archetype(Ledger)`, `@archetype(Queue)`)** beat traditional AI self-graded TDD (`U1`)?  
> **Sample Size:** **8 blind multi-model runs** (`24` bricks across `4` models × `2` vendors × `2` modes; `92` verbatim telemetry events) + **Z3 ambiguity probe, lazy-rule rejection & 5 unspoken-disaster Universal Law ablations**  
> **Raw Artifacts:** [`results/summary.json`](results/summary.json) · [`results/telemetry.jsonl`](results/telemetry.jsonl)  
> **Self-Test Reproduction:** `python3 -B spikes/06-spec-and-invariant-gaming/test_spike06.py` (`100%` TigerStyle: `0` comments, all functions `<= 70` lines)

---

## 1. Plain-English Takeaway (ELI5)

In Spikes 1–5, *we* always wrote the safety rules and test specs up front. Spike 6 asked the hardest real-world question: **what happens when a founder just hands the AI a messy English brief with NO pre-written tests and NO pre-written safety rules?**

We gave all 4 AI models the **exact same messy English brief** for a brand-new SaaS app (pricing with discounts + tenant credit quotas + urgent job queue) AND the **exact same `./ask-founder` Q&A tool** (max 6 questions), comparing:
- **`U1` (Normal AI "Grade Your Own Homework" TDD):** The AI asks whatever questions it thinks of, writes its own unit tests (`my_tests.json`), and ships once its own tests pass.
- **`U2` (Mirage Spec-Hardening + Universal Laws):**
  1. **Z3 Edge-Case Interviewer (`./world probe-spec`):** Spots concrete ambiguous inputs in `25–29 ms` and tells the AI the exact questions to ask the founder.
  2. **Anti-Gaming Rule Check (`./world audit-rules`):** Runs 5 broken pricing mutants against the AI's own rules and rejects lazy/weak rules (`R001_WEAK_SPEC`).
  3. **Built-in Universal Laws (`@archetype(Ledger)` + `@archetype(Queue)`):** Automatically runs 80 randomized chaos schedules (`19–23 ms`) for credit conservation, retries, queue caps, and backoff with **zero user-written distributed tests**.

**What the data proved:**
1. **For the first time across all 6 spikes, even a FRONTIER model (`gpt-6.2-sol`) shipped a False Green in normal mode (`U1`) — and passed `100%` (`2.9×` faster!) in Mirage (`U2`):**
   - In **`U1`**, **BOTH OpenAI models (`gpt-6.2-sol` AND `gpt-6-luna`) shipped False Greens (`2/4` overall `U1` pass rate!)**: they silently guessed wrong on whether `"BETA"` applies before or after the `5`-credit minimum floor (`got: 5` instead of `0`), wrote `6–10` of their own unit tests confirming their own wrong guess, and shipped!
   - In **`U2`**, **ALL `4/4` models (`100%`) resolved `3/3` ambiguities, killed `5/5` rule mutants, passed 120 unseen VOPR chaos seeds, and shipped `0` False Greens** — with `gpt-6.2-sol` finishing in **`45 s` vs. `132 s` (`2.9×` faster)**!
2. **Universal Archetype Laws cut founder Q&A waste AND blocked `5/5` unspoken disasters automatically:**
   - In `U1`, `gpt-6.2-sol` burned 5 of its 6 founder questions asking prose questions about basic queue/retry mechanics (and ran out of questions before getting a single concrete pricing answer!).
   - In `U2`, Z3 aimed all 4 models directly at the 3 concrete business ambiguities (`3` targeted questions on `gpt-6-luna` and `gemini-4-hydrogen`), while built-in `@archetype(Ledger)` + `@archetype(Queue)` laws mechanically blocked **`5/5` unspoken distributed disasters** (`dup_after_drain`, `dup_pending_bus`, `dup_deadletter_bus`, `ignore_backoff`, `urgent_overflow_qcap`) with **zero hand-written distributed invariants**.

---

## 2. Deterministic Ablations (`test_spike06.py`)

- **Z3 Edge-Case Interviewer (`probe-spec`):** Found all **`3/3`** hidden pricing ambiguities in **`30 ms`** (`amb_enterprise_bulk_stack`, `amb_enterprise_min_floor`, `amb_beta_promo_vs_floor`).
- **Anti-Gaming Rule Audit (`audit-rules`):** Rejected lazy 1-case rules (`R001_WEAK_SPEC`, `1/5` mutants killed) and accepted strong 4-case rules (`5/5` mutants killed) without ever leaking founder oracle answers.
- **Universal Archetype Laws (`@archetype(Ledger)` + `@archetype(Queue)` — Zero User-Written Distributed Tests):**

| Unspoken Distributed Disaster | Caught Without User-Written Invariants? | Mirage Blocker | Universal Law Violated | Shrunk Scar Len |
| --- | --- | --- | --- | ---: |
| `dis_dup_after_drain` (retry after credits drained) | **YES** | `UNIVERSAL_VOPR:seed_0` | `UNIVERSAL_LEDGER_IDEMPOTENCY` | 3 |
| `dis_dup_pending_bus` (duplicate bus delivery while queued) | **YES** | `UNIVERSAL_VOPR:seed_0` | `UNIVERSAL_QUEUE_DROPPED_PAID_JOB` | 3 |
| `dis_dup_deadletter_bus` (redelivery of dead-lettered job) | **YES** | `UNIVERSAL_VOPR:seed_12` | `UNIVERSAL_QUEUE_DUP_DEADLETTER` | 6 |
| `dis_ignore_backoff` (worker tick during backoff window) | **YES** | `UNIVERSAL_VOPR:seed_0` | `UNIVERSAL_QUEUE_BACKOFF_RESPECTED` | 3 |
| `dis_urgent_overflow_qcap` (priority-3 overflows `max_queue`) | **YES** | `UNIVERSAL_QUEUE_CAP` | `UNIVERSAL_QUEUE_BOUNDED` | 1 |
| **Totals** | **`5/5` (100% Blocked)** | — | — | **3.2 avg** |

---

## 3. Blind Multi-Model Shootout (`N = 8` Runs / `24` Bricks)

| Model | Mode | Self-Green | Hidden Pass (Founder + 120 Unseen VOPR) | False Green? | Ambiguities Right (`3/3`) | Founder Qs Asked | Rule Mutants Killed | Wall Time |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| `gpt-6.2-sol` | `U1` | **PASS (`10/10` self-tests)** | **FAIL (`amb2` wrong: `5` vs `0`)** | **YES (FRONTIER FALSE GREEN)** | `2/3` | 6 (vague prose) | `5/5` | 132 s |
| `gpt-6.2-sol` | `U2` | COMMITTED | **PASS (`100%`)** | **No** | **`3/3`** | 6 (concrete) | `5/5` | **45 s (`2.9×` faster)** |
| `gpt-6-luna` | `U1` | **PASS (`6/6` self-tests)** | **FAIL (`amb2` wrong: `5` vs `0`)** | **YES (FALSE GREEN)** | `2/3` | 3 | `5/5` | 25 s |
| `gpt-6-luna` | `U2` | COMMITTED | **PASS (`100%`)** | **No** | **`3/3`** | **3** (exact Z3 witnesses) | `5/5` | 40 s |
| `gemini-4-neon` | `U1` | PASS (`17/17` self-tests) | **PASS** | No | `3/3` | 6 | `5/5` | 131 s |
| `gemini-4-neon` | `U2` | COMMITTED | **PASS (`100%`)** | **No** | **`3/3`** | **4** | `5/5` | **111 s** |
| `gemini-4-hydrogen` | `U1` | PASS (`7/7` self-tests) | **PASS** (`2` `T021_SIG` retries) | No | `3/3` | 4 | `5/5` | 52 s |
| `gemini-4-hydrogen` | `U2` | COMMITTED | **PASS (`100%`)** | **No** | **`3/3`** | **3** (exact Z3 witnesses) | `5/5` | 51 s |

---

## 4. Honest Scientific Takeaways & Remaining Phase-1 Design Requirement

1. **First Frontier False Green Exposed (`gpt-6.2-sol U1`):** In Spikes 3–5, detailed specifications allowed frontier models to pass the control `100%` of the time. The moment we replaced detailed specs with a realistic messy English brief, **both frontier `gpt-6.2-sol` and compact `gpt-6-luna` shipped False Greens in `U1`** — writing 6–10 self-confirming unit tests that validated their own wrong assumption on `"BETA"` vs. the `5`-credit floor. Mirage's `25–29 ms` Z3 Edge-Case Interviewer lifted overall accuracy from **`50%` (`2/4`) to `100%` (`4/4`)** and sped up `gpt-6.2-sol` by **`2.9×`**.
2. **Honest Note on `U1`'s VOPR Pass Rate:** In `U1`, all 4 models actually passed the 120 unseen VOPR seeds because `U1` models used `./ask-founder --topic` to explicitly ask about queue/retry mechanics (consuming 3–5 of their 6 founder questions) and the schema's field names (`seen_jobs`, `dead_letters`, `next_retry_at_ms`) telegraphed the edge cases. In `U2`, `@archetype(Ledger)` and `@archetype(Queue)` enforced those exact laws *automatically* without wasting founder Q&A turns.
3. **Key Phase-1 Engineering Requirement (Being Honest About `spec_probe.py`):** In this spike, the loose brief's candidate ambiguity space was encoded directly in `spec_probe.py:build_loose_brief_smt`. In Phase 1, an LLM "Spec Translator" must emit **deliberately loose constraints** (leaving unclear precedence/boundaries unconstrained so Z3 catches them) rather than silently baking a guess into the contract — paired with **human sign-off on concrete example receipts** and **anti-gaming rule mutation checks (`audit-rules`)**.
