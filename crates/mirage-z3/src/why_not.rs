use crate::solver::{Z3Status, run_z3_smt2};
use crate::verify::{
    SmtCtx, SmtVal, build_base_smt, mangle_param, remap_model, smt_int, smt_str_lit,
};
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::{Schema, Ty};
use std::collections::BTreeMap;
use std::time::Instant;

#[derive(Debug, Clone)]
pub struct CounterfactualDelta {
    pub param: String,
    pub original: JsonVal,
    pub counterfactual: JsonVal,
}

#[derive(Debug, Clone)]
pub struct WhyNotReport {
    pub counterfactual_found: bool,
    pub target: String,
    pub deltas: Vec<CounterfactualDelta>,
    pub counterfactual_inputs: BTreeMap<String, JsonVal>,
    pub elapsed_ms: i64,
}

impl WhyNotReport {
    pub fn to_json(&self) -> JsonVal {
        let ds: Vec<JsonVal> = self
            .deltas
            .iter()
            .map(|d| {
                JsonVal::obj(vec![
                    ("param", JsonVal::Str(d.param.clone())),
                    ("from", d.original.clone()),
                    ("to", d.counterfactual.clone()),
                ])
            })
            .collect();
        JsonVal::obj(vec![
            (
                "counterfactual_found",
                JsonVal::Bool(self.counterfactual_found),
            ),
            ("target", JsonVal::Str(self.target.clone())),
            ("minimal_deltas", JsonVal::Arr(ds)),
            (
                "counterfactual_inputs",
                JsonVal::Obj(self.counterfactual_inputs.clone()),
            ),
            ("elapsed_ms", JsonVal::Int(self.elapsed_ms)),
        ])
    }
}

fn push_soft(
    softs: &mut Vec<String>,
    orig_leaves: &mut BTreeMap<String, JsonVal>,
    sym: &str,
    smt_lit: String,
    orig_name: String,
    val: JsonVal,
) {
    softs.push(format!("(assert-soft (= {sym} {smt_lit}) :weight 1)"));
    orig_leaves.insert(orig_name, val);
}

fn emit_scalar_soft(
    sym_val: &SmtVal,
    orig_jv: &JsonVal,
    ty: &Ty,
    schema: &Schema,
    orig_name: &str,
    softs: &mut Vec<String>,
    orig_leaves: &mut BTreeMap<String, JsonVal>,
) {
    let entry = match (sym_val, ty) {
        (SmtVal::Atom(s), Ty::Int | Ty::Budget) => orig_jv
            .as_i64()
            .map(|n| (s.as_str(), smt_int(n), JsonVal::Int(n))),
        (SmtVal::Atom(s), Ty::Bool) => orig_jv.as_bool().map(|b| {
            let lit = if b { "true" } else { "false" }.to_string();
            (s.as_str(), lit, JsonVal::Bool(b))
        }),
        (SmtVal::Atom(s), Ty::Enum(ename)) => orig_jv
            .as_str()
            .and_then(|var| {
                schema
                    .enums
                    .get(ename)?
                    .variants
                    .iter()
                    .position(|v| v == var)
            })
            .map(|idx| (s.as_str(), idx.to_string(), JsonVal::Int(idx as i64))),
        (SmtVal::Str(s), Ty::Str) => orig_jv
            .as_str()
            .map(|st| (s.as_str(), smt_str_lit(st), JsonVal::Str(st.to_string()))),
        _ => None,
    };
    if let Some((sym, lit, val)) = entry {
        push_soft(softs, orig_leaves, sym, lit, orig_name.to_string(), val);
    }
}

fn emit_soft_constraints(
    sym_val: &SmtVal,
    orig_jv: &JsonVal,
    ty: &Ty,
    schema: &Schema,
    orig_name: &str,
    softs: &mut Vec<String>,
    orig_leaves: &mut BTreeMap<String, JsonVal>,
) {
    match (sym_val, ty) {
        (SmtVal::Rec(fields), Ty::Record(rname)) => {
            if let (Some(obj), Some(rdef)) = (orig_jv.as_obj(), schema.records.get(rname)) {
                for (fname, fty) in &rdef.fields {
                    if let (Some(fsv), Some(fjv)) = (fields.get(fname), obj.get(fname)) {
                        let sub = format!("{orig_name}__{fname}");
                        emit_soft_constraints(fsv, fjv, fty, schema, &sub, softs, orig_leaves);
                    }
                }
            }
        }
        (SmtVal::Opt { is_some, val }, Ty::Option(inner)) => {
            let some_flag = !matches!(orig_jv, JsonVal::Null);
            let lit = if some_flag { "true" } else { "false" }.to_string();
            push_soft(
                softs,
                orig_leaves,
                is_some,
                lit,
                format!("{orig_name}__is_some"),
                JsonVal::Bool(some_flag),
            );
            if let Some(sv) = orig_jv.get("some") {
                let sub = format!("{orig_name}__val");
                emit_soft_constraints(val, sv, inner, schema, &sub, softs, orig_leaves);
            }
        }
        (sv, Ty::Trusted(inner) | Ty::Untrusted(inner) | Ty::Pii(inner)) => {
            emit_soft_constraints(sv, orig_jv, inner, schema, orig_name, softs, orig_leaves);
        }
        _ => emit_scalar_soft(sym_val, orig_jv, ty, schema, orig_name, softs, orig_leaves),
    }
}

fn target_smt_constraint(
    res_val: &SmtVal,
    ret_ty: &Ty,
    want_val: Option<&JsonVal>,
    schema: &Schema,
) -> Option<(String, String)> {
    if let Some(wv) = want_val
        && let Some(eq) = smt_matches_json(res_val, wv, ret_ty, schema)
    {
        return Some((format!("result == {}", wv.to_compact_string()), eq));
    }
    match res_val {
        SmtVal::Res { is_ok, .. } => Some(("Result::Ok".to_string(), is_ok.clone())),
        SmtVal::Opt { is_some, .. } => Some(("Option::Some".to_string(), is_some.clone())),
        SmtVal::Atom(s) if matches!(ret_ty, Ty::Bool) => {
            Some(("result == true".to_string(), s.clone()))
        }
        _ => None,
    }
}

fn smt_matches_json(sv: &SmtVal, jv: &JsonVal, ty: &Ty, schema: &Schema) -> Option<String> {
    match (sv, ty) {
        (SmtVal::Atom(s), Ty::Int | Ty::Budget) => {
            jv.as_i64().map(|n| format!("(= {s} {})", smt_int(n)))
        }
        (SmtVal::Atom(s), Ty::Bool) => jv
            .as_bool()
            .map(|b| format!("(= {s} {})", if b { "true" } else { "false" })),
        (SmtVal::Atom(s), Ty::Enum(en)) => {
            let var = jv.as_str()?;
            let idx = schema
                .enums
                .get(en)?
                .variants
                .iter()
                .position(|v| v == var)?;
            Some(format!("(= {s} {idx})"))
        }
        (SmtVal::Str(s), Ty::Str) => jv.as_str().map(|st| format!("(= {s} {})", smt_str_lit(st))),
        (SmtVal::Res { is_ok, ok_v, err_v }, Ty::Result(ok_t, err_t)) => {
            if let Some(ov) = jv.get("ok") {
                let inner = smt_matches_json(ok_v, ov, ok_t, schema)?;
                Some(format!("(and {is_ok} {inner})"))
            } else if let Some(ev) = jv.get("err") {
                let inner = smt_matches_json(err_v, ev, err_t, schema)?;
                Some(format!("(and (not {is_ok}) {inner})"))
            } else {
                None
            }
        }
        (SmtVal::Opt { is_some, val }, Ty::Option(inner_t)) => match jv {
            JsonVal::Null => Some(format!("(not {is_some})")),
            other => {
                let target = other.get("some").unwrap_or(other);
                let inner = smt_matches_json(val, target, inner_t, schema)?;
                Some(format!("(and {is_some} {inner})"))
            }
        },
        (s, Ty::Trusted(inner) | Ty::Untrusted(inner) | Ty::Pii(inner)) => {
            smt_matches_json(s, jv, inner, schema)
        }
        _ => None,
    }
}

fn build_why_not_script(ctx: &SmtCtx<'_>, target_expr: &str, softs: &[String]) -> String {
    let mut script = build_base_smt(ctx);
    for ob in &ctx.obligations {
        script.push_str(&format!("(assert (=> {} {}))\n", ob.path_cond, ob.goal));
    }
    script.push_str(&format!("(assert {target_expr})\n"));
    for s in softs {
        script.push_str(s);
        script.push('\n');
    }
    script.push_str("(check-sat)\n(get-model)\n");
    script
}

fn diff_orig_and_model(
    orig_leaves: &BTreeMap<String, JsonVal>,
    model: &BTreeMap<String, JsonVal>,
) -> Vec<CounterfactualDelta> {
    let mut deltas = Vec::new();
    for (k, orig_v) in orig_leaves {
        if let Some(new_v) = model.get(k)
            && new_v != orig_v
        {
            deltas.push(CounterfactualDelta {
                param: k.clone(),
                original: orig_v.clone(),
                counterfactual: new_v.clone(),
            });
        }
    }
    deltas
}

fn empty_why_not(target: String, t0: Instant) -> WhyNotReport {
    WhyNotReport {
        counterfactual_found: false,
        target,
        deltas: Vec::new(),
        counterfactual_inputs: BTreeMap::new(),
        elapsed_ms: t0.elapsed().as_millis() as i64,
    }
}

pub fn analyze_why_not_z3(
    brick: &CanonicalBrick,
    orig_args: &[JsonVal],
    want_val: Option<&JsonVal>,
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    timeout_ms: Option<u64>,
) -> Result<WhyNotReport, MirageError> {
    let t0 = Instant::now();
    let mut ctx = SmtCtx::new(schema, all_bricks);
    let mut softs = Vec::new();
    let mut orig_leaves = BTreeMap::new();
    for (idx, ((pname, pty), orig_jv)) in brick
        .param_names
        .iter()
        .zip(brick.param_types.iter())
        .zip(orig_args.iter())
        .enumerate()
    {
        let sym = mangle_param(idx, pname);
        ctx.mangled_to_orig.insert(sym.clone(), pname.clone());
        let sv = ctx.declare_ty(&sym, pty, "true");
        emit_soft_constraints(
            &sv,
            orig_jv,
            pty,
            schema,
            pname,
            &mut softs,
            &mut orig_leaves,
        );
        ctx.env.push(sv);
    }
    for req in &brick.contract.requires {
        if let Some(ra) = ctx.encode(req, "true").as_atom() {
            ctx.assumes.push(ra.to_string());
        }
    }
    let res_val = ctx.encode(&brick.body, "true");
    let Some((target_desc, target_expr)) =
        target_smt_constraint(&res_val, &brick.return_ty, want_val, schema)
    else {
        return Ok(empty_why_not("no_scalar_or_result_target".to_string(), t0));
    };
    let script = build_why_not_script(&ctx, &target_expr, &softs);
    let resp = run_z3_smt2(&script, timeout_ms)?;
    if resp.status != Z3Status::Sat {
        return Ok(empty_why_not(target_desc, t0));
    }
    let model = remap_model(resp.model, &ctx.mangled_to_orig);
    let deltas = diff_orig_and_model(&orig_leaves, &model);
    Ok(WhyNotReport {
        counterfactual_found: true,
        target: target_desc,
        deltas,
        counterfactual_inputs: model,
        elapsed_ms: t0.elapsed().as_millis() as i64,
    })
}
