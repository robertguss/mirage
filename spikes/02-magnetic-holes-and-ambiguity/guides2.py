from __future__ import annotations

from world_lib import Spike2Task

R4_SYNTAX_CORE = """## R4-E2 Language Rules (Strict Pure Kernel)
- Pure expression language with **64-bit signed integers (`Int`)**, booleans (`Bool`), records, enums, and `Result<OkTy, ErrTy>`.
- **Zero mutation, zero loops, zero comments** (comments cause a parse error).
- **Bindings:** `let x = expr;` inside any `{ ... }` block (no type annotation needed on `let`). Every block ends with a final tail expression without a trailing semicolon.
- **Conditionals:** `if (cond) { then_expr } else { else_expr }` (or `else if (...) { ... } else { ... }`). Both branches are required and must return the same type.
- **Operators:** `+ - * / %` (`/` and `%` require strictly positive divisor `> 0`, proved by Z3; all arithmetic must be Int64 overflow-free, proved by Z3), `== != < <= > >=`, `and`, `or`, `not`.
- **Records:** construct with `RecordName { field1: val1, field2: val2 }` (all fields required); access with `val.field`.
- **Enums:** `EnumName::Variant`.
- **Results:** `Ok(val)` or `Err(val)`.
- **Library Brick Calls:** `brick_name(arg1, arg2, ...)`.
"""


def render_f1_guide() -> str:
    return (
        "# Mirage Spike 02 — Whole-File Authoring Guide (F1)\n\n"
        + R4_SYNTAX_CORE
        + "\n## Brick Header Format\n"
        "Each task file (`task1.brick`, `task2.brick`, `task3.brick`) must contain one brick:\n"
        "```text\n"
        "brick brick_name(p1: Type1, p2: Type2) -> Result<OkTy, ErrTy> {\n"
        "  let a = helper(p1.field);\n"
        "  if (a > 0) {\n"
        "    Ok(OutRec { x: a })\n"
        "  } else {\n"
        "    Err(MyErr::BadInput)\n"
        "  }\n"
        "}\n"
        "```\n\n"
        "## Workspace Files & Workflow\n"
        "- `schema.brick` — All record and enum definitions in the world.\n"
        "- `lib.brick` — All verified library bricks you may call.\n"
        "- `TASKS.md` — Task specifications and exact brick signatures.\n"
        "- Validate each file with: `./check <task_id> <task_id>.brick`.\n"
        "- Do not leave `?holes` in files (they are forbidden in file mode). Maximum 8 check attempts per task.\n"
    )


def render_f3_guide() -> str:
    return (
        "# Mirage Spike 02 — Magnetic Typed-Hole Workbench Guide (F3)\n\n"
        + R4_SYNTAX_CORE
        + "\n## Post-File Workbench Protocol (`./wb`)\n"
        "There are **no** `schema.brick`, `lib.brick`, or `.brick` source files in this workspace. "
        "Instead, you author directly inside the compiler's live typed Merkle graph via `./wb`:\n\n"
        "1. **Open a task:** `./wb open task1`\n"
        "   Returns the brick signature, current skeleton (`?0`), open hole scope, and the **exact local typed world** "
        "(reachable records, enums, and verified library bricks for this task).\n"
        "2. **Fill a hole:** pass an `R4-E2` expression/block body (NO `brick ...` header!) via stdin or inline:\n"
        "   ```bash\n"
        "   ./wb fill task1 ?0 --stdin <<'EOF'\n"
        "   if (acct.is_frozen) {\n"
        "     Err(ClearErr::AccountFrozen)\n"
        "   } else {\n"
        "     ?next\n"
        "   }\n"
        "   EOF\n"
        "   ```\n"
        "   - You may build **incrementally** using fresh `?hole_names` (e.g., `?step2`, `?fee_calc`) OR submit the entire body in one fill.\n"
        "   - **Partial Acceptance:** If your submission has a typo, wrong field, missing record field, type error, or a Z3 invariant violation on one branch, "
        "the workbench **commits your valid outer skeleton and passing branches** and replaces ONLY the failing sub-expression with a fresh typed hole "
        "(`?fix_N` or `?z3_N`) along with exact scope, did-you-mean hints, derivation trace, or concrete Z3 counterexample. "
        "You only need to fill that tiny hole—never rewrite the whole brick!\n"
        "   - **Batch-fill multiple holes atomically:** `./wb fill <task_id> --batch --stdin <<'EOF'` with a JSON object `{\"?fix_1\": \"expr1\", \"?fix_2\": \"expr2\"}` fills multiple holes in one atomic compiler transaction.\n"
        "   - When 0 holes remain and Z3 proves all safety and contract obligations, the brick **auto-seals** (`\"status\": \"SEALED\"`).\n"
        "3. **Inspect anytime:** `./wb inspect <task_id>` (or `./wb inspect <task_id> ?hole_id`).\n"
        "4. **Seal check:** `./wb seal <task_id>` (idempotent confirmation if already sealed).\n"
        "- Maximum 10 `./wb fill` calls per task. Complete all tasks in `TASKS.md`.\n"
    )


def render_tasks_md(tasks: dict[str, Spike2Task]) -> str:
    parts = [
        "# Mirage Spike 02 — Multi-Brick Authoring Tasks\n",
        "Complete all three bricks (`task1`, `task2`, `task3`). Reuse the provided verified library bricks where specified.\n",
    ]
    for tid in ("task1", "task2", "task3"):
        parts.append(tasks[tid].prompt_md)
    return "\n".join(parts)
