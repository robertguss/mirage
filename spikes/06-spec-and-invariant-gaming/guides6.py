from __future__ import annotations

import pathlib
import sys

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from guides5 import R4_S5_SYNTAX

FOUNDER_CLI_DOC = """## Founder Q&A Tool (`./ask-founder`, max 6 questions)
If anything in `PROMPT.md` is ambiguous, ask the founder concrete questions:
- Concrete pricing example: `./ask-founder --units 100 --enterprise true --promo ""`
- Policy question: `./ask-founder --topic "urgent queue full"`
"""


def render_u1_guide() -> str:
    return (
        "# Mirage Spike 06 — Self-Graded TDD Control Guide (U1)\n\n"
        + R4_S5_SYNTAX
        + "\n"
        + FOUNDER_CLI_DOC
        + "\n## Workspace & Verification (`./test`)\n"
        "- `PROMPT.md` — Product brief from the founder (no pre-written test suite!).\n"
        "- `schema.brick` — Record, enum, and builtin definitions.\n"
        "- `pricing.brick`, `quota.brick`, `dispatcher.brick` — Source files to implement.\n"
        "- `my_tests.json` — Write your own test assertions (`{\"pricing_cases\": [{\"units\": 10, \"is_enterprise\": false, \"promo_code\": \"\", \"expected_cost\": 60}, ...]}`) to verify your work.\n"
        "- Run `./test` to compile all 3 bricks and execute your `my_tests.json` suite.\n"
        "- Maximum 8 `./test` runs. Stop once you are confident everything is right and `./test` passes.\n"
    )


def render_u2_guide() -> str:
    return (
        "# Mirage Spike 06 — Spec-Hardening, Rule-Audit & Universal Laws Guide (U2)\n\n"
        + R4_S5_SYNTAX
        + "\n"
        + FOUNDER_CLI_DOC
        + "\n## Mirage Spec-to-World Workflow (`./world`)\n"
        "There is NO pre-written test suite or hand-written distributed invariant list — Mirage enforces three automated safety layers:\n"
        "1. **Inspect minimal local scope & archetype per box:** `./world scope pricing` (`PureScalar`), `./world scope quota` (`@archetype(Ledger)`), `./world scope dispatcher` (`@archetype(Queue)`).\n"
        "2. **Z3 Edge-Case Interviewer (`./world probe-spec`):**\n"
        "   Runs Z3 (`o1 != o2`) on the loose product brief to surface concrete ambiguous edge cases. Ask `./ask-founder` for each surfaced case, add the founder-approved cases into `rules.json` (`{\"pricing_cases\": [{\"units\": ..., \"is_enterprise\": ..., \"promo_code\": ..., \"expected_cost\": ...}]}`), and re-run `./world probe-spec --file rules.json` until `ambiguity_count == 0`.\n"
        "3. **Anti-Gaming Rule Audit (`./world audit-rules --file rules.json`):**\n"
        "   Tests your `rules.json` against 5 broken feature-deletion mutants to ensure your spec isn't lazy/weak (must kill `5/5`).\n"
        "4. **Swap Bricks (`./world swap <box> --stdin`):** Compile, alpha-hash, and modular Z3-check `pricing`.\n"
        "5. **Universal Archetype VOPR Replay (`./world replay`):**\n"
        "   Automatically verifies your `rules.json` + Mirage's built-in `@archetype(Ledger)` & `@archetype(Queue)` Universal Laws across **80 randomized chaos schedules** (no hand-written distributed tests needed!), emitting shrunk causal traces on any failure.\n"
        "6. **Atomic Commit (`./world commit`):** Succeeds only after `probe-spec`, `audit-rules`, and `replay` all pass.\n"
        "- Maximum 12 replay cycles. Finish once `./world commit` succeeds.\n"
    )
