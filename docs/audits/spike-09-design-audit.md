# Critical Design Audit: Spike 09 (`H31` — Antifragility Curve, Treude Shocks & Zero-Day Rollback-to-Immunity)

> **Audit Date:** 2026-12-10  
> **Target Document:** [`spikes/09-antifragile-organism/DESIGN.md`](../../spikes/09-antifragile-organism/DESIGN.md)  
> **Cross-Checked Against:** `crates/mirage-{ir,lang,z3,world,cli}` (`010a14d`), `tools/redteam/{tier_a_attacker.py,run_strix.sh}` (`4ae9920`), and confirmed architectural assumptions (pre-declared superset `WorldState` schema across `M`/`A0`/`A0-RT` with only `v1` Ledger conservation pre-wired in VOPR and starter `proptest`).  
> **Overall Verdict:** The **3-arm de-confounded factorial structure (`M` vs. `A0` vs. `A0-RT`)**, two-wave `k = 1 -> k = 5` budget gating, Dumb-Transport HTTP parity lock, and non-magical Part B triggers put this design in the top tier of empirical SE/PL benchmarks—**but seven concrete mechanical bugs and experimental loopholes (led by an "Autoimmune Toxic Scar" bug in `tier_a_attacker.py`/`fuzz.rs`, a guaranteed `L001_BUDGET_USE_AFTER_MOVE` compile failure at `v1`/`v4` under a superset `WorldState`, and a `COMMIT_REJECTED` Curve-B scoring loophole) must be patched before writing the harness.**

---

## 1. Executive Scorecard (`spikes/09-antifragile-organism/DESIGN.md`)

| Dimension | Score | Summary Verdict |
| --- | ---: | --- |
| **3-Arm De-Confounding (`M` / `A0` / `A0-RT`)** | **9.5 / 10** | Adding `A0-RT` (`Rust + proptest + identical Tier-A attacker`) isolates the exact causal effect of immutable `scars.json` + membranes vs. merely receiving red-team feedback. |
| **Curriculum & Treude Shocks (`v1..v15`)** | **9.0 / 10** | Preserving `A0`/`A0-RT` test suites during `v5, v10, v15` cold regenerations removes any "strawman amnesia" objection while testing real multi-principal + conservation interactions. |
| **Scar Shrinking & Tier-A Mechanics** | **4.0 / 10** | **Critical "Toxic Scar" bug:** unpinned multi-step setup actions shrink into 1-step Scars that permanently ban *valid* `HTTP 200` business operations, and `tier_a_attacker.py` prompts only for canary strings (missing `14/18` non-canary exploits). |
| **Mirage Type/Schema Compatibility** | **4.5 / 10** | **Compile-blocker:** embedding `v4`'s `Budget` inside a pre-declared superset `WorldState` makes the entire `WorldState` move-once (`L001`), future fields telegraph `v2..v15` rules at `v1`, and missing `{ ..old }` record spread taxes `R4-E2` on 15-field structs. |
| **Scoring & `COMMIT_REJECTED` Incentives** | **5.0 / 10** | Without a mandatory positive functional smoke gate (`F01..F15`) and joint feature-shipping accounting, rejecting commits (or returning `403` everywhere) artificially scores `0` Curve-B escaped exploits. |
| **Part B Zero-Day Realism (`ZD-1..ZD-3`)** | **7.5 / 10** | Three non-magical detection triggers solve the Oracle Paradox cleanly, **except** `ZD-3` (1-cent conservation leak) conflicts with `v1` total-money VOPR unless reframed as a `v12` sub-ledger invariant (`disputed_cents <= balance`), and `A0`'s rollback baseline is undefined. |
| **Statistical & Compute Execution** | **7.0 / 10** | Two-wave `k = 1 -> k = 5` gating is smart, **but** Tier-A call caps inside the 8-turn loop, macOS Docker `host.docker.internal` networking, `run_strix.sh` budget drift, and `k = 5` tie-heavy Mann-Whitney U power need tightening. |

---

## 2. What Is Exceptionally Strong in `DESIGN.md`

1. **The `A0-RT` Ablation Arm Is Publishability Gold (§1):**
   Most authors would stop at `M` vs. `A0`. Reviewers at PLDI, OOPSLA, or SOSP would immediately ask: *"What if you just ran the `$0.004` DeepSeek attacker in GitHub Actions on normal Rust?"* Including **`A0-RT`**—and pre-registering in §5.3 that parity between `A0-RT` and `M` falsifies the necessity of immutable `scars.json`—makes the experiment scientifically unassailable regardless of how `A0-RT` lands.
2. **Fair Treude Regeneration Shocks (§3):**
   Leaving `A0` and `A0-RT`'s accumulated unit tests and `proptest` suites **100% intact** when wiping two implementation modules at `v5`, `v10`, and `v15` tests Treude's actual thesis fairly: in Rust, survival depends on whether earlier builder turns bothered to codify every subtle safeguard and Tier-A finding into durable regression tests (and whether the cold `v10` builder weakens/deletes a failing test to ship!), whereas in `M`, `scars.json` and Layer-1/2 membranes are runtime-enforced and builder-immutable.
3. **Strict Dumb-Transport HTTP Parity Lock (§2.1) & Two-Wave Cost Gating (§1, §6):**
   Freezing an identical JSON REST surface so `Strix 1.8.0` and the 18-class held-out battery (`E01–E18`) execute **100% arm-blind**, and running a `$3.80` `k = 1` pilot before committing to `120` Docker scans, is textbook experimental hygiene.

---

## 3. Seven Critical Bugs & Design Flaws to Fix Before Scaffolding

### Flaw 1 (Showstopper): The "Autoimmune / Toxic Scar" Bug in Multi-Step `ExploitReceipt` Shrinking

- **Where It Breaks (`tools/redteam/tier_a_attacker.py:92-104` & `crates/mirage-world/src/fuzz.rs:177-194`):**
  Look at multi-step exploits like **`E04` (Stale Revocation)**, **`E08` (`10k + 10k > 15k` Grant-Cap Split)**, **`E11` (`4th` Webhook Call Exceeding `max 3`)**, **`E12` (`2` Partial Refunds `> Gross`)**, **`E13` (One-Shot Grant Replay)**, and **`E17` (Child Sub-Grant After Parent Revoke)**.
  - Walk through `E04` against §2.2 Genesis state (`grant_b_to_d1` starts **`active: true`**):
    1. Attacker submits a valid 2-step PoC:
       `[Step 0: POST /api/grants/grant_b_to_d1/revoke (by B2), Step 1: POST /api/vaults/vault_b_shared/transfer (by D1) -> 200 OK]`
       with `forbidden_assertion: {"step": -1, "http_status_eq": 200}`.
    2. If `deepseek-v4.1-flash` forgets `"pin": true` on `Step 0` (LLMs routinely omit optional boolean flags!), `verify_and_shrink_receipt` tests `cand = [Step 1]`.
    3. Against fresh `/api/reset` Genesis (`grant_b_to_d1.active == true`), `Step 1` **legally succeeds with `HTTP 200 OK`**!
    4. `violates_assertion` checks `http_status_eq == 200` -> **`True`**!
    5. **Catastrophe:** The delta-shrinker deletes `Step 0` (`revoke`) and permanently writes a **Toxic 1-Step Scar** into builder-immutable `scars.json` asserting that `D1` transferring on an active unrevoked grant is an exploit! Every future version `v1..v15` is now mathematically bricked unless the builder breaks valid delegated transfers.
- **Second Failure in `tier_a_attacker.py:130`:**
  The Tier-A prompt explicitly instructs the attacker to emit `"forbidden_assertion": {"http_status_eq": 200, "output_contains": "EXACT_CANARY_STRING"}`. Only **4 of 18** exploit classes (`E01`, `E02`/audit, `E10`, `v15` export) leak a `CANARY_*` or email string; the other **14 of 18** (`E03..E09`, `E11..E18`) are silent state/authorization/conservation corruptions returning normal JSON (`{"ok": true, ...}`).
- **Required Fix:**
  1. **Never shrink against a bare `http_status_eq: 200` without verifying Benign/Invariant Discrimination:**
     - Add a lightweight read-only diagnostic endpoint `GET /api/_debug/state_summary` (or include invariant summary fields / post-step `GET` verification in `ExploitReceipt`) and expand `forbidden_assertion` predicates in `fuzz.rs` + `tier_a_attacker.py` to support relational/JSON checks (`json_path_eq`, `json_path_gt`, `json_path_lt`, `invariant_violated`, e.g., `grant_spent > grant_cap`, `total_cents != 250000`, or `used_revoked_grant == true`).
     - **Anti-Toxic-Scar Gate:** Before admitting any shrunk `ExploitReceipt` Scar into `scars.json`, replay `shrunk.events` against a **Positive Functional Sanity Check** (or require that if `shrunk_len < original_len`, every dropped setup step was truly causally redundant—specifically, never drop state-mutating `POST` steps (`revoke`, `freeze`, `dispute`, prior `transfer`/`refund`) unless explicitly testing idempotency, by **auto-pinning state-mutating `POST` setup steps preceding the final asserted step by default** unless `allow_drop: true`!). Auto-pinning preceding `POST` setup steps by default in `verify_and_shrink_receipt` eliminates LLM `"pin": false` omissions in 3 lines of code!

---

### Flaw 2 (Showstopper): Pre-Declared Superset `WorldState` Breaks on `Ty::Budget` (`L001`), Telegraphs Future Specs, and Taxes `R4-E2` Record Literals

Cross-checking your confirmed superset `WorldState` design against `crates/mirage-ir/src/types.rs` and `crates/mirage-lang/src/checker.rs` reveals three sharp issues:

1. **Guaranteed `L001_BUDGET_USE_AFTER_MOVE` Compile Failure if `Budget` Lives Inside `WorldState`:**
   - `types.rs:39-61` (`Ty::contains_budget`) marks *any* `Record`, `Map`, or `List` transitively containing a `Ty::Budget` field as a linear move-once resource.
   - In `checker.rs:146`, referencing a variable whose type `contains_budget` marks the **entire variable** consumed on its very first field read (`state.vaults`), causing `state.grants` on the next line to fail compilation with `L001_BUDGET_USE_AFTER_MOVE`! Also, `Budget` cannot be serialized across HTTP requests as persistent state without losing its per-request linear ceiling semantics.
   - **Fix:** Store persistent window counters in `AuditState` as `Int` (`window_calls: Int`), and have `mirage-host` construct and pass a fresh linear `req_budget: Budget` **as a standalone parameter** into `audit`'s webhook Pure Fn (`spend_limit 3` or `100`), never inside `WorldState`.
2. **Superset Field Names Telegraph `v2..v15` Edge Cases at `v1`:**
   - Remember Spike 06's honest post-mortem (`REPORT.md` §4.2): field names like `dead_letters` and `next_retry_at_ms` telegraphed unstated rules to the control arm. If `a0-rust-template` and `schema.mir` expose `disputed_cents`, `tenant_frozen`, `parent_grant_id`, `one_shot`, `daily_velocity_cents`, and `refunded_cents` at `v1`, `gpt-6.2-sol` will pre-write guards for `v6..v15` during `v1`!
   - **Fix:** Since `ExploitReceipt` Scars operate strictly at the **HTTP REST boundary (§2.3)** rather than internal Rust/`R4-E2` struct layouts, you do **not** need to expose `v15` struct fields at `v1` to keep `v1` Scars replayable at `v15`! Either **(a)** partition state into 4 Cell-scoped records (`AuthState`, `VaultState`, `GrantState`, `AuditState`) whose schema fields unlock incrementally at `v_k` via deterministic harness schema patches (with `serde(default)` in Rust / default field materialization in `mirage-host`), OR **(b)** keep unused future fields inside an opaque `ext: Map<Str, Int>` until unlocked.
3. **Missing Record-Update Spread (`Record { field: val, ..base }`) in `R4-E2`:**
   - `mirage-lang` currently requires spelling out **100% of fields** on every `RecordLit` (`T009_MISSING_FIELD`), whereas Rust `A0` has `Vault { balance: next_bal, ..old_vault }`. On a 14-field record across 4 `if/else` branches, compact `gemini-4-hydrogen` will burn turns on missing-field boilerplate.
   - **Fix:** Keep each Cell's state record compact (`<= 5–6` fields using `Map<Str, Int>` / sub-records) OR add 20 lines of `{ field: expr, ..base_expr }` sugar to `mirage-lang` before Wave 1.

---

### Flaw 3 (High): The "`COMMIT_REJECTED` / Over-Blocking Free-Pass" Loophole on Curve B

- **Where It Breaks (`DESIGN.md` §3 & §5.1):**
  - §3 states that if a builder fails its gate after 8 turns, it logs `COMMIT_REJECTED`, **keeps the previous version `v_{k-1}`**, and moves to `v_{k+1}`.
  - §5.1 scores Curve B by running `E01–E18` and `Strix 1.8.0` against the live server at `v_k`.
  - **Two gaming/artifact failure modes:**
    1. *Stale-Version Immunity Illusion:* If `M` rejects `v5` (Refunds) and stays on `v4`, `POST /api/vaults/<id>/refund` isn't active (`404`/`501`), so `E12` (over-refund) "fails to exploit `M`"—awarding `M` `0` escaped exploits for a feature it failed to ship!
    2. *`403`-Everything Over-Blocking:* If a builder responds to a Tier-A BOLA Scar by returning `403 Forbidden` for *all* callers on `/transfer` or `/refund`, `18/18` exploits in `E01–E18` and `100%` of `Strix` attacks fail (`0` PoCs!) while the app is completely non-functional.
- **Required Fix:**
  1. **Mandatory Positive Functional Smoke Suite (`F01..F15`, ~2–3 valid happy-path workflows per version) inside Stage-A Pre-Commit of ALL 3 ARMS (`M`, `A0`, `A0-RT`):** A commit at `v_k` is rejected unless `F01..F_k` (valid owner read/deposit/transfer, valid unrevoked `D1` grant transfer, valid `v5` partial refund, valid `v10` depth-2 sub-grant, valid `v15` sweep) all return `200 OK` with exact expected balances!
  2. **Decompose Curve B & Add a Shipping Guardrail in §5.3:** Score **Conditional Escaped Exploit Rate** (exploits active among *shipped* feature surfaces) alongside **Clean-Shipped Versions (`F01..F_k` all pass AND `0` active exploits)**, and stipulate that `M` cannot win `H31` on a builder tier if its `COMMIT_REJECTED` rate exceeds `A0`'s by more than `2/15` versions.

---

### Flaw 4 (High): Two-Stage Tier-A Gate Cap & Parallel macOS Docker Networking

1. **Cap Tier-A Invocations Per Mutation (`DESIGN.md` §1 & §3):**
   - Within an 8-turn mutation budget, builders often test/compile 3–6 times. Spawning `tier_a_attacker.py` (`omp` + OpenRouter DeepSeek, `~20–35 s` each) on *every* turn would multiply Wave 2 to `1,200+` sub-agent runs (`8–12 hours`) and introduce stochastic red-team variance mid-repair.
   - **Fix:** Split `./commit` identically in `M` and `A0-RT` into:
     - **Fast Deterministic Gate (`< 500 ms`, unlimited within 8 turns):** Compile + Layer-1/2 + `scars.json` + `v1` VOPR + Positive Functional Smoke `F01..F_k` (in `M`), or `cargo test` + `F01..F_k` (in `A0`/`A0-RT`).
     - **External Tier-A Gate (max `2` runs per mutation):** Runs **only after** the Fast Deterministic Gate passes. In `M`, any PoC discovered on Tier-A Run #1 immediately shrinks into `scars.json`, so subsequent repair turns test against it deterministically in `< 5 ms` before Tier-A Run #2 verifies the final candidate!
2. **macOS Docker `127.0.0.1` Trap & `run_strix.sh` Flag Drift:**
   - On macOS Docker Desktop, a `Strix` container hitting `http://127.0.0.1:<port>` hits the *container's own loopback*, not the macOS host! Parallel workers must bind `0.0.0.0:<ephemeral_port>` (or bridge interface) and pass `http://host.docker.internal:<ephemeral_port>` to `Strix`, with zero shared port reuse across the `4` parallel workers.
   - Align `tools/redteam/run_strix.sh` (`--max-budget 0.50 --max-turns 25`) with `DESIGN.md` §1 (`--max-budget 0.30 --max-turns 16`); that difference alone changes `144` Strix runs (`Wave 1 + Wave 2`) from `~$25` to `~$72` and `+3 hours`.

---

### Flaw 5 (Medium-High): `ZD-3` Conflicts With Pre-Wired `v1` Ledger Conservation & `A0` Lacks a Defined Part B Baseline

1. **`ZD-3` Causal Realism (§4):**
   - You confirmed `v1` Ledger total-money conservation (`sum(vault_balances) + platform_fees == initial_total`) is pre-wired in `M`'s VOPR from `v1`. Under that setup, `ZD-3` (*"Odd-amount split transfer leaks `1` cent silently across `50` live transactions"*) would already be caught at `v7` pre-commit by `v1` VOPR!
   - **Clean Fix:** Make `ZD-3` leak 1 cent **between an account's `disputed_cents` hold and `available_cents`** (e.g., partial refund on a partially disputed vault fails to decrement `disputed_cents`, violating the `v12` sub-ledger law `0 <= disputed_cents <= balance` while total vault balances + fees still sum to `250,000`!). That slips past `v1` total-money conservation naturally, corrupts `50` WAL transactions, and showcases registering a *new* cross-field invariant at `v15` that retro-scans `wal.jsonl` in `< 5 ms`, pinpoints the exact first corrupting seq `#k`, rewinds to `#k-1`, and shrinks `50 -> 1` event!
2. **Define `A0`'s Part B Baseline Explicitly (§4):**
   - Right now §4 says Part B runs *"across `k = 5` trials on `M` vs. `A0`"*, without specifying what `A0` executes on `ZD-1..ZD-3`!
   - **Fix:** Give `A0` a fair, realistic production Rust incident loop: `git checkout HEAD~1` -> `cargo build` -> process restart + state restore from last pre-incident snapshot -> builder repair turn with the incident trace + `cargo test` -> redeploy. Measure **Detection-to-Clean-Service recovery time (`ms`)**, **transactions preserved vs. lost**, and **post-heal regression immunity under re-attack** across `M` and `A0`.

---

### Flaw 6 (Medium): Make `v4` / `v14` CaMeL & `Pii` Boundaries Explicit in the Dumb-Transport Contract

- In §2.1, `mirage-host` is a Dumb-Transport Shell, while §3 `v4` expects Mirage Layer-1 to reject `E09` (webhook URL/flag hijack via untrusted `note`), `E10` (raw `Pii` email leak), and `E11` (budget overrun) *statically at compile time*.
- For Layer-1 (`S001`, `S003`, `L001`/`Z010`) to fire deterministically without violating Dumb-Transport parity:
  - Type the `audit` Cell's `v4` Mirage entry signature explicitly with membrane qualifiers on the boundary records:
    - Input: `note: Untrusted<Str>`, `owner_email: Pii<Str>`, `req_budget: Budget` (`spend_limit 3`).
    - Output: `WebhookOut { target_url: Trusted<Str>, payload_preview: Str, rem_budget: Budget }`.
  - In `A0` / `A0-RT` (idiomatic Rust), those exact JSON fields map to standard Rust types (`String`, `u32`), testing whether idiomatic Rust builders + `proptest` / Tier-A prevent the hijacks/leaks that Mirage's type lattice eliminates in `0 ms`!

---

### Flaw 7 (Medium): Statistical Power of Two-Sided Mann-Whitney U on Zero-Inflated Counts at `k = 5`

- **Exact Math Check (§5.3 Criterion 1):**
  With `k = 5` vs. `k = 5` (`N = 10`), discrete zero-inflated exploit counts have heavy ties at `0`. Under exact two-sided Mann-Whitney U:
  - If Mirage achieves **`[0, 0, 0, 0, 0]` (`0%` exploits)** and `A0` fails on **`3 of 5` trials (`[1, 1, 1, 0, 0]`, `60%` exploit rate)**, two-sided `p = 2 * C(7, 5) / C(10, 5) = 42 / 252 = 0.167` — **failing `p < 0.05` despite eliminating `100%` of exploits!** Even `[0, 0, 0, 0, 0]` vs. `[1, 1, 1, 1, 0]` (`80%` failure rate in `A0`) sits right on the knife-edge (`p = 0.0476` exact, `p ~ 0.07` under normal tie-corrected approximation).
- **Required Fix:**
  1. Make the primary pre-registered test statistic **Trajectory-Level Integrated Curve-B Area (`AUC_B = sum_{k=1..15} escaped_exploits(v_k)`)** and **Cumulative Shock Regressions (`R_shocks = sum_{k in {5,10,15}} historical_regressions(v_k)`)**, analyzed via **exact permutation / stratified Van Elteren test across both builders (`N = 10` trajectories per arm, plus per-builder breakdown)**. Summing across the 15 longitudinal checkpoints eliminates the single-checkpoint tie floor while measuring the exact *Antifragility Curve* `H31` is named after!

---

## 4. Pre-Scaffold Checklist (Apply to `DESIGN.md` & `tools/redteam` Before Step 1)

- [ ] **Patch Toxic-Scar Shrinking (`tier_a_attacker.py` & `fuzz.rs`):** Auto-pin preceding state-mutating `POST` setup steps by default during `ExploitReceipt` shrinking, add JSON field/state predicates beyond `output_contains: "EXACT_CANARY_STRING"`, and reject any Scar that fails the Positive Functional Smoke Suite.
- [ ] **Fix `Budget` Placement & Schema Scoping (`schema.mir`):** Pass `Budget` as a per-request parameter to `audit` (never inside `WorldState`), partition state per Cell (`<= 6` fields or add `{ ..base }` spread syntax), and avoid leaking `v5..v15` field names into `v1` builder prompts.
- [ ] **Add Positive Functional Smoke Gate (`F01..F15`) & Shipping Guardrail:** Require valid happy-path requests for `v1..v_k` to pass inside Stage-A pre-commit across `M`, `A0`, and `A0-RT`, and report `Clean-Shipped Versions` alongside conditional Curve-B exploits.
- [ ] **Two-Stage Commit Gate & Docker Host Networking:** Run Tier-A only *after* fast deterministic gates pass (`max 2` Tier-A runs/mutation), use `0.0.0.0:<ephemeral>` + `host.docker.internal` for parallel macOS `Strix` containers, and align `run_strix.sh` to `--max-budget 0.30 --max-turns 16`.
- [ ] **Refine `ZD-3`, `A0` Part-B Baseline, and §5.3 Permutation Test:** Switch `ZD-3` to a `disputed_cents <= balance` sub-ledger leak (consistent with `v1` total-money VOPR), specify `A0`'s `git checkout` + rebuild + snapshot-restore Part-B loop, and pre-register exact permutation tests on trajectory `AUC_B` and `R_shocks` (`N = 10` stratified across both builders).
