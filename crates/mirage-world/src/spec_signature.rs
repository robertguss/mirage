use mirage_core::json::JsonVal;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::{Schema, Ty};
use std::collections::{BTreeMap, BTreeSet};

struct SigCollector<'a> {
    schema: &'a Schema,
    inputs: Vec<JsonVal>,
    preconditions: Vec<JsonVal>,
    enum_legend: BTreeMap<String, JsonVal>,
    omitted_fields: Vec<JsonVal>,
}

fn bound_precond(name: &str, op: &str, bound: i64) -> JsonVal {
    JsonVal::obj(vec![
        ("op", JsonVal::Str(op.to_string())),
        (
            "args",
            JsonVal::Arr(vec![JsonVal::Str(name.to_string()), JsonVal::Int(bound)]),
        ),
    ])
}

impl<'a> SigCollector<'a> {
    fn push_input(&mut self, name: &str, ty: &str) {
        self.inputs.push(JsonVal::obj(vec![
            ("name", JsonVal::Str(name.to_string())),
            ("ty", JsonVal::Str(ty.to_string())),
        ]));
    }

    fn push_omitted(&mut self, name: &str, ty: &Ty) {
        self.omitted_fields.push(JsonVal::obj(vec![
            ("name", JsonVal::Str(name.to_string())),
            ("ty", JsonVal::Str(ty.canonical_str())),
        ]));
    }

    fn collect_ty(
        &mut self,
        prefix: &str,
        ty: &Ty,
        bounds: Option<(i64, i64)>,
        seen_records: &mut BTreeSet<String>,
    ) {
        match ty {
            Ty::Int => {
                self.push_input(prefix, "Int");
                if let Some((lo, hi)) = bounds {
                    self.preconditions.push(bound_precond(prefix, ">=", lo));
                    self.preconditions.push(bound_precond(prefix, "<=", hi));
                }
            }
            Ty::Bool => self.push_input(prefix, "Bool"),
            Ty::Trusted(inner) | Ty::Untrusted(inner) | Ty::Pii(inner) => {
                self.collect_ty(prefix, inner, bounds, seen_records);
            }
            Ty::Enum(ename) => self.collect_enum(prefix, ename),
            Ty::Record(rname) => self.collect_record(prefix, rname, seen_records),
            Ty::Str
            | Ty::Bytes
            | Ty::Budget
            | Ty::Option(_)
            | Ty::Result(_, _)
            | Ty::List(_)
            | Ty::Map(_, _) => self.push_omitted(prefix, ty),
        }
    }

    fn collect_enum(&mut self, prefix: &str, ename: &str) {
        self.push_input(prefix, "Int");
        let Some(edef) = self.schema.enums.get(ename) else {
            return;
        };
        let hi = edef.variants.len().saturating_sub(1) as i64;
        self.preconditions.push(bound_precond(prefix, ">=", 0));
        self.preconditions.push(bound_precond(prefix, "<=", hi));
        let mut legend = BTreeMap::new();
        for (idx, variant) in edef.variants.iter().enumerate() {
            legend.insert(variant.clone(), JsonVal::Int(idx as i64));
        }
        self.enum_legend
            .insert(prefix.to_string(), JsonVal::Obj(legend));
    }

    fn collect_record(&mut self, prefix: &str, rname: &str, seen_records: &mut BTreeSet<String>) {
        if !seen_records.insert(rname.to_string()) {
            self.push_omitted(prefix, &Ty::Record(rname.to_string()));
            return;
        }
        if let Some(rdef) = self.schema.records.get(rname) {
            for (fname, fty) in &rdef.fields {
                let next_name = format!("{prefix}_{fname}");
                self.collect_ty(&next_name, fty, rdef.field_bound(fname), seen_records);
            }
        }
        seen_records.remove(rname);
    }
}

pub fn emit_brick_spec_signature(
    slot_id: &str,
    brick: &CanonicalBrick,
    schema: &Schema,
) -> JsonVal {
    let mut collector = SigCollector {
        schema,
        inputs: Vec::new(),
        preconditions: Vec::new(),
        enum_legend: BTreeMap::new(),
        omitted_fields: Vec::new(),
    };
    let mut seen_records = BTreeSet::new();
    for (name, ty) in brick.param_names.iter().zip(brick.param_types.iter()) {
        collector.collect_ty(name, ty, None, &mut seen_records);
    }
    JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("box", JsonVal::Str(slot_id.to_string())),
        ("brick", JsonVal::Str(brick.name.clone())),
        ("inputs", JsonVal::Arr(collector.inputs)),
        ("preconditions", JsonVal::Arr(collector.preconditions)),
        ("enum_legend", JsonVal::Obj(collector.enum_legend)),
        ("omitted_fields", JsonVal::Arr(collector.omitted_fields)),
    ])
}
