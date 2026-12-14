use crate::verify::verify_brick_z3;
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_ir::ir::{
    BinOp, BuiltinOp, CanonicalBrick, IrExpr, IrKind, MatchArmIr, MatchPatIr, UnOp,
};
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
        let surv: Vec<JsonVal> = self
            .survived_mutants
            .iter()
            .map(|s| JsonVal::Str(s.clone()))
            .collect();
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(self.ok)),
            ("mutants_killed", JsonVal::Int(self.mutants_killed as i64)),
            ("mutants_total", JsonVal::Int(self.mutants_total as i64)),
            ("survived_mutants", JsonVal::Arr(surv)),
        ])
    }
}

fn safe_off_by_one(expr: &IrExpr) -> IrExpr {
    let v0 = IrExpr::synth(Ty::Int, IrKind::Var(0));
    let is_max = IrExpr::synth(
        Ty::Bool,
        IrKind::Binary {
            op: BinOp::Eq,
            left: Box::new(v0.clone()),
            right: Box::new(IrExpr::synth(Ty::Int, IrKind::IntLit(i64::MAX))),
        },
    );
    let minus_one = IrExpr::synth(
        Ty::Int,
        IrKind::Binary {
            op: BinOp::Sub,
            left: Box::new(v0.clone()),
            right: Box::new(IrExpr::synth(Ty::Int, IrKind::IntLit(1))),
        },
    );
    let plus_one = IrExpr::synth(
        Ty::Int,
        IrKind::Binary {
            op: BinOp::Add,
            left: Box::new(v0),
            right: Box::new(IrExpr::synth(Ty::Int, IrKind::IntLit(1))),
        },
    );
    let body = IrExpr::synth(
        Ty::Int,
        IrKind::If {
            cond: Box::new(is_max),
            then_br: Box::new(minus_one),
            else_br: Box::new(plus_one),
        },
    );
    IrExpr::synth(
        Ty::Int,
        IrKind::Let {
            value: Box::new(expr.clone()),
            body: Box::new(body),
        },
    )
}

fn mutate_expr_for_ty(
    expr: &IrExpr,
    ty: &Ty,
    schema: &Schema,
    prefix: &str,
) -> Vec<(String, IrExpr)> {
    let mut out = Vec::new();
    match ty {
        Ty::Int => {
            let neg_const = IrExpr::synth(Ty::Int, IrKind::IntLit(-999_999));
            out.push((format!("{prefix}OFF_BY_ONE"), safe_off_by_one(expr)));
            out.push((format!("{prefix}CONST_NEG"), neg_const));
        }
        Ty::Bool => {
            let inv = IrExpr::synth(
                Ty::Bool,
                IrKind::Unary {
                    op: UnOp::Not,
                    expr: Box::new(expr.clone()),
                },
            );
            out.push((format!("{prefix}INVERT_BOOL"), inv));
        }
        Ty::Enum(ename) => {
            if let Some(ed) = schema.enums.get(ename)
                && ed.variants.len() >= 2
            {
                for (idx, v) in ed.variants.iter().take(2).enumerate() {
                    out.push((
                        format!("{prefix}CONST_ENUM_{idx}"),
                        IrExpr::synth(
                            Ty::Enum(ename.clone()),
                            IrKind::EnumLit {
                                enum_name: ename.clone(),
                                variant: v.clone(),
                            },
                        ),
                    ));
                }
            }
        }
        Ty::Record(rname) => mutate_record_fields(expr, rname, schema, prefix, &mut out),
        Ty::Trusted(inner_ty) => mutate_trusted(expr, inner_ty, schema, prefix, &mut out),
        Ty::Option(inner_ty) => mutate_option(expr, inner_ty, schema, prefix, &mut out),
        Ty::Result(ok_ty, err_ty) => {
            mutate_result_ok(expr, ok_ty, err_ty, schema, prefix, &mut out)
        }
        _ => {}
    }
    out
}

fn mutate_record_fields(
    expr: &IrExpr,
    rname: &str,
    schema: &Schema,
    prefix: &str,
    out: &mut Vec<(String, IrExpr)>,
) {
    let Some(rdef) = schema.records.get(rname) else {
        return;
    };
    let var0 = IrExpr::synth(Ty::Record(rname.to_string()), IrKind::Var(0));
    for (target_name, target_ty) in &rdef.fields {
        let base_access = IrExpr::synth(
            target_ty.clone(),
            IrKind::FieldAccess {
                base: Box::new(var0.clone()),
                field: target_name.clone(),
            },
        );
        let sub_muts = mutate_expr_for_ty(
            &base_access,
            target_ty,
            schema,
            &format!("{prefix}{target_name}_"),
        );
        if let Some((mname, mfield)) = sub_muts.into_iter().next() {
            let mut fields = Vec::with_capacity(rdef.fields.len());
            for (fname, fty) in &rdef.fields {
                if fname == target_name {
                    fields.push((fname.clone(), mfield.clone()));
                } else {
                    fields.push((
                        fname.clone(),
                        IrExpr::synth(
                            fty.clone(),
                            IrKind::FieldAccess {
                                base: Box::new(var0.clone()),
                                field: fname.clone(),
                            },
                        ),
                    ));
                }
            }
            let rec_body = IrExpr::synth(
                Ty::Record(rname.to_string()),
                IrKind::RecordLit {
                    name: rname.to_string(),
                    fields,
                },
            );
            let wrapped = IrExpr::synth(
                Ty::Record(rname.to_string()),
                IrKind::Let {
                    value: Box::new(expr.clone()),
                    body: Box::new(rec_body),
                },
            );
            out.push((mname, wrapped));
        }
    }
}

fn mutate_trusted(
    expr: &IrExpr,
    inner_ty: &Ty,
    schema: &Schema,
    prefix: &str,
    out: &mut Vec<(String, IrExpr)>,
) {
    let trusted_ty = Ty::Trusted(Box::new(inner_ty.clone()));
    let unwrapped = IrExpr::synth(
        inner_ty.clone(),
        IrKind::Builtin {
            op: BuiltinOp::UnwrapTrusted,
            args: vec![expr.clone()],
        },
    );
    let sub_muts = mutate_expr_for_ty(&unwrapped, inner_ty, schema, prefix);
    for (mname, mval) in sub_muts {
        let rewrapped = IrExpr::synth(
            trusted_ty.clone(),
            IrKind::Builtin {
                op: BuiltinOp::TrustLiteral,
                args: vec![mval],
            },
        );
        out.push((mname, rewrapped));
    }
}

fn mutate_option(
    expr: &IrExpr,
    inner_ty: &Ty,
    schema: &Schema,
    prefix: &str,
    out: &mut Vec<(String, IrExpr)>,
) {
    let opt_ty = Ty::Option(Box::new(inner_ty.clone()));
    out.push((
        format!("{prefix}CONST_NONE"),
        IrExpr::synth(opt_ty.clone(), IrKind::OptionNone),
    ));
    let val_var = IrExpr::synth(inner_ty.clone(), IrKind::Var(0));
    let sub_muts = mutate_expr_for_ty(&val_var, inner_ty, schema, &format!("{prefix}SOME_"));
    for (mname, mval) in sub_muts.into_iter().take(2) {
        let m_expr = IrExpr::synth(
            opt_ty.clone(),
            IrKind::Match {
                scrutinee: Box::new(expr.clone()),
                arms: vec![
                    MatchArmIr {
                        pat: MatchPatIr::Some,
                        body: IrExpr::synth(opt_ty.clone(), IrKind::OptionSome(Box::new(mval))),
                    },
                    MatchArmIr {
                        pat: MatchPatIr::None,
                        body: IrExpr::synth(opt_ty.clone(), IrKind::OptionNone),
                    },
                ],
            },
        );
        out.push((mname, m_expr));
    }
}

fn mutate_result_ok(
    expr: &IrExpr,
    ok_ty: &Ty,
    err_ty: &Ty,
    schema: &Schema,
    prefix: &str,
    out: &mut Vec<(String, IrExpr)>,
) {
    let res_ty = Ty::Result(Box::new(ok_ty.clone()), Box::new(err_ty.clone()));
    let ok_var = IrExpr::synth(ok_ty.clone(), IrKind::Var(0));
    let err_var = IrExpr::synth(err_ty.clone(), IrKind::Var(0));
    let sub_muts = mutate_expr_for_ty(&ok_var, ok_ty, schema, &format!("{prefix}OK_"));
    for (mname, mok) in sub_muts.into_iter().take(2) {
        let m_expr = IrExpr::synth(
            res_ty.clone(),
            IrKind::Match {
                scrutinee: Box::new(expr.clone()),
                arms: vec![
                    MatchArmIr {
                        pat: MatchPatIr::Ok,
                        body: IrExpr::synth(res_ty.clone(), IrKind::ResultOk(Box::new(mok))),
                    },
                    MatchArmIr {
                        pat: MatchPatIr::Err,
                        body: IrExpr::synth(
                            res_ty.clone(),
                            IrKind::ResultErr(Box::new(err_var.clone())),
                        ),
                    },
                ],
            },
        );
        out.push((mname, m_expr));
    }
}

fn build_mutants(brick: &CanonicalBrick, schema: &Schema) -> Vec<(String, CanonicalBrick)> {
    let expr_muts = mutate_expr_for_ty(&brick.body, &brick.return_ty, schema, "M_");
    expr_muts
        .into_iter()
        .map(|(mname, mbody)| {
            let cb = CanonicalBrick::finalize(
                brick.name.clone(),
                brick.param_names.clone(),
                brick.param_types.clone(),
                brick.return_ty.clone(),
                brick.contract.clone(),
                mbody,
            );
            (mname, cb)
        })
        .collect()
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
    let mutants = build_mutants(brick, schema);
    if mutants.is_empty() {
        return Err(MirageError::new(
            "R001_WEAK_SPEC",
            format!(
                "Cannot audit rules on '{}': no mutable scalar/enum fields in return type",
                brick.name
            ),
        ));
    }
    let mut survived = Vec::new();
    let mut killed = 0usize;
    for (mname, mbrick) in &mutants {
        let rep = verify_brick_z3(mbrick, schema, all_bricks, None)?;
        if rep.ok {
            survived.push(mname.clone());
        } else if matches!(
            rep.failed_code.as_deref(),
            Some("Z010_SPEND_LIMIT" | "Z020_POSTCONDITION" | "Z023_FIELD_RANGE")
        ) {
            killed += 1;
        } else if matches!(
            rep.failed_code.as_deref(),
            Some(
                "Z001_INT_OVERFLOW"
                    | "Z002_DIV_ZERO"
                    | "Z003_LOOP_BOUNDS"
                    | "Z004_INDEX_BOUNDS"
                    | "Z022_CALLEE_PRECONDITION"
                    | "Z023_CLAMP_RANGE"
            )
        ) {
            survived.push(mname.clone());
        } else {
            return Err(MirageError::new(
                rep.failed_code.as_deref().unwrap_or("R002_INCONCLUSIVE"),
                format!("Could not establish an obligation violation for {mname}"),
            ));
        }
    }
    let ok = survived.is_empty();
    if !ok {
        return Err(MirageError::new(
            "R001_WEAK_SPEC",
            format!(
                "Contract on '{}' failed to kill mutants: {}",
                brick.name,
                survived.join(", ")
            ),
        ));
    }
    Ok(RuleAuditReport {
        ok,
        mutants_killed: killed,
        mutants_total: mutants.len(),
        survived_mutants: survived,
    })
}
