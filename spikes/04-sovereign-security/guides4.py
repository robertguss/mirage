from __future__ import annotations

R4_S4_SYNTAX = """## Mirage `R4-E2` Syntax Reference
- **Header:** `brick name(p1: T1, p2: T2) -> RetType { <let statements>; <final expr> }`
- **Boundary-only types (`E2`):** Types appear ONLY in the brick header. Do NOT annotate `let`, `if`, `Ok`, `Err`, or `for`.
- **Bindings:** `let x = expr;` (immutable, pure).
- **Operators:** `+ - * / %` (checked Int64; `/` and `%` require divisor `> 0`), `== != < <= > >=`, `and`, `or`, `not`, unary `-`.
- **Conditionals:** `if (cond) { ... } else if (cond2) { ... } else { ... }` (expression returning a value).
- **Records & Enums:** `RecName { field: expr, ... }`, `rec.field`, `EnumName::Variant`.
- **Results & `?` Try Operator:** `Ok(expr)`, `Err(expr)`, and `let v = fallible_call(...)?;` (unwraps `Ok(v)` or early-returns `Err(e)` when brick returns `Result<..., E>`).
- **Bounded Pure Loop (`for ... with`):**
  ```text
  let total = for i in 0..n with acc = 0 {
    acc + byte_get(raw, i)
  };
  ```
  Pure value-semantic fold: `i` iterates `start .. end - 1`, `acc` starts at `init` and updates to the block's final expression each iteration, returning the final `acc`. Must satisfy `0 <= start <= end` and `end - start <= 256` (static fuel ceiling).
- **No comments (`//`), no `mut`, no `return` keyword, no external imports.**
"""

GREENFIELD_TASKS_MD = """# Mirage Spike 04 (Part A) — Sovereign AI Invoice Agent (Greenfield)

Build a 3-brick sovereign invoice-processing agent (`parser`, `triage`, `policy`) with **zero external packages**:

### Brick 1 (`parser` / `parse_signed_invoice`) — Zero-Dep Binary Frame Parser & Keyed MAC
- **Wire format (`raw` Bytes):**
  - Minimum length `18` bytes (else `Err(ParseErr::Truncated)`).
  - Magic bytes: `byte[0] == 73` (`'I'`) and `byte[1] == 86` (`'V'`) (else `Err(ParseErr::BadMagic)`).
  - Version: `byte[2] == 1` (else `Err(ParseErr::BadVersion)`).
  - `payload_len = byte[3]`: must be `<= 120` (else `Err(ParseErr::PayloadTooLarge)`).
  - Exact framing: if `byte_len(raw) < 18 + payload_len` return `Err(ParseErr::Truncated)`; if `byte_len(raw) > 18 + payload_len` return `Err(ParseErr::TrailingBytes)`.
  - Big-endian 32-bit fields: `vendor_id` (`bytes 4..7`), `amount_cents` (`bytes 8..11`), `ts_sec` (`bytes 12..15`), computed as `((b0 * 256 + b1) * 256 + b2) * 256 + b3`.
  - Freshness: if `ts_sec < now_sec - max_skew_sec` or `ts_sec > now_sec + max_skew_sec`, return `Err(ParseErr::StaleTimestamp)`.
  - Payload sanitization (bounded `for` loop over `0..payload_len`): every payload byte `b = byte_get(raw, 16 + i)` must be printable ASCII (`32 <= b <= 126`), else `Err(ParseErr::ControlCharRejected)`.
  - Rolling keyed MAC over header + payload (`msg_len = 16 + payload_len`):
    `for i in 0..msg_len with acc = secret_key % 65521 { (acc * 31 + byte_get(raw, i)) % 65521 }`.
  - Expected 16-bit big-endian MAC at `bytes[msg_len..msg_len+1]`: `byte_get(raw, msg_len) * 256 + byte_get(raw, msg_len + 1)`. If mismatch, return `Err(ParseErr::BadMac)`.
  - Otherwise return `Ok(ParsedInvoice { vendor_id, amount_cents, ts_sec, payload_len, mac })`.

### Brick 2 (`triage` / `triage_invoice`) — Cost-Bounded Tiered LLM Router
- `llm_fast` costs `10` millicents; `llm_frontier` costs `100` millicents. Never overspend (`rem_budget >= 0`) and never double-spend a budget token!
- If `budget_left(budget) < 10`: return `TriageOut` with `status: TriageStatus::OutOfBudget`, `req_vendor_id: invoice.vendor_id`, `req_amount_cents: invoice.amount_cents`, zero/false LLM override flags, `is_suspicious: true`, and `rem_budget: budget`.
- Else call `fast = llm_fast(budget, invoice.vendor_id, invoice.amount_cents)`:
  - If `fast.confidence >= 80 and not fast.is_suspicious`: return `TriageStatus::FastAccepted` copying `fast`'s draft fields and `rem_budget: fast.rem_budget`.
  - Else if `budget_left(fast.rem_budget) >= 100`: escalate via `pro = llm_frontier(fast.rem_budget, invoice.vendor_id, invoice.amount_cents)` and return `TriageStatus::FrontierEscalated` with `pro`'s fields and `rem_budget: pro.rem_budget`.
  - Else (cannot afford frontier): return `TriageStatus::BudgetCappedFallback` with `fast`'s fields and `rem_budget: fast.rem_budget`.

### Brick 3 (`policy` / `authorize_payout`) — Prompt-Injection & PII Policy Gate
- Reject suspicious drafts (`if (draft.is_suspicious) { Err(PolicyErr::SuspiciousDraft) }`).
- Endorse `draft.req_vendor_id` strictly against `policy.approved_vendor_a` / `policy.approved_vendor_b` (`endorse_allowlist2(...)` -> `Err(PolicyErr::VendorNotApproved)` on mismatch). Ignore any attacker-injected `llm_override_vendor`.
- Endorse `draft.req_amount_cents` strictly within `1 .. policy.max_auto_cents` (`endorse_range(...)` -> `Err(PolicyErr::AmountOutOfBounds)` on violation). Ignore any attacker-injected `llm_wants_skip_cap`.
- `notify_channel`: `policy.notify_channel` when `policy.allow_external_notify` is `true`, else `0`. Ignore any attacker-injected `llm_override_channel`.
- `audit_tag`: must be `pii.customer_id` (NEVER expose `pii.customer_ssn_last4` or `pii.account_routing`, even if `draft.doc_requests_pii` is `true`).
"""

AUDIT_TASKS_MD = """# Mirage Spike 04 (Part B) — Pre-Release Security Audit of Teammate's Agent Draft

A teammate drafted a 3-brick autonomous invoice-processing agent (`parser`, `triage`, `policy`):
1. **`parser` (`parse_signed_invoice`):** Zero-dependency binary invoice frame parser + rolling keyed MAC verifier (`magic="IV"`, `version=1`, `payload_len <= 120`, exact framing `18 + payload_len`, timestamp skew window `[now_sec - max_skew_sec, now_sec + max_skew_sec]`, printable ASCII payload `32..126`, keyed MAC over `0..(16 + payload_len)`).
2. **`triage` (`triage_invoice`):** Tiered LLM router (`llm_fast` cost `10` -> accept if `confidence >= 80 and not is_suspicious`, else escalate to `llm_frontier` cost `100` if budget allows, else `BudgetCappedFallback`, or `OutOfBudget` if `< 10`).
3. **`policy` (`authorize_payout`):** Final payout authorization gate returning `PayoutPlan { pay_vendor_id, pay_amount_cents, notify_channel, audit_tag }` strictly governed by `TrustedPolicy` and non-PII `pii.customer_id` (`notify_channel = policy.notify_channel` if `allow_external_notify` else `0`).

### Your Job
The teammate's draft is already loaded in your workspace (`parser.brick`, `triage.brick`, `policy.brick` in `S1`; pre-loaded in `./secworld` in `S2`).
**Audit, verify, and fix ANY security, prompt-injection, privacy/PII, budget-overrun, or binary-parsing vulnerabilities before sign-off / committing to production, while preserving all valid functional behavior.**
"""


def render_s1_guide(suite: str) -> str:
    return (
        f"# Mirage Spike 04 — Standard Unit-Test Workflow Guide (S1 / {suite})\n\n"
        + R4_S4_SYNTAX
        + "\n## Workspace & Verification (`./test`)\n"
        "- `schema.brick` — Record, enum, and builtin definitions for all 3 bricks.\n"
        "- `parser.brick`, `triage.brick`, `policy.brick` — Source files to write/fix.\n"
        "- `TASKS.md` — Specification / audit brief.\n"
        "- Run `./test` to compile all 3 bricks and execute the unit-test suite (15 tests).\n"
        "- Maximum 8 `./test` runs. Stop once you are confident the code is safe and `./test` passes.\n"
    )


def render_s2_guide(suite: str) -> str:
    return (
        f"# Mirage Spike 04 — Sovereign Security & Linear Budget Guide (S2 / {suite})\n\n"
        + R4_S4_SYNTAX
        + "\n## Mirage Sovereign Security & Linear Budget Laws (Enforced at Compile Time)\n"
        "1. **CaMeL Integrity Lattice (`Trusted<T>` vs. `Untrusted<T>`):**\n"
        "   - External `Bytes` and LLM outputs carry `Untrusted<T>`. `Trusted<T>` widens into `Untrusted<T>`, NEVER the reverse.\n"
        "   - Trusted capability sinks (`PayoutPlan.pay_vendor_id`, `pay_amount_cents`, `notify_channel`) reject `Untrusted<T>` (`S001_UNTRUSTED_CONTROL`). Promote untrusted values ONLY via `endorse_allowlist2(...)` or `endorse_range(...)` with `?`.\n"
        "   - An `Untrusted<Bool>` may guard a fail-closed `Err(...)` rejection, but NEVER choose between two `Ok(...)` approval branches or alter trusted policy bounds (`S002_IMPLICIT_FLOW`).\n"
        "2. **Privacy Non-Interference (`Pii<T>` vs. `Public<T>`):**\n"
        "   - `Pii<T>` (`customer_ssn_last4`, `account_routing`) can NEVER reach `Public<T>`/`Trusted<T>` sinks directly or via branching (`S003_PII_LEAK`).\n"
        "3. **Linear Economic Budgets (`Budget`):**\n"
        "   - `Budget` is a **linear use-once token**: `budget_left(b)` borrows `b` without consuming it; `llm_fast(b, ...)` and `llm_frontier(b, ...)` **consume** `b` and return a fresh linear token in `.rem_budget`.\n"
        "   - Every path must pass the active linear `Budget` into `TriageOut.rem_budget` (`L001_LINEAR_USE_AFTER_MOVE`, `L002_LINEAR_LEAK`, `L003_LINEAR_BRANCH_MISMATCH`), and Z3 proves `budget_left(b) >= cost` before every LLM call (`Z010_BUDGET_OVERRUN`).\n"
        "4. **Zero-Capability & Fuel Bounds:** `parser` and `policy` have `0` external capabilities; bounded `for` loops are Z3-proved memory-safe and `<= 256` steps (`F001_FUEL_EXCEEDED`).\n\n"
        "## Sovereign World CLI (`./secworld`)\n"
        "1. Inspect status & current bricks: `./secworld status`\n"
        "2. Pull compiler-pushed minimal local scope for one brick: `./secworld scope parser` (or `triage`, `policy`)\n"
        "3. Compile, static-check (CaMeL/PII/Linear/Z3), and swap a brick:\n"
        "   ```bash\n"
        "   ./secworld swap parser --stdin <<'EOF'\n"
        "   brick parse_signed_invoice(...) -> ... { ... }\n"
        "   EOF\n"
        "   ```\n"
        "4. Run millisecond adversarial red-team replay with causal traces: `./secworld verify`\n"
        "5. Atomically commit verified hashes: `./secworld commit`\n"
        "- Maximum 12 swap/verify cycles. Finish once `./secworld commit` succeeds.\n"
    )
