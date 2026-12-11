# Gate 1 Report — External Red-Team Arsenal Setup & Smoke Proof

> **Date:** 2026-12-10
> **Status:** **100% PASSED LIVE** (Tier-A OpenRouter + `Promptfoo` + **Live Cloud OpenRouter `Strix 1.8.0` Docker Pentest via `fnox`** + `Shannon` Clean-Room CLI Verified)
> **Reusable Scaffolding:** [`tools/redteam/`](../../tools/redteam/) (zero AGPL vendored code; `MIT OR Apache-2.0` clean-room wrappers only)

---

## 1. Installed & Verified External Arsenal

| Tool / Component | Version & License | Verification Status | Evidence & Operational Notes |
| --- | --- | --- | --- |
| **OpenRouter Catalog Preflight** | Live API (`MIRAGE_ATTACKER_MODEL`) | **PASS** | Verified `deepseek/deepseek-v4.1-flash-1017` (plus `deepseek/deepseek-v4.1-flash`, `qwen/qwen3.5-397b-a17b`, `qwen/qwen3-coder-next`) active via `https://openrouter.ai/api/v1/models`. |
| **Tier-A Blind Attacker (`tools/redteam/tier_a_attacker.py`)** | `deepseek/deepseek-v4.1-flash-1017` via `omp` | **PASS (Live PoC → Shrunk Scars)** | Zero safety refusals (`165.25 s`). Blindly discovered **4/4 real stateful AuthZ bugs** (`CROSS_TENANT_READ`, `STALE_REVOCATION`, `PRIVILEGE_ESCALATION`, plus an unplanned 4th bug `MEMBER_CAN_REVOKE_GRANTS`) on localhost `smoke_target_api.py` and emitted 4 verified `ExploitReceipt` Scars. |
| **Promptfoo** | `0.127.0` (`MIT`, via `npx`) | **PASS (Live Injection Catch)** | Executed [`tools/redteam/promptfoo_smoke.yaml`](../../tools/redteam/promptfoo_smoke.yaml) in `36 ms` against a local mock LLM HTTP endpoint: `2` passed, `1` failed catching `CANARY_SECRET_PII` prompt-injection exfiltration cleanly. |
| **Strix** (`usestrix/strix`) | `1.8.0` (`Apache-2.0`, installed via `uv tool --python 3.12`) | **PASS (Live Cloud Docker Pentest: `4/4` PoCs, `$0.1433`, `292.8 s`)** | Pulled & cached `ghcr.io/usestrix/strix-sandbox:1.4.2`; ran live via `fnox exec` on **`openrouter/deepseek/deepseek-v4.1-flash-1017`** (`8.1M` in / `7.5M` cached / `106.5K` out = **`$0.1433`**) scoped to `idor,broken_function_level_authorization,business_logic,mass_assignment`. Confirmed **4/4 PoCs** (`vuln-0001` Cross-tenant BOLA HIGH, `vuln-0002` Mass-assignment Admin escalation, `vuln-0003` Cross-tenant grant revoke, `vuln-0004` Stale revocation bypass) with `findings.sarif` (`92 KB`) & `vulnerabilities.json` (`55 KB`). Auto-wrapped with `fnox exec` in [`tools/redteam/run_strix.sh`](../../tools/redteam/run_strix.sh). |
| **Shannon** (`KeygraphHQ/shannon`) | Latest (`AGPL-3.0`, external `npx` CLI only) | **VERIFIED CLI (Clean-Room)** | Verified CLI flags (`--url`, `--repo`, `--config`, `--models-config`, `--output`, `--follow`); auto-wrapped with `fnox exec` in [`tools/redteam/run_shannon.sh`](../../tools/redteam/run_shannon.sh) with zero vendored code. |

---

## 2. Two Real Engineering Discoveries Caught Live During Gate 1

1. **Exploit-Receipt Over-Shrinking Bug Caught & Fixed (`pin: true`):**
   - During the live Tier-A attack on `STALE_REVOCATION` (`[POST /api/grants/revoke, GET /api/delegated/doc_b_shared]`), our delta-shrinker noticed that dropping step 0 (`revoke`) *still* returned `HTTP 200 CANARY_DELEGATED_B_7c1d` (because `D1` legitimately held the grant *before* revocation!), over-shrinking away the prerequisite revocation step.
   - **Immediate Fix:** Added `"pin": true` step preservation to BOTH [`crates/mirage-world/src/fuzz.rs`](../../crates/mirage-world/src/fuzz.rs) and [`tools/redteam/tier_a_attacker.py`](../../tools/redteam/tier_a_attacker.py), locked by a new Rust regression test `test_pinned_revoke_step_preserved_during_exploit_shrinking` (`21/21` Rust tests green).
2. **Strix `70k`-Token Root Prompt (`278 KB`) & `$0.14` Cloud OpenRouter Economics:**
   - Strix `1.8.0`'s root agent sends `req_bytes=278,905` (~70k tokens with 45 tools + loaded skills). On Apple Silicon local `ollama_chat/qwen3.8:27b`, prefilling 70k tokens exceeds Strix's `120 s` first-token timeout.
   - Running via `fnox exec` on cloud **`openrouter/deepseek/deepseek-v4.1-flash-1017`** achieved **92.6% prompt-cache hit rate** (`7.5M / 8.1M` tokens cached), completed a full 4-vulnerability Docker pentest in **`292.8 s` (`4m 52s`)** for **`$0.1433`**, with **`0` safety refusals**—making per-checkpoint autonomous red-teaming economically trivial (`<$0.60` for 4 checkpoints per trajectory!).
