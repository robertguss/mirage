#!/usr/bin/env bash
set -euo pipefail

TARGET_URL="${1:?Usage: run_shannon.sh <target_url> <repo_dir> [output_dir]}"
REPO_DIR="${2:?Usage: run_shannon.sh <target_url> <repo_dir> [output_dir]}"
OUT_DIR="${3:-/tmp/mirage-shannon-out}"

if [ -z "${OPENROUTER_API_KEY:-}" ]; then
  echo "ERROR: OPENROUTER_API_KEY must be exported to run external Shannon (AGPL-3.0 clean-room CLI)." >&2
  exit 2
fi

mkdir -p "${OUT_DIR}"
exec npx --yes @keygraph/shannon@latest start \
  --url "${TARGET_URL}" \
  --repo "${REPO_DIR}" \
  --output "${OUT_DIR}" \
  --follow
