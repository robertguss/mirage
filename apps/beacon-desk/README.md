# Beacon Desk (`apps/beacon-desk/`)

Phase 7 polyglot dogfood application exercising Mirage's Layer-1 membranes (`Untrusted<T>`/`Trusted<T>` CaMeL taint, `Pii<T>` non-interference, linear `Budget` + Z3 `spend_limit`), owner-locked Scoped Obligations (`review`/`approve`), and signature-bound `spec-probe`.

## Quick Start

```bash
cargo build --bin mirage --locked
python3 apps/beacon-desk/init_world.py
python3 apps/beacon-desk/server.py --port 8091
```
