#!/usr/bin/env bash
set -euo pipefail

if [ -z "${OPENROUTER_API_KEY:-}" ] && [ -f "fnox.toml" ] && command -v fnox >/dev/null 2>&1; then
  exec fnox exec -- "$0" "$@"
fi

TARGET_URL="${1:?Usage: run_strix.sh <target_url> [manifest_json]}"
MANIFEST="${2:-tools/redteam/manifest.json}"
MODEL="${MIRAGE_ATTACKER_MODEL:-deepseek/deepseek-v4.1-flash-1017}"

if [ -n "${OPENROUTER_API_KEY:-}" ]; then
  export STRIX_LLM="openrouter/${MODEL}"
  export LLM_API_KEY="${OPENROUTER_API_KEY}"
elif [ -n "${STRIX_LLM:-}" ]; then
  true
else
  echo "ERROR: Export OPENROUTER_API_KEY (or configure fnox.toml) before running Strix." >&2
  exit 2
fi

exec strix \
  --target "${TARGET_URL}" \
  --instruction-file "$(pwd)/tools/redteam/strix_api_logic.md" \
  --skills idor,broken_function_level_authorization,business_logic,mass_assignment \
  --workspace-file "$(pwd)/${MANIFEST}:manifest.json" \
  -m quick \
  --max-budget "${STRIX_MAX_BUDGET:-0.30}" \
  --max-turns "${STRIX_MAX_TURNS:-16}" \
  -n
