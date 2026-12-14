use crate::commands::select_entry_brick;
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_ir::project::project_brick_r4;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::cas::WorldStore;
use mirage_world::history_diff::{
    ExploreSpec, SlotOverride, diff_histories_explore_with_overrides, diff_histories_wal,
};
use mirage_world::impact::{ImpactManifest, Z3CheckOutcome, evaluate_impact_manifest};
use mirage_world::obligation::{
    ObligationRecord, ObligationStatus, evaluate_obligations, review_provisional_obligations,
};
use mirage_world::obligation_migrate::FieldFill;
use mirage_z3::verify::verify_brick_z3;
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

pub fn cmd_world_obligate_add(dir: &Path, raw_json: &str) -> Result<JsonVal, MirageError> {
    cmd_world_obligate_add_with_auth(dir, raw_json, None)
}

pub fn cmd_world_obligate_add_with_auth(
    dir: &Path,
    raw_json: &str,
    owner_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let parsed = parse_json(raw_json)?;
    let record = ObligationRecord::from_json(&parsed)?;
    let store = WorldStore::open(dir);
    let (saved, total) = store.upsert_obligation_with_auth(record, owner_token)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("obligation", saved.to_json()),
        ("obligations_count", JsonVal::Int(total as i64)),
    ]))
}

pub fn cmd_world_obligate_list(
    dir: &Path,
    status_filter: Option<&str>,
    slot_filter: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let want_status = match status_filter {
        Some(s) => Some(ObligationStatus::parse(s)?),
        None => None,
    };
    let store = WorldStore::open(dir);
    let records = store.load_obligations()?;
    let filtered: Vec<JsonVal> = records
        .iter()
        .filter(|r| want_status.is_none_or(|st| r.status == st))
        .filter(|r| r.scope.matches_filter(slot_filter, None))
        .map(ObligationRecord::to_json)
        .collect();
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("count", JsonVal::Int(filtered.len() as i64)),
        ("obligations", JsonVal::Arr(filtered)),
    ]))
}

pub fn cmd_world_obligate_status(
    dir: &Path,
    id: &str,
    status_raw: &str,
    rationale: &str,
    superseded_by: Option<&str>,
) -> Result<JsonVal, MirageError> {
    cmd_world_obligate_status_with_auth(dir, id, status_raw, rationale, superseded_by, None)
}

pub fn cmd_world_obligate_status_with_auth(
    dir: &Path,
    id: &str,
    status_raw: &str,
    rationale: &str,
    superseded_by: Option<&str>,
    owner_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let status = ObligationStatus::parse(status_raw)?;
    let store = WorldStore::open(dir);
    let updated = store.update_obligation_status_with_auth(
        id,
        status,
        rationale,
        superseded_by.map(String::from),
        owner_token,
    )?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("obligation", updated.to_json()),
    ]))
}

pub fn cmd_world_obligate_lock_owner(
    dir: &Path,
    new_token: &str,
    current_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.lock_owner(new_token, current_token)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("owner_locked", JsonVal::Bool(m.owner_token_hash.is_some())),
        (
            "owner_token_hash",
            m.owner_token_hash
                .map(JsonVal::Str)
                .unwrap_or(JsonVal::Null),
        ),
    ]))
}

pub fn cmd_world_obligate_review(
    dir: &Path,
    slot_filter: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let all_bricks = store.load_bricks_map(&m.candidate_hashes)?;
    let mut slot_bricks = BTreeMap::new();
    for (slot_id, hash) in &m.candidate_hashes {
        slot_bricks.insert(slot_id.clone(), store.load_brick(hash)?);
    }
    let records = store.load_obligations()?;
    Ok(review_provisional_obligations(
        &records,
        slot_filter,
        m.owner_token_hash.is_some(),
        &slot_bricks,
        &all_bricks,
        &schema,
    ))
}

pub fn cmd_world_obligate_approve(
    dir: &Path,
    ids: Option<&[String]>,
    rationale: &str,
    owner_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let (approved_ids, remaining_provisional, authorized_count) =
        store.approve_provisional_obligations(ids, rationale, owner_token)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("approved_count", JsonVal::Int(approved_ids.len() as i64)),
        (
            "approved_ids",
            JsonVal::Arr(approved_ids.into_iter().map(JsonVal::Str).collect()),
        ),
        (
            "remaining_provisional_count",
            JsonVal::Int(remaining_provisional as i64),
        ),
        ("authorized_count", JsonVal::Int(authorized_count as i64)),
    ]))
}

pub fn cmd_world_obligate_verify(
    dir: &Path,
    slot_filter: Option<&str>,
    tag_filter: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let all_bricks = store.load_bricks_map(&m.candidate_hashes)?;
    let mut slot_bricks = BTreeMap::new();
    for (slot_id, hash) in &m.candidate_hashes {
        slot_bricks.insert(slot_id.clone(), store.load_brick(hash)?);
    }
    let records = store.load_obligations()?;
    let report = evaluate_obligations(
        &records,
        slot_filter,
        tag_filter,
        &slot_bricks,
        &all_bricks,
        &schema,
    );
    Ok(report.to_json())
}

pub fn cmd_world_obligate_migrate(
    dir: &Path,
    raw_fills: &[String],
    dry_run: bool,
) -> Result<JsonVal, MirageError> {
    let mut fills = Vec::with_capacity(raw_fills.len());
    for raw in raw_fills {
        fills.push(FieldFill::parse(raw)?);
    }
    let store = WorldStore::open(dir);
    let (summary, verify) = store.migrate_obligations(&fills, dry_run)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("dry_run", JsonVal::Bool(dry_run)),
        (
            "migrated_count",
            JsonVal::Int(summary.migrated_ids.len() as i64),
        ),
        (
            "migrated_ids",
            JsonVal::Arr(summary.migrated_ids.into_iter().map(JsonVal::Str).collect()),
        ),
        (
            "unchanged_ids",
            JsonVal::Arr(
                summary
                    .unchanged_ids
                    .into_iter()
                    .map(JsonVal::Str)
                    .collect(),
            ),
        ),
        (
            "skipped_superseded",
            JsonVal::Int(summary.skipped_superseded as i64),
        ),
        ("verify_ok", JsonVal::Bool(verify.ok)),
        ("verify", verify.to_json()),
    ]))
}

fn compile_slot_override(
    store: &WorldStore,
    slot_id: &str,
    src: &str,
) -> Result<SlotOverride, MirageError> {
    let m = store.load_manifest()?;
    let old_hash = m
        .candidate_hashes
        .get(slot_id)
        .ok_or_else(|| MirageError::new("W007_UNKNOWN_BOX", format!("Unknown box '{slot_id}'")))?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let old_entry = store.load_brick(old_hash)?;
    let mut peers = store.load_bricks_map(&m.candidate_hashes)?;
    peers.remove(&old_entry.name);
    let checked = check_source(
        src,
        Some(&schema),
        Some(&peers),
        &CheckOptions { allow_holes: false },
    )?;
    let entry = select_entry_brick(&checked, slot_id)?.clone();
    Ok(SlotOverride {
        slot_id: slot_id.to_string(),
        entry,
        helpers: checked.bricks,
    })
}

pub fn cmd_world_diff_histories(
    dir: &Path,
    spec_json: Option<&str>,
    slot_filter: Option<&str>,
    visible_paths: &[String],
) -> Result<JsonVal, MirageError> {
    cmd_world_diff_histories_with_alts(dir, spec_json, slot_filter, visible_paths, None, None)
}

pub fn cmd_world_diff_histories_with_alts(
    dir: &Path,
    spec_json: Option<&str>,
    slot_filter: Option<&str>,
    visible_paths: &[String],
    alt_a_src: Option<&str>,
    alt_b_src: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let has_alts = alt_a_src.is_some() || alt_b_src.is_some();
    if has_alts && spec_json.is_none() {
        return Err(MirageError::new(
            "W017_HISTORY_DIFF",
            "--alt-a / --alt-b require --spec <explore.json>",
        ));
    }
    let report = match spec_json {
        Some(raw) => {
            let spec = ExploreSpec::from_json(&parse_json(raw)?)?;
            let (ov_a, ov_b) = if has_alts {
                let slot = slot_filter.ok_or_else(|| {
                    MirageError::new(
                        "W017_HISTORY_DIFF",
                        "--alt-a / --alt-b require --slot <box>",
                    )
                })?;
                let store = WorldStore::open(dir);
                let a = alt_a_src
                    .map(|s| compile_slot_override(&store, slot, s))
                    .transpose()?;
                let b = alt_b_src
                    .map(|s| compile_slot_override(&store, slot, s))
                    .transpose()?;
                (a, b)
            } else {
                (None, None)
            };
            diff_histories_explore_with_overrides(dir, &spec, slot_filter, ov_a, ov_b)?
        }
        None => diff_histories_wal(dir, slot_filter, visible_paths)?,
    };
    Ok(report.to_json())
}

pub fn cmd_world_impact(
    dir: &Path,
    manifest_path: Option<&Path>,
    record_hashes: bool,
    run_z3: bool,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let path: PathBuf = match manifest_path {
        Some(p) => p.to_path_buf(),
        None => store.dir().join("impact.json"),
    };
    let raw = fs::read_to_string(&path).map_err(|e| {
        MirageError::new(
            "W018_IMPACT",
            format!("Failed reading impact manifest '{}': {e}", path.display()),
        )
    })?;
    let mut manifest = ImpactManifest::from_json(&parse_json(&raw)?)?;
    let all_bricks = store.load_bricks_map(&m.candidate_hashes)?;
    let mut slot_bricks = BTreeMap::new();
    for (slot_id, hash) in &m.candidate_hashes {
        slot_bricks.insert(slot_id.clone(), store.load_brick(hash)?);
    }
    let target_brick = slot_bricks.get(&manifest.slot).ok_or_else(|| {
        MirageError::new(
            "W007_UNKNOWN_BOX",
            format!("Unknown box '{}'", manifest.slot),
        )
    })?;
    let z3 = if run_z3 {
        let rep = verify_brick_z3(target_brick, &schema, &all_bricks, None)?;
        Z3CheckOutcome {
            checked: true,
            ok: rep.ok,
            report: rep.to_json(),
        }
    } else {
        Z3CheckOutcome {
            checked: false,
            ok: true,
            report: JsonVal::Null,
        }
    };
    let records = store.load_obligations()?;
    let ob_report = evaluate_obligations(
        &records,
        Some(&manifest.slot),
        None,
        &slot_bricks,
        &all_bricks,
        &schema,
    );
    let report = evaluate_impact_manifest(
        &mut manifest,
        &path,
        dir,
        record_hashes,
        z3,
        ob_report,
        m.owner_token_hash.is_some(),
    )?;
    Ok(report.to_json())
}

pub fn cmd_world_schema(dir: &Path, schema_src: &str) -> Result<JsonVal, MirageError> {
    let checked = check_source(schema_src, None, None, &CheckOptions { allow_holes: false })?;
    if !checked.bricks.is_empty() {
        return Err(MirageError::new(
            "W019_SCHEMA",
            "Schema update must contain only enum/record declarations, not bricks",
        ));
    }
    let store = WorldStore::open(dir);
    let (m, new_hash) = store.stage_schema(&checked.schema)?;
    let all_bricks = store.load_bricks_map(&m.candidate_hashes)?;
    let mut needs_reswap = Vec::new();
    for (slot_id, bhash) in &m.candidate_hashes {
        let brick = store.load_brick(bhash)?;
        let proj = project_brick_r4(&brick);
        let mut peers = all_bricks.clone();
        peers.remove(&brick.name);
        if check_source(
            &proj,
            Some(&checked.schema),
            Some(&peers),
            &CheckOptions { allow_holes: false },
        )
        .is_err()
        {
            needs_reswap.push(JsonVal::Str(slot_id.clone()));
        }
    }
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("active_schema_hash", JsonVal::Str(m.schema_hash)),
        ("candidate_schema_hash", JsonVal::Str(new_hash)),
        ("slots_needing_reswap", JsonVal::Arr(needs_reswap)),
    ]))
}
