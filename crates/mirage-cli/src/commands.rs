use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_ir::hash::compute_schema_hash;
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_world::cas::{WorldManifest, WorldStore};
use mirage_world::eval::{Value, eval_brick};
use mirage_z3::loose_spec::{merge_loose_specs, probe_loose_spec};
use mirage_z3::rule_audit::audit_brick_rules;
use mirage_z3::verify::verify_brick_z3;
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
        ("schema_hash", JsonVal::Str(compute_schema_hash(&checked.schema))),
        ("bricks", JsonVal::Arr(brick_reports)),
        ("holes", JsonVal::Arr(holes_json)),
    ]))
}

pub fn cmd_eval(src: &str, brick_name: &str, args_json: &str) -> Result<JsonVal, MirageError> {
    let checked = check_source(src, None, None, &CheckOptions { allow_holes: false })?;
    let brick = checked
        .bricks
        .get(brick_name)
        .ok_or_else(|| MirageError::new("E011_UNKNOWN_BRICK", format!("Brick '{brick_name}' not found")))?;
    let parsed = parse_json(args_json)?;
    let arr = parsed
        .as_arr()
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "eval args must be a JSON array"))?;
    if arr.len() != brick.param_types.len() {
        return Err(MirageError::new("T011_ARITY", format!("Expected {} args, got {}", brick.param_types.len(), arr.len())));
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
    let spec_a = parse_json(spec_a_raw)?;
    let merged = match spec_b_raw {
        Some(raw_b) => merge_loose_specs(&spec_a, &parse_json(raw_b)?)?,
        None => spec_a,
    };
    let rep = probe_loose_spec(&merged, 8)?;
    Ok(rep.to_json())
}

pub fn cmd_world_init(
    dir: &Path,
    schema_src: &str,
    boxes: &[(String, String)],
) -> Result<JsonVal, MirageError> {
    let base = check_source(schema_src, None, None, &CheckOptions { allow_holes: false })?;
    let store = WorldStore::open(dir);
    let mut active_hashes = BTreeMap::new();
    let mut active_sources = BTreeMap::new();
    let mut compiled_bricks = base.bricks.clone();
    for (box_id, bsrc) in boxes {
        let checked = check_source(bsrc, Some(&base.schema), Some(&compiled_bricks), &CheckOptions { allow_holes: false })?;
        let brick = select_entry_brick(&checked, box_id)?.clone();
        active_hashes.insert(box_id.clone(), brick.merkle_hash.clone());
        active_sources.insert(box_id.clone(), bsrc.clone());
        for b in checked.bricks.values() {
            compiled_bricks.insert(b.name.clone(), b.clone());
        }
    }
    let manifest = WorldManifest {
        schema_src: schema_src.to_string(),
        archetypes: BTreeMap::new(),
        active_hashes: active_hashes.clone(),
        candidate_hashes: active_hashes.clone(),
        fuzz_passed_hashes: Some(active_hashes.clone()),
        active_sources: active_sources.clone(),
        candidate_sources: active_sources,
        prev_active_hashes: None,
        prev_active_sources: None,
        version: 1,
    };
    store.init(&manifest, &JsonVal::obj(vec![]))?;
    for (box_id, hash) in &active_hashes {
        let src = manifest.active_sources.get(box_id).expect("source exists");
        store.put_cas_blob(hash, &JsonVal::obj(vec![("box_id", JsonVal::Str(box_id.clone())), ("source", JsonVal::Str(src.clone()))]))?;
    }
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("version", JsonVal::Int(1)),
        ("boxes", JsonVal::Int(active_hashes.len() as i64)),
    ]))
}

pub fn cmd_world_status(dir: &Path) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let scars = store.load_scars()?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("version", JsonVal::Int(m.version)),
        ("scars_count", JsonVal::Int(scars.len() as i64)),
        ("manifest", m.to_json()),
    ]))
}

fn select_entry_brick<'a>(
    checked: &'a mirage_lang::checker::CheckedModule,
    box_id: &str,
) -> Result<&'a mirage_ir::ir::CanonicalBrick, MirageError> {
    if checked.brick_order.iter().any(|n| n == box_id) {
        if let Some(b) = checked.bricks.get(box_id) {
            return Ok(b);
        }
    }
    let last_name = checked
        .brick_order
        .last()
        .ok_or_else(|| MirageError::new("W006_NO_BRICK", format!("No brick found for box '{box_id}'")))?;
    checked
        .bricks
        .get(last_name)
        .ok_or_else(|| MirageError::new("W006_NO_BRICK", format!("Missing entry brick '{last_name}'")))
}

fn compile_peer_bricks(
    m: &WorldManifest,
    schema: &mirage_ir::types::Schema,
    exclude_box: &str,
) -> BTreeMap<String, mirage_ir::ir::CanonicalBrick> {
    let mut out = BTreeMap::new();
    for (bid, src) in &m.candidate_sources {
        if bid == exclude_box {
            continue;
        }
        if let Ok(cm) = check_source(src, Some(schema), Some(&out), &CheckOptions { allow_holes: false }) {
            for b in cm.bricks.values() {
                out.insert(b.name.clone(), b.clone());
            }
        }
    }
    out
}

pub fn cmd_world_scope(dir: &Path, box_id: &str) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let bsrc = m
        .candidate_sources
        .get(box_id)
        .ok_or_else(|| MirageError::new("W007_UNKNOWN_BOX", format!("Unknown box '{box_id}'")))?;
    let base = check_source(&m.schema_src, None, None, &CheckOptions { allow_holes: false })?;
    let peers = compile_peer_bricks(&m, &base.schema, box_id);
    let checked = check_source(bsrc, Some(&base.schema), Some(&peers), &CheckOptions { allow_holes: false })?;
    let brick = select_entry_brick(&checked, box_id)?;
    let mut roots = brick.param_types.clone();
    roots.push(brick.return_ty.clone());
    let scoped = base.schema.minimal_scope(&roots);
    let full_bytes = base.schema.render_r4().len();
    let scoped_text = scoped.render_r4();
    let scoped_bytes = scoped_text.len();
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("box", JsonVal::Str(box_id.to_string())),
        ("brick", brick.summary_json()),
        ("scoped_schema", JsonVal::Str(scoped_text)),
        ("scoped_bytes", JsonVal::Int(scoped_bytes as i64)),
        ("full_schema_bytes", JsonVal::Int(full_bytes as i64)),
        ("source", JsonVal::Str(bsrc.clone())),
    ]))
}

pub fn cmd_world_swap(dir: &Path, box_id: &str, new_src: &str, run_z3: bool) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let _guard = store.lock()?;
    let mut m = store.load_manifest()?;
    if !m.candidate_sources.contains_key(box_id) {
        return Err(MirageError::new("W007_UNKNOWN_BOX", format!("Unknown box '{box_id}'")));
    }
    let base = check_source(&m.schema_src, None, None, &CheckOptions { allow_holes: false })?;
    let peers = compile_peer_bricks(&m, &base.schema, box_id);
    let checked = check_source(new_src, Some(&base.schema), Some(&peers), &CheckOptions { allow_holes: false })?;
    let brick = select_entry_brick(&checked, box_id)?;
    let mut z3_json = JsonVal::Null;
    if run_z3 {
        let zrep = verify_brick_z3(brick, &checked.schema, &checked.bricks, None)?;
        z3_json = zrep.to_json();
        if !zrep.ok {
            let mut err = MirageError::new(
                zrep.failed_code.unwrap_or_else(|| "Z020_POSTCONDITION".to_string()),
                zrep.failed_desc.unwrap_or_else(|| "Z3 verification failed".to_string()),
            )
            .with_details(z3_json);
            if let Some(sp) = zrep.failed_span {
                if sp.is_known() {
                    err = err.with_span(sp.line, sp.col);
                }
            }
            return Err(err);
        }
    }
    store.put_cas_blob(
        &brick.merkle_hash,
        &JsonVal::obj(vec![
            ("box_id", JsonVal::Str(box_id.to_string())),
            ("source", JsonVal::Str(new_src.to_string())),
            ("summary", brick.summary_json()),
        ]),
    )?;
    m.candidate_hashes.insert(box_id.to_string(), brick.merkle_hash.clone());
    m.candidate_sources.insert(box_id.to_string(), new_src.to_string());
    m.fuzz_passed_hashes = None;
    store.save_manifest(&m)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("box", JsonVal::Str(box_id.to_string())),
        ("merkle_hash", JsonVal::Str(brick.merkle_hash.clone())),
        ("z3", z3_json),
    ]))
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

pub fn cmd_world_rewind(dir: &Path) -> Result<JsonVal, MirageError> {
    let store = WorldStore::open(dir);
    let m = store.rewind()?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("status", JsonVal::Str("REWOUND".to_string())),
        ("version", JsonVal::Int(m.version)),
    ]))
}

pub fn read_text_file(path: &str) -> Result<String, MirageError> {
    fs::read_to_string(path).map_err(|e| MirageError::new("IO009_READ", format!("Failed reading '{path}': {e}")))
}
