# Mirage TigerStyle Engineering Discipline

Mirage adopts [TigerBeetle's TigerStyle](https://github.com/tigerbeetle/tigerbeetle/blob/main/docs/TIGER_STYLE.md) adapted to our zero-comment, AI-authored, formally verified engineering standard.

---

## 1. Priority Order

Design goals in strict priority order: **Safety → Performance → Agent & Human Experience**.

Simplicity is never a concession—it is the hardest revision that satisfies all three axes at once.

---

## 2. Safety & Structural Laws

- **Simple, explicit control flow; no unbounded recursion:** Every loop, queue, parser depth, AST size, and solver step carries a fixed, explicit upper bound.
- **Hard 70-line limit per function:** Push `if`/`match` control flow up into coordinators and keep leaf helpers small and pure.
- **Paired positive & negative assertions:** Assert preconditions, postconditions, and invariants on every load-bearing boundary (aim for ≥2 assertions per function where meaningful). Split compound assertions (`assert a; assert b`) and assert both the valid positive space and invalid negative space.
- **Handle every error explicitly:** Never swallow errors, ignore return values, or rely on silent library defaults.
- **Shrink variable scope & avoid aliases:** Declare bindings at the smallest scope right before use (minimizing POCPOU / TOCTOU gaps).
- **Big-endian naming with units last:** Use `snake_case`, descriptive nouns, and put units/qualifiers last in descending significance (`latency_ms_max`, `node_count_max`, `tokens_used_total`).
- **Strict zero-comment code policy:** Rationale, design invariants, and methodology belong in Markdown docs (`docs/`), commit messages, formal contracts, and executable assertions—never inline source code comments.

---

## 3. How TigerStyle Shapes Mirage *the Language*

TigerStyle is not only how we write Mirage's toolchain—its core laws become first-class language guarantees inside Mirage itself:
- *"Put a limit on everything"* → Static fuel bounds and linear economic/token budgets (`Cow 16`).
- *"No unbounded recursion"* → Bounded, total Pure Kernel so Z3 verification and cost bounds stay decidable (`Cow 0A`).
- *"Assert positive and negative space"* → Z3 preconditions, postconditions, and permanent Counterexample Scars (`Cow 9`).
- *"Separate control plane and data plane"* → Compile-time `TrustedControl` vs. `UntrustedData` CaMeL separation (`Cow 14`).
- *"Run at your own pace rather than reacting wildly to external events"* → Pure event-logged World Boxes decoupled from ambient OS/network interrupts (`Cow 0B`).
