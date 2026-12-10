use crate::verify::verify_brick_z3;
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_ir::ir::{BinOp, CanonicalBrick, IrExpr, IrKind};
use mirage_ir::types::{Schema, Ty};
use std::collections::BTreeMap;

#[derive(Debug, Clone)]
pub struct RuleAuditReport {
    pub ok: bool,
    pub mutants_killed: usize,
    pub mutants_total: usize,
    pub survived_mutants: Vec<String>,
}

impl RuleAuditReport {
    pub fn to_json(&self) -> JsonVal {
        let surv: Vec<JsonVal> = self.survived_mutants.iter().map(|s| JsonVal::Str(s.clone())).collect();
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(self.ok)),
            ("mutants_killed", JsonVal::Int(self.mutants_killed as i64)),
            ("mutants_total", JsonVal::Int(self.mutants_total as i64)),
            ("survived_mutants", JsonVal::Arr(surv)),
        ])
    }
}

fn mutate_int_offset(expr: &IrExpr, delta: i64) -> IrExpr {
    IrExpr {
        ty: expr.ty.clone(),
        kind: IrKind::Binary {
            op: BinOp::Add,
            left: Box::new(expr.clone()),
            right: Box::new(IrExpr { ty: Ty::Int, kind: IrKind::IntLit(delta) }),
        },
    }
}

fn mutate_negate_bool(expr: &IrExpr) -> IrExpr {
    IrExpr {
        ty: Ty::Bool,
        kind: IrKind::Unary { op: mirage_ir::ir::UnOp::Not, expr: Box::new(expr.clone()) },
    }
}

fn build_mutants(brick: &CanonicalBrick) -> Vec<(String, CanonicalBrick)> {
    let mut out = Vec::new();
    match &brick.return_ty {
        Ty::Int => {
            let m1 = CanonicalBrick::finalize(
                brick.name.clone(),
                brick.param_names.clone(),
                brick.param_types.clone(),
                brick.return_ty.clone(),
                brick.contract.clone(),
                mutate_int_offset(&brick.body, 1),
            );
            let m2 = CanonicalBrick::finalize(
                brick.name.clone(),
                brick.param_names.clone(),
                brick.param_types.clone(),
                brick.return_ty.clone(),
                brick.contract.clone(),
                IrExpr { ty: Ty::Int, kind: IrKind::IntLit(-999_999) },
            );
            out.push(("M_OFF_BY_ONE".to_string(), m1));
            out.push(("M_CONST_NEG_HUGE".to_string(), m2));
        }
        Ty::Bool => {
            let m1 = CanonicalBrick::finalize(
                brick.name.clone(),
                brick.param_names.clone(),
                brick.param_types.clone(),
                brick.return_ty.clone(),
                brick.contract.clone(),
                mutate_negate_bool(&brick.body),
            );
            out.push(("M_INVERT_BOOL".to_string(), m1));
        }
        _ => {}
    }
    out
}

pub fn audit_brick_rules(
    brick: &CanonicalBrick,
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<RuleAuditReport, MirageError> {
    if brick.contract.ensures.is_empty() {
        return Err(MirageError::new(
            "R001_WEAK_SPEC",
            format!("Brick '{}' has zero ensures postconditions", brick.name),
        ));
    }
    let mutants = build_mutants(brick);
    let mut survived = Vec::new();
    let mut killed = 0usize;
    for (mname, mbrick) in &mutants {
        let rep = verify_brick_z3(mbrick, schema, all_bricks, None)?;
        if rep.ok {
            survived.push(mname.clone());
        } else {
            killed += 1;
        }
    }
    let ok = survived.is_empty();
    if !ok {
        return Err(MirageError::new(
            "R001_WEAK_SPEC",
            format!("Contract on '{}' failed to kill mutants: {}", brick.name, survived.join(", ")),
        ));
    }
    Ok(RuleAuditReport {
        ok,
        mutants_killed: killed,
        mutants_total: mutants.len(),
        survived_mutants: survived,
    })
}
