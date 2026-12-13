#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

z3 --version
cargo build --locked -p mirage-cli
cargo test --locked --workspace
bash specs/lean/check.sh --z3
cargo kani -p mirage-ir --output-format terse
cargo kani -p mirage-world --output-format terse
bash specs/tla/check.sh --rust
python3 spikes/11-multitenant-rbac-gateway/test_spike11.py
