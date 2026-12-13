use crate::cas::WorldStore;
use crate::eval::{Value, eval_brick};
use crate::organism::eval_slot_args;
use mirage_core::error::MirageError;
use mirage_core::fs_lock::atomic_write_json;
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::domain_hash_hex;
use mirage_ir::ir::{CanonicalBrick, IrExpr, IrKind, MatchPatIr};
use mirage_ir::types::{Schema, Ty};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::time::Instant;

#[derive(Debug, Clone)]
pub struct BranchStep {
    pub line: usize,
    pub col: usize,
    pub took: bool,
}

impl BranchStep {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("line", JsonVal::Int(self.line as i64)),
            ("col", JsonVal::Int(self.col as i64)),
            ("took", JsonVal::Bool(self.took)),
        ])
    }
}

fn trace_expr_branches(
    expr: &IrExpr,
    env: &mut Vec<Value>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    steps: &mut Vec<BranchStep>,
) {
    match &expr.kind {
        IrKind::Let { value, body } => {
            trace_expr_branches(value, env, all_bricks, steps);
            if let Ok(v) = eval_sub(value, env, all_bricks) {
                env.push(v);
                trace_expr_branches(body, env, all_bricks, steps);
                env.pop();
            }
        }
        IrKind::If {
            cond,
            then_br,
            else_br,
        } => {
            trace_expr_branches(cond, env, all_bricks, steps);
            if let Ok(Value::Bool(b)) = eval_sub(cond, env, all_bricks) {
                steps.push(BranchStep {
                    line: expr.span.line,
                    col: expr.span.col,
                    took: b,
                });
                if b {
                    trace_expr_branches(then_br, env, all_bricks, steps);
                } else {
                    trace_expr_branches(else_br, env, all_bricks, steps);
                }
            }
        }
        IrKind::Match { scrutinee, arms } => {
            trace_expr_branches(scrutinee, env, all_bricks, steps);
            if let Ok(sv) = eval_sub(scrutinee, env, all_bricks) {
                for arm in arms {
                    match (&arm.pat, &sv) {
                        (
                            MatchPatIr::EnumVariant { variant, .. },
                            Value::Enum { variant: got, .. },
                        ) if variant == got => {
                            trace_expr_branches(&arm.body, env, all_bricks, steps);
                            break;
                        }
                        (MatchPatIr::Ok, Value::ResultOk(inner))
                        | (MatchPatIr::Err, Value::ResultErr(inner))
                        | (MatchPatIr::Some, Value::OptionSome(inner)) => {
                            env.push((**inner).clone());
                            trace_expr_branches(&arm.body, env, all_bricks, steps);
                            env.pop();
                            break;
                        }
                        (MatchPatIr::None, Value::OptionNone) => {
                            trace_expr_branches(&arm.body, env, all_bricks, steps);
                            break;
                        }
                        _ => {}
                    }
                }
            }
        }
        _ => {}
    }
}

fn eval_sub(
    expr: &IrExpr,
    env: &[Value],
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<Value, MirageError> {
    let params: Vec<String> = (0..env.len()).map(|i| format!("p{i}")).collect();
    let types: Vec<Ty> = vec![Ty::Int; env.len()];
    let tmp = CanonicalBrick::finalize(
        "__trace".to_string(),
        params,
        types,
        expr.ty.clone(),
        Default::default(),
        expr.clone(),
    );
    eval_brick(&tmp, env.to_vec(), all_bricks)
}

pub fn trace_brick_branches(
    brick: &CanonicalBrick,
    args: &[Value],
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Vec<BranchStep> {
    let mut env = args.to_vec();
    let mut steps = Vec::new();
    trace_expr_branches(&brick.body, &mut env, all_bricks, &mut steps);
    steps
}

#[derive(Default)]
struct DiffCounters {
    total: i64,
    unchanged: i64,
    newly_rejected: i64,
    newly_accepted: i64,
    output_changed: i64,
    samples: Vec<JsonVal>,
}

impl DiffCounters {
    fn record(
        &mut self,
        entry: &JsonVal,
        action: &str,
        raw_args: &[JsonVal],
        out_a: JsonVal,
        out_c: JsonVal,
    ) {
        self.total += 1;
        if out_a == out_c {
            self.unchanged += 1;
            return;
        }
        let a_err = out_a.get("err").is_some() || out_a.get("runtime_error").is_some();
        let c_err = out_c.get("err").is_some() || out_c.get("runtime_error").is_some();
        if !a_err && c_err {
            self.newly_rejected += 1;
        } else if a_err && !c_err {
            self.newly_accepted += 1;
        } else {
            self.output_changed += 1;
        }
        if self.samples.len() < 20 {
            self.samples.push(JsonVal::obj(vec![
                ("seq", entry.get("seq").cloned().unwrap_or(JsonVal::Null)),
                ("action", JsonVal::Str(action.to_string())),
                ("args", JsonVal::Arr(raw_args.to_vec())),
                ("active_output", out_a),
                ("candidate_output", out_c),
            ]));
        }
    }
}

fn load_slots(
    store: &WorldStore,
    hashes: &BTreeMap<String, String>,
) -> Result<BTreeMap<String, CanonicalBrick>, MirageError> {
    let mut out = BTreeMap::new();
    for (sid, h) in hashes {
        out.insert(sid.clone(), store.load_brick(h)?);
    }
    Ok(out)
}

pub fn diff_reality_wal(dir: &Path, slot_filter: Option<&str>) -> Result<JsonVal, MirageError> {
    let t0 = Instant::now();
    let store = WorldStore::open(dir);
    let m = store.load_manifest()?;
    let active_schema = store.load_schema(&m.schema_hash)?;
    let cand_schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let active_all = store.load_bricks_map(&m.active_hashes)?;
    let cand_all = store.load_bricks_map(&m.candidate_hashes)?;
    let active_slots = load_slots(&store, &m.active_hashes)?;
    let cand_slots = load_slots(&store, &m.candidate_hashes)?;
    let entries = load_jsonl_file(&store.dir().join("runtime_wal.jsonl"))?;
    let mut cnt = DiffCounters::default();
    for entry in &entries {
        let Some(action) = entry.get("action").and_then(|v| v.as_str()) else {
            continue;
        };
        if let Some(sf) = slot_filter
            && action != sf
        {
            continue;
        }
        let (Some(ab), Some(cb)) = (active_slots.get(action), cand_slots.get(action)) else {
            continue;
        };
        let empty = Vec::new();
        let raw_args = entry.get("args").and_then(|v| v.as_arr()).unwrap_or(&empty);
        let out_a = eval_slot_json(ab, raw_args, &active_schema, &active_all);
        let out_c = eval_slot_json(cb, raw_args, &cand_schema, &cand_all);
        cnt.record(entry, action, raw_args, out_a, out_c);
    }
    let changed = cnt.newly_rejected + cnt.newly_accepted + cnt.output_changed;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("total_replayed", JsonVal::Int(cnt.total)),
        ("unchanged", JsonVal::Int(cnt.unchanged)),
        ("changed", JsonVal::Int(changed)),
        ("newly_rejected", JsonVal::Int(cnt.newly_rejected)),
        ("newly_accepted", JsonVal::Int(cnt.newly_accepted)),
        ("output_changed", JsonVal::Int(cnt.output_changed)),
        ("samples", JsonVal::Arr(cnt.samples)),
        ("elapsed_ms", JsonVal::Int(t0.elapsed().as_millis() as i64)),
    ]))
}

fn eval_slot_json(
    brick: &CanonicalBrick,
    args: &[JsonVal],
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> JsonVal {
    match eval_slot_args(brick, args, schema, all_bricks) {
        Ok((v, _)) => v.to_json(),
        Err(e) => JsonVal::obj(vec![("runtime_error", JsonVal::Str(e.code))]),
    }
}

fn load_jsonl_file(path: &Path) -> Result<Vec<JsonVal>, MirageError> {
    if !path.exists() {
        return Ok(Vec::new());
    }
    let raw = fs::read_to_string(path)
        .map_err(|e| MirageError::new("W009_WAL", format!("Read jsonl failed: {e}")))?;
    let mut out = Vec::new();
    for line in raw.lines() {
        let t = line.trim();
        if !t.is_empty() {
            out.push(parse_json(t)?);
        }
    }
    Ok(out)
}

type FieldSpecs = BTreeMap<String, Vec<(Ty, Option<(i64, i64)>)>>;

fn collect_pii_field_specs(schema: &Schema) -> (BTreeSet<String>, FieldSpecs) {
    let mut names = BTreeSet::new();
    let mut specs: FieldSpecs = BTreeMap::new();
    for rdef in schema.records.values() {
        for (fname, fty) in &rdef.fields {
            if fty.contains_pii(schema) {
                names.insert(fname.clone());
                specs
                    .entry(fname.clone())
                    .or_default()
                    .push((fty.clone(), rdef.field_bound(fname)));
            }
        }
    }
    (names, specs)
}

fn scrub_hash_u64(raw: &JsonVal) -> (String, u64) {
    let compact = raw.to_compact_string();
    let digest = domain_hash_hex("mirage.pii.scrub.v1", compact.as_bytes());
    let val = u64::from_str_radix(&digest[..16], 16).unwrap_or(0);
    (digest, val)
}

fn map_int_to_range(hash: u64, bound: Option<(i64, i64)>) -> i64 {
    let (lo, hi) = bound.unwrap_or((0, 999_999));
    if lo >= hi {
        return lo;
    }
    let span = (i128::from(hi) - i128::from(lo)) as u128 + 1;
    let offset = (u128::from(hash) % span) as i128;
    (i128::from(lo) + offset) as i64
}

fn scrub_pii_leaf(
    raw: &JsonVal,
    ty: &Ty,
    bound: Option<(i64, i64)>,
    schema: &Schema,
    count: &mut usize,
) -> JsonVal {
    *count += 1;
    let (digest, hash) = scrub_hash_u64(raw);
    match ty {
        Ty::Int | Ty::Budget => JsonVal::Int(map_int_to_range(hash, bound)),
        Ty::Bool => JsonVal::Bool((hash & 1) == 1),
        Ty::Enum(en) => schema
            .enums
            .get(en)
            .filter(|ed| !ed.variants.is_empty())
            .map(|ed| JsonVal::Str(ed.variants[(hash as usize) % ed.variants.len()].clone()))
            .unwrap_or_else(|| JsonVal::Str(format!("[SCRUBBED_PII_{}]", &digest[..8]))),
        Ty::Bytes => JsonVal::Str(format!("scrub_{}", &digest[..8])),
        _ => JsonVal::Str(format!("[SCRUBBED_PII_{}]", &digest[..8])),
    }
}

fn scrub_by_ty(
    jv: &JsonVal,
    ty: &Ty,
    bound: Option<(i64, i64)>,
    schema: &Schema,
    in_pii: bool,
    count: &mut usize,
) -> JsonVal {
    match ty {
        Ty::Pii(inner) => scrub_by_ty(jv, inner, bound, schema, true, count),
        Ty::Trusted(inner) | Ty::Untrusted(inner) => {
            scrub_by_ty(jv, inner, bound, schema, in_pii, count)
        }
        Ty::Record(rname) => scrub_record_by_ty(jv, rname, schema, in_pii, count),
        Ty::Option(inner) => match jv {
            JsonVal::Null => JsonVal::Null,
            other => match other.get("some") {
                Some(sv) => JsonVal::obj(vec![(
                    "some",
                    scrub_by_ty(sv, inner, bound, schema, in_pii, count),
                )]),
                None => scrub_by_ty(other, inner, bound, schema, in_pii, count),
            },
        },
        Ty::Result(ok_t, err_t) => match jv.as_obj() {
            Some(obj) if obj.contains_key("ok") => JsonVal::obj(vec![(
                "ok",
                scrub_by_ty(&obj["ok"], ok_t, None, schema, in_pii, count),
            )]),
            Some(obj) if obj.contains_key("err") => JsonVal::obj(vec![(
                "err",
                scrub_by_ty(&obj["err"], err_t, None, schema, in_pii, count),
            )]),
            _ => jv.clone(),
        },
        Ty::List(el) => match jv.as_arr() {
            Some(xs) => JsonVal::Arr(
                xs.iter()
                    .map(|x| scrub_by_ty(x, el, None, schema, in_pii, count))
                    .collect(),
            ),
            None => jv.clone(),
        },
        Ty::Map(_, vt) => match jv.as_obj() {
            Some(map) => JsonVal::Obj(
                map.iter()
                    .map(|(k, v)| (k.clone(), scrub_by_ty(v, vt, None, schema, in_pii, count)))
                    .collect(),
            ),
            None => jv.clone(),
        },
        _ if in_pii => scrub_pii_leaf(jv, ty, bound, schema, count),
        _ => jv.clone(),
    }
}

fn scrub_record_by_ty(
    jv: &JsonVal,
    rname: &str,
    schema: &Schema,
    in_pii: bool,
    count: &mut usize,
) -> JsonVal {
    let (Some(obj), Some(rdef)) = (jv.as_obj(), schema.records.get(rname)) else {
        return jv.clone();
    };
    let mut out = BTreeMap::new();
    for (k, v) in obj {
        if let Some((_, fty)) = rdef.fields.iter().find(|(fnm, _)| fnm == k) {
            let b = rdef.field_bound(k);
            out.insert(k.clone(), scrub_by_ty(v, fty, b, schema, in_pii, count));
        } else {
            out.insert(k.clone(), v.clone());
        }
    }
    JsonVal::Obj(out)
}

fn match_record_for_obj<'a>(
    map: &BTreeMap<String, JsonVal>,
    schema: &'a Schema,
) -> Option<&'a str> {
    if map.is_empty() {
        return None;
    }
    for (rname, rdef) in &schema.records {
        if rdef.fields.len() == map.len() && rdef.fields.iter().all(|(f, _)| map.contains_key(f)) {
            return Some(rname.as_str());
        }
    }
    None
}

fn unwrap_pii(mut t: &Ty) -> &Ty {
    while let Ty::Pii(i) | Ty::Trusted(i) | Ty::Untrusted(i) = t {
        t = i;
    }
    t
}

fn pick_field_spec<'a>(
    v: &JsonVal,
    candidates: &'a [(Ty, Option<(i64, i64)>)],
) -> &'a (Ty, Option<(i64, i64)>) {
    candidates
        .iter()
        .find(|(ty, _)| {
            matches!(
                (v, unwrap_pii(ty)),
                (JsonVal::Int(_), Ty::Int | Ty::Budget)
                    | (JsonVal::Bool(_), Ty::Bool)
                    | (JsonVal::Str(_), Ty::Str | Ty::Bytes | Ty::Enum(_))
                    | (JsonVal::Arr(_), Ty::List(_))
                    | (
                        JsonVal::Obj(_),
                        Ty::Record(_) | Ty::Map(_, _) | Ty::Result(_, _)
                    )
                    | (_, Ty::Option(_))
            )
        })
        .unwrap_or(&candidates[0])
}

fn scrub_untyped_json(
    jv: &JsonVal,
    specs: &FieldSpecs,
    schema: &Schema,
    count: &mut usize,
) -> JsonVal {
    match jv {
        JsonVal::Obj(map) => {
            if let Some(rname) = match_record_for_obj(map, schema) {
                return scrub_record_by_ty(jv, rname, schema, false, count);
            }
            let mut out = BTreeMap::new();
            for (k, v) in map {
                if let Some(cands) = specs.get(k) {
                    let (ty, bound) = pick_field_spec(v, cands);
                    out.insert(k.clone(), scrub_by_ty(v, ty, *bound, schema, false, count));
                } else {
                    out.insert(k.clone(), scrub_untyped_json(v, specs, schema, count));
                }
            }
            JsonVal::Obj(out)
        }
        JsonVal::Arr(xs) => JsonVal::Arr(
            xs.iter()
                .map(|x| scrub_untyped_json(x, specs, schema, count))
                .collect(),
        ),
        other => other.clone(),
    }
}

fn scrub_wal_entry(
    entry: &JsonVal,
    slots: &BTreeMap<String, CanonicalBrick>,
    specs: &FieldSpecs,
    schema: &Schema,
    count: &mut usize,
) -> JsonVal {
    let Some(map) = entry.as_obj() else {
        return scrub_untyped_json(entry, specs, schema, count);
    };
    let brick = map
        .get("action")
        .and_then(JsonVal::as_str)
        .and_then(|a| slots.get(a));
    let mut out = BTreeMap::new();
    for (k, v) in map {
        if k == "args"
            && let (Some(arr), Some(b)) = (v.as_arr(), brick)
        {
            let scrubbed_args = arr
                .iter()
                .enumerate()
                .map(|(i, arg)| match b.param_types.get(i) {
                    Some(ty) => scrub_by_ty(arg, ty, None, schema, false, count),
                    None => scrub_untyped_json(arg, specs, schema, count),
                })
                .collect();
            out.insert(k.clone(), JsonVal::Arr(scrubbed_args));
        } else if k == "output"
            && let Some(b) = brick
        {
            out.insert(
                k.clone(),
                scrub_by_ty(v, &b.return_ty, None, schema, false, count),
            );
        } else {
            out.insert(k.clone(), scrub_untyped_json(v, specs, schema, count));
        }
    }
    JsonVal::Obj(out)
}

fn copy_dir_files(src: &Path, dst: &Path) -> Result<usize, MirageError> {
    fs::create_dir_all(dst)
        .map_err(|e| MirageError::new("IO001_DIR", format!("mkdir failed: {e}")))?;
    let mut copied = 0usize;
    for entry in fs::read_dir(src)
        .map_err(|e| MirageError::new("IO009_READ", format!("read_dir failed: {e}")))?
    {
        let entry =
            entry.map_err(|e| MirageError::new("IO009_READ", format!("dir entry failed: {e}")))?;
        let path = entry.path();
        if path.is_file()
            && let Some(name) = path.file_name()
        {
            fs::copy(&path, dst.join(name))
                .map_err(|e| MirageError::new("IO002_WRITE", format!("copy failed: {e}")))?;
            copied += 1;
        }
    }
    Ok(copied)
}

struct ScrubCtx<'a> {
    scrub_pii: bool,
    specs: &'a FieldSpecs,
    schema: &'a Schema,
    slots: &'a BTreeMap<String, CanonicalBrick>,
}

fn clone_jsonl_files(
    src_root: &Path,
    dst_root: &Path,
    ctx: &ScrubCtx<'_>,
    scrubbed_count: &mut usize,
) -> Result<usize, MirageError> {
    let mut wal_cloned = 0usize;
    for jname in ["wal.jsonl", "runtime_wal.jsonl"] {
        let sp = src_root.join(jname);
        if sp.exists() {
            let entries = load_jsonl_file(&sp)?;
            let mut lines = String::new();
            for e in &entries {
                let out = if ctx.scrub_pii {
                    if jname == "runtime_wal.jsonl" {
                        scrub_wal_entry(e, ctx.slots, ctx.specs, ctx.schema, scrubbed_count)
                    } else {
                        scrub_untyped_json(e, ctx.specs, ctx.schema, scrubbed_count)
                    }
                } else {
                    e.clone()
                };
                lines.push_str(&out.to_compact_string());
                lines.push('\n');
                wal_cloned += 1;
            }
            fs::write(dst_root.join(jname), lines).map_err(|e| {
                MirageError::new("IO002_WRITE", format!("Write {jname} failed: {e}"))
            })?;
        }
    }
    Ok(wal_cloned)
}

fn load_clone_slots(
    store: &WorldStore,
    hashes: &BTreeMap<String, String>,
) -> Result<BTreeMap<String, CanonicalBrick>, MirageError> {
    let mut slots = BTreeMap::new();
    for (sid, h) in hashes {
        slots.insert(sid.clone(), store.load_brick(h)?);
    }
    Ok(slots)
}

pub fn clone_world(
    src_dir: &Path,
    dst_dir: &Path,
    scrub_pii: bool,
) -> Result<JsonVal, MirageError> {
    let src_store = WorldStore::open(src_dir);
    let _guard = src_store.lock()?;
    let m = src_store.load_manifest()?;
    let schema = src_store.load_schema(&m.schema_hash)?;
    let slots = load_clone_slots(&src_store, &m.active_hashes)?;
    let dst_root = dst_dir.join(".mirage");
    let cas_copied = copy_dir_files(&src_store.dir().join("cas"), &dst_root.join("cas"))?;
    atomic_write_json(&dst_root.join("world.json"), &m.to_json())?;
    let (pii_fields, specs) = if scrub_pii {
        collect_pii_field_specs(&schema)
    } else {
        (BTreeSet::new(), BTreeMap::new())
    };
    let mut scrubbed_count = 0usize;
    for fname in [
        "snapshot.json",
        "snapshot_prev.json",
        "runtime_base_snapshot.json",
        "scars.json",
        "obligations.json",
        "impact.json",
        "sector2.json",
    ] {
        let sp = src_store.dir().join(fname);
        if sp.exists() {
            let raw = fs::read_to_string(&sp)
                .map_err(|e| MirageError::new("IO009_READ", format!("Read {fname} failed: {e}")))?;
            let jv = parse_json(&raw)?;
            let out = if scrub_pii {
                scrub_untyped_json(&jv, &specs, &schema, &mut scrubbed_count)
            } else {
                jv
            };
            atomic_write_json(&dst_root.join(fname), &out)?;
        }
    }
    let ctx = ScrubCtx {
        scrub_pii,
        specs: &specs,
        schema: &schema,
        slots: &slots,
    };
    let wal_cloned = clone_jsonl_files(src_store.dir(), &dst_root, &ctx, &mut scrubbed_count)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("dst_dir", JsonVal::Str(dst_dir.display().to_string())),
        ("scrub_pii", JsonVal::Bool(scrub_pii)),
        ("cas_files_copied", JsonVal::Int(cas_copied as i64)),
        (
            "pii_schema_fields",
            JsonVal::Arr(pii_fields.into_iter().map(JsonVal::Str).collect()),
        ),
        ("pii_values_scrubbed", JsonVal::Int(scrubbed_count as i64)),
        ("wal_entries_cloned", JsonVal::Int(wal_cloned as i64)),
    ]))
}
