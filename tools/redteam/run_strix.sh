#!/usr/bin/env bash
set -euo pipefail

TARGET_URL="${1:?Usage: run_strix.sh <target_url> [manifest_json]}"
MANIFEST="${2:-tools/redteam/manifest.json}"
MODEL="${MIRAGE_ATTACKER_MODEL:-deepseek/deepseek-v4.1-flash-1017}"

if [ -n "${OPENROUTER_API_KEY:-}" ]; then
  export STRIX_LLM="openrouter/${MODEL}"
  export LLM_API_KEY="${OPENROUTER_API_KEY}"
elif [ -n "${STRIX_LLM:-}" ]; then
  true
else
  echo "ERROR: Export OPENROUTER_API_KEY (or set STRIX_LLM + LLM_API_KEY) before running Strix." >&2
  echo "Note: Strix root prompt is ~70k tokens (278 KB), so cloud OpenRouter (e.g. deepseek/deepseek-v4.1-flash-1017) is required over local 27B Ollama." >&2
  exit 2
fi

exec strix \
  --target "${TARGET_URL}" \
  --instruction-file tools/redteam/strix_api_logic.md \
  --skills idor,broken_function_level_authorization,business_logic,mass_assignment \
  --workspace-file "${MANIFEST}:manifest.json" \
  -m quick \
  --max-budget 0.50 \
  --max-turns 25 \
  -n
