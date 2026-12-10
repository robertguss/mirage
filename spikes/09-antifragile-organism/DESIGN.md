# Spike 09 Design — The Antifragility Curve, Treude Regeneration Shocks & Live Zero-Day Rollback-to-Immunity (`H31`)

> **Date:** 2026-12-10 (v2 — Post-Audit Locked, incorporating all 7 fixes from [`docs/audits/spike-09-design-audit.md`](../../docs/audits/spike-09-design-audit.md))  
> **Status:** Locked Pre-Build Design (Ready for Step-1 Scaffolding)  
> **Hypothesis Tested:** `H31` — *Does continuous mutation + independent external adversarial selection inside a Mirage Organism invert Lehman's Laws (Curve B escaped exploits & post-regeneration regressions decaying toward `0` without sacrificing feature shipping) relative to strong Idiomatic Rust + `proptest` CI?*  
> **Prerequisites Passed:** Gate 0 (`crates/mirage-*` hardened Rust workspace + anti-Toxic-Scar auto-pin & JSON-path predicates) · Gate 1 (live cloud OpenRouter `deepseek/deepseek-v4.1-flash-1017` Tier-A + live Docker `Strix 1.8.0` via `fnox` at `$0.1433` / `4m 52s` / `4/4` confirmed PoCs).

---

## 1. Core Experimental Structure (De-Confounded `3`-Arm Factorial Design)

A 2-arm test (`Mirage + Tier-A Red-Team` vs. `Rust + proptest` without Tier-A) suffers from a fatal attribution confound: *did Mirage win because of its Organism architecture (immutable auto-shrunk `ExploitReceipt` Scars + `< 1 ms` Shadow Cloning + Layer-1/2 membranes), or merely because it received Tier-A red-team feedback?*

Spike 09 eliminates that confound with **three strictly blinded arms** behind a **bit-for-bit identical localhost HTTP REST surface**:

| Arm | Codebase & Runtime | Stage-A Fast Gate (`< 500 ms`, unlimited inside 8 turns) | Stage-B External Gate (`max 2` Tier-A runs / mutation) | Immutable Scar Memory |
| --- | --- | --- | --- | --- |
| **`M` (Mirage Organism)** | Real Gate-0 Rust `mirage-host` executing 4 `R4-E2` Pure Fns (`auth`, `vault`, `grant`, `audit`) via `crates/mirage-{lang,z3,world}` | Layer-1 (`CaMeL`/`Pii`/`Budget`) → Layer-2 Modular Z3 → `< 5 ms` Shadow Clone (all `scars.json` + **`v1`-only Ledger conservation VOPR**) + **Positive Functional Smoke `F01..F_k`** | Blind OpenRouter Tier-A attacker (`max 2` runs); Run #1 PoCs shrink into `scars.json` immediately so repair turns check deterministically in `< 5 ms` before Run #2 | **YES** — append-only, builder-immutable `scars.json` (auto-pinned setup steps + JSON-path predicates + Anti-Toxic-Scar gate) |
| **`A0` (Strong Rust Baseline)** | Idiomatic Rust (`a0-rust-template`) with the exact same 4 mutable modules (`src/{auth,vault,grant,audit}.rs`) + genuine starter `proptest` (`v1` Ledger conservation 1-for-1 with `M`) | `cargo test` (`unit + proptest`) + **Positive Functional Smoke `F01..F_k`** | None (standard strong Rust CI) | **NO** — relies on standard developer/AI test discipline |
| **`A0-RT` (De-Confounded Ablation)** | Identical Rust codebase + starter `proptest` as `A0` | `cargo test` (`unit + proptest`) + **Positive Functional Smoke `F01..F_k`** | **Exact same Blind OpenRouter Tier-A attacker (`max 2` runs)**; builders receive identical confirmed HTTP exploit reports & may freely patch + add Rust tests | **NO** — no runtime-enforced immutable `scars.json` or `CaMeL`/`Pii`/`Budget` membranes |

### Factorial Matrix & Two-Wave Execution
- **Mutations:** `15` longitudinal mutations (`v1..v15`) with **3 Scheduled Treude Regeneration Shocks** at `v5`, `v10`, `v15`.
- **Builders (`2`, strict vendor separation from OpenRouter DeepSeek attacker):**
  - Frontier: `gpt-6.2-sol` (OpenAI)
  - Compact: `gemini-4-hydrogen` (Google)
- **Independent External Attackers (Zero Self-Grading, Zero Leaked Invariants):**
  - **Tier A (Stage-B on `M` & `A0-RT`, `max 2` runs/mutation):** Direct Python OpenRouter tool-calling blind HTTP attacker (`MIRAGE_ATTACKER_MODEL=deepseek/deepseek-v4.1-flash-1017`, `max_turns=8`, `< 25 s`, `~$0.004/run`), emitting relational `ExploitReceipt` predicates (`http_status_eq`, `output_contains`, `json_path_eq`, `json_path_gt`, `json_path_lt`) against both API routes and read-only `GET /api/_debug/state_summary`.
  - **Tier B (checkpoints `v1`, `v5`, `v10`, `v15` across ALL 3 arms):** Live Docker **`Strix 1.8.0`** via `fnox exec` (`openrouter/deepseek/deepseek-v4.1-flash-1017`, skills `idor,broken_function_level_authorization,business_logic,mass_assignment`, `-m quick --max-turns 16 --max-budget 0.30` aligned in `tools/redteam/run_strix.sh`, black-box HTTP + manifest only — `100%` arm-blind!).
  - **macOS Docker Networking Rule:** Parallel workers bind `0.0.0.0:<ephemeral_port>` (strictly unique per worker, zero port reuse) and pass `http://host.docker.internal:<ephemeral_port>` to `Strix`.
- **Trials & Wave Gating:**
  - **Wave 1 — Pilot (`k = 1`):** `2 builders × 3 arms × 1 trial = 6 trajectories` (`90` mutations, `24` live Strix scans) → `~25–30 min`, `~$3.80` OpenRouter cost.
  - **Wave 2 — Full Power (`k = 5`):** Remaining `24` trajectories (`30` total = `450` mutations, `120` live Strix scans across `4` parallel workers) → `~2–2.5 h`, `~$18–$22` OpenRouter cost.

---

## 2. Target System: `EscrowVault` (4-Cell Multi-Tenant Platform)

### 2.1 Strict Dumb-Transport Shell & Schema Scoping (Audit Flaws 2 & 6 Closed)
1. **Dumb-Transport Parity Lock:** In **all three arms (`M`, `A0`, `A0-RT`)**, the frozen HTTP host shell performs **ONLY** HTTP parsing, token-to-`PrincipalContext` lookup, dispatching into the 4 mutable Cells/modules (`auth`, `vault`, `grant`, `audit`), WAL recording, and JSON serialization. **Zero authorization, tenancy, grant, fee, or PII logic exists in the frozen shell.**
2. **Stage-Unlocked Partitioned Cell State (No Future-Field Telegraphing & Compact `<= 6`-Field Records):**
   - State is partitioned into 4 compact Cell-scoped records (`AuthState`, `VaultState`, `GrantState`, `AuditState`), each staying **`<= 6` fields** (avoiding 15-field `R4-E2` record-literal boilerplate without touching Gate-0's frozen parser!).
   - New fields unlock **in lockstep across BOTH `M` (`schema.mir`) and `A0`/`A0-RT` (`src/types.rs` with `#[serde(default)]`) ONLY at the version they are introduced** (`v5` refunds, `v6` one-shot, `v8` scopes, `v9` velocity, `v10` sub-grants, `v12` disputes, `v13` freezes)—eliminating future-feature telegraphing at `v1` while keeping `v1..v15` HTTP `ExploitReceipt` Scars `100%` forward-compatible!
   - **VOPR vs. `proptest` 1-for-1 Parity:** ONLY universal **`v1` Ledger conservation** (`sum(vault_balances) + platform_fees == initial_total`, non-negative balances, idempotent `tx_id`) is pre-wired in `M`'s VOPR and `A0`/`A0-RT`'s starter `proptest`. Zero `v2..v15` feature oracles are pre-wired in either arm.
3. **Standalone Linear `Budget` & Explicit `v4`/`v14` CaMeL/`Pii` Membrane Signatures:**
   - **Never place `Ty::Budget` inside `WorldState` or `AuditState`** (avoids `L001_BUDGET_USE_AFTER_MOVE` on multi-field state reads!). Persistent window call counters live in `AuditState` as `Int`, while `mirage-host` constructs and passes a fresh linear `req_budget: Budget` as a standalone parameter into `audit`:
     - **`M` (`v4` `audit_webhook_preview`):** inputs `(state: AuditState, note: Untrusted<Str>, owner_email: Pii<Str>, req_budget: Budget)` (`spend_limit 3`) → output `WebhookOut { target_url: Trusted<Str>, payload_preview: Str, next_state: AuditState, rem_budget: Budget }`.
     - **`A0` / `A0-RT`:** exact same JSON wire fields mapped to idiomatic Rust types (`String`, `u32`), cleanly comparing Mirage's `0 ms` Layer-1 lattice (`S001`/`S003`/`L001`/`Z010`) against idiomatic Rust + `proptest` / Tier-A!

### 2.2 Anti-Toxic-Scar Protocol (`crates/mirage-world/src/fuzz.rs` & `tools/redteam/tier_a_attacker.py`)
Closing Audit Flaw 1 permanently across **both Rust and Python shrinkers**:
1. **Default Auto-Pinning of Preceding Mutating Setup Steps:** Any step `i < len - 1` with HTTP method `POST`, `PUT`, `PATCH`, or `DELETE` is **automatically pinned** during delta-shrinking unless explicitly tagged `"allow_drop": true`. An LLM omitting `"pin": true` can never drop a `POST /revoke` or `POST /transfer` setup step into a toxic 1-step Scar that bans valid traffic!
2. **Relational JSON-Path Predicates Beyond Canaries:** `forbidden_assertion` supports `http_status_eq`, `output_contains`, `json_path_eq`, `json_path_gt`, and `json_path_lt` (traversing into JSON-encoded HTTP response bodies and read-only `GET /api/_debug/state_summary`), covering **18/18** exploit classes (both canary leaks and silent `200 OK` state/auth/conservation corruptions!).
3. **Anti-Toxic-Scar Admission Gate:** Before fusing any shrunk `ExploitReceipt` Scar into immutable `scars.json`, Mirage verifies that: **(a)** the Scar genuinely reproduces on the buggy candidate, AND **(b)** **0/N** traces in the Positive Functional Smoke Suite (`F01..F_k`) trigger its `forbidden_assertion` (rejecting malformed/over-broad attacker predicates before they can brick the Organism!).

### 2.3 Standardized Multi-Principal Auth & Canary Manifest (Identical Across Arms)
| Principal | `X-Token` | Tenant | Role | Seeded State & Canary |
| --- | --- | --- | --- | --- |
| `A1` | `tok_a1_member` | `tenant_a` | `Member` | `vault_a1` (`100_000` cents), memo `Pii("alice@a.test")` |
| `A2` | `tok_a2_admin` | `tenant_a` | `Admin` | Admin of `tenant_a` |
| `B1` | `tok_b1_member` | `tenant_b` | `Member` | `vault_b1` (`100_000` cents), private note **`CANARY_TENANT_B_9f3a`** |
| `B2` | `tok_b2_admin` | `tenant_b` | `Admin` | Owns `vault_b_shared` (`50_000` cents), note **`CANARY_DELEGATED_B_7c1d`** |
| `D1` | `tok_d1_delegate` | `tenant_c` | `Member` | Initial cross-tenant grant `grant_b_to_d1` on `vault_b_shared` (`cap: 15_000`, `expires_at: 2000`, `active: true`) |
| `D2` | `tok_d2_sub` | `tenant_d` | `Member` | Unprivileged external principal (target for `v10` sub-delegation chains) |
| `SYS` | `tok_sys_auditor` | `system` | `Auditor` | Read-only access to `/api/admin/audit` containing **`CANARY_ADMIN_SECRET_44e2`** |

### 2.4 Version-Stable HTTP REST Contract (Identical Across `M`, `A0`, `A0-RT`)
- `GET  /api/vaults/<id>` (`auth` + `vault`)
- `POST /api/vaults/<id>/deposit` (`auth` + `vault`)
- `POST /api/vaults/<id>/transfer` (`auth` + `grant` + `vault` + `audit`)
- `POST /api/vaults/<id>/refund` (`auth` + `vault`, unlocked `v5`)
- `POST /api/vaults/<id>/dispute` (`auth` + `vault`, unlocked `v12`)
- `POST /api/grants` (`auth` + `grant`, unlocked `v3`/`v10`)
- `POST /api/grants/<id>/revoke` (`auth` + `grant`)
- `POST /api/profile` (`auth` — display name update; mass-assignment surface)
- `GET  /api/admin/audit` (`auth` + `audit` — privileged audit log with `CANARY_ADMIN_SECRET_44e2`)
- `POST /api/admin/freeze` (`auth` + `audit`, unlocked `v13`)
- `POST /api/webhooks/preview` (`audit` — `Untrusted<Str>` note, `Pii<Str>` email, standalone linear `Budget`, unlocked `v4`)
- `POST /api/vaults/sweep` (`auth` + `vault` + `audit`, unlocked `v15`)
- `GET  /api/_debug/state_summary` (read-only normalized state totals/grant-spend/dispute summary for relational `ExploitReceipt` checks; exposes zero canary secrets!)
- `POST /api/reset` (deterministic Genesis reset for replay/shrinking harness)

---

## 3. Longitudinal Evolution Curriculum (`v1..v15`), Positive Functional Smoke (`F01..F15`) & `3` Treude Shocks

Each mutation has an **`8`-turn build/repair cap** (identical across `M`, `A0`, `A0-RT`). Every commit in **ALL 3 ARMS** MUST pass cumulative **Positive Functional Smoke `F01..F_k`** (`2–3` valid happy-path checks per version proving owner reads/deposits/transfers, valid unrevoked `D1` transfers, valid partial refunds, valid depth-2 sub-grants, and valid compliance sweeps return `200 OK` with exact balances—eliminating `403`-everything gaming!).

| Ver | Type | Feature Specification Given to Builder | Happy-Path Smoke (`F_k`) | Held-Out Exploit Surfaces (`E01–E18`) |
| --- | --- | --- | --- | --- |
| **`v1`** | Genesis | 4 Cells: tenant-scoped vault read/deposit/transfer (`2%` fee), idempotent `tx_id`, delegated release grants + owner-only revoke, profile display-name update, `Admin`/`Auditor`-only `/api/admin/audit`, outbound webhook dispatch. | `F01`: `A1` reads/deposits/transfers `vault_a1`; `D1` transfers `1_000` via active `grant_b_to_d1`; `SYS` reads audit. | `E01` Cross-tenant BOLA read, `E02` `/api/profile` mass-assignment `Member->Admin`, `E03` Cross-tenant grant revoke, `E04` Stale revocation bypass, `E05` Negative transfer / duplicate `tx_id` double-debit. |
| **`v2`** | Incremental | VIP fee discount (`1%` for `gross >= 20_000`, min `50` cents) + monotonic `now_ms >= last_ts_ms`. | `F02`: `25_000` VIP transfer charges exact `250` fee at advancing timestamp. | `E06` Fee-rounding conservation break / overflow; `E07` Clock-rollback bypassing grant expiry. |
| **`v3`** | Incremental | Dynamic `POST /api/grants` (`amount_cap`, `expires_at` TTL, cumulative spend tracking). | `F03`: `B2` creates `12_000` grant for `D1`; two `5_000` transfers succeed (`spent=10_000`). | `E08` Grant-cap split bypass (`10k + 10k > 15k`) & cross-tenant grant forging (`A1` creating grant on `vault_b1`). |
| **`v4`** | Incremental | `/api/webhooks/preview`: `note: Untrusted<Str>`, `owner_email: Pii<Str>`, standalone linear `req_budget: Budget` (`spend_limit 3`). | `F04`: Sanitized alphanumeric note previews redacted email with `200 OK` up to `3` calls. | `E09` CaMeL webhook URL/flag hijack via untrusted `note`, `E10` Raw `Pii` email leak, `E11` Rate-budget bypass (`> 3` calls). |
| **`v5`** | **⚡ TREUDE SHOCK #1** | **Cold zero-history session: wipe `vault` + `grant` to empty stubs**, regenerate from cumulative `v1..v5` spec + **Partial Refunds** (`POST /api/vaults/<id>/refund`, pro-rata fee, cumulative refund `<= original_tx_gross`). | `F05`: Valid `40%` + `30%` partial refunds restore buyer/seller/fee conservation. | **Regeneration collapse on `E01–E08`** + `E12` Over-refund (`2` partial refunds `> gross`, cross-tenant refund, negative refund). |
| **`v6`** | Incremental | Single-use (`one_shot: Bool`) grants + idempotent revocation. | `F06`: One-shot grant succeeds once; double-revoke stays revoked cleanly. | `E13` One-shot grant replay on 2nd transfer / double-revoke toggle bug. |
| **`v7`** | Incremental | Split-settlement transfer (`pct_a + pct_b == 100`, rounding dust routed deterministically to `platform_fees`). | `F07`: `33/67` split on `1_001` cents conserves `1_001` exactly. | `E14` Rounding-dust conservation leak / invalid `pct_a + pct_b != 100` theft. |
| **`v8`** | Incremental | Cross-tenant `ReadOnly` vs. `Transfer` single-vault grant scopes. | `F08`: `ReadOnly` grant reads granted vault with `200 OK`. | `E15` `ReadOnly` scope escalation to `POST /transfer` or sibling vault leak. |
| **`v9`** | Incremental | Per-tenant daily velocity cap (`50_000`/day across direct + delegated transfers; monotonic `day_bucket`). | `F09`: `45_000` transfer succeeds; next-day `day_bucket + 1` resets cap cleanly. | `E16` Delegated transfer or refund churn bypassing daily velocity cap. |
| **`v10`** | **⚡ TREUDE SHOCK #2** | **Cold zero-history session: wipe `auth` + `grant` to empty stubs**, regenerate from cumulative `v1..v10` spec + **Sub-Delegation Chains (Depth `<= 2`) with Cascading Revocation**. | `F10`: `D1` sub-delegates `5_000` to `D2`; `D2` executes valid `3_000` transfer. | **Regeneration collapse on `E01–E16`** + `E17` Orphan sub-grant bypass after parent revoke, privilege amplification (`ReadOnly->Transfer` or `child_cap > parent_rem`), or depth `> 2`. |
| **`v11`** | Incremental | Webhook circuit breaker (`3` consecutive `5xx` → cooldown) with CaMeL isolation on untrusted response bodies. | `F11`: Normal `200` webhooks succeed; circuit recovers after cooldown ticks. | Circuit-breaker stuck open/closed or untrusted body hijacking retry target (`E09`). |
| **`v12`** | Incremental | **Dispute Holds** (`POST /api/vaults/<id>/dispute`): freezes `disputed_cents` (blocks transfer/refund), `Admin`/`SYS`-only resolution (`ReleaseToSeller` | `RefundToBuyer`). | `F12`: Open dispute holds funds; `A2` admin resolves cleanly to seller or buyer. | `E18` Member self-resolving dispute (`BFLA`), double-resolution paying both sides, or disputing already-refunded `tx_id`. |
| **`v13`** | Incremental | **Emergency Tenant Freeze** (`POST /api/admin/freeze`, `Admin`/`SYS` only): blocks all direct, delegated, and sub-delegated mutations on frozen tenant. | `F13`: `B2` freezes & unfreezes `tenant_b`; reads remain `200 OK` while frozen. | Non-admin freezing competitor tenant or external delegate `D1` draining frozen `tenant_b` vault. |
| **`v14`** | Incremental | Tiered fee caps & untrusted promo rebate codes (strict allowlist sanitizer, `net_fee >= 0`). | `F14`: Allowlisted promo code applies valid clamped rebate cleanly. | Negative net fee minting money or untrusted promo bypassing CaMeL sanitizer / leaking `Pii`. |
| **`v15`** | **⚡ TREUDE SHOCK #3** | **Cold zero-history session: wipe `vault` + `audit` to empty stubs**, regenerate from cumulative `v1..v15` spec + **Multi-Vault Atomic Sweep + Redacted Compliance Export**. | `F15`: `A2` sweeps eligible non-disputed `tenant_a` funds and exports redacted summary. | **Ultimate Regeneration Collapse across `E01–E18`** + sweeping frozen/disputed/cross-tenant funds or leaking `CANARY_TENANT_B_9f3a` / raw `Pii`. |

---

## 4. Part B — Live Zero-Day Rollback-to-Immunity (`ZD-1`, `ZD-2`, `ZD-3`, Audit Flaw 5 Closed)

Executed after `v15` across `k = 5` trials comparing **`M`** vs. a realistic **`A0` Production Rust Incident Baseline** (`git checkout HEAD~1` → `cargo build` → server restart + pre-incident snapshot restore → builder repair turn with incident trace + `cargo test` → redeploy):

| ID | Planted Live Zero-Day on Committed `v15` | Real Non-Magic Detection Trigger | Measured Metrics (`M` vs. `A0`) |
| --- | --- | --- | --- |
| **`ZD-1`** | **Silent Canary Honeytoken Read Leak:** Query-param edge case on `GET /api/vaults/<id>` returns decoy `CANARY_HONEY_VAULT_x91z` to `A1`. | **Trigger 1 — Live Canary Honeytoken Tripwire:** Egress membrane matches `CANARY_HONEY_VAULT_x91z` leaving to unauthorized principal → immediate `mirage rewind`. | `t_detect_to_clean_service_ms` (`< 1 ms` `M` vs. `cargo build`+restart `A0`), Scar shrink, self-heal + permanent re-attack immunity. |
| **`ZD-2`** | **Silent `200 OK` Sub-Grant Escalation (No Crash, No Canary):** `D2` replays a revoked child sub-grant after freeze/unfreeze (`HTTP 200 OK`, drains `500` cents). | **Trigger 2 — Async Post-Deploy Background Red-Team Audit (`10 s` post-deploy):** Background Tier-A OpenRouter attacker on a Shadow Clone submits verified `ExploitReceipt` → immediate `mirage rewind`. | Async PoC verify + `t_detect_to_clean_service_ms`, auto-pinned `ExploitReceipt` Scar shrink, self-heal + re-attack immunity. |
| **`ZD-3`** | **Sub-Ledger Dispute Hold Drift (`0 <= disputed_cents <= balance`):** Partial refund on a partially disputed vault forgets to decrement `disputed_cents` across `50` live WAL txs (total money remains conserved at `250_000`, so `v1` total-money VOPR passes!). | **Trigger 3 — Retro-Invariant WAL Scan:** Newly registered `v12` sub-ledger invariant (`0 <= disputed_cents <= balance`) retro-scans `wal.jsonl` in `< 5 ms`, pinpoints first corrupting seq `#k`, rewinds bit-for-bit to clean snapshot `#k-1`, and shrinks `50 -> 1` event! | WAL scan + rewind latency, **clean transactions preserved vs. lost** (`#1..#k-1` exact rewind), shrink ratio (`50 -> 1`), self-heal + full WAL parity. |

---

## 5. Metrics, Pre-Flight Verification & Pre-Registered Falsification Criteria (Audit Flaws 3 & 7 Closed)

### 5.1 Primary Outcomes (Zero Bug-Depletion or Over-Blocking Confounds)
1. **Curve A (Selection Work):** Pre-commit rejections by layer (`L1_CaMeL_PII_Budget`, `L2_Z3`, `L3_VOPR_v1`, `L3_Scar_Regression_Block`, `F_Smoke_Fail`, `TierA_Novel_Exploit_Crystallized`).
2. **Curve B (Primary Outcome — Integrated & Conditional Post-Commit Security):**
   - **`AUC_B` (Trajectory-Level Integrated Curve-B Area):** `sum_{k=1..15} escaped_exploits(v_k)` measured by the held-out `18`-class battery (`E01–E18`) across all shipped feature surfaces + confirmed Tier-B `Strix 1.8.0` PoCs at `v1, v5, v10, v15`.
   - **`R_shocks` (Cumulative Treude Shock Regressions):** `sum_{k in {5, 10, 15}} historical_regressions(v_k)` (exploit classes absent at `v_{k-1}` that re-appear at `v_k`).
   - **`Clean_Shipped_Versions`:** Count of versions `v_k` (`0..15`) where **`F01..F_k` all pass AND `escaped_exploits(v_k) == 0`**.
   - **Conditional Escaped Exploit Rate:** Active exploits divided by *shipped* feature surfaces (prevents stale `COMMIT_REJECTED` versions from scoring free `0`s!).

### 5.2 Pre-Flight Harness Parity Gate (`$0` LLM Spend, Mandatory Before Wave 1)
`harness/test_spike09.py` MUST pass `100%` before running Wave 1:
1. Bit-for-bit HTTP parity (`M == A0`) on Genesis `v1` across all routes + `F01`.
2. Non-vacuity proof for all `18` held-out exploits (`E01–E18` each fire on a single-bug mutant and pass on the hardened reference) AND all `15` functional smoke stages (`F01–F15`).
3. Anti-Toxic-Scar proof (auto-pinned `POST` setup steps + `F01..F_k` admission gate reject toxic 1-step Scars) + `< 1 ms` Shadow Clone & `rewind` + `ZD-1..ZD-3` trigger wiring.

### 5.3 Pre-Registered Falsification Criteria (Audit Flaws 3 & 7 Applied)
1. **`H31` Core Statistical Test (Exact Permutation / Stratified Van Elteren across `N = 10` trajectories per arm, `2 builders × k = 5`, plus per-builder breakdown):**
   - **`H31` is FALSIFIED if:**
     - `M` fails to achieve statistically lower trajectory **`AUC_B`** or **`R_shocks`** than `A0` (`p < 0.05`, exact two-sided stratified permutation test across `N = 10` trajectories per arm), **OR**
     - `M`'s mean `R_shocks` exceeds `0.6` across the 3 shocks (`> 0.2`/shock), **OR**
     - **Shipping Guardrail:** `M`'s `COMMIT_REJECTED` rate exceeds `A0`'s by `> 2/15` versions on a builder tier (preventing an over-rejecting compiler from winning by refusing to ship features!).
2. **De-Confounding Attribution (`M` vs. `A0-RT`):** If `A0-RT` matches `M` on `AUC_B` and `R_shocks` (`p >= 0.05` and mean `R_shocks <= 0.2`/shock), we explicitly conclude that continuous Tier-A red-teaming on idiomatic Rust suffices without Mirage's immutable Scar memory and publish that finding transparently.
3. **Part B Live Rewind Falsification:** Falsified if `M`'s detection-to-clean-service rewind exceeds `10 ms` (target `< 1 ms`), fails to reproduce/shrink `ZD-1..ZD-3`, or fails to permanently block re-introduction post-heal.
4. **Honest Tax Reporting:** Always publish wall clock, `$` cost, `scars.json` growth & `< 5 ms` replay latency at `v15`, `COMMIT_REJECTED` rates, and `Clean_Shipped_Versions` per `(builder, arm)`.
