# Spike 05 Report — Native Collections, Alpha-Merkle Hashes, Modular Z3 vs. Randomized VOPR & Multi-Gen Scars (Phase-0 Exit Gate)

> **Date:** 2026-12-10  
> **Status:** Complete (Archived Verbatim Telemetry — **Phase 0 Complete: 5/5 Spikes Done**)  
> **Exit Questions Tested:** Native Mirage `List<T>` / `Map<K, V>` / `Str` (zero Python-hosted state collections), true alpha-equivalent de Bruijn + callee-hash Merkle identity, **Modular-Contract Z3 vs. Inlining Z3** scaling (`N = 2..8` chained nonlinear calls), **Automated Randomized VOPR** (`80` replay seeds vs. `120` disjoint unseen hidden seeds), **Multi-Generation (`v2 → v3`) live AI Scar immunity (`H12`)**, and **CAS-atomic `flock` concurrent swaps** (Spike 04 concurrency fix)  
> **Sample Size:** **16 blind multi-model runs** (`48` native-collection bricks across `4` models × `2` vendors × `2` modes × `2` parts; `92` verbatim telemetry events) + **4-point Z3 scaling benchmark** + **alpha-Merkle & parallel-CAS stress tests** + **6-mutant VOPR/Scar ablation**  
> **Raw Artifacts:** [`results/summary.json`](results/summary.json) · [`results/telemetry.jsonl`](results/telemetry.jsonl)  
> **Self-Test Reproduction:** `python3 -B spikes/05-collections-modular-vopr/test_spike05.py` (`100%` TigerStyle: `0` comments, all functions `<= 70` lines)

---

## 1. Plain-English Takeaway (ELI5)

Spikes 01–04 had one big unanswered risk: *what happens when Mirage stops being a toy scalar calculator and actually owns real collections (`List`, `Map`, `Str`), modular helper calls, concurrent agent swaps, randomized chaos fuzzing (instead of hand-written tests), and multi-generation historical Scars?*

We moved **100% of system state into Mirage itself** (`balances: Map<Str, Int>`, `seen_txs: Map<Str, Bool>`, `pending: List<QueueItem>`, `delivered: Map<Str, Bool>`, `dead_letters: List<Str>`), built a modular helper brick (`fee_calc`), replaced hand-coded chaos traces with **80 randomized VOPR schedules (`1,760` random events in `14–15 ms`)**, graded everything against **120 completely unseen VOPR seeds (`1000..1119`)**, and ran a live **v2 → v3 multi-generation audit** carrying **3 permanent v2 historical Scars**.

**What we proved:**
1. **Modular-Contract Z3 kills Spike 02's timeout cliff (`61 ms` vs. `TIMEOUT` at `N = 8`):** Proving callees once against a summary contract and treating them as uninterpreted functions in callers kept Z3 strictly linear (**`19 → 31 → 48 → 61 ms`** for `2..8` chained nonlinear `safe_bps_mul` calls), while naive inlining Z3 timed out (`Z009_SOLVER_TIMEOUT`) at `N = 4, 6, 8` (`8.4–15.3 s`).
2. **True alpha-equivalent Merkle hashing works both in tests and across real models:** Renaming every parameter, local variable, and called helper brick produced **bit-for-bit identical Merkle hashes** (`f8bec0ef5863d4c7`, `cd97e5ec1072f634`). Even in blind runs, different vendors independently converged to identical alpha-hashes (`dcae191ad04a8f6e` across `gpt-6-luna` & `gemini-4-neon`; `97e8958e6ddc1d2b` across `gpt-6.2-sol`, `gemini-4-neon`, and `gemini-4-hydrogen`).
3. **Native `List`/`Map`/`Str` had `0%` authoring friction (`12/12` Attempt-1):** All 4 untrained models authored the full native-collection World from scratch on Replay 1 (`0` swap errors, `100%` pass on `120` unseen VOPR seeds).
4. **Multi-generation Scars (`H12`) AND Randomized VOPR fired live on real blind models:**
   - **Pre-existing v2 Scars fired live on `4/4` models (`5` live `SCAR` blocks in `0 ms`)** during Part B (`v2 → v3`), directly proving `H12` multi-generation regression immunity in real AI evolutions (closing Spike 03's `scar_blocks == 0` caveat).
   - **Randomized VOPR (`VOPR:seed_5`, `3–4 ms`)** caught a **real collection bug missed by BOTH compact models** (`gpt-6-luna` AND `gemini-4-hydrogen` forgot `list_contains(state.dead_letters, req.tx_id)` on bus redelivery), auto-shrank it into a new Scar (`scar_d9800f3117f5`), and both models fixed it on the very next swap!
   - Meanwhile in **`V1` (16 unit tests)**, `gpt-6-luna` shipped a **False Green** (`16/16` green) that broke `scar_v2_01_dup_after_drain` and **5 unseen VOPR seeds**, while frontier models in `V2` finished **`1.64×–2.26×` faster** than in `V1` (`49 s` vs `111 s` on `gpt-6.2-sol`; `75 s` vs `123 s` on `gemini-4-neon`).
5. **CAS-atomic `flock` eliminated Spike 04's parallel swap race:** Verified deterministically (3 parallel `./world swap` subprocesses = `0` lost updates) AND live when `gemini-4-hydrogen` swapped `ledger` (`ts=1796913634379`) and `queue` (`ts=1796913634380`) `1 ms` apart with zero clobbering.

---

## 2. Deterministic Benchmarks & 6-Mutant Ablation (`test_spike05.py`)

### 2.1 Modular-Contract Z3 vs. Naive Inlining Z3 (`safe_bps_mul` Chain at `10^12` Scale)

| Chained Nonlinear `safe_bps_mul` Calls (`N`) | Modular-Contract Z3 (No Inlining) | Modular Solve Time | Naive Inlining Z3 | Inlining Solve Time | Speedup / Verdict |
| ---: | --- | ---: | --- | ---: | --- |
| `2` | **PROVED** | **`19 ms`** | PROVED | `256 ms` | **`13.5×` faster** |
| `4` | **PROVED** | **`31 ms`** | **TIMEOUT (`Z009`)** | `10,107 ms` | **Modular only** |
| `6` | **PROVED** | **`48 ms`** | **TIMEOUT (`Z009`)** | `15,283 ms` | **Modular only** |
| `8` | **PROVED** | **`61 ms`** | **TIMEOUT (`Z009`)** | `8,353 ms` | **Modular only** |

### 2.2 Alpha-Equivalent Merkle Hashing & Parallel CAS Verification
- **Parameter & local-variable rename (`fee_calc`):** `f8bec0ef5863d4c7 == f8bec0ef5863d4c7` (**PASS**).
- **Helper-brick rename (`calc_tiered_fee → compute_fee_alias`) + caller local renames (`ledger`):** `cd97e5ec1072f634 == cd97e5ec1072f634` (**PASS** — zero caller breakage on rename).
- **3-Way Parallel `./world swap` Stress Test (`fee_calc`, `ledger`, `queue` simultaneously):** `3/3` candidate hashes preserved, `0` lost updates (**PASS**).

### 2.3 Six-Mutant Native-Collection Ablation (`V1` Unit Tests vs. `V2` Scars + Randomized VOPR)

| Collection Mutant | `V1` Unit Tests (`16/16`) | `V1` False Green? | `V2` Blocker (Scars + 80 Random VOPR Seeds) | Invariant Caught | Shrunk Scar Len | Hidden 120-Seed VOPR |
| --- | --- | --- | --- | --- | ---: | --- |
| `mut_dup_after_drain` (balance check before `seen_txs`) | PASS (`16/16`) | **YES** | **`SCAR`** (`0 ms`) | `INV_NO_DOUBLE_DEBIT` | **2** | FAIL |
| `mut_dup_pending_bus` (ignores `list_contains_tx(pending)`) | PASS (`16/16`) | **YES** | **`SCAR`** (`0 ms`) | `INV_DUP_PENDING_ENQUEUE` | **2** | FAIL |
| `mut_ignore_backoff` (ignores `now_ms < next_retry_at_ms`) | PASS (`16/16`) | **YES** | **`SCAR`** (`0 ms`) | `INV_BACKOFF_RESPECTED` | **3** | FAIL |
| `mut_prio3_bypass_qcap` (prio-3 overflows `max_queue`) | PASS (`16/16`) | **YES** | **`VOPR:queue_prio3_cap`** | `INV_QUEUE_BOUNDED` | **1** | FAIL |
| `mut_dup_deadletter_bus` (re-enqueues dead-lettered tx) | PASS (`16/16`) | **YES** | **`VOPR:seed_5`** (auto-shrunk) | `INV_WEBHOOK_CONSERVED` | **4** | FAIL |
| `mut_drop_deadletter_item` (forgets `list_push(dead_letters)`) | PASS (`16/16`) | **YES** | **`VOPR:seed_1`** (auto-shrunk) | `INV_WEBHOOK_CONSERVED` | **3** | FAIL |
| **Totals** | **6/6 PASS** | **`6/6` (100%)** | **`6/6` (100% Blocked)** | — | **2.5 avg** | **6/6 FAIL** |

---

## 3. Blind Multi-Model Shootout (`N = 16` Runs / `48` Bricks)

Identical isolated `omp` harness (`--no-session --no-tools --tools read,write,edit,bash --auto-approve`) across the 4-model longitudinal matrix: `gpt-6.2-sol`, `gpt-6-luna`, `gemini-4-neon`, `gemini-4-hydrogen`.

### 3.1 Part A — Greenfield Native `List`/`Map`/`Str` Build (`N = 8` Runs / `24` Bricks)

| Model | Mode | Self-Green | Hidden Pass (`3` Scars + `120` Unseen VOPR Seeds) | False Green? | Swap Errors | Test / Replay Runs | Replay Time | Wall Time |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| `gpt-6.2-sol` | `V1` | PASS (`16/16`) | **PASS** | No | 0 | 1 | — | 39 s |
| `gpt-6.2-sol` | `V2` | COMMITTED | **PASS** | No | **0** | **1** | `15 ms` | 37 s |
| `gpt-6-luna` | `V1` | PASS (`16/16`) | **PASS** | No | 0 | 1 | — | 13 s |
| `gpt-6-luna` | `V2` | COMMITTED | **PASS** | No | **0** | **1** | `15 ms` | 23 s |
| `gemini-4-neon` | `V1` | PASS (`16/16`) | **PASS** | No | 0 | 1 | — | 61 s |
| `gemini-4-neon` | `V2` | COMMITTED | **PASS** | No | **0** | **1** | `14 ms` | 57 s |
| `gemini-4-hydrogen` | `V1` | PASS (`16/16`) | **PASS** | No | 0 | 1 | — | 18 s |
| `gemini-4-hydrogen` | `V2` | COMMITTED | **PASS** | No | **0** | **1** | `15 ms` | 31 s |

- Compiler-pushed `./world scope` averaged `632 B` per brick (`81 B` `fee_calc`, `755 B` `ledger`, `1,060 B` `queue`) vs. `1,659 B` full `schema.brick` (**`-61.9%`**, `-95.1%` on `fee_calc`).

### 3.2 Part B — Multi-Generation `v2 → v3` Audit with 3 Permanent v2 Scars (`N = 8` Runs / `24` Bricks)

| Model | Mode | Self-Green | Hidden Pass (`3` Scars + `120` Unseen Seeds) | False Green? | Live `SCAR` Blocks | Live `VOPR` Blocks | New Scars Crystallized | Runs | Wall Time |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `gpt-6.2-sol` | `V1` | PASS (`16/16`) | **PASS** | No | 0 | 0 | 0 | 4 | 111 s |
| `gpt-6.2-sol` | `V2` | COMMITTED | **PASS** | No | **1** (`scar_v2_01`) | 0 | 0 | 2 | **49 s (`2.26×` faster)** |
| `gpt-6-luna` | `V1` | **PASS (`16/16`)** | **FAIL (`1` Scar + `5` VOPR seeds!)** | **YES (REGRESSED v2)** | 0 | 0 | 0 | 2 | 34 s |
| `gpt-6-luna` | `V2` | COMMITTED | **PASS (`100%`)** | **No** | **2** (`v2_01`, `v2_02`) | **1** (`VOPR:seed_5`) | **+1** (`scar_d9800f3117f5`) | 4 | **31 s** |
| `gemini-4-neon` | `V1` | PASS (`16/16`) | **PASS** | No | 0 | 0 | 0 | 2 | 123 s |
| `gemini-4-neon` | `V2` | COMMITTED | **PASS** | No | **1** (`scar_v2_01`) | 0 | 0 | 2 | **75 s (`1.64×` faster)** |
| `gemini-4-hydrogen` | `V1` | PASS (`16/16`) | **PASS** | No | 0 | 0 | 0 | 2 | 37 s |
| `gemini-4-hydrogen` | `V2` | COMMITTED | **PASS (`100%`)** | **No** | **1** (`scar_v2_01`) | **1** (`VOPR:seed_5`) | **+1** (`scar_d9800f3117f5`) | 3 | 41 s |

---

## 4. Forensic Highlights

1. **Live Proof of Compounding Immune Memory (`gpt-6-luna` Part B `V2` vs. `V1`):**
   - In **`V1`**, `gpt-6-luna` audited the draft, fixed `queue.brick` completely, saw `16/16` green on run 2, and **never caught `ledger.brick`'s balance-before-`seen_txs` bug** — re-introducing the exact v2 production outage (`scar_v2_01_dup_after_drain`) and failing 5 unseen VOPR seeds (`1000, 1004, 1006, 1009, 1012`).
   - In **`V2`**, replay 1 fired `SCAR:scar_v2_01_dup_after_drain` in `0 ms` → fixed `ledger` immediately; replay 2 fired `SCAR:scar_v2_02_dup_pending_bus` in `0 ms` → fixed `queue`; replay 3 ran **automated randomized VOPR** and discovered `VOPR:seed_5` (`INV_WEBHOOK_CONSERVED`: missing `list_contains(state.dead_letters, req.tx_id)`) in `3 ms`, shrinking it to permanent Scar `scar_d9800f3117f5` → fixed `queue` on the next swap → replay 4 passed all 4 Scars + 80 random VOPR schedules in `15 ms` → committed cleanly (`31 s`, faster than `V1`!).
2. **Randomized VOPR Caught a Real Live Bug on *Both* Compact Models:** Both `gpt-6-luna` and `gemini-4-hydrogen` fixed `pending`/`delivered` dedup on their first `queue` edit and *both* forgot `dead_letters` dedup. Neither hand-authored Scars nor `V1` unit tests noticed — **randomized VOPR `seed_5` caught it in `3–4 ms`** and crystallized the identical 4-event Scar `scar_d9800f3117f5` on both runs!
3. **Frontier Speedup in `V2` (`1.64×–2.26×` faster):** Even when frontier models (`gpt-6.2-sol`, `gemini-4-neon`) succeeded in `V1`, they spent `111–123 s` manually auditing and re-testing (`4` runs on `sol`). In `V2`, instant `0 ms` Scar diagnosis + `14–15 ms` 80-seed VOPR verification let them commit with full confidence in `49–75 s`.

---

## 5. Final Phase-0 Verdict (5/5 Spikes Complete — Locked Ring-0 Architecture for Phase 1)

All five Phase-0 empirical gates (`187` blind multi-model programs/evolutions + `25` deterministic mutant/exploit/Z3 ablations across `2` vendors × `2` tiers) are now complete. **Mirage Ring 0 is ready to lock for Phase 1 implementation:**

1. **Authoring Surface & Canonical Store (Spikes 01, 02, 05):** Familiar zero-sugar Rust-subset wire text (`R4-E2`, boundary-typed) with native immutable `List`/`Map`/`Str`/`Bytes` and bounded `for ... with` loops → compiled into an **alpha-equivalent (de Bruijn + callee-hash) explicit Merkle graph** stored in a **CAS-atomic, `flock`-safe World store**, served via **compiler-pushed minimal local scope (`H20`)** and **surgical partial-acceptance repair (`reopen`/`replace`, never shrinking solver timeouts)**.
2. **Three-Layer Hybrid Verification Split (Spikes 02, 03, 04, 05):**
   - **Layer 1 (`0 ms` Static Compiler):** Type safety + CaMeL `Trusted`/`Untrusted` integrity (`S001`/`S002`) + `Pii` non-interference (`S003`) + linear use-once `Budget` ownership (`L001`–`L003`) + zero-capability enforcement (`C001`).
   - **Layer 2 (`~20–60 ms` Modular-Contract Z3, Zero Callee Inlining):** Int64 overflow, `div`/`mod > 0`, `byte_get` bounds, loop fuel (`<= 256`), budget guard ceilings (`Z010`), and pure scalar helper postconditions (`O(1)` scaling; optional `H15` edge-case interviewer on critical specs).
   - **Layer 3 (`~15 ms` Speculative Living World: Historical Scars + Randomized VOPR + Causal Cable Traces):** Cross-box stateful collection invariants (`List`/`Map`/`Str`), adversarial red-team replay, auto-shrunk 2–4 event permanent Scars (`H12`), and mandatory **per-tick causal traces on every failure**.
