use crate::solver::{Z3Status, run_z3_smt2};
use crate::verify::{SmtCtx, SmtVal, build_base_smt, mangle_param, remap_model};
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::Schema;
use std::collections::BTreeMap;
use std::time::Instant;

#[derive(Debug, Clone)]
pub struct FrameProofReport {
    pub status: String,
    pub proven_equivalent: bool,
    pub witness: BTreeMap<String, JsonVal>,
    pub elapsed_ms: i64,
}

impl FrameProofReport {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("status", JsonVal::Str(self.status.clone())),
            ("proven_equivalent", JsonVal::Bool(self.proven_equivalent)),
            ("witness", JsonVal::Obj(self.witness.clone())),
            ("elapsed_ms", JsonVal::Int(self.elapsed_ms)),
        ])
    }
}

fn smt_val_eq(a: &SmtVal, b: &SmtVal) -> Option<String> {
    match (a, b) {
        (SmtVal::Atom(x), SmtVal::Atom(y)) => Some(format!("(= {x} {y})")),
        (SmtVal::Str(x), SmtVal::Str(y)) => Some(format!("(= {x} {y})")),
        (SmtVal::Seq { len_sym: x }, SmtVal::Seq { len_sym: y }) => Some(format!("(= {x} {y})")),
        (SmtVal::Rec(mx), SmtVal::Rec(my)) => {
            if mx.len() != my.len() {
                return None;
            }
            let mut parts = Vec::with_capacity(mx.len());
            for (k, vx) in mx {
                let vy = my.get(k)?;
                parts.push(smt_val_eq(vx, vy)?);
            }
            if parts.is_empty() {
                Some("true".to_string())
            } else {
                Some(format!("(and {})", parts.join(" ")))
            }
        }
        (
            SmtVal::Opt {
                is_some: ix,
                val: vx,
            },
            SmtVal::Opt {
                is_some: iy,
                val: vy,
            },
        ) => {
            let veq = smt_val_eq(vx, vy)?;
            Some(format!("(and (= {ix} {iy}) (=> {ix} {veq}))"))
        }
        (
            SmtVal::Res {
                is_ok: ix,
                ok_v: ox,
                err_v: ex,
            },
            SmtVal::Res {
                is_ok: iy,
                ok_v: oy,
                err_v: ey,
            },
        ) => {
            let oeq = smt_val_eq(ox, oy)?;
            let eeq = smt_val_eq(ex, ey)?;
            Some(format!("(and (= {ix} {iy}) (ite {ix} {oeq} {eeq}))"))
        }
        _ => None,
    }
}

fn frame_rep(
    status: &str,
    equiv: bool,
    witness: BTreeMap<String, JsonVal>,
    t0: Instant,
) -> FrameProofReport {
    FrameProofReport {
        status: status.to_string(),
        proven_equivalent: equiv,
        witness,
        elapsed_ms: t0.elapsed().as_millis() as i64,
    }
}

pub fn prove_frame_equivalence_z3(
    old_brick: &CanonicalBrick,
    new_brick: &CanonicalBrick,
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    timeout_ms: Option<u64>,
) -> Result<FrameProofReport, MirageError> {
    let t0 = Instant::now();
    if old_brick.merkle_hash == new_brick.merkle_hash {
        return Ok(frame_rep(
            "IDENTICAL_MERKLE_HASH",
            true,
            BTreeMap::new(),
            t0,
        ));
    }
    if old_brick.param_types != new_brick.param_types || old_brick.return_ty != new_brick.return_ty
    {
        return Ok(frame_rep("SIGNATURE_CHANGED", false, BTreeMap::new(), t0));
    }
    let mut ctx = SmtCtx::new(schema, all_bricks);
    for (idx, (pname, pty)) in old_brick
        .param_names
        .iter()
        .zip(old_brick.param_types.iter())
        .enumerate()
    {
        let sym = mangle_param(idx, pname);
        ctx.mangled_to_orig.insert(sym.clone(), pname.clone());
        let sv = ctx.declare_ty(&sym, pty, "true");
        ctx.env.push(sv);
    }
    for req in old_brick
        .contract
        .requires
        .iter()
        .chain(new_brick.contract.requires.iter())
    {
        if let Some(ra) = ctx.encode(req, "true").as_atom() {
            ctx.assumes.push(ra.to_string());
        }
    }
    let out_old = ctx.encode(&old_brick.body, "true");
    let out_new = ctx.encode(&new_brick.body, "true");
    let Some(eq_expr) = smt_val_eq(&out_old, &out_new) else {
        return Ok(frame_rep("UNSUPPORTED_OPAQUE", false, BTreeMap::new(), t0));
    };
    let mut script = build_base_smt(&ctx);
    script.push_str(&format!(
        "(assert (not {eq_expr}))\n(check-sat)\n(get-model)\n"
    ));
    let resp = run_z3_smt2(&script, timeout_ms)?;
    match resp.status {
        Z3Status::Unsat => Ok(frame_rep("PROVEN_EQUIVALENT", true, BTreeMap::new(), t0)),
        Z3Status::Sat => Ok(frame_rep(
            "DIVERGENCE_WITNESS",
            false,
            remap_model(resp.model, &ctx.mangled_to_orig),
            t0,
        )),
        Z3Status::Unknown => Ok(frame_rep("UNKNOWN", false, BTreeMap::new(), t0)),
    }
}
