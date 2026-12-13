use crate::eval::Value;
use crate::obligation::{ObligationKind, ObligationRecord, ObligationStatus};
use crate::trajectory::{StateBinding, Trajectory, TrajectoryStep};
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::{Schema, Ty};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FieldFill {
    pub record: String,
    pub field: String,
    pub value: JsonVal,
}

impl FieldFill {
    pub fn parse(raw: &str) -> Result<Self, MirageError> {
        let err = |msg: String| MirageError::new("W016_OBLIGATION", msg);
        let (lhs, rhs) = raw.split_once('=').ok_or_else(|| {
            err(format!(
                "Invalid --fill '{raw}'; expected Record.field=json"
            ))
        })?;
        let mut parts = lhs.split('.');
        let record = parts.next().unwrap_or("").trim();
        let field = parts.next().unwrap_or("").trim();
        if record.is_empty() || field.is_empty() || parts.next().is_some() {
            return Err(err(format!(
                "Invalid --fill target '{lhs}'; expected Record.field"
            )));
        }
        let value = parse_json(rhs.trim())?;
        Ok(Self {
            record: record.to_string(),
            field: field.to_string(),
            value,
        })
    }
}

#[derive(Debug, Clone)]
pub struct MigrationSummary {
    pub migrated_ids: Vec<String>,
    pub unchanged_ids: Vec<String>,
    pub skipped_superseded: usize,
}

fn validate_enum_membership(val: &Value, schema: &Schema) -> Result<(), MirageError> {
    match val {
        Value::Enum { name, variant } => {
            let edef = schema.enums.get(name).ok_or_else(|| {
                MirageError::new("W016_OBLIGATION", format!("Unknown enum '{name}'"))
            })?;
            if !edef.variants.iter().any(|v| v == variant) {
                return Err(MirageError::new(
                    "W016_OBLIGATION",
                    format!("Unknown variant '{variant}' for enum '{name}'"),
                ));
            }
            Ok(())
        }
        Value::List(xs) => {
            for x in xs {
                validate_enum_membership(x, schema)?;
            }
            Ok(())
        }
        Value::Map(m) => {
            for v in m.values() {
                validate_enum_membership(v, schema)?;
            }
            Ok(())
        }
        Value::Record { fields, .. } => {
            for v in fields.values() {
                validate_enum_membership(v, schema)?;
            }
            Ok(())
        }
        Value::OptionSome(v) | Value::ResultOk(v) | Value::ResultErr(v) => {
            validate_enum_membership(v, schema)
        }
        Value::Int(_)
        | Value::Bool(_)
        | Value::Str(_)
        | Value::Bytes(_)
        | Value::Budget(_)
        | Value::OptionNone => Ok(()),
    }
}

pub fn validate_fills(fills: &[FieldFill], schema: &Schema) -> Result<(), MirageError> {
    if fills.is_empty() {
        return Err(MirageError::new(
            "W016_OBLIGATION",
            "Migration requires at least one --fill Record.field=json",
        ));
    }
    let mut seen = BTreeSet::new();
    for fill in fills {
        let key = (fill.record.as_str(), fill.field.as_str());
        if !seen.insert(key) {
            return Err(MirageError::new(
                "W016_OBLIGATION",
                format!("Duplicate --fill for '{}.{}'", fill.record, fill.field),
            ));
        }
        let rdef = schema.records.get(&fill.record).ok_or_else(|| {
            MirageError::new(
                "W016_OBLIGATION",
                format!("Unknown record '{}' in candidate schema", fill.record),
            )
        })?;
        let (_, fty) = rdef
            .fields
            .iter()
            .find(|(n, _)| n == &fill.field)
            .ok_or_else(|| {
                MirageError::new(
                    "W016_OBLIGATION",
                    format!(
                        "Unknown field '{}.{}' in candidate schema",
                        fill.record, fill.field
                    ),
                )
            })?;
        let decoded = Value::from_json(&fill.value, fty, schema).map_err(|e| {
            MirageError::new(
                "W016_OBLIGATION",
                format!(
                    "Default value for '{}.{}' failed schema check: {}",
                    fill.record, fill.field, e.message
                ),
            )
        })?;
        validate_enum_membership(&decoded, schema)?;
        if let Some((lo, hi)) = rdef.field_bound(&fill.field) {
            let n = decoded.as_i64()?;
            if n < lo || n > hi {
                return Err(MirageError::new(
                    "W016_OBLIGATION",
                    format!(
                        "Default value {n} for '{}.{}' outside [{lo}..={hi}]",
                        fill.record, fill.field
                    ),
                ));
            }
        }
    }
    Ok(())
}

fn apply_fills_record(jv: &mut JsonVal, rname: &str, schema: &Schema, fills: &[FieldFill]) -> bool {
    let JsonVal::Obj(map) = jv else {
        return false;
    };
    let mut changed = false;
    for fill in fills {
        if fill.record == *rname && !map.contains_key(&fill.field) {
            map.insert(fill.field.clone(), fill.value.clone());
            changed = true;
        }
    }
    if let Some(rdef) = schema.records.get(rname) {
        for (fname, fty) in &rdef.fields {
            if let Some(fval) = map.get_mut(fname)
                && apply_fills_by_ty(fval, fty, schema, fills)
            {
                changed = true;
            }
        }
    }
    changed
}

fn apply_fills_by_ty(jv: &mut JsonVal, ty: &Ty, schema: &Schema, fills: &[FieldFill]) -> bool {
    match ty {
        Ty::Trusted(inner) | Ty::Untrusted(inner) | Ty::Pii(inner) => {
            apply_fills_by_ty(jv, inner, schema, fills)
        }
        Ty::Record(rname) => apply_fills_record(jv, rname, schema, fills),
        Ty::Option(inner) => match jv {
            JsonVal::Null => false,
            JsonVal::Obj(map) if map.contains_key("some") => map
                .get_mut("some")
                .is_some_and(|v| apply_fills_by_ty(v, inner, schema, fills)),
            other if !matches!(inner.as_ref(), Ty::Option(_)) => {
                apply_fills_by_ty(other, inner, schema, fills)
            }
            _ => false,
        },
        Ty::Result(ok_t, err_t) => {
            let JsonVal::Obj(map) = jv else {
                return false;
            };
            let mut changed = false;
            if let Some(v) = map.get_mut("ok")
                && apply_fills_by_ty(v, ok_t, schema, fills)
            {
                changed = true;
            }
            if let Some(v) = map.get_mut("err")
                && apply_fills_by_ty(v, err_t, schema, fills)
            {
                changed = true;
            }
            changed
        }
        Ty::List(inner) => {
            let JsonVal::Arr(xs) = jv else {
                return false;
            };
            let mut changed = false;
            for item in xs {
                if apply_fills_by_ty(item, inner, schema, fills) {
                    changed = true;
                }
            }
            changed
        }
        Ty::Map(_, val_t) => {
            let JsonVal::Obj(map) = jv else {
                return false;
            };
            let mut changed = false;
            for v in map.values_mut() {
                if apply_fills_by_ty(v, val_t, schema, fills) {
                    changed = true;
                }
            }
            changed
        }
        Ty::Int | Ty::Bool | Ty::Str | Ty::Bytes | Ty::Budget | Ty::Enum(_) => false,
    }
}

fn step_bindings(step: &TrajectoryStep) -> Vec<StateBinding> {
    let mut bindings = step.state_inputs.clone();
    if let Some(index) = step.state_arg_index
        && let Some(key) = &step.state_key
    {
        bindings.push(StateBinding {
            index,
            key: key.clone(),
        });
    }
    bindings.sort_by_key(|b| b.index);
    bindings
}

fn migrate_step_args(
    step: &mut TrajectoryStep,
    brick: &CanonicalBrick,
    bindings: &[StateBinding],
    schema: &Schema,
    fills: &[FieldFill],
) -> bool {
    let mut changed = false;
    let bound_indices: BTreeSet<usize> = bindings.iter().map(|b| b.index).collect();
    if step.args.len() == brick.param_types.len() {
        for (idx, (arg, ty)) in step.args.iter_mut().zip(&brick.param_types).enumerate() {
            if !bound_indices.contains(&idx) && apply_fills_by_ty(arg, ty, schema, fills) {
                changed = true;
            }
        }
    } else if step.args.len() + bindings.len() == brick.param_types.len() {
        let mut arg_pos = 0usize;
        for (idx, ty) in brick.param_types.iter().enumerate() {
            if bound_indices.contains(&idx) {
                continue;
            }
            if let Some(arg) = step.args.get_mut(arg_pos)
                && apply_fills_by_ty(arg, ty, schema, fills)
            {
                changed = true;
            }
            arg_pos += 1;
        }
    }
    changed
}

fn migrate_trajectory(
    traj: &mut Trajectory,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
    fills: &[FieldFill],
) -> bool {
    let mut state_types: BTreeMap<String, Ty> = BTreeMap::new();
    let mut changed = false;
    for step in &mut traj.steps {
        let Some(brick) = slot_bricks.get(&step.box_id) else {
            continue;
        };
        let bindings = step_bindings(step);
        for b in &bindings {
            if let Some(ty) = brick.param_types.get(b.index) {
                state_types
                    .entry(b.key.clone())
                    .or_insert_with(|| ty.clone());
            }
        }
        if migrate_step_args(step, brick, &bindings, schema, fills) {
            changed = true;
        }
    }
    for (key, ty) in &state_types {
        if let Some(val) = traj.initial_state.get_mut(key)
            && apply_fills_by_ty(val, ty, schema, fills)
        {
            changed = true;
        }
    }
    changed
}

pub fn migrate_obligations_in_memory(
    records: &mut [ObligationRecord],
    fills: &[FieldFill],
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
    now_ms: i64,
) -> Result<MigrationSummary, MirageError> {
    validate_fills(fills, schema)?;
    let mut migrated_ids = Vec::new();
    let mut unchanged_ids = Vec::new();
    let mut skipped_superseded = 0usize;
    for rec in records {
        if rec.status == ObligationStatus::Superseded {
            skipped_superseded += 1;
            continue;
        }
        let changed = match &mut rec.kind {
            ObligationKind::Forbidden { trajectory, .. }
            | ObligationKind::Capability { trajectory, .. } => {
                migrate_trajectory(trajectory, slot_bricks, schema, fills)
            }
            ObligationKind::PairedEquivalence {
                primary, control, ..
            } => {
                let p = migrate_trajectory(primary, slot_bricks, schema, fills);
                let c = migrate_trajectory(control, slot_bricks, schema, fills);
                p || c
            }
        };
        if changed {
            rec.updated_ms = now_ms;
            migrated_ids.push(rec.id.clone());
        } else {
            unchanged_ids.push(rec.id.clone());
        }
    }
    Ok(MigrationSummary {
        migrated_ids,
        unchanged_ids,
        skipped_superseded,
    })
}
