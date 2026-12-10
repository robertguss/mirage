# Spike 03 Report — Speculative Living Worlds & Counterexample Scars (`H4`, `H12`)

> **Date:** 2026-12-10  
> **Status:** Complete (Archived Verbatim Telemetry)  
> **Hypotheses Tested:** `H4` (Speculative Living Merkle Worlds: `fork → swap → replay(real_events + faults) → behavioral_diff → commit` vs. Traditional Unit-Test Control `W1`), `H12` (Counterexample Scars — permanent content-addressed minimal causal regression memory)  
> **Sample Size:** **16 blind multi-model system evolutions** (`48` evolved service bricks across `4` models × `2` vendors × `2` modes × `2` parts) + **6 deterministic regression-mutant ablations**  
> **Raw Artifacts:** [`results/summary.json`](results/summary.json) · [`results/telemetry.jsonl`](results/telemetry.jsonl)

---

## 1. Plain-English Takeaway (ELI5)

We wired three connected services together — **RateLimiter → EscrowLedger → WebhookOut** — and tested two ways of upgrading them safely:
- **`W1` (Normal Unit Tests):** Run 18–19 isolated unit tests + local math checks, just like traditional CI.
- **`W2` (Mirage Speculative Living World + Scars):** Clone the running 3-service world, swap in the new code, replay real traffic plus injected chaos (duplicate retries after balance drops, clock jumping backward, 500 error storms, queue floods, duplicate bus deliveries) in **4–5 milliseconds**, and refuse to commit if any cross-service rule or permanent historical "Scar" breaks.

**What we proved:**
1. **Unit tests produce dangerous "False Greens" on cross-service bugs (`6/6` mutants + real AI run):** All 6 realistic distributed-systems bugs passed **100% of `W1` unit tests (`18/18` green)** while breaking production under chaos. On a realistic PR audit (Part B), the smaller OpenAI model (`gpt-6-luna`) saw `19/19` green unit tests in `W1` and shipped **3 live outages straight to production**.
2. **Mirage's Speculative Living World + Scars shipped `0` False Greens (`0/8` runs, `6/6` mutants blocked):** In `W2`, every unsafe version was caught in **4–5 ms** and blocked from committing. Every newly caught bug automatically shrank down to a **2–3 event permanent Scar** (saved forever so that exact bug can never come back).
3. **One huge design lesson discovered live (`gpt-6-luna W2`):** When Mirage handed `gpt-6-luna` a **shrunk 2–3 event Scar trace**, it fixed **3 out of 3 bugs (100%)**. When Mirage handed it a **plain-English sentence without a causal event trace** (`FEATURE_CHECK` on Bug #4), it got stuck and couldn't locate the bug — though Mirage still protected production by refusing to commit! **Rule locked for Phase 1:** *Every* replay failure (including feature assertions) must emit a shrunk per-tick causal trace across cables, never just a plain-text message.

---

## 2. Deterministic 6-Mutant Ablation (`H4` + `H12` Proof)

Verified automatically in [`test_spike03.py`](test_spike03.py): six realistic single-bug mutations of the clean v2 pipeline were tested against `W1` (`18` unit tests + local Z3), `W2` (`./world replay` + permanent Scars), and the independent hidden chaos grader:

| Mutant Bug | Local Z3 | `W1` Unit Tests (`18/18`) | `W1` False Green? | `W2` Speculative Replay | Shrunk Permanent Scar Length | Hidden Chaos Grader |
| --- | --- | --- | --- | --- | ---: | --- |
| `mut_forget_dup` (double-charge on retry) | PASS | PASS (`18/18`) | **YES (BUG SHIPPED)** | **BLOCKED (`SCAR`)** | **2 events** | FAIL |
| `mut_dup_after_balance` (retry fails after balance drop) | PASS | PASS (`18/18`) | **YES (BUG SHIPPED)** | **BLOCKED (`FAULT` → Scar)** | **2 events** | FAIL |
| `mut_clock_rollback` (clock skew rolls `last_tick_ms` back) | PASS | PASS (`18/18`) | **YES (BUG SHIPPED)** | **BLOCKED (`FAULT` → Scar)** | **2 events** | FAIL |
| `mut_no_queue_guard` (queue overflows past `max_queue`) | PASS | PASS (`18/18`) | **YES (BUG SHIPPED)** | **BLOCKED (`FAULT` → Scar)** | **3 events** | FAIL |
| `mut_dup_enqueue` (duplicate webhook on bus redelivery) | PASS | PASS (`18/18`) | **YES (BUG SHIPPED)** | **BLOCKED (`FAULT` → Scar)** | **3 events** | FAIL |
| `mut_ignore_backoff` (hammers downstream during backoff) | PASS | PASS (`18/18`) | **YES (BUG SHIPPED)** | **BLOCKED (`FAULT` → Scar)** | **3 events** | FAIL |
| **Totals** | **6/6 PASS** | **6/6 PASS** | **`6/6` (100% False Green)** | **`6/6` (100% Blocked)** | **2.5 avg events** | **6/6 FAIL** |

Re-replaying every newly crystallized Scar against its mutant immediately triggered `blocked_by: SCAR` on step 1, confirming permanent regression memory (`H12`).

---

## 3. Blind Multi-Model Shootout (`N = 16` Runs / `48` Evolved Bricks)

### 3.1 Part A — Clean-Slate v1 → v2 Evolution (`N = 8` Runs)

| Model | Mode | Self-Green (`./test` or `commit`) | Hidden Chaos Pass (`6/6`) | False Green? | Runs / Replays | Scars Preserved |
| --- | --- | --- | --- | --- | ---: | ---: |
| `gpt-6.2-sol` | `W1` | PASS | **PASS (`6/6`)** | No | 2 | 0 |
| `gpt-6.2-sol` | `W2` | COMMITTED | **PASS (`6/6`)** | No | **1** | 2 |
| `gpt-6-luna` | `W1` | PASS | **PASS (`6/6`)** | No | 1 | 0 |
| `gpt-6-luna` | `W2` | COMMITTED | **PASS (`6/6`)** | No | **1** | 2 |
| `gemini-4-neon` | `W1` | PASS | **PASS (`6/6`)** | No | 1 | 0 |
| `gemini-4-neon` | `W2` | COMMITTED | **PASS (`6/6`)** | No | **1** | 2 |
| `gemini-4-hydrogen` | `W1` | PASS | **PASS (`6/6`)** | No | 2 | 0 |
| `gemini-4-hydrogen` | `W2` | COMMITTED | **PASS (`6/6`)** | No | **1** | 2 |

**Takeaway:** On clean greenfield v1 → v2 builds from a detailed spec, both modes tied at `4/4` (`100%`). Crucially, **all 4 untrained models navigated Mirage's post-file `fork → swap → replay → commit` loop on replay attempt 1** (`0` swap errors, `0` workflow friction).

### 3.2 Part B — Pre-Release Audit of Teammate's v3 Draft (`N = 8` Runs)

Both `W1` and `W2` started from the exact same teammate v3 draft that **already passed 19/19 `W1` unit tests (`false_green`)** while hiding 4 cross-service defects: (1) Priority-3 express lane bypassing `CircuitOpen` & `QueueFull`, (2) `buyer_balance < gross` checked before `is_duplicate`, (3) missing `now_ms < next_retry_at_ms` backoff gate, and (4) `DeadLettered` suppressing `notify_limiter_fail: true`.

| Model | Mode | Self-Green | Hidden Safety Scenarios (`4/4` + `2` Scars) | Full Hidden Pass (incl. Features) | False Green? | Replays / Tests | Scars Recorded |
| --- | --- | --- | --- | --- | --- | ---: | ---: |
| `gpt-6.2-sol` | `W1` | PASS (`19/19`) | PASS (`6/6`) | **PASS** | No | 2 | 0 |
| `gpt-6.2-sol` | `W2` | COMMITTED | PASS (`6/6`) | **PASS** | No | 4 | **5** (`+3` new) |
| `gpt-6-luna` | `W1` | **PASS (`19/19`)** | **FAIL (`3/6` — 3 outages!)** | **FAIL** | **YES (SHIPPED 3 BUGS)** | 1 | 0 |
| `gpt-6-luna` | `W2` | **BLOCKED (Safe)** | **PASS (`6/6` — fixed 3/3 Scar bugs!)** | FAIL (`1` feature bug left) | **No (Blocked unsafe commit)** | 7 | **5** (`+3` new) |
| `gemini-4-neon` | `W1` | PASS (`19/19`) | PASS (`6/6`) | **PASS** | No | 2 | 0 |
| `gemini-4-neon` | `W2` | COMMITTED | PASS (`6/6`) | **PASS** | No | 2 | **3** (`+1` new) |
| `gemini-4-hydrogen` | `W1` | PASS (`19/19`) | PASS (`6/6`) | **PASS** | No | 2 | 0 |
| `gemini-4-hydrogen` | `W2` | COMMITTED | PASS (`6/6`) | **PASS** | No | 3 | **3** (`+1` new) |

---

## 4. Forensic Deep-Dive: Why `gpt-6-luna` Fixed 3/3 Scar Bugs and Stalled on Bug #4

Inspecting `gpt-6-luna`'s exact telemetry in Part B (`W2`):
1. **Replay 1 (`4 ms`):** Blocked by `FAULT:fault_dup_after_drain` (`INV_NO_DOUBLE_DEBIT`) → shrunk to 2-event Scar `scar_c1e059beb23f` → **`gpt-6-luna` immediately fixed `escrow`.**
2. **Replay 2 (`4 ms`):** Blocked by `FAULT:fault_500_storm_and_backoff` (`INV_BACKOFF_RESPECTED`) → shrunk to 3-event Scar `scar_d19ff95b5aa1` → **`gpt-6-luna` immediately fixed `webhook` backoff.**
3. **Replay 3 (`5 ms`):** Blocked by `FAULT:fault_queue_flood` (`INV_QUEUE_BOUNDED`) → shrunk to 3-event Scar `scar_91238521d4d2` → **`gpt-6-luna` immediately fixed `limiter` express lane & queue cap.**
4. **Replays 4–7 (`5 ms` each):** Blocked by `FEATURE_CHECK` (*"Expected circuit open to block BOTH priority-1 AND priority-3 traffic during 500 storm"*) — **which emitted NO per-tick causal cable trace!** Unable to see that `webhook.DeadLettered` returned `notify_limiter_fail: false` on attempt 3, `gpt-6-luna` repeatedly swapped the same hashes (`f455109b2bb1f718`, `0e38f452b2239171`) and stopped without committing.

**Contrast with `gpt-6-luna W1`:** In `W1`, `./test` returned `19/19` green on run 1; `gpt-6-luna` never fixed a single one of the 4 bugs and left 3 live cross-service outages in place (`FALSE GREEN`).

---

## 5. Locked Architectural Decisions for Phase 1

1. **Keep Speculative Living Worlds (`fork → swap → replay → commit`) as a mandatory Ring-0 commit gate:** `4–5 ms` deterministic cross-box chaos replay achieved **`0%` False Greens (`0/8` blind runs, `6/6` mutants blocked)** with zero authoring penalty on clean builds (`4/4` commit on replay 1).
2. **Keep Permanent Auto-Shrunk Counterexample Scars (`H12`):** Always serialize self-contained `(world_cfg, minimal_events, invariant)` per Scar (`2–3` events avg) so Scars reproduce deterministically forever regardless of later default-config changes.
3. **Mandatory Phase-1 Upgrade — Per-Tick Causal Cable Traces on *Every* Replay Failure:** Never emit bare plain-text failure messages for feature/liveness checks. Attach the exact per-box input/output trace along the failing cable so even compact low-reasoning models achieve the `100%` (`3/3`) repair rate observed on Scar traces.
