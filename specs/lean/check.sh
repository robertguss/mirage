#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "[lean] building MirageCore proofs + mirage-lean-oracle..."
lake build
echo "[lean] checking module coverage and theorem dependencies..."
{
  cat Audit.lean
  while IFS= read -r source; do
    module="${source%.lean}"
    printf 'run_cmd do unless ((← Lean.getEnv).getModuleIdx? `%s).isSome do throwError "Missing module %s"\n' "${module//\//.}" "$module"
  done < <(find MirageCore -name '*.lean' | sort)
} | lake env lean --stdin
python3 diff_fuzz.py "$@"
