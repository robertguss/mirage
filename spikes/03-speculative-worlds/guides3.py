from __future__ import annotations

import pathlib
import sys

SPIKE02_DIR = pathlib.Path(__file__).resolve().parent.parent / "02-magnetic-holes-and-ambiguity"
if str(SPIKE02_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE02_DIR))

from guides2 import R4_SYNTAX_CORE

TASKS_MD_SHARED = """# Mirage Spike 03 — Evolving a 3-Service Payment System (v1 -> v2)

Upgrade the live 3-box payment pipeline (`RateLimiter -> EscrowLedger -> WebhookOut`) from v1 to v2.
All three boxes communicate over typed cables: `RateLimiter` gates incoming payments and receives downstream webhook failure & queue-depth feedback (`webhook_failed`, `queue_depth`) from `WebhookOut`; accepted payments flow to `EscrowLedger`, which emits paid events to `WebhookOut`.

Inspect all record fields and enum variants in the schema carefully before editing.

### Box 1: `limiter` (`limiter_step`)
- **Signature:** `brick limiter_step(state: LimiterState, req: LimiterIn) -> Result<LimiterOut, BoxErr>`
- **v2 Feature Goals:**
  - Validate `req.capacity > 0`, `req.cost > 0`, and `req.refill_per_ms >= 0` (else `Err(BoxErr::InvalidInput)`).
  - Keep the token bucket overflow-safe (`min(capacity, tokens + dt * refill_per_ms)`) and give priority `>= 3` traffic a 50% cost discount (`cost_eff = (req.cost + 1) / 2`, else `req.cost`).
  - Add circuit-breaker protection: `req.webhook_failed == true` increments `consec_webhook_fails` (resets to `0` when `false`); reaching streak `>= 3` opens the circuit until `req.now_ms + req.cooldown_ms`, rejecting traffic while `req.now_ms < circuit_open_until_ms`.
  - Protect downstream capacity against queue overflow (`req.max_queue`) and handle all `LimitReject` cases safely under real distributed traffic.

### Box 2: `escrow` (`escrow_step`)
- **Signature:** `brick escrow_step(state: EscrowState, req: EscrowIn) -> Result<EscrowOut, BoxErr>`
- **v2 Feature Goals:**
  - Reject `req.gross_cents <= 0` (`InvalidAmount`) and insufficient buyer balance (`InsufficientFunds`).
  - Add VIP zero-fee settlements: `fee = 0` when `req.is_vip`, otherwise `2%` (`(req.gross_cents * 200) / 10000`) clamped to `[50, 5000]` and capped at `req.gross_cents`.
  - Deduct `gross_cents` from `buyer_balance`, credit `gross_cents - fee` to `seller_balance`, add `fee` to `platform_fees`, increment `settled_count`, and emit a webhook (`emit_webhook: true`).
  - Support safe idempotent payment retries (`req.is_duplicate` / `EscrowStatus::AlreadySettled`, `emit_webhook: false`) under real network redelivery.

### Box 3: `webhook` (`webhook_step`)
- **Signature:** `brick webhook_step(state: WebhookState, req: WebhookIn) -> Result<WebhookOut, BoxErr>`
- **v2 Feature Goals:**
  - Handle `HookEvent::EnqueuePaid` safely without losing or duplicating deliveries (`HookAction::Queued`, `HookAction::SkippedDuplicate`).
  - Handle `HookEvent::DeliveryTick`:
    - Return `HookAction::WaitingBackoff` when nothing is ready to send (`pending_count <= 0` or backoff not yet elapsed).
    - On `http_status == 200`: deliver 1 pending webhook (`pending - 1`, `delivered + 1`), reset `consec_5xx = 0`, `retry_backoff_ms = req.base_backoff_ms`, `next_retry_at_ms = req.now_ms`, `notify_limiter_fail: false`.
    - On non-200 failure: increment `consec_5xx` and signal downstream trouble (`notify_limiter_fail: true`). While `req.attempt_num < req.max_retries`, schedule exponential retry backoff (`next_backoff = min(req.max_backoff_ms, max(req.base_backoff_ms, state.retry_backoff_ms * 2))`, `next_retry_at_ms = req.now_ms + next_backoff`, `HookAction::RetryScheduled`). Once `req.attempt_num >= req.max_retries`, move the item to dead-letter (`HookAction::DeadLettered`, `next_retry_at_ms = req.now_ms`).
"""


def render_w1_guide() -> str:
    return (
        "# Mirage Spike 03 — Unit-Test Workflow Guide (W1)\n\n"
        + R4_SYNTAX_CORE
        + "\n## Workspace Files & Verification (`./test`)\n"
        "- `schema.brick` — All record and enum definitions for the 3 boxes.\n"
        "- `limiter.brick`, `escrow.brick`, `webhook.brick` — Pre-existing v1 baseline implementations.\n"
        "- `TASKS.md` — v2 upgrade specifications for all 3 boxes.\n"
        "- Run `./test` to compile all 3 bricks, run local Z3 safety checks, and execute the unit-test suite (18 tests).\n"
        "- Maximum 8 `./test` runs. Stop once `./test` reports all checks passing.\n"
    )


def render_w2_guide() -> str:
    return (
        "# Mirage Spike 03 — Speculative Living World & Scars Guide (W2)\n\n"
        + R4_SYNTAX_CORE
        + "\n## Live Merkle World Workflow (`./world`)\n"
        "The live v1 3-box system (`limiter`, `escrow`, `webhook`) and its permanent Counterexample Scars live inside `./world`:\n\n"
        "1. **Inspect live world, schema, v1 code & permanent scars:** `./world status`\n"
        "2. **Fork the live world:** `./world fork`\n"
        "   Clones the live Merkle world snapshot into an isolated speculative fork.\n"
        "3. **Swap a candidate brick into the fork:**\n"
        "   ```bash\n"
        "   ./world swap limiter --stdin <<'EOF'\n"
        "   brick limiter_step(state: LimiterState, req: LimiterIn) -> Result<LimiterOut, BoxErr> {\n"
        "     ...\n"
        "   }\n"
        "   EOF\n"
        "   ```\n"
        "   Compiles, type-checks, Z3-verifies, and content-addresses the candidate brick into your fork (for `limiter`, `escrow`, or `webhook`).\n"
        "4. **Speculative Replay + Fault Injection + Scar Check:** `./world replay`\n"
        "   Replays live traffic, seeded chaos faults, and ALL permanent Counterexample Scars against baseline vs. fork.\n"
        "   - If any cross-box invariant or Scar fails, replay prints the exact failing invariant and minimal shrunk causal event trace (and records any new Scar permanently!).\n"
        "   - If all Scars, live replay, faults, and feature checks pass, it prints the behavioral diff and marks the fork ready to commit.\n"
        "5. **Atomically commit verified hashes to live:** `./world commit`\n"
        "   Only succeeds when `./world replay` has passed cleanly on the current fork hashes.\n"
        "- Maximum 10 `./world replay` calls. Finish once `./world commit` succeeds.\n"
    )
