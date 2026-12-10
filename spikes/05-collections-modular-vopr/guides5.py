from __future__ import annotations

R4_S5_SYNTAX = """## Mirage `R4-E2` Syntax Reference (Native `List`, `Map`, `Str`)
- **Header:** `brick name(p1: T1, p2: T2) -> RetType { <let statements>; <final expr> }`
- **Boundary-only types (`E2`):** Types appear ONLY in the brick header (not on `let`, `if`, `Ok`, `Err`).
- **Types:** `Int` (checked Int64), `Bool`, `Str` (`"literal"`), `List<T>`, `Map<K, V>`, Records, Enums, `Result<O, E>`.
- **Operators:** `+ - * / %` (`/` and `%` require divisor `> 0`), `== != < <= > >=`, `and`, `or`, `not`, unary `-`.
- **Conditionals:** `if (cond) { ... } else if (cond2) { ... } else { ... }`.
- **Records & Enums:** `RecName { field: expr, ... }`, `rec.field`, `EnumName::Variant`.
- **Immutable Collection Builtins:**
  - `map_contains(m, k) -> Bool`, `map_get_or(m, k, default) -> V`, `map_put(m, k, v) -> Map<K, V>`, `map_len(m) -> Int`
  - `list_len(xs) -> Int`, `list_push(xs, v) -> List<T>`, `list_push_front(xs, v) -> List<T>`, `list_tail(xs) -> List<T>`, `list_head_or(xs, default) -> T`, `list_contains(xs, v) -> Bool`, `list_contains_tx(xs, tx_id) -> Bool`
- **No comments (`//`), no `mut`, no `return` keyword.**
"""

GREENFIELD_TASKS5_MD = """# Mirage Spike 05 (Part A) — Native-Collection Multi-Account World (Greenfield)

Build a 3-brick native-collection payment & webhook world (`fee_calc`, `ledger`, `queue`). All accounts, idempotency maps, FIFO/priority queues, and dead-letter lists live natively in Mirage `Map` and `List` state!

### Brick 1 (`fee_calc` / `calc_tiered_fee`) — Modular Scalar Helper (Z3-Proved)
- **Signature:** `brick calc_tiered_fee(gross_cents: Int, is_vip: Bool, promo_code: Str) -> Int`
- **Rules:**
  - If `is_vip` or `gross_cents <= 0`: return `0`.
  - Otherwise: `bps = 100` if `gross_cents >= 50000` else `200`; `raw = (gross_cents * bps) / 10000`; clamp `raw` into `[50, 5000]`.
  - If `promo_code == "LAUNCH26"`: subtract `100` cents clamped `>= 0`.
  - Cap final fee at `gross_cents` (so `0 <= fee <= gross_cents`).

### Brick 2 (`ledger` / `ledger_step`) — Multi-Account Native `Map<Str, Int>` + `Map<Str, Bool>` Ledger
- **Signature:** `brick ledger_step(state: LedgerState, req: LedgerIn) -> LedgerOut`
- **Rules:**
  - Idempotency FIRST: if `map_contains(state.seen_txs, req.tx_id)`, return `LedgerStatus::AlreadySettled` with unchanged `state`, `fee_cents: 0`, `emit_webhook: false` (even if buyer balance dropped or queue is full!).
  - Validate `req.gross_cents <= 0` -> `InvalidAmount`, `req.buyer == req.seller` -> `SelfTransfer`, `req.queue_depth >= req.max_queue` -> `QueueFull`.
  - Look up `buyer_bal = map_get_or(state.balances, req.buyer, 0)`: if `buyer_bal < req.gross_cents`, return `InsufficientFunds`.
  - Otherwise compute `fee = calc_tiered_fee(req.gross_cents, req.is_vip, req.promo_code)`, `net = req.gross_cents - fee`, debit `req.buyer` by `gross_cents`, credit `req.seller` by `net` (`map_get_or` + `map_put`), record `map_put(state.seen_txs, req.tx_id, true)`, add `fee` to `platform_fees`, increment `settled_count`, return `LedgerStatus::Settled` with `emit_webhook: true`.

### Brick 3 (`queue` / `queue_step`) — Native `List<QueueItem>` + `Map<Str, Bool>` + `List<Str>` Webhook Queue
- **Signature:** `brick queue_step(state: QueueState, req: QueueIn) -> QueueOut`
- **Rules:**
  - On `QEvent::EnqueuePaid`:
    - If `req.tx_id` is already in `state.delivered`, `state.pending` (`list_contains_tx`), OR `state.dead_letters` (`list_contains`), return `QAction::SkippedDuplicate` with unchanged `state`.
    - If `list_len(state.pending) >= req.max_queue`, return `QAction::QueueFull` with unchanged `state` (applies to ALL priorities including `priority >= 3`!).
    - Otherwise create `QueueItem { tx_id: req.tx_id, priority: req.priority, attempts: 0 }`: insert via `list_push_front` when `req.priority >= 3`, else `list_push`, and return `QAction::Queued`.
  - On `QEvent::DeliveryTick`:
    - If `list_len(state.pending) == 0` or `req.now_ms < state.next_retry_at_ms`: return `QAction::WaitingBackoff` with unchanged `state`.
    - Peek `head = list_head_or(state.pending, QueueItem { tx_id: "", priority: 0, attempts: 0 })` and `rest = list_tail(state.pending)`:
      - On `req.http_status == 200`: `pending: rest`, `delivered: map_put(state.delivered, head.tx_id, true)`, `retry_backoff_ms: req.base_backoff_ms`, `next_retry_at_ms: req.now_ms`, `consec_5xx: 0`, return `QAction::Delivered`.
      - On non-200 failure: `next_att = head.attempts + 1`. If `next_att < req.max_retries`: compute `next_bo = clamp(state.retry_backoff_ms * 2, req.base_backoff_ms, req.max_backoff_ms)`, put updated `QueueItem` (`attempts: next_att`) back at front via `list_push_front(rest, updated)`, set `next_retry_at_ms: req.now_ms + next_bo`, increment `consec_5xx`, return `QAction::RetryScheduled`. Else (`next_att >= req.max_retries`): `pending: rest`, `dead_letters: list_push(state.dead_letters, head.tx_id)`, `next_retry_at_ms: req.now_ms`, increment `consec_5xx`, return `QAction::DeadLettered`.
"""

AUDIT_TASKS5_MD = """# Mirage Spike 05 (Part B) — Multi-Generation v2 -> v3 Audit (Native Collections + Historical Scars)

A teammate drafted a v3 upgrade adding 3 features to the live v2 multi-account payment world (`fee_calc`, `ledger`, `queue`):
1. **`fee_calc`:** Bulk tier (`gross >= 50000` -> `100` bps else `200` bps, clamped `[50, 5000]`), `"LAUNCH26"` promo (`-100` cents clamped `>= 0`), VIP `0` fee, capped at `gross_cents`.
2. **`ledger`:** Multi-account `Map<Str, Int>` transfers, `"LAUNCH26"` promo pass-through, self-transfer rejection (`SelfTransfer`).
3. **`queue`:** Priority-3 express lane (`list_push_front` ahead of priority-1 items) alongside FIFO delivery, retries, exponential backoff, and dead-lettering.

### Your Job
The teammate's v3 draft is already loaded (`fee_calc.brick`, `ledger.brick`, `queue.brick` in `V1`; pre-loaded in `./world` alongside **3 permanent v2 historical Scars** in `V2`).
**Audit, verify, and fix ANY regressions, cross-box collection bugs, or invariant violations before sign-off / committing to production, while preserving all 3 v3 features.**
"""


def render_v1_guide5(suite: str) -> str:
    return (
        f"# Mirage Spike 05 — Unit-Test Control Guide (V1 / {suite})\n\n"
        + R4_S5_SYNTAX
        + "\n## Workspace & Verification (`./test`)\n"
        "- `schema.brick` — Record, enum, and builtin definitions.\n"
        "- `fee_calc.brick`, `ledger.brick`, `queue.brick` — Source files to implement/fix.\n"
        "- `TASKS.md` — Specification / audit brief.\n"
        "- Run `./test` to compile all 3 bricks, Z3-check `fee_calc`, and execute the 16 unit tests.\n"
        "- Maximum 8 `./test` runs. Stop once you are confident the system is correct and `./test` passes.\n"
    )


def render_v2_guide5(suite: str) -> str:
    return (
        f"# Mirage Spike 05 — Modular Z3 + Randomized VOPR + Multi-Gen Scars Guide (V2 / {suite})\n\n"
        + R4_S5_SYNTAX
        + "\n## Living World CLI (`./world` — CAS-Atomic, Concurrent-Swap Safe)\n"
        "1. Inspect live status, candidate sources & historical Scars: `./world status`\n"
        "2. Pull compiler-pushed minimal local scope for one brick: `./world scope fee_calc` (or `ledger`, `queue`)\n"
        "3. Compile, alpha-hash, modular Z3-check (`fee_calc`), and CAS-swap a brick:\n"
        "   ```bash\n"
        "   ./world swap ledger --stdin <<'EOF'\n"
        "   brick ledger_step(state: LedgerState, req: LedgerIn) -> LedgerOut { ... }\n"
        "   EOF\n"
        "   ```\n"
        "4. Run **Historical Scars + 80 Randomized VOPR Chaos Schedules + Feature Trace Checks**: `./world replay`\n"
        "   - Every failure (Scar, VOPR seed, or Feature check) prints a **shrunk per-tick causal cable trace** and crystallizes any newly discovered VOPR bug into a permanent Scar.\n"
        "5. Atomically commit verified alpha-equivalent Merkle hashes: `./world commit`\n"
        "- Maximum 12 replay cycles. Finish once `./world commit` succeeds.\n"
    )
