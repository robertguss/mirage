use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use std::collections::BTreeSet;

#[derive(Debug, Clone)]
pub struct TraceCheckReport {
    pub ok: bool,
    pub steps_checked: usize,
    pub violation: Option<String>,
}

fn extract_scar_set(entry: &JsonVal) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    if let Some(arr) = entry.get("scar_ids").and_then(|v| v.as_arr()) {
        for item in arr {
            if let Some(s) = item.as_str() {
                out.insert(s.to_string());
            }
        }
    }
    out
}

fn check_commit_step(
    step_idx: usize,
    prev: Option<&JsonVal>,
    cur: &JsonVal,
    cur_scars: &BTreeSet<String>,
    prev_active: &mut Option<JsonVal>,
) -> Option<String> {
    let Some(p) = prev else {
        return Some(format!(
            "step {step_idx} (COMMIT): commit without prior state"
        ));
    };
    let prev_fuzz = p
        .get("fuzz_passed")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);
    if !prev_fuzz {
        return Some(format!(
            "step {step_idx} (COMMIT): NoUnverifiedCommit violated (fuzz_passed was false)"
        ));
    }
    if p.get("candidate_hashes") != cur.get("active_hashes") {
        return Some(format!(
            "step {step_idx} (COMMIT): active_hashes did not flip to candidate_hashes"
        ));
    }
    if !extract_scar_set(p).is_subset(cur_scars) {
        return Some(format!(
            "step {step_idx} (COMMIT): NoScarViolatingCommit violated (scars drifted)"
        ));
    }
    *prev_active = p.get("active_hashes").cloned();
    None
}

fn check_rewind_step(
    step_idx: usize,
    cur: &JsonVal,
    prev_active: &Option<JsonVal>,
) -> Option<String> {
    if let Some(pa) = prev_active.as_ref()
        && cur.get("active_hashes") != Some(pa)
    {
        return Some(format!(
            "step {step_idx} (REWIND): active_hashes did not restore previous checkpoint"
        ));
    }
    if cur.get("candidate_hashes") != cur.get("active_hashes") {
        return Some(format!(
            "step {step_idx} (REWIND): candidate_hashes did not reset to rewound active_hashes"
        ));
    }
    if cur.get("fuzz_passed").and_then(|v| v.as_bool()) == Some(true) {
        return Some(format!(
            "step {step_idx} (REWIND): fuzz_passed must be cleared on rewind"
        ));
    }
    None
}

fn check_step(
    step_idx: usize,
    prev: Option<&JsonVal>,
    cur: &JsonVal,
    seen_scars: &mut BTreeSet<String>,
    prev_version: &mut i64,
    prev_active: &mut Option<JsonVal>,
) -> Option<String> {
    let op = cur.get("op").and_then(|v| v.as_str()).unwrap_or("");
    let ver = cur.get("version").and_then(|v| v.as_i64()).unwrap_or(0);
    if ver < *prev_version {
        return Some(format!(
            "step {step_idx} ({op}): VersionMonotonicity violated ({ver} < {})",
            *prev_version
        ));
    }
    let cur_scars = extract_scar_set(cur);
    if !seen_scars.is_subset(&cur_scars) {
        return Some(format!(
            "step {step_idx} ({op}): ScarMonotonicity violated (Sector 2 scar lost)"
        ));
    }
    if matches!(op, "ADMIT_SCAR" | "EXCISE")
        && cur.get("fuzz_passed").and_then(JsonVal::as_bool) != Some(false)
    {
        return Some(format!(
            "step {step_idx} ({op}): stale fuzz_passed was not cleared on Scar admission"
        ));
    }
    if op == "EXCISE" {
        let id = cur
            .get("details")
            .and_then(|d| d.get("scar_id"))
            .and_then(JsonVal::as_str)
            .unwrap_or("");
        if id.is_empty() || !cur_scars.contains(id) {
            return Some(format!("step {step_idx} (EXCISE): missing target Scar"));
        }
    }
    if op == "COMMIT"
        && let Some(err) = check_commit_step(step_idx, prev, cur, &cur_scars, prev_active)
    {
        return Some(err);
    }
    if op == "ROLLBACK_DRAFT" && cur.get("candidate_hashes") != cur.get("active_hashes") {
        return Some(format!(
            "step {step_idx} (ROLLBACK_DRAFT): candidate_hashes did not match active_hashes"
        ));
    }
    if op == "REWIND"
        && let Some(err) = check_rewind_step(step_idx, cur, prev_active)
    {
        return Some(err);
    }
    *seen_scars = cur_scars;
    *prev_version = ver;
    None
}

pub fn validate_lifecycle_wal(entries: &[JsonVal]) -> Result<TraceCheckReport, MirageError> {
    let mut seen_scars = BTreeSet::new();
    let mut prev_version = 0i64;
    let mut prev_active: Option<JsonVal> = None;
    for (idx, cur) in entries.iter().enumerate() {
        let prev = if idx > 0 {
            Some(&entries[idx - 1])
        } else {
            None
        };
        if let Some(v) = check_step(
            idx,
            prev,
            cur,
            &mut seen_scars,
            &mut prev_version,
            &mut prev_active,
        ) {
            return Ok(TraceCheckReport {
                ok: false,
                steps_checked: idx + 1,
                violation: Some(v),
            });
        }
    }
    Ok(TraceCheckReport {
        ok: true,
        steps_checked: entries.len(),
        violation: None,
    })
}
