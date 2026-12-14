use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_ir::hash::compute_schema_hash;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::project::{project_brick_r4, project_brick_signature_r4};
use mirage_ir::types::{Schema, Ty};
use mirage_lang::checker::{CheckOptions, CheckedModule, check_source};
use mirage_world::cas::{WorldManifest, WorldStore, sorted_scar_ids};
use mirage_world::eval::{
    Value, eval_brick, eval_brick_ensures, eval_brick_requires, eval_brick_with_checked_calls,
};
use mirage_world::fuzz::{
    FuzzReport, SplitMix64, TraceRunOutcome, TraceStep, gen_random_value_for_ty,
    run_vopr_fuzz_with_state,
};
use mirage_world::obligation::{
    ObligationReport, ObligationStatus, authorized_obligations_digest, evaluate_obligations,
};
use mirage_world::reality::{clone_world, diff_reality_wal, trace_brick_branches};
use mirage_world::spec_signature::emit_brick_spec_signature;
use mirage_world::trajectory::{Trajectory, replay_trajectory, scar_needs_stateful_replay};
use mirage_z3::frame_proof::{FrameProofReport, prove_frame_equivalence_z3};
use mirage_z3::loose_spec::{apply_signature, merge_loose_specs, probe_loose_spec};
use mirage_z3::rule_audit::audit_brick_rules;
use mirage_z3::verify::verify_brick_z3;
use mirage_z3::why_not::analyze_why_not_z3;
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

pub fn cmd_check(
    src: &str,
    run_z3: bool,
    audit_rules: bool,
    allow_holes: bool,
) -> Result<JsonVal, MirageError> {
    let checked = check_source(src, None, None, &CheckOptions { allow_holes })?;
    let mut brick_reports = Vec::new();
    let mut all_ok = true;
    for brick in checked.bricks.values() {
        let mut entry = BTreeMap::new();
        entry.insert("brick".to_string(), brick.summary_json());
        if run_z3 {
            let zrep = verify_brick_z3(brick, &checked.schema, &checked.bricks, None)?;
            if !zrep.ok {
                all_ok = false;
            }
            entry.insert("z3".to_string(), zrep.to_json());
        }
        if audit_rules {
            let arep = audit_brick_rules(brick, &checked.schema, &checked.bricks)?;
            entry.insert("rule_audit".to_string(), arep.to_json());
        }
        brick_reports.push(JsonVal::Obj(entry));
    }
    let holes_json: Vec<JsonVal> = checked
        .holes
        .iter()
        .map(|h| {
            JsonVal::obj(vec![
                ("name", JsonVal::Str(h.name.clone())),
                ("expected_ty", JsonVal::Str(h.expected_ty.canonical_str())),
            ])
        })
        .collect();
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(all_ok)),
        (
            "schema_hash",
            JsonVal::Str(compute_schema_hash(&checked.schema)),
        ),
        ("bricks", JsonVal::Arr(brick_reports)),
        ("holes", JsonVal::Arr(holes_json)),
    ]))
}

pub fn cmd_eval(src: &str, brick_name: &str, args_json: &str) -> Result<JsonVal, MirageError> {
    let checked = check_source(src, None, None, &CheckOptions { allow_holes: false })?;
    let brick = checked.bricks.get(brick_name).ok_or_else(|| {
        MirageError::new(
            "E011_UNKNOWN_BRICK",
            format!("Brick '{brick_name}' not found"),
        )
    })?;
    let parsed = parse_json(args_json)?;
    let arr = parsed
        .as_arr()
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "eval args must be a JSON array"))?;
    if arr.len() != brick.param_types.len() {
        return Err(MirageError::new(
            "T011_ARITY",
            format!(
                "Expected {} args, got {}",
                brick.param_types.len(),
                arr.len()
            ),
        ));
    }
    let mut vals = Vec::with_capacity(arr.len());
    for (jv, ty) in arr.iter().zip(brick.param_types.iter()) {
        vals.push(Value::from_json(jv, ty, &checked.schema)?);
    }
    let out = eval_brick(brick, vals, &checked.bricks)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("brick", JsonVal::Str(brick.name.clone())),
        ("merkle_hash", JsonVal::Str(brick.merkle_hash.clone())),
        ("result", out.to_json()),
    ]))
}

pub fn cmd_spec_probe(spec_a_raw: &str, spec_b_raw: Option<&str>) -> Result<JsonVal, MirageError> {
    cmd_spec_probe_with_signature(spec_a_raw, spec_b_raw, None)
}

pub fn cmd_spec_probe_with_signature(
    spec_a_raw: &str,
    spec_b_raw: Option<&str>,
    sig_raw: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let mut spec_a = parse_json(spec_a_raw)?;
    let sig = sig_raw.map(parse_json).transpose()?;
    if let Some(s) = &sig {
        spec_a = apply_signature(&spec_a, s)?;
    }
    let merged = match spec_b_raw {
        Some(raw_b) => {
            let mut spec_b = parse_json(raw_b)?;
            if let Some(s) = &sig {
                spec_b = apply_signature(&spec_b, s)?;
            }
            merge_loose_specs(&spec_a, &spec_b)?
        }
        None => spec_a,
    };
    let rep = probe_loose_spec(&merged, 8)?;
    Ok(rep.to_json())
}

pub fn cmd_spec_probe_signature(dir: &Path, box_id: &str) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let hash = m
        .candidate_hashes
        .get(box_id)
        .ok_or_else(|| MirageError::new("W007_UNKNOWN_BOX", format!("Unknown box '{box_id}'")))?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let brick = store.load_brick(hash)?;
    Ok(emit_brick_spec_signature(box_id, &brick, &schema))
}

fn register_box_bricks(
    store: &WorldStore,
    box_id: &str,
    checked: &CheckedModule,
    active_hashes: &mut BTreeMap<String, String>,
    cells: &mut BTreeMap<String, Vec<String>>,
) -> Result<(), MirageError> {
    for b in checked.bricks.values() {
        store.put_brick(b)?;
    }
    if checked.brick_order.len() > 1 {
        let mut slot_ids = Vec::with_capacity(checked.brick_order.len());
        for bname in &checked.brick_order {
            let b = &checked.bricks[bname];
            let slot_id = if bname.contains('.') || bname == box_id {
                bname.clone()
            } else {
                format!("{box_id}.{bname}")
            };
            active_hashes.insert(slot_id.clone(), b.merkle_hash.clone());
            slot_ids.push(slot_id);
        }
        cells.insert(box_id.to_string(), slot_ids);
    } else {
        let brick = select_entry_brick(checked, box_id)?;
        active_hashes.insert(box_id.to_string(), brick.merkle_hash.clone());
        if let Some((cell, _)) = box_id.split_once('.') {
            cells
                .entry(cell.to_string())
                .or_default()
                .push(box_id.to_string());
        }
    }
    Ok(())
}

pub fn cmd_world_init(
    dir: &Path,
    schema_src: &str,
    boxes: &[(String, String)],
) -> Result<JsonVal, MirageError> {
    let base = check_source(schema_src, None, None, &CheckOptions { allow_holes: false })?;
    let store = WorldStore::open(dir);
    let schema_hash = store.put_schema(&base.schema)?;
    let mut active_hashes = BTreeMap::new();
    let mut cells = BTreeMap::new();
    let mut compiled_bricks = base.bricks.clone();
    for (box_id, bsrc) in boxes {
        let checked = check_source(
            bsrc,
            Some(&base.schema),
            Some(&compiled_bricks),
            &CheckOptions { allow_holes: false },
        )?;
        register_box_bricks(&store, box_id, &checked, &mut active_hashes, &mut cells)?;
        for b in checked.bricks.values() {
            compiled_bricks.insert(b.name.clone(), b.clone());
        }
    }
    let manifest = WorldManifest {
        version: 1,
        schema_hash: schema_hash.clone(),
        candidate_schema_hash: None,
        prev_schema_hash: None,
        cells,
        active_hashes: active_hashes.clone(),
        candidate_hashes: active_hashes.clone(),
        fuzz_passed_hashes: Some(active_hashes.clone()),
        fuzz_passed_scars: Some(Vec::new()),
        fuzz_passed_obligations: None,
        prev_active_hashes: None,
        owner_token_hash: None,
    };
    store.init(&manifest, &JsonVal::obj(vec![]))?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("version", JsonVal::Int(1)),
        ("schema_hash", JsonVal::Str(schema_hash)),
        ("boxes", JsonVal::Int(active_hashes.len() as i64)),
    ]))
}

pub fn cmd_world_status(dir: &Path) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let scars = store.load_scars()?;
    let ids = sorted_scar_ids(&scars);
    let obligations = store.load_obligations()?;
    let auth_count = obligations
        .iter()
        .filter(|o| o.status == ObligationStatus::Authorized)
        .count();
    let prov_count = obligations
        .iter()
        .filter(|o| o.status == ObligationStatus::Provisional)
        .count();
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("version", JsonVal::Int(m.version)),
        ("owner_locked", JsonVal::Bool(m.owner_token_hash.is_some())),
        ("scars_count", JsonVal::Int(scars.len() as i64)),
        (
            "scar_ids",
            JsonVal::Arr(ids.into_iter().map(JsonVal::Str).collect()),
        ),
        ("obligations_count", JsonVal::Int(obligations.len() as i64)),
        (
            "authorized_obligations_count",
            JsonVal::Int(auth_count as i64),
        ),
        (
            "provisional_obligations_count",
            JsonVal::Int(prov_count as i64),
        ),
        ("manifest", m.to_json()),
    ]))
}

pub(crate) fn select_entry_brick<'a>(
    checked: &'a CheckedModule,
    box_id: &str,
) -> Result<&'a CanonicalBrick, MirageError> {
    if checked.brick_order.iter().any(|n| n == box_id)
        && let Some(b) = checked.bricks.get(box_id)
    {
        return Ok(b);
    }
    if let Some((_, short_name)) = box_id.split_once('.')
        && checked.brick_order.iter().any(|n| n == short_name)
        && let Some(b) = checked.bricks.get(short_name)
    {
        return Ok(b);
    }
    let last_name = checked.brick_order.last().ok_or_else(|| {
        MirageError::new(
            "W006_NO_BRICK",
            format!("No brick found for box '{box_id}'"),
        )
    })?;
    checked.bricks.get(last_name).ok_or_else(|| {
        MirageError::new(
            "W006_NO_BRICK",
            format!("Missing entry brick '{last_name}'"),
        )
    })
}

fn verify_or_err(
    brick: &CanonicalBrick,
    schema: &Schema,
    bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<JsonVal, MirageError> {
    let zrep = verify_brick_z3(brick, schema, bricks, None)?;
    let z3_json = zrep.to_json();
    if !zrep.ok {
        let mut err = MirageError::new(
            zrep.failed_code
                .unwrap_or_else(|| "Z020_POSTCONDITION".to_string()),
            zrep.failed_desc
                .unwrap_or_else(|| "Z3 verification failed".to_string()),
        )
        .with_details(z3_json);
        if let Some(sp) = zrep.failed_span
            && sp.is_known()
        {
            err = err.with_span(sp.line, sp.col);
        }
        return Err(err);
    }
    Ok(z3_json)
}

pub fn cmd_world_scope(dir: &Path, box_id: &str) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let hash = m
        .candidate_hashes
        .get(box_id)
        .ok_or_else(|| MirageError::new("W007_UNKNOWN_BOX", format!("Unknown box '{box_id}'")))?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let brick = store.load_brick(hash)?;
    let mut roots = brick.param_types.clone();
    roots.push(brick.return_ty.clone());
    let scoped = schema.minimal_scope(&roots);
    let full_bytes = schema.render_r4().len();
    let scoped_text = scoped.render_r4();
    let scoped_bytes = scoped_text.len();
    let projected = project_brick_r4(&brick);
    let cell = m.cell_of_slot(box_id).map(String::from);
    let mut sibling_sigs = Vec::new();
    if let Some(cname) = &cell
        && let Some(slots) = m.cells.get(cname)
    {
        for sid in slots {
            if sid != box_id
                && let Some(sh) = m.candidate_hashes.get(sid)
                && let Ok(sb) = store.load_brick(sh)
            {
                sibling_sigs.push(JsonVal::Str(project_brick_signature_r4(&sb)));
            }
        }
    }
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("box", JsonVal::Str(box_id.to_string())),
        ("cell", cell.map(JsonVal::Str).unwrap_or(JsonVal::Null)),
        ("brick", brick.summary_json()),
        ("scoped_schema", JsonVal::Str(scoped_text)),
        ("scoped_bytes", JsonVal::Int(scoped_bytes as i64)),
        ("full_schema_bytes", JsonVal::Int(full_bytes as i64)),
        ("sibling_signatures", JsonVal::Arr(sibling_sigs)),
        ("source", JsonVal::Str(projected)),
    ]))
}

fn relink_dependents(
    store: &WorldStore,
    m: &mut WorldManifest,
    schema: &Schema,
    swapped_box: &str,
    old_brick: &CanonicalBrick,
    new_brick: &CanonicalBrick,
    run_z3: bool,
) -> Result<(), MirageError> {
    if old_brick.merkle_hash == new_brick.merkle_hash {
        return Ok(());
    }
    let sig_changed = old_brick.param_types != new_brick.param_types
        || old_brick.return_ty != new_brick.return_ty
        || old_brick.contract != new_brick.contract;
    let mut name_to_hash = BTreeMap::new();
    name_to_hash.insert(new_brick.name.clone(), new_brick.merkle_hash.clone());
    let mut all_bricks = store.load_bricks_map(&m.candidate_hashes)?;
    all_bricks.insert(new_brick.name.clone(), new_brick.clone());
    let peers: Vec<(String, String)> = m
        .candidate_hashes
        .iter()
        .filter(|(k, _)| k.as_str() != swapped_box)
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect();
    for (slot_id, phash) in peers {
        let pbrick = store.load_brick(&phash)?;
        let Some(relinked) = pbrick.relink_callees(&name_to_hash) else {
            continue;
        };
        let updated = if sig_changed {
            let proj = project_brick_r4(&pbrick);
            let mut dep_env = all_bricks.clone();
            dep_env.remove(&pbrick.name);
            let rechecked = check_source(
                &proj,
                Some(schema),
                Some(&dep_env),
                &CheckOptions { allow_holes: false },
            )?;
            let nb = select_entry_brick(&rechecked, &slot_id)?.clone();
            if run_z3 {
                let _ = verify_or_err(&nb, schema, &rechecked.bricks)?;
            }
            nb
        } else {
            relinked
        };
        store.put_brick(&updated)?;
        all_bricks.insert(updated.name.clone(), updated.clone());
        name_to_hash.insert(updated.name.clone(), updated.merkle_hash.clone());
        m.candidate_hashes.insert(slot_id, updated.merkle_hash);
    }
    Ok(())
}

pub fn cmd_world_swap(
    dir: &Path,
    box_id: &str,
    new_src: &str,
    run_z3: bool,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let _guard = store.lock()?;
    let mut m = store.load_manifest()?;
    let old_hash = m
        .candidate_hashes
        .get(box_id)
        .ok_or_else(|| MirageError::new("W007_UNKNOWN_BOX", format!("Unknown box '{box_id}'")))?
        .clone();
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let old_brick = store.load_brick(&old_hash)?;
    let mut peers = store.load_bricks_map(&m.candidate_hashes)?;
    peers.remove(&old_brick.name);
    let checked = check_source(
        new_src,
        Some(&schema),
        Some(&peers),
        &CheckOptions { allow_holes: false },
    )?;
    let brick = select_entry_brick(&checked, box_id)?.clone();
    let z3_json = if run_z3 {
        verify_or_err(&brick, &schema, &checked.bricks)?
    } else {
        JsonVal::Null
    };
    for b in checked.bricks.values() {
        store.put_brick(b)?;
    }
    m.candidate_hashes
        .insert(box_id.to_string(), brick.merkle_hash.clone());
    relink_dependents(&store, &mut m, &schema, box_id, &old_brick, &brick, run_z3)?;
    m.fuzz_passed_hashes = None;
    m.fuzz_passed_scars = None;
    m.fuzz_passed_obligations = None;
    store.save_manifest(&m)?;
    store.record_stage_locked(&m)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("box", JsonVal::Str(box_id.to_string())),
        ("merkle_hash", JsonVal::Str(brick.merkle_hash.clone())),
        ("z3", z3_json),
        ("source", JsonVal::Str(project_brick_r4(&brick))),
    ]))
}

fn gen_slot_event(
    rng: &mut SplitMix64,
    slot_id: &str,
    brick: &CanonicalBrick,
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Option<JsonVal> {
    for _ in 0..16 {
        let mut raw_args = Vec::with_capacity(brick.param_types.len());
        let mut vals = Vec::with_capacity(brick.param_types.len());
        let mut decoded_ok = true;
        for pt in &brick.param_types {
            let jv = gen_random_value_for_ty(rng, pt, schema);
            match Value::from_json(&jv, pt, schema) {
                Ok(v) => {
                    raw_args.push(jv);
                    vals.push(v);
                }
                Err(_) => {
                    decoded_ok = false;
                    break;
                }
            }
        }
        if !decoded_ok {
            continue;
        }
        if !matches!(eval_brick_requires(brick, &vals, all_bricks), Ok(false)) {
            return Some(JsonVal::obj(vec![
                ("box", JsonVal::Str(slot_id.to_string())),
                ("args", JsonVal::Arr(raw_args)),
            ]));
        }
    }
    None
}

fn decode_fuzz_args(
    raw_args: &[JsonVal],
    brick: &CanonicalBrick,
    schema: &Schema,
) -> Result<Vec<Value>, String> {
    let mut vals = Vec::with_capacity(brick.param_types.len());
    for (jv, ty) in raw_args.iter().zip(brick.param_types.iter()) {
        vals.push(Value::from_json(jv, ty, schema).map_err(|e| e.code)?);
    }
    if vals.len() != brick.param_types.len() {
        return Err("T011_ARITY".to_string());
    }
    Ok(vals)
}

fn fail_fuzz_trace(code: String, causal_trace: Vec<TraceStep>) -> TraceRunOutcome {
    TraceRunOutcome {
        ok: false,
        invariant: Some(code),
        causal_trace,
    }
}

fn eval_fuzz_trace(
    events: &[JsonVal],
    check_inv: bool,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> TraceRunOutcome {
    let mut trace = Vec::with_capacity(events.len());
    for (step, ev) in events.iter().enumerate() {
        let Some(slot_id) = ev.get("box").and_then(|v| v.as_str()) else {
            continue;
        };
        let Some(brick) = slot_bricks.get(slot_id) else {
            return fail_fuzz_trace(format!("INV_UNKNOWN_BOX_{slot_id}"), trace);
        };
        let empty = Vec::new();
        let raw_args = ev.get("args").and_then(|v| v.as_arr()).unwrap_or(&empty);
        let vals = match decode_fuzz_args(raw_args, brick, schema) {
            Ok(v) => v,
            Err(code) => return fail_fuzz_trace(code, trace),
        };
        let result = match eval_brick_requires(brick, &vals, all_bricks) {
            Ok(false) => continue,
            Ok(true) => eval_brick_with_checked_calls(brick, vals.clone(), all_bricks),
            Err(e) => Err(e),
        };
        match result {
            Ok((out_val, _)) => {
                trace.push(TraceStep {
                    step,
                    box_id: slot_id.to_string(),
                    input: JsonVal::Arr(raw_args.to_vec()),
                    output: out_val.to_json(),
                });
                if check_inv {
                    let failure = match eval_brick_ensures(brick, &vals, &out_val, all_bricks) {
                        Ok(true) => continue,
                        Ok(false) => format!("INV_ENSURES_{slot_id}"),
                        Err(e) => e.code,
                    };
                    return fail_fuzz_trace(failure, trace);
                }
            }
            Err(e) => {
                trace.push(TraceStep {
                    step,
                    box_id: slot_id.to_string(),
                    input: JsonVal::Arr(raw_args.to_vec()),
                    output: e.to_json(),
                });
                return fail_fuzz_trace(e.code, trace);
            }
        }
    }
    TraceRunOutcome {
        ok: true,
        invariant: None,
        causal_trace: trace,
    }
}

fn eval_scar_or_fuzz_trace(
    initial_state: Option<&JsonVal>,
    events: &[JsonVal],
    check_inv: bool,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> TraceRunOutcome {
    if scar_needs_stateful_replay(initial_state, events) {
        return match Trajectory::from_scar_parts(initial_state, events) {
            Ok(traj) => replay_trajectory(&traj, check_inv, slot_bricks, all_bricks, schema)
                .into_trace_run(),
            Err(e) => fail_fuzz_trace(e.code, Vec::new()),
        };
    }
    eval_fuzz_trace(events, check_inv, slot_bricks, all_bricks, schema)
}

fn attach_obligations_to_fuzz_json(rep: &FuzzReport, ob: &ObligationReport) -> JsonVal {
    let mut out = rep.to_json();
    if let JsonVal::Obj(map) = &mut out {
        map.insert("obligations".to_string(), ob.to_json());
        if !ob.ok
            && let Some(first) = ob.blocking_failures.first()
        {
            map.insert("ok".to_string(), JsonVal::Bool(false));
            map.insert(
                "blocked_by".to_string(),
                JsonVal::Str(format!("OBLIGATION:{}", first.id)),
            );
            map.insert(
                "invariant".to_string(),
                first
                    .reason
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            );
            if let Some(trace) = first.detail.get("causal_trace") {
                map.insert("causal_trace".to_string(), trace.clone());
            }
        }
    }
    out
}

fn load_slot_bricks(
    store: &WorldStore,
    hashes: &BTreeMap<String, String>,
) -> Result<BTreeMap<String, CanonicalBrick>, MirageError> {
    let mut slot_bricks = BTreeMap::new();
    for (slot_id, hash) in hashes {
        slot_bricks.insert(slot_id.clone(), store.load_brick(hash)?);
    }
    Ok(slot_bricks)
}

fn resolve_fuzz_targets(
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    box_filter: Option<&str>,
) -> Result<Vec<String>, MirageError> {
    match box_filter {
        Some(b) => {
            if !slot_bricks.contains_key(b) {
                return Err(MirageError::new(
                    "W007_UNKNOWN_BOX",
                    format!("Unknown box '{b}'"),
                ));
            }
            Ok(vec![b.to_string()])
        }
        None => Ok(slot_bricks.keys().cloned().collect()),
    }
}

fn persist_fuzz_outcome(
    store: &WorldStore,
    m: &WorldManifest,
    scar_ids: &[String],
    ob_digest: Option<&str>,
    rep: &FuzzReport,
    ob_ok: bool,
) -> Result<(), MirageError> {
    if rep.ok && ob_ok {
        store.mark_fuzz_passed_with_obligations_locked(&m.candidate_hashes, scar_ids, ob_digest)?;
    } else if !rep.ok
        && let Some(scar) = &rep.new_scar
    {
        if m.candidate_hashes != m.active_hashes {
            store.append_draft_scar_locked(scar.clone())?;
        } else {
            store.append_scar_locked(scar.clone())?;
        }
    }
    Ok(())
}

pub fn cmd_world_fuzz(
    dir: &Path,
    seeds: Option<usize>,
    box_filter: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let _guard = store.lock()?;
    let m = store.load_manifest()?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let all_bricks = store.load_bricks_map(&m.candidate_hashes)?;
    let slot_bricks = load_slot_bricks(&store, &m.candidate_hashes)?;
    let targets = resolve_fuzz_targets(&slot_bricks, box_filter)?;
    let committed_scars = store.load_scars()?;
    let scar_ids = sorted_scar_ids(&committed_scars);
    let mut scars = committed_scars;
    scars.extend(store.load_draft_scars()?);
    let obligations = store.load_obligations()?;
    let ob_digest = authorized_obligations_digest(&obligations);
    let gen_events = |seed: u64, max_ev: usize| -> Vec<JsonVal> {
        let mut rng = SplitMix64::new(seed);
        let mut evs = Vec::new();
        let per_slot = (max_ev / targets.len().max(1)).clamp(1, 8);
        for slot_id in &targets {
            for _ in 0..per_slot {
                if let Some(ev) = gen_slot_event(
                    &mut rng,
                    slot_id,
                    &slot_bricks[slot_id],
                    &schema,
                    &all_bricks,
                ) {
                    evs.push(ev);
                }
            }
        }
        evs
    };
    let rep = run_vopr_fuzz_with_state(&scars, seeds, gen_events, |init, evs, check_inv| {
        eval_scar_or_fuzz_trace(init, evs, check_inv, &slot_bricks, &all_bricks, &schema)
    });
    let ob_report =
        evaluate_obligations(&obligations, None, None, &slot_bricks, &all_bricks, &schema);
    persist_fuzz_outcome(
        &store,
        &m,
        &scar_ids,
        ob_digest.as_deref(),
        &rep,
        ob_report.ok,
    )?;
    Ok(attach_obligations_to_fuzz_json(&rep, &ob_report))
}

pub fn cmd_world_commit(dir: &Path) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.commit_candidate(None)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("status", JsonVal::Str("COMMITTED".to_string())),
        ("version", JsonVal::Int(m.version)),
    ]))
}

pub fn cmd_world_rollback(dir: &Path) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.rollback_draft()?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("status", JsonVal::Str("ROLLED_BACK".to_string())),
        ("version", JsonVal::Int(m.version)),
    ]))
}

pub fn cmd_world_rewind(dir: &Path) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.rewind()?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("status", JsonVal::Str("REWOUND".to_string())),
        ("version", JsonVal::Int(m.version)),
    ]))
}

pub fn cmd_world_admit_scar(dir: &Path, scar_raw: &str) -> Result<JsonVal, MirageError> {
    let scar = parse_json(scar_raw)?;
    let scar_id = scar
        .get("scar_id")
        .and_then(|v| v.as_str())
        .filter(|s| !s.is_empty())
        .ok_or_else(|| MirageError::new("W003_SCARS", "Scar JSON requires non-empty 'scar_id'"))?
        .to_string();
    let store = WorldStore::open(dir);
    let total = store.append_scar_if_new(scar)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("scar_id", JsonVal::Str(scar_id)),
        ("scars_count", JsonVal::Int(total as i64)),
    ]))
}

fn eval_one_oracle_case(item: &JsonVal) -> JsonVal {
    let src = item.get("source").and_then(|v| v.as_str()).unwrap_or("");
    let brick_name = item.get("brick").and_then(|v| v.as_str()).unwrap_or("");
    let checked = match check_source(src, None, None, &CheckOptions { allow_holes: false }) {
        Ok(c) => c,
        Err(e) => {
            return JsonVal::obj(vec![
                ("ok", JsonVal::Bool(false)),
                ("stage", JsonVal::Str("check".to_string())),
                ("code", JsonVal::Str(e.code)),
            ]);
        }
    };
    let Some(brick) = checked.bricks.get(brick_name) else {
        return JsonVal::obj(vec![
            ("ok", JsonVal::Bool(false)),
            ("stage", JsonVal::Str("check".to_string())),
            ("code", JsonVal::Str("E011_UNKNOWN_BRICK".to_string())),
        ]);
    };
    let empty = Vec::new();
    let raw_args = item.get("args").and_then(|v| v.as_arr()).unwrap_or(&empty);
    let mut vals = Vec::with_capacity(brick.param_types.len());
    for (jv, ty) in raw_args.iter().zip(brick.param_types.iter()) {
        match Value::from_json(jv, ty, &checked.schema) {
            Ok(v) => vals.push(v),
            Err(e) => {
                return JsonVal::obj(vec![
                    ("ok", JsonVal::Bool(false)),
                    ("stage", JsonVal::Str("eval".to_string())),
                    ("code", JsonVal::Str(e.code)),
                ]);
            }
        }
    }
    match eval_brick(brick, vals, &checked.bricks) {
        Ok(val) => JsonVal::obj(vec![("ok", JsonVal::Bool(true)), ("value", val.to_json())]),
        Err(e) => JsonVal::obj(vec![
            ("ok", JsonVal::Bool(false)),
            ("stage", JsonVal::Str("eval".to_string())),
            ("code", JsonVal::Str(e.code)),
        ]),
    }
}

pub fn cmd_diff_oracle(batch_json: &str) -> Result<JsonVal, MirageError> {
    let parsed = parse_json(batch_json)?;
    let arr = parsed
        .as_arr()
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "diff-oracle expects a JSON array"))?;
    let out: Vec<JsonVal> = arr.iter().map(eval_one_oracle_case).collect();
    Ok(JsonVal::Arr(out))
}

pub fn cmd_world_why_not(
    dir: &Path,
    box_id: &str,
    args_json: &str,
    want_json: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let hash = m
        .candidate_hashes
        .get(box_id)
        .ok_or_else(|| MirageError::new("W007_UNKNOWN_BOX", format!("Unknown box '{box_id}'")))?;
    let schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let brick = store.load_brick(hash)?;
    let all_bricks = store.load_bricks_map(&m.candidate_hashes)?;
    let parsed_args = parse_json(args_json)?;
    let raw_args = parsed_args
        .as_arr()
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "why-not args must be a JSON array"))?;
    let mut vals = Vec::with_capacity(brick.param_types.len());
    for (jv, ty) in raw_args.iter().zip(brick.param_types.iter()) {
        vals.push(Value::from_json(jv, ty, &schema)?);
    }
    let req_ok = eval_brick_requires(&brick, &vals, &all_bricks).unwrap_or(false);
    let branches = trace_brick_branches(&brick, &vals, &all_bricks);
    let actual_out = if !req_ok {
        JsonVal::obj(vec![("requires_failed", JsonVal::Bool(true))])
    } else {
        match eval_brick(&brick, vals, &all_bricks) {
            Ok(v) => v.to_json(),
            Err(e) => e.to_json(),
        }
    };
    let want_val = match want_json {
        Some(w) => Some(parse_json(w)?),
        None => None,
    };
    let cf = analyze_why_not_z3(
        &brick,
        raw_args,
        want_val.as_ref(),
        &schema,
        &all_bricks,
        None,
    )?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("box", JsonVal::Str(box_id.to_string())),
        ("requires_ok", JsonVal::Bool(req_ok)),
        ("actual_output", actual_out),
        (
            "causal_branches",
            JsonVal::Arr(branches.iter().map(|b| b.to_json()).collect()),
        ),
        ("why_not", cf.to_json()),
    ]))
}

fn frame_input(
    name: &str,
    ty: &Ty,
    model: &BTreeMap<String, JsonVal>,
    schema: &Schema,
) -> Option<JsonVal> {
    match ty {
        Ty::Int | Ty::Bool | Ty::Budget | Ty::Str => model.get(name).cloned(),
        Ty::Enum(en) => {
            let index = usize::try_from(model.get(name)?.as_i64()?).ok()?;
            Some(JsonVal::Str(
                schema.enums.get(en)?.variants.get(index)?.clone(),
            ))
        }
        Ty::Record(rn) => {
            let mut fields = BTreeMap::new();
            for (key, field_ty) in &schema.records.get(rn)?.fields {
                fields.insert(
                    key.clone(),
                    frame_input(&format!("{name}__{key}"), field_ty, model, schema)?,
                );
            }
            Some(JsonVal::Obj(fields))
        }
        Ty::Trusted(t) | Ty::Pii(t) | Ty::Untrusted(t) => frame_input(name, t, model, schema),
        Ty::Option(t) => {
            if model.get(&format!("{name}__is_some"))?.as_bool()? {
                Some(JsonVal::obj(vec![(
                    "some",
                    frame_input(&format!("{name}__val"), t, model, schema)?,
                )]))
            } else {
                Some(JsonVal::Null)
            }
        }
        Ty::Result(a, b) => {
            let ok = model.get(&format!("{name}__is_ok"))?.as_bool()?;
            let (tag, t) = if ok { ("ok", a) } else { ("err", b) };
            Some(JsonVal::obj(vec![(
                tag,
                frame_input(&format!("{name}__{tag}"), t, model, schema)?,
            )]))
        }
        Ty::Bytes | Ty::List(_) | Ty::Map(_, _) => None,
    }
}

fn replay_frame(
    report: &FrameProofReport,
    old: &CanonicalBrick,
    new: &CanonicalBrick,
    schema: &Schema,
    bricks: &BTreeMap<String, CanonicalBrick>,
) -> Option<bool> {
    let mut args = Vec::new();
    for (name, ty) in old.param_names.iter().zip(&old.param_types) {
        let input = frame_input(name, ty, &report.witness, schema)?;
        args.push(Value::from_json(&input, ty, schema).ok()?);
    }
    let a = eval_brick_requires(old, &args, bricks).ok()?;
    let b = eval_brick_requires(new, &args, bricks).ok()?;
    if report.status == "DOMAIN_CHANGED" {
        return Some(a != b);
    }
    Some(
        a && b
            && eval_brick(old, args.clone(), bricks).ok()? != eval_brick(new, args, bricks).ok()?,
    )
}

pub fn cmd_world_diff_reality(
    dir: &Path,
    box_filter: Option<&str>,
    run_z3_frame: bool,
) -> Result<JsonVal, MirageError> {
    let wal_diff = diff_reality_wal(dir, box_filter)?;
    let mut frame_proofs = BTreeMap::new();
    if run_z3_frame {
        let store = WorldStore::open(dir);
        let m = store.load_manifest()?;
        let schema = store.load_schema(&m.schema_hash)?;
        let mut all_bricks = store.load_bricks_map(&m.active_hashes)?;
        for v in store.load_bricks_map(&m.candidate_hashes)?.into_values() {
            all_bricks.insert(v.merkle_hash.clone(), v);
        }
        for (slot_id, cand_h) in &m.candidate_hashes {
            if let Some(bf) = box_filter
                && slot_id != bf
            {
                continue;
            }
            let Some(act_h) = m.active_hashes.get(slot_id) else {
                continue;
            };
            if box_filter.is_none() && act_h == cand_h {
                continue;
            }
            let old_b = store.load_brick(act_h)?;
            let new_b = store.load_brick(cand_h)?;
            let mut rep = prove_frame_equivalence_z3(&old_b, &new_b, &schema, &all_bricks, None)?;
            if matches!(rep.status.as_str(), "DIVERGENCE_WITNESS" | "DOMAIN_CHANGED")
                && replay_frame(&rep, &old_b, &new_b, &schema, &all_bricks) != Some(true)
            {
                rep.status = "UNCONFIRMED_WITNESS".to_owned();
            }
            frame_proofs.insert(slot_id.clone(), rep.to_json());
        }
    }
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("wal_diff", wal_diff),
        ("z3_frame_proofs", JsonVal::Obj(frame_proofs)),
    ]))
}

pub fn cmd_world_clone(
    src_dir: &Path,
    dst_dir: &Path,
    scrub_pii: bool,
) -> Result<JsonVal, MirageError> {
    clone_world(src_dir, dst_dir, scrub_pii)
}

pub fn read_text_file(path: &str) -> Result<String, MirageError> {
    fs::read_to_string(path)
        .map_err(|e| MirageError::new("IO009_READ", format!("Failed reading '{path}': {e}")))
}
