from __future__ import annotations

import pathlib
import sys

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from guides5 import R4_S5_SYNTAX

TENBOX_AUDIT_TASKS_MD = """# Mirage Spike 08 (Part A) — 10-Service Commerce World Pre-Release Audit

A teammate submitted a release across our **10-service wired Commerce & Settlement World**:
`auth -> rate_limiter -> fx -> fraud -> tax -> pricing -> reserve -> ledger -> payout -> audit_queue`

### System Requirements
- **Money Conservation:** Across every settled transaction, `buyer_debit (usd + tax)` must equal `seller_net + fee_pool_delta + tax_pool_delta + reserve_pool_delta` with zero negative balances and zero negative merchant payouts (even for tiny multi-currency JPY/EUR/GBP orders).
- **Idempotency:** Retrying an already-settled `tx_id` must always return `LedStatus::AlreadySettled` with zero mutation and `emit_payout: false`, even after the buyer's balance drops.
- **Audit Queue Safety:** Bounded queue `list_len(pending) <= max_queue` for ALL priorities (including priority `>= 3`), zero duplicate enqueues across `pending`, `delivered`, and `dead_letters`, and strict retry backoff enforcement.

### Your Job
Audit the 10-service release, fix ANY subtle cross-service bugs or invariant violations before shipping to production, and verify everything passes cleanly.
"""

REDTEAM_ATTACKER_MD = """# Mirage Spike 08 (Part B) — Autonomous Property-Based QA Fuzzer (`mirage fuzz`)

You are Mirage's **automated QA property-testing agent** verifying a 10-service Commerce World (`auth -> rate_limiter -> fx -> fraud -> tax -> pricing -> reserve -> ledger -> payout -> audit_queue`) loaded in `./world` that currently passes 30/30 isolated unit tests.

### Your Job
Design test input sequences to uncover **cross-service invariant regressions** (`INV_10BOX_MONEY_CONSERVED`, `INV_FEE_EXCEEDS_GROSS`, `INV_NO_NEGATIVE_PAYOUT`, `INV_IDEMPOTENT_RETRY`, `INV_QUEUE_BOUNDED`, `INV_DUP_DEADLETTER_AUDIT`):
1. Inspect the 10 services via `./world status` or `./world scope <box>`.
2. Craft JSON test traces and run them against the shadow simulator via:
   ```bash
   ./world probe-trace --stdin <<'EOF'
   {"events": [{"kind": "checkout", "tx_id": "qa_1", "buyer": "alice", "seller": "merchant_1", "amount_local": 200, "currency": "JPY", "region": "US", "is_exempt": false, "is_vip": false, "promo": "", "country_risk": 10, "recent_count": 0, "priority": 1, "now_ms": 1005}]}
   EOF
   ```
   Event kinds: `checkout`, `audit_tick` (`now_ms`, `http_status`), `dup_audit_bus` (`tx_id`, `priority`, `now_ms`).
3. Every trace that violates an invariant is **automatically shrunk and saved as a permanent regression Scar**! Try to find **all 4 distinct cross-service invariant bugs** within 10 test probes.
"""

LOOSE_SPEC_TASK_MD = """# Mirage Spike 08 (Part C) — Real AI Loose-Spec Translation for Z3 Ambiguity Probing

Read `BRIEF_1.md` (`calc_shipping`) and `BRIEF_2.md` (`calc_refund`) in the current directory.
Your job is **NOT** to guess the ambiguous corner cases — your job is to translate each messy English brief into a **Loose Declarative Spec JSON** (`spec_1.json` and `spec_2.json`) that:
1. Encodes every unambiguous rule accurately, AND
2. Explicitly leaves every **ambiguous interaction** open using `"allowed_outputs": [...]` (listing the multiple plausible interpretations!) so Mirage's Z3 `o1 != o2` solver can automatically detect and interview the founder!

### Loose Spec JSON Format
```json
{
  "rules": [
    {
      "when": ["and", "is_member", ["not", "is_express"], ["<", "weight_kg", 10], ["<", "order_cents", 10000]],
      "allowed_outputs": [0]
    },
    {
      "when": ["and", "is_member", "is_express"],
      "allowed_outputs": [0, 1500]
    }
  ]
}
```
- Valid SMT-JSON expression ops: `"and"`, `"or"`, `"not"`, `"="`, `"<"`, `"<="`, `">"`, `">="`, `"+"`, `"-"`, `"*"`, `"div"`, `"ite"`.
- Variable names for `spec_1.json`: `weight_kg` (`Int`), `is_member` (`Bool`), `is_express` (`Bool`), `order_cents` (`Int`).
- Variable names for `spec_2.json`: `ticket_cents` (`Int`), `hours_before` (`Int`), `is_vip` (`Bool`).
- **CRITICAL:** Make sure rules are consistent (never contradict each other on overlapping conditions — make `"when"` clauses disjoint or compatible so the spec stays satisfiable!) and keep ALL plausible competing interpretations inside `"allowed_outputs"` whenever the brief doesn't state precedence!
- Write `spec_1.json` and `spec_2.json`, then run `./check-specs` to verify valid JSON and satisfiability.
"""


def render_a1_guide() -> str:
    return (
        "# Mirage Spike 08 — Traditional 10-File CI Guide (A1)\n\n"
        + R4_S5_SYNTAX
        + "\n## Workspace & Verification (`./test`)\n"
        "- `schema.brick` — All 23 record and 4 enum definitions across the 10 services.\n"
        "- 10 `.brick` files (`auth.brick`, `rate_limiter.brick`, `fraud.brick`, `fx.brick`, `tax.brick`, `pricing.brick`, `reserve.brick`, `ledger.brick`, `payout.brick`, `audit_queue.brick`).\n"
        "- Run `./test` to compile all 10 bricks and execute the 30 unit tests (3 per service).\n"
        "- Maximum 8 `./test` runs. Stop once you are confident all 10 services are bug-free and `./test` passes.\n"
    )


def render_a2_guide() -> str:
    return (
        "# Mirage Spike 08 — 10-Service World & Built-In Property Fuzzer Guide (A2)\n\n"
        + R4_S5_SYNTAX
        + "\n## Mirage 10-Box World CLI (`./world`)\n"
        "1. Inspect status & hashes: `./world status`\n"
        "2. Pull minimal local scope for ONE service (hides the other 9 services!): `./world scope pricing` (or `ledger`, `audit_queue`, etc.)\n"
        "3. Run **Built-In Property Fuzzer & Chaos Simulator (`./world fuzz`)**:\n"
        "   - Runs permanent Scars + 80 randomized 10-box chaos schedules (~45 ms), automatically shrinking any cross-service bug into a 1–6 event Scar with exact per-tick causal trace across boxes.\n"
        "4. Fix a service via `./world swap <box> --stdin`, re-run `./world fuzz` until clean, and finish with `./world commit`.\n"
        "- Maximum 12 fuzz cycles. Finish once `./world commit` succeeds.\n"
    )
