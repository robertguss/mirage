#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SPEC_DIR="${ROOT_DIR}/specs/tla"
CACHE_DIR="${ROOT_DIR}/.cache/tla"
EXPECTED_SHA="936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"
TLA_URL="https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar"

JAR_PATH="${TLA2TOOLS_JAR:-${CACHE_DIR}/tla2tools.jar}"
if [[ ! -f "${JAR_PATH}" ]]; then
    mkdir -p "${CACHE_DIR}"
    if [[ -f "${ROOT_DIR}/../mo/build/models/tla2tools.jar" ]]; then
        cp "${ROOT_DIR}/../mo/build/models/tla2tools.jar" "${JAR_PATH}"
    else
        curl -fsSL "${TLA_URL}" -o "${JAR_PATH}"
    fi
fi

ACTUAL_SHA="$(shasum -a 256 "${JAR_PATH}" | awk '{print $1}')"
if [[ "${ACTUAL_SHA}" != "${EXPECTED_SHA}" ]]; then
    echo "ERROR: tla2tools.jar SHA-256 mismatch: got ${ACTUAL_SHA}, expected ${EXPECTED_SHA}" >&2
    exit 1
fi

LOG_DIR="${CACHE_DIR}/logs"
META_DIR="${CACHE_DIR}/states"
mkdir -p "${LOG_DIR}" "${META_DIR}"

run_tlc() {
    local cfg="$1"
    local log_file="$2"
    local workers="$3"
    rm -rf "${META_DIR:?}/"*
    local module=OrganismLifecycle
    if [[ "$cfg" == Recovery* ]]; then module=Recovery; fi
    if [[ "$cfg" == Crash* ]]; then module=CrashConsistency; fi
    if [[ "$cfg" == Admission* ]]; then module=Admission; fi
    java -XX:+UseParallelGC -cp "${JAR_PATH}" tlc2.TLC \
        -workers "${workers}" \
        -deadlock \
        -metadir "${META_DIR}" \
        -config "${SPEC_DIR}/${cfg}" \
        "${SPEC_DIR}/${module}.tla" > "${log_file}" 2>&1
}

run_positive() {
    local cfg="$1"
    local log_file="${LOG_DIR}/${cfg%.cfg}.log"
    echo "==> [PASS] ${cfg}"
    if ! run_tlc "${cfg}" "${log_file}" auto; then
        cat "${log_file}" >&2
        exit 1
    fi
    grep -E "states generated|distinct states found|Finished in" "${log_file}" || true
}

run_positive "OrganismLifecycle.cfg"
run_positive "OrganismTransitiveExcise.cfg"
run_positive "OrganismProgress.cfg"
run_positive "RecoveryNone.cfg"
run_positive "CrashNone.cfg"
run_positive "AdmissionNone.cfg"

run_negative() {
    local cfg="$1"
    local expected_inv="$2"
    local log_file="${LOG_DIR}/${cfg%.cfg}.log"
    echo "==> [NEG ] ${cfg} (must violate ${expected_inv})"
    if run_tlc "${cfg}" "${log_file}" 1; then
        echo "ERROR: ${cfg} unexpectedly PASSED (expected violation of ${expected_inv})" >&2
        exit 1
    fi
    if ! grep -q "Error: Invariant ${expected_inv} is violated." "${log_file}"; then
        echo "ERROR: ${cfg} failed for wrong reason (expected Invariant ${expected_inv} is violated)" >&2
        cat "${log_file}" >&2
        exit 1
    fi
    grep -E "Error: Invariant|distinct states found|Finished in" "${log_file}" || true
}

run_negative "OrganismBadStaleScarFuzz.cfg" "NoScarViolatingCommit"
run_negative "OrganismBadUncommittedScar.cfg" "NoUncommittedScarLeak"
run_negative "OrganismBadToxicScar.cfg" "ZeroAutoimmunity"
run_negative "OrganismBadRewindUnrevoke.cfg" "RevocationMonotonicity"
run_negative "OrganismBadRewindBudget.cfg" "BudgetNonInflation"
run_negative "OrganismBadScarRollback.cfg" "ScarMonotonicity"
run_negative "OrganismBadExciseIndependent.cfg" "ExcisePreservesIndependent"
run_negative "OrganismBadExciseDependent.cfg" "ExciseRemovesCausalCone"

run_negative "RecoveryStale.cfg" "LiveAgreement"
run_negative "RecoveryOverwrite.cfg" "CheckpointRestored"

run_negative "CrashEarlyClear.cfg" "CheckpointAtomic"
run_negative "CrashLostPrevious.cfg" "CheckpointAtomic"
run_negative "CrashSkipTruncate.cfg" "LogMatchesCheckpoint"
run_negative "CrashEarlyAck.cfg" "AcknowledgedSurvives"
run_negative "AdmissionForget.cfg" "LessonPrecedesRemoval"
run_negative "AdmissionStale.cfg" "ApprovalCleared"
run_negative "AdmissionDuplicate.cfg" "SingleAppend"

if [[ "${1:-}" == "--rust" ]]; then
    cd "${ROOT_DIR}"
    cargo test --locked -p mirage-world checkpoint::tests
    export TLA2TOOLS_JAR="${JAR_PATH}"
    python3 specs/tla/validate_trace.py --self-test
    MIRAGE_TLC_VALIDATOR="${SPEC_DIR}/validate_trace.py" cargo test --locked -p mirage-cli \
        --test verification_regressions -- --nocapture rewind_restores_code excision_rule bound_inputs_complete
fi

echo "==> ALL TLA+ CHECKS PASSED (6 positive + 17 negative controls)"
