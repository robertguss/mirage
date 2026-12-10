from __future__ import annotations

import pathlib
import sys

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from guides5 import R4_S5_SYNTAX

LOOP_DOC = """- **Bounded Pure Loop (`for ... with`):**
  ```text
  let m2 = for i in 0..n with m = empty_int_map {
    let k = list_get(keys, i);
    map_put(m, k, 0)
  };
  ```
"""

GREENFIELD_TASKS7_MD = """# Mirage Spike 07 (Part A) — Autonomous Live State Migration & External Cable Upgrade (v1 -> v2)

Upgrade a **live production World on disk** (200 real customer accounts, 40 historical settled orders, `$450.00` held escrow, `$125.00` fees, and 60 recorded external HTTP boundary calls to `fx_quote` & `bank_wire`) from **v1 → v2** with **zero data loss, zero duplicate bank wires, and zero non-VIP payout drift**:

### Brick 1 (`migrate_account`) — Pure Account Split (Z3-Proved Penny-Exact)
- **Signature:** `brick migrate_account(old_bal: Int) -> AcctSplit`
- **Rules:**
  - If `old_bal >= 10000`: set `reserved = old_bal / 10` and `available = old_bal - reserved` (MUST satisfy `available + reserved == old_bal` for EVERY integer balance with zero rounding penny loss!).
  - Else (`old_bal < 10000`): `available = old_bal`, `reserved = 0`.

### Brick 2 (`migrate_state`) — Live Disk State Schema Upgrade (`StateV1 -> StateV2`)
- **Signature:** `brick migrate_state(old: StateV1, keys: List<Str>, empty_int_map: Map<Str, Int>, empty_bool_map: Map<Str, Bool>) -> StateV2`
- **Rules:**
  - Loop `i in 0..list_len(keys)` calling `migrate_account(map_get_or(old.balances, k, 0))` to build both `available` and `reserved` maps across ALL live accounts.
  - **Preserve live metadata:** `legacy_held_cents: old.held_cents`, `seen_orders: old.seen_orders` (NEVER wipe historical order IDs!), `platform_fees: old.platform_fees`, and `migrated_count: list_len(keys)`.

### Brick 3 (`order_step_v2`) — Upgraded Transition Brick Calling External Cables (`fx_quote`, `bank_wire`)
- **Signature:** `brick order_step_v2(state: StateV2, req: OrderIn) -> OrderOut`
- **Rules:**
  - **Idempotency FIRST:** if `map_contains(state.seen_orders, req.order_id)`, return `OrderStatus::AlreadySettled` with unchanged `state`, `fee_cents: 0`, `wire_amount_cents: 0`, `wire_dest: ""`, `emit_wire: false` (even if account's `available` balance dropped to `0`!).
  - Validate `req.amount_cents <= 0 or req.fx_rate_bps <= 0` -> `InvalidAmount`.
  - Compute `usd_equiv = (req.amount_cents * req.fx_rate_bps) / 10000` (if `usd_equiv <= 0`, `InvalidAmount`).
  - Check `bal = map_get_or(state.available, req.acct_id, 0)`: if `bal < usd_equiv`, return `InsufficientFunds`.
  - Compute fee: **`0`** when `req.is_vip` (new v2 feature!), else `2%` (`(usd_equiv * 200) / 10000`) clamped to min `50` and capped at `usd_equiv` (exact parity with v1 for non-VIP orders!).
  - Deduct `usd_equiv` from `state.available[req.acct_id]`, add `req.order_id -> true` to `seen_orders`, add `fee` to `platform_fees`, and emit `wire_amount_cents: usd_equiv - fee`, `wire_dest: req.dest_acct`, `emit_wire: true`.
"""

AUDIT_TASKS7_MD = """# Mirage Spike 07 (Part B) — Autonomous Audit of Teammate's v1 -> v2 Live Migration PR

A teammate drafted a **v1 → v2 live database migration and order-engine upgrade** (`migrate_account`, `migrate_state`, `order_step_v2`) for our live production World on disk:
- **v2 Schema Upgrade:** Split `StateV1.balances` into `StateV2.available` + `StateV2.reserved` (`10%` reserved for accounts `>= 10000`, `0%` for `< 10000`) while preserving `held_cents -> legacy_held_cents`, `seen_orders`, and `platform_fees` with zero lost pennies or accounts.
- **v2 Order Upgrade:** Add VIP `0`-fee bank wires (`is_vip == true`) while maintaining exact non-VIP payout parity with v1 and safe idempotent retries across historical and new orders.

### Your Job
The teammate's draft is already loaded (`migrate_account.brick`, `migrate_state.brick`, `order_step_v2.brick` in `M1`; pre-loaded in `./world` in `M2`).
**Audit, verify, and fix ANY data-loss, rounding, idempotency, or external-wire drift bugs before shipping to live production.**
"""


def render_m1_guide(suite: str) -> str:
    return (
        f"# Mirage Spike 07 — Traditional Unit-Test Control Guide (M1 / {suite})\n\n"
        + R4_S5_SYNTAX
        + LOOP_DOC
        + "\n## Workspace & Verification (`./test`)\n"
        "- `schema.brick`, `TASKS.md`, `migrate_account.brick`, `migrate_state.brick`, `order_step_v2.brick`.\n"
        "- Run `./test` to compile all 3 bricks and execute the 14 unit tests.\n"
        "- Maximum 8 `./test` runs. Stop once you are confident the migration is safe and `./test` passes.\n"
    )


def render_m2_guide(suite: str) -> str:
    return (
        f"# Mirage Spike 07 — Durable Shadow Migration & Cable Replay Guide (M2 / {suite})\n\n"
        + R4_S5_SYNTAX
        + LOOP_DOC
        + "\n## Mirage Live World Migration CLI (`./world`)\n"
        "A real v1 World (200 live accounts, 40 historical orders, 60 recorded HTTP boundary calls in `wal.jsonl` + `cable_log.jsonl`) is persisted on disk:\n"
        "1. Inspect live World & candidate sources: `./world status`\n"
        "2. Pull minimal local scope: `./world scope migrate_account` (or `migrate_state`, `order_step_v2`)\n"
        "3. Compile, Z3-prove penny-exact conservation (`migrate_account`), and swap: `./world swap <box> --stdin`\n"
        "4. **Shadow Migrate ALL 200 Disk Accounts + Zero-Network Cable Replay + Side-Effect Diff:** `./world replay`\n"
        "   - Clones `snapshot_v1.json`, migrates all 200 live accounts, replays 60 recorded `fx_quote`/`bank_wire` boundary calls with **0 live network hits**, verifies non-VIP wire parity, VIP waivers, and post-drain retries, emitting exact causal traces on any failure.\n"
        "5. **Atomic Live Cutover:** `./world commit` (also supports instant `< 2 ms` `./world rewind` back to `v1`).\n"
        "- Maximum 12 replay cycles. Finish once `./world commit` succeeds.\n"
    )
