use crate::ast::{BrickAst, ExprAst, ExprKind, MatchArmAst, MatchPatAst, ModuleAst, TyAst};
use crate::parser::parse_module;
use mirage_core::bounds::{LOOP_FUEL_DEFAULT_MAX, LOOP_FUEL_HARD_MAX};
use mirage_core::error::{MirageError, Span};
use mirage_core::json::JsonVal;
use mirage_ir::ir::{
    BinOp, BrickContract, BuiltinOp, CanonicalBrick, IrExpr, IrKind, MatchArmIr, MatchPatIr, UnOp,
};
use mirage_ir::types::{EnumDef, RecordDef, Schema, Ty};
use std::collections::{BTreeMap, BTreeSet};

type MatchPatBinding = (MatchPatIr, String, Option<(usize, bool, String)>);

struct ForFoldSpec<'a> {
    idx_name: &'a str,
    start: &'a ExprAst,
    end: &'a ExprAst,
    fuel_max: Option<i64>,
    acc_name: &'a str,
    init: &'a ExprAst,
    step: &'a ExprAst,
    span: Span,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HoleInfo {
    pub name: String,
    pub expected_ty: Ty,
    pub locals: Vec<(String, Ty)>,
    pub span: Span,
}

#[derive(Debug, Clone, Default)]
pub struct CheckOptions {
    pub allow_holes: bool,
}

#[derive(Debug, Clone)]
pub struct CheckedModule {
    pub schema: Schema,
    pub bricks: BTreeMap<String, CanonicalBrick>,
    pub brick_order: Vec<String>,
    pub holes: Vec<HoleInfo>,
}

#[derive(Debug, Clone)]
struct Binding {
    id: usize,
    name: String,
    ty: Ty,
    untrusted_origin: bool,
    pii_origin: bool,
}

#[derive(Debug, Clone)]
struct CheckOutcome {
    ir: IrExpr,
    untrusted_taint: bool,
    pii_taint: bool,
    did_spend: bool,
    used_privileged_sink: bool,
}

impl CheckOutcome {
    fn pure(ir: IrExpr) -> Self {
        Self {
            ir,
            untrusted_taint: false,
            pii_taint: false,
            did_spend: false,
            used_privileged_sink: false,
        }
    }

    fn from_sub(ir: IrExpr, a: &CheckOutcome) -> Self {
        Self {
            ir,
            untrusted_taint: a.untrusted_taint,
            pii_taint: a.pii_taint,
            did_spend: a.did_spend,
            used_privileged_sink: a.used_privileged_sink,
        }
    }

    fn from_two(ir: IrExpr, a: &CheckOutcome, b: &CheckOutcome) -> Self {
        Self {
            ir,
            untrusted_taint: a.untrusted_taint || b.untrusted_taint,
            pii_taint: a.pii_taint || b.pii_taint,
            did_spend: a.did_spend || b.did_spend,
            used_privileged_sink: a.used_privileged_sink || b.used_privileged_sink,
        }
    }

    fn from_three(ir: IrExpr, a: &CheckOutcome, b: &CheckOutcome, c: &CheckOutcome) -> Self {
        Self {
            ir,
            untrusted_taint: a.untrusted_taint || b.untrusted_taint || c.untrusted_taint,
            pii_taint: a.pii_taint || b.pii_taint || c.pii_taint,
            did_spend: a.did_spend || b.did_spend || c.did_spend,
            used_privileged_sink: a.used_privileged_sink
                || b.used_privileged_sink
                || c.used_privileged_sink,
        }
    }
}

struct BrickChecker<'a> {
    schema: &'a Schema,
    bricks: &'a BTreeMap<String, CanonicalBrick>,
    opts: &'a CheckOptions,
    stack: Vec<Binding>,
    local_names: Vec<String>,
    next_binding_id: usize,
    consumed_budgets: BTreeSet<usize>,
    holes: Vec<HoleInfo>,
}

impl<'a> BrickChecker<'a> {
    fn new(
        schema: &'a Schema,
        bricks: &'a BTreeMap<String, CanonicalBrick>,
        opts: &'a CheckOptions,
    ) -> Self {
        Self {
            schema,
            bricks,
            opts,
            stack: Vec::new(),
            local_names: Vec::new(),
            next_binding_id: 0,
            consumed_budgets: BTreeSet::new(),
            holes: Vec::new(),
        }
    }

    fn push_local_binding(
        &mut self,
        name: String,
        ty: Ty,
        untrusted_origin: bool,
        pii_origin: bool,
    ) -> usize {
        self.local_names.push(name.clone());
        self.push_binding(name, ty, untrusted_origin, pii_origin)
    }

    fn push_binding(
        &mut self,
        name: String,
        ty: Ty,
        untrusted_origin: bool,
        pii_origin: bool,
    ) -> usize {
        assert!(!name.is_empty());
        let id = self.next_binding_id;
        self.next_binding_id += 1;
        let has_pii = pii_origin || ty.contains_pii(self.schema);
        let has_unt = untrusted_origin || ty.contains_untrusted(self.schema);
        self.stack.push(Binding {
            id,
            name,
            ty,
            untrusted_origin: has_unt,
            pii_origin: has_pii,
        });
        id
    }

    fn lookup(&self, name: &str) -> Option<(usize, &Binding)> {
        for (rev_idx, b) in self.stack.iter().rev().enumerate() {
            if b.name == name {
                return Some((rev_idx, b));
            }
        }
        None
    }

    fn err(code: &str, msg: impl Into<String>, span: Span) -> MirageError {
        MirageError::new(code, msg).with_span(span.line, span.col)
    }

    fn check_assignable(&self, got: &Ty, expected: &Ty, span: Span) -> Result<(), MirageError> {
        if got == expected {
            return Ok(());
        }
        if got.contains_pii(self.schema) && !expected.contains_pii(self.schema) {
            return Err(Self::err(
                "S003_PII_LEAK",
                format!(
                    "Pii value {} cannot flow into non-Pii {}",
                    got.canonical_str(),
                    expected.canonical_str()
                ),
                span,
            ));
        }
        if got.contains_untrusted(self.schema) && !expected.contains_untrusted(self.schema) {
            return Err(Self::err(
                "S001_UNTRUSTED_CONTROL",
                format!(
                    "Untrusted value {} cannot flow into {}",
                    got.canonical_str(),
                    expected.canonical_str()
                ),
                span,
            ));
        }
        Err(Self::err(
            "T001_TYPE_MISMATCH",
            format!(
                "Expected {}, got {}",
                expected.canonical_str(),
                got.canonical_str()
            ),
            span,
        ))
    }

    fn check_lit(&self, kind: &ExprKind, span: Span) -> Option<CheckOutcome> {
        let (ty, ir) = match kind {
            ExprKind::IntLit(v) => (Ty::Int, IrKind::IntLit(*v)),
            ExprKind::BoolLit(b) => (Ty::Bool, IrKind::BoolLit(*b)),
            ExprKind::StrLit(s) => (Ty::Str, IrKind::StrLit(s.clone())),
            ExprKind::BytesLit(bs) => (Ty::Bytes, IrKind::BytesLit(bs.clone())),
            _ => return None,
        };
        Some(CheckOutcome::pure(IrExpr::new(ty, ir, span)))
    }

    fn check_expr(
        &mut self,
        expr: &ExprAst,
        expected: Option<&Ty>,
    ) -> Result<CheckOutcome, MirageError> {
        if let Some(lit) = self.check_lit(&expr.kind, expr.span) {
            return Ok(lit);
        }
        match &expr.kind {
            ExprKind::Var(name) => self.check_var(name, expr.span),
            ExprKind::Hole(name) => self.check_hole(name, expected, expr.span),
            ExprKind::Unary { op, expr: inner } => self.check_unary(*op, inner, expr.span),
            ExprKind::Binary { op, left, right } => self.check_binary(*op, left, right, expr.span),
            ExprKind::Let {
                name,
                ann,
                value,
                body,
            } => self.check_let(name, ann.as_ref(), value, body, expected, expr.span),
            ExprKind::If {
                cond,
                then_br,
                else_br,
            } => self.check_if(cond, then_br, else_br, expected, expr.span),
            ExprKind::Match { scrutinee, arms } => {
                self.check_match(scrutinee, arms, expected, expr.span)
            }
            ExprKind::ForFold {
                idx_name,
                start,
                end,
                fuel_max,
                acc_name,
                init,
                step,
            } => self.check_for(ForFoldSpec {
                idx_name,
                start,
                end,
                fuel_max: *fuel_max,
                acc_name,
                init,
                step,
                span: expr.span,
            }),
            ExprKind::RecordLit {
                name,
                fields,
                spread,
            } => self.check_record_lit(name, fields, spread.as_deref(), expr.span),
            ExprKind::FieldAccess { base, field } => {
                self.check_field_access(base, field, expr.span)
            }
            ExprKind::EnumLit { enum_name, variant } => {
                self.check_enum_lit(enum_name, variant, expr.span)
            }
            ExprKind::ResultOk(inner) => self.check_result_ctor(true, inner, expected, expr.span),
            ExprKind::ResultErr(inner) => self.check_result_ctor(false, inner, expected, expr.span),
            ExprKind::OptionSome(inner) => self.check_option_some(inner, expected, expr.span),
            ExprKind::OptionNone => self.check_option_none(expected, expr.span),
            ExprKind::Call { callee, args } => self.check_call(callee, args, expected, expr.span),
            _ => unreachable!(),
        }
    }

    fn check_var(&mut self, name: &str, span: Span) -> Result<CheckOutcome, MirageError> {
        let Some((db_idx, b)) = self.lookup(name) else {
            return Err(Self::err(
                "T002_UNKNOWN_VAR",
                format!("Unknown identifier '{name}'"),
                span,
            ));
        };
        let b_id = b.id;
        let ty = b.ty.clone();
        let taint = b.untrusted_origin || ty.contains_untrusted(self.schema);
        let pii = b.pii_origin || ty.contains_pii(self.schema);
        if ty.contains_budget(self.schema) && !self.consumed_budgets.insert(b_id) {
            return Err(Self::err(
                "L001_BUDGET_USE_AFTER_MOVE",
                format!("Linear Budget '{name}' already consumed"),
                span,
            ));
        }
        Ok(CheckOutcome {
            ir: IrExpr::new(ty, IrKind::Var(db_idx), span),
            untrusted_taint: taint,
            pii_taint: pii,
            did_spend: false,
            used_privileged_sink: false,
        })
    }

    fn check_hole(
        &mut self,
        name: &str,
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let exp_ty = expected.cloned().ok_or_else(|| {
            Self::err(
                "H002_HOLE_NEEDS_TYPE",
                format!("Hole '?{name}' has no expected type"),
                span,
            )
        })?;
        let locals: Vec<(String, Ty)> = self
            .stack
            .iter()
            .map(|b| (b.name.clone(), b.ty.clone()))
            .collect();
        if !self.opts.allow_holes {
            let ljson: Vec<JsonVal> = locals
                .iter()
                .map(|(n, t)| {
                    JsonVal::obj(vec![
                        ("name", JsonVal::Str(n.clone())),
                        ("ty", JsonVal::Str(t.canonical_str())),
                    ])
                })
                .collect();
            let det = JsonVal::obj(vec![
                ("hole", JsonVal::Str(name.to_string())),
                ("expected_ty", JsonVal::Str(exp_ty.canonical_str())),
                ("locals", JsonVal::Arr(ljson)),
            ]);
            return Err(Self::err(
                "H001_UNFILLED_HOLE",
                format!("Unfilled typed hole '?{name}'"),
                span,
            )
            .with_details(det));
        }
        self.holes.push(HoleInfo {
            name: name.to_string(),
            expected_ty: exp_ty.clone(),
            locals,
            span,
        });
        Ok(CheckOutcome::pure(IrExpr::new(
            exp_ty,
            IrKind::Hole {
                name: name.to_string(),
            },
            span,
        )))
    }

    fn check_unary(
        &mut self,
        op: UnOp,
        inner: &ExprAst,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let want = match op {
            UnOp::Neg => Ty::Int,
            UnOp::Not => Ty::Bool,
        };
        let sub = self.check_expr(inner, Some(&want))?;
        self.check_assignable(&sub.ir.ty, &want, span)?;
        Ok(CheckOutcome::from_sub(
            IrExpr::new(
                want,
                IrKind::Unary {
                    op,
                    expr: Box::new(sub.ir.clone()),
                },
                span,
            ),
            &sub,
        ))
    }

    fn check_binary(
        &mut self,
        op: BinOp,
        left: &ExprAst,
        right: &ExprAst,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let l = self.check_expr(left, None)?;
        let r = self.check_expr(right, Some(&l.ir.ty))?;
        let out_ty = match op {
            BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div | BinOp::Mod => {
                self.check_assignable(&l.ir.ty, &Ty::Int, span)?;
                self.check_assignable(&r.ir.ty, &Ty::Int, span)?;
                Ty::Int
            }
            BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge => {
                self.check_assignable(&l.ir.ty, &Ty::Int, span)?;
                self.check_assignable(&r.ir.ty, &Ty::Int, span)?;
                Ty::Bool
            }
            BinOp::And | BinOp::Or => {
                self.check_assignable(&l.ir.ty, &Ty::Bool, span)?;
                self.check_assignable(&r.ir.ty, &Ty::Bool, span)?;
                Ty::Bool
            }
            BinOp::Eq | BinOp::Ne => {
                self.check_assignable(&r.ir.ty, &l.ir.ty, span)?;
                if l.ir.ty.contains_pii(self.schema) {
                    return Err(Self::err(
                        "S003_PII_LEAK",
                        "Use pii_eq instead of direct comparison on Pii values",
                        span,
                    ));
                }
                if l.ir.ty.contains_budget(self.schema) {
                    return Err(Self::err(
                        "L001_BUDGET_USE_AFTER_MOVE",
                        "Cannot compare Budget tokens directly",
                        span,
                    ));
                }
                Ty::Bool
            }
        };
        let ir = IrExpr::new(
            out_ty,
            IrKind::Binary {
                op,
                left: Box::new(l.ir.clone()),
                right: Box::new(r.ir.clone()),
            },
            span,
        );
        Ok(CheckOutcome::from_two(ir, &l, &r))
    }

    fn check_let(
        &mut self,
        name: &str,
        ann: Option<&TyAst>,
        value: &ExprAst,
        body: &ExprAst,
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let ann_ty = match ann {
            Some(a) => Some(resolve_ty(a, self.schema, span)?),
            None => None,
        };
        let val = self.check_expr(value, ann_ty.as_ref())?;
        if let Some(aty) = &ann_ty {
            self.check_assignable(&val.ir.ty, aty, span)?;
        }
        let is_budget = val.ir.ty.contains_budget(self.schema);
        let b_id = self.push_local_binding(
            name.to_string(),
            val.ir.ty.clone(),
            val.untrusted_taint,
            val.pii_taint,
        );
        let res = self.check_expr(body, expected);
        self.stack.pop();
        let bod = res?;
        if is_budget && !self.consumed_budgets.contains(&b_id) {
            return Err(Self::err(
                "L002_BUDGET_LEAKED",
                format!("Linear Budget '{name}' was never returned or closed"),
                span,
            ));
        }
        Ok(CheckOutcome {
            ir: IrExpr::new(
                bod.ir.ty.clone(),
                IrKind::Let {
                    value: Box::new(val.ir),
                    body: Box::new(bod.ir),
                },
                span,
            ),
            untrusted_taint: bod.untrusted_taint,
            pii_taint: bod.pii_taint,
            did_spend: val.did_spend || bod.did_spend,
            used_privileged_sink: val.used_privileged_sink || bod.used_privileged_sink,
        })
    }

    fn check_control_isolation(
        &self,
        untrusted_ctrl: bool,
        pii_ctrl: bool,
        out_ty: &Ty,
        privileged: bool,
        span: Span,
    ) -> Result<(), MirageError> {
        if untrusted_ctrl && privileged {
            return Err(Self::err(
                "S001_UNTRUSTED_CONTROL",
                "Untrusted condition cannot control Trusted output or privileged sink",
                span,
            ));
        }
        if pii_ctrl && !out_ty.contains_pii(self.schema) {
            return Err(Self::err(
                "S003_PII_LEAK",
                "Pii-derived condition cannot influence non-Pii output",
                span,
            ));
        }
        Ok(())
    }

    fn check_if_branches(
        &mut self,
        then_br: &ExprAst,
        else_br: &ExprAst,
        expected: Option<&Ty>,
        saved: &BTreeSet<usize>,
        span: Span,
    ) -> Result<(CheckOutcome, CheckOutcome), MirageError> {
        let (t, at, e, ae) = if expected.is_none() && matches!(then_br.kind, ExprKind::OptionNone) {
            let e = self.check_expr(else_br, None)?;
            let ae = self.outer_consumed(saved);
            self.consumed_budgets = saved.clone();
            let t = self.check_expr(then_br, Some(&e.ir.ty))?;
            self.check_assignable(&t.ir.ty, &e.ir.ty, span)?;
            let at = self.outer_consumed(saved);
            (t, at, e, ae)
        } else {
            let t = self.check_expr(then_br, expected)?;
            let at = self.outer_consumed(saved);
            self.consumed_budgets = saved.clone();
            let e = self.check_expr(else_br, Some(&t.ir.ty))?;
            self.check_assignable(&e.ir.ty, &t.ir.ty, span)?;
            let ae = self.outer_consumed(saved);
            (t, at, e, ae)
        };
        if ae != at {
            return Err(Self::err(
                "L003_BUDGET_BRANCH_MISMATCH",
                "if/else branches must consume identical Budget bindings",
                span,
            ));
        }
        self.consumed_budgets = ae;
        Ok((t, e))
    }

    fn check_if(
        &mut self,
        cond: &ExprAst,
        then_br: &ExprAst,
        else_br: &ExprAst,
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let c = self.check_expr(cond, Some(&Ty::Bool))?;
        self.check_assignable(&c.ir.ty, &Ty::Bool, span)?;
        let saved = self.consumed_budgets.clone();
        let (t, e) = self.check_if_branches(then_br, else_br, expected, &saved, span)?;
        let privileged = t.ir.ty.contains_trusted(self.schema)
            || t.did_spend
            || e.did_spend
            || t.used_privileged_sink
            || e.used_privileged_sink;
        self.check_control_isolation(c.untrusted_taint, c.pii_taint, &t.ir.ty, privileged, span)?;
        let ir = IrExpr::new(
            t.ir.ty.clone(),
            IrKind::If {
                cond: Box::new(c.ir.clone()),
                then_br: Box::new(t.ir.clone()),
                else_br: Box::new(e.ir.clone()),
            },
            span,
        );
        Ok(CheckOutcome::from_three(ir, &c, &t, &e))
    }

    fn check_match_arm(
        &mut self,
        scr: &CheckOutcome,
        arm: &MatchArmAst,
        saved: &BTreeSet<usize>,
        seen_tags: &mut BTreeSet<String>,
        result_ty: &mut Option<Ty>,
        first_outer: &mut Option<BTreeSet<usize>>,
    ) -> Result<(MatchArmIr, CheckOutcome), MirageError> {
        self.consumed_budgets = saved.clone();
        let (pat_ir, tag, pushed) = self.bind_match_pat(scr, &arm.pat, arm.span)?;
        if !seen_tags.insert(tag.clone()) {
            return Err(Self::err(
                "T006_DUPLICATE_ARM",
                format!("Duplicate match arm '{tag}'"),
                arm.span,
            ));
        }
        let out = self.check_expr(&arm.body, result_ty.as_ref());
        self.pop_match_binding(pushed, out.is_ok(), arm.span)?;
        let arm_out = out?;
        if let Some(rt) = result_ty.as_ref() {
            self.check_assignable(&arm_out.ir.ty, rt, arm.span)?;
        } else {
            *result_ty = Some(arm_out.ir.ty.clone());
        }
        let outer = self.outer_consumed(saved);
        if let Some(fc) = first_outer.as_ref() {
            if fc != &outer {
                return Err(Self::err(
                    "L003_BUDGET_BRANCH_MISMATCH",
                    "match arms must consume identical outer Budget bindings",
                    arm.span,
                ));
            }
        } else {
            *first_outer = Some(outer);
        }
        let ir = MatchArmIr {
            pat: pat_ir,
            body: arm_out.ir.clone(),
        };
        Ok((ir, arm_out))
    }

    fn check_match(
        &mut self,
        scrutinee: &ExprAst,
        arms: &[MatchArmAst],
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        if arms.is_empty() {
            return Err(Self::err(
                "T005_NON_EXHAUSTIVE",
                "match must have at least one arm",
                span,
            ));
        }
        let scr = self.check_expr(scrutinee, None)?;
        let saved = self.consumed_budgets.clone();
        let mut arm_irs = Vec::with_capacity(arms.len());
        let mut seen_tags = BTreeSet::new();
        let mut result_ty = expected.cloned();
        let mut first_outer = None;
        let mut flags = (
            scr.untrusted_taint,
            scr.pii_taint,
            scr.did_spend,
            scr.used_privileged_sink,
        );
        for arm in arms {
            let (arm_ir, arm_out) = self.check_match_arm(
                &scr,
                arm,
                &saved,
                &mut seen_tags,
                &mut result_ty,
                &mut first_outer,
            )?;
            flags.0 |= arm_out.untrusted_taint;
            flags.1 |= arm_out.pii_taint;
            flags.2 |= arm_out.did_spend;
            flags.3 |= arm_out.used_privileged_sink;
            arm_irs.push(arm_ir);
        }
        self.verify_exhaustive(&scr.ir.ty, &seen_tags, span)?;
        let out_ty = result_ty.expect("non-empty match has type");
        let privileged = out_ty.contains_trusted(self.schema) || flags.2 || flags.3;
        self.check_control_isolation(
            scr.untrusted_taint,
            scr.pii_taint,
            &out_ty,
            privileged,
            span,
        )?;
        Ok(CheckOutcome {
            ir: IrExpr::new(
                out_ty,
                IrKind::Match {
                    scrutinee: Box::new(scr.ir),
                    arms: arm_irs,
                },
                span,
            ),
            untrusted_taint: flags.0,
            pii_taint: flags.1,
            did_spend: flags.2,
            used_privileged_sink: flags.3,
        })
    }

    fn outer_consumed(&self, saved: &BTreeSet<usize>) -> BTreeSet<usize> {
        self.consumed_budgets
            .iter()
            .copied()
            .filter(|id| saved.contains(id) || self.stack.iter().any(|b| b.id == *id))
            .collect()
    }

    fn pop_match_binding(
        &mut self,
        pushed: Option<(usize, bool, String)>,
        arm_ok: bool,
        span: Span,
    ) -> Result<(), MirageError> {
        if let Some((bid, is_bud, bname)) = pushed {
            self.stack.pop();
            if arm_ok && is_bud && !self.consumed_budgets.contains(&bid) {
                return Err(Self::err(
                    "L002_BUDGET_LEAKED",
                    format!("Linear Budget '{bname}' leaked in match arm"),
                    span,
                ));
            }
        }
        Ok(())
    }

    fn push_pat_binding(
        &mut self,
        pat_ir: MatchPatIr,
        tag: &str,
        bname: &str,
        ty: &Ty,
        scr: &CheckOutcome,
    ) -> MatchPatBinding {
        let is_bud = ty.contains_budget(self.schema);
        let bid = self.push_local_binding(
            bname.to_string(),
            ty.clone(),
            scr.untrusted_taint,
            scr.pii_taint,
        );
        (
            pat_ir,
            tag.to_string(),
            Some((bid, is_bud, bname.to_string())),
        )
    }

    fn bind_match_pat(
        &mut self,
        scr: &CheckOutcome,
        pat: &MatchPatAst,
        span: Span,
    ) -> Result<MatchPatBinding, MirageError> {
        match (&scr.ir.ty, pat) {
            (Ty::Enum(ename), MatchPatAst::EnumVariant { enum_name, variant }) => {
                if ename != enum_name {
                    return Err(Self::err(
                        "T001_TYPE_MISMATCH",
                        format!("Expected enum {ename}, got {enum_name}"),
                        span,
                    ));
                }
                let edef = self.schema.enums.get(ename).ok_or_else(|| {
                    Self::err("T003_UNKNOWN_TYPE", format!("Unknown enum {ename}"), span)
                })?;
                if !edef.has_variant(variant) {
                    return Err(Self::err(
                        "T004_UNKNOWN_VARIANT",
                        format!("Unknown variant {ename}::{variant}"),
                        span,
                    ));
                }
                let ir = MatchPatIr::EnumVariant {
                    enum_name: ename.clone(),
                    variant: variant.clone(),
                };
                Ok((ir, variant.clone(), None))
            }
            (Ty::Result(ok_ty, _), MatchPatAst::Ok(bname)) => {
                Ok(self.push_pat_binding(MatchPatIr::Ok, "Ok", bname, ok_ty, scr))
            }
            (Ty::Result(_, err_ty), MatchPatAst::Err(bname)) => {
                Ok(self.push_pat_binding(MatchPatIr::Err, "Err", bname, err_ty, scr))
            }
            (Ty::Option(inner_ty), MatchPatAst::Some(bname)) => {
                Ok(self.push_pat_binding(MatchPatIr::Some, "Some", bname, inner_ty, scr))
            }
            (Ty::Option(_), MatchPatAst::None) => Ok((MatchPatIr::None, "None".to_string(), None)),
            _ => Err(Self::err(
                "T001_TYPE_MISMATCH",
                "Pattern does not match scrutinee type",
                span,
            )),
        }
    }

    fn verify_exhaustive(
        &self,
        scr_ty: &Ty,
        seen: &BTreeSet<String>,
        span: Span,
    ) -> Result<(), MirageError> {
        match scr_ty {
            Ty::Enum(ename) => {
                let edef = self.schema.enums.get(ename).expect("enum checked");
                for v in &edef.variants {
                    if !seen.contains(v) {
                        return Err(Self::err(
                            "T005_NON_EXHAUSTIVE",
                            format!("Missing match arm {ename}::{v}"),
                            span,
                        ));
                    }
                }
                Ok(())
            }
            Ty::Result(_, _) => {
                if !seen.contains("Ok") || !seen.contains("Err") {
                    return Err(Self::err(
                        "T005_NON_EXHAUSTIVE",
                        "Result match must cover both Ok and Err",
                        span,
                    ));
                }
                Ok(())
            }
            Ty::Option(_) => {
                if !seen.contains("Some") || !seen.contains("None") {
                    return Err(Self::err(
                        "T005_NON_EXHAUSTIVE",
                        "Option match must cover both Some and None",
                        span,
                    ));
                }
                Ok(())
            }
            _ => Err(Self::err(
                "T001_TYPE_MISMATCH",
                "match requires Enum, Option, or Result scrutinee",
                span,
            )),
        }
    }

    fn check_for_step(
        &mut self,
        spec: &ForFoldSpec<'_>,
        bounds: (&CheckOutcome, &CheckOutcome),
        init_out: &CheckOutcome,
    ) -> Result<CheckOutcome, MirageError> {
        let (s, e) = bounds;
        let saved = self.consumed_budgets.clone();
        self.push_local_binding(
            spec.idx_name.to_string(),
            Ty::Int,
            s.untrusted_taint || e.untrusted_taint,
            s.pii_taint || e.pii_taint,
        );
        self.push_local_binding(
            spec.acc_name.to_string(),
            init_out.ir.ty.clone(),
            init_out.untrusted_taint,
            init_out.pii_taint,
        );
        let step_res = self.check_expr(spec.step, Some(&init_out.ir.ty));
        self.stack.pop();
        self.stack.pop();
        let step_out = step_res?;
        self.check_assignable(&step_out.ir.ty, &init_out.ir.ty, spec.span)?;
        if self.consumed_budgets != saved {
            return Err(Self::err(
                "L001_BUDGET_USE_AFTER_MOVE",
                "Loop body cannot consume outer linear Budget tokens",
                spec.span,
            ));
        }
        Ok(step_out)
    }

    fn check_for(&mut self, spec: ForFoldSpec<'_>) -> Result<CheckOutcome, MirageError> {
        let fuel = spec.fuel_max.unwrap_or(LOOP_FUEL_DEFAULT_MAX);
        if !(1..=LOOP_FUEL_HARD_MAX).contains(&fuel) {
            return Err(Self::err(
                "F001_LOOP_FUEL_EXCEEDED",
                format!("Loop fuel {fuel} outside 1..={LOOP_FUEL_HARD_MAX}"),
                spec.span,
            ));
        }
        let s = self.check_expr(spec.start, Some(&Ty::Int))?;
        self.check_assignable(&s.ir.ty, &Ty::Int, spec.span)?;
        let e = self.check_expr(spec.end, Some(&Ty::Int))?;
        self.check_assignable(&e.ir.ty, &Ty::Int, spec.span)?;
        let init_out = self.check_expr(spec.init, None)?;
        if init_out.ir.ty.contains_budget(self.schema) {
            return Err(Self::err(
                "L001_BUDGET_USE_AFTER_MOVE",
                "Linear Budget cannot be threaded through a loop accumulator",
                spec.span,
            ));
        }
        let step_out = self.check_for_step(&spec, (&s, &e), &init_out)?;
        let privileged = init_out.ir.ty.contains_trusted(self.schema)
            || init_out.did_spend
            || step_out.did_spend
            || init_out.used_privileged_sink
            || step_out.used_privileged_sink;
        self.check_control_isolation(
            s.untrusted_taint || e.untrusted_taint,
            s.pii_taint || e.pii_taint,
            &init_out.ir.ty,
            privileged,
            spec.span,
        )?;
        let ir = IrExpr::new(
            init_out.ir.ty.clone(),
            IrKind::ForFold {
                start: Box::new(s.ir.clone()),
                end: Box::new(e.ir.clone()),
                fuel_max: fuel,
                init: Box::new(init_out.ir.clone()),
                step: Box::new(step_out.ir.clone()),
            },
            spec.span,
        );
        Ok(CheckOutcome {
            ir,
            untrusted_taint: s.untrusted_taint
                || e.untrusted_taint
                || init_out.untrusted_taint
                || step_out.untrusted_taint,
            pii_taint: s.pii_taint || e.pii_taint || init_out.pii_taint || step_out.pii_taint,
            did_spend: s.did_spend || e.did_spend || init_out.did_spend || step_out.did_spend,
            used_privileged_sink: s.used_privileged_sink
                || e.used_privileged_sink
                || init_out.used_privileged_sink
                || step_out.used_privileged_sink,
        })
    }

    fn check_record_fields(
        &mut self,
        name: &str,
        rdef: &RecordDef,
        fields: &[(String, ExprAst)],
    ) -> Result<BTreeMap<String, CheckOutcome>, MirageError> {
        let mut provided: BTreeMap<String, CheckOutcome> = BTreeMap::new();
        for (fname, fexpr) in fields {
            let fty = rdef.field_ty(fname).ok_or_else(|| {
                Self::err(
                    "T007_UNKNOWN_FIELD",
                    format!("Unknown field '{name}.{fname}'"),
                    fexpr.span,
                )
            })?;
            if provided.contains_key(fname) {
                return Err(Self::err(
                    "T008_DUP_FIELD",
                    format!("Duplicate field '{fname}' in {name}"),
                    fexpr.span,
                ));
            }
            let out = self.check_expr(fexpr, Some(fty))?;
            self.check_assignable(&out.ir.ty, fty, fexpr.span)?;
            provided.insert(fname.clone(), out);
        }
        Ok(provided)
    }

    fn check_record_lit(
        &mut self,
        name: &str,
        fields: &[(String, ExprAst)],
        spread: Option<&ExprAst>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let rdef = self
            .schema
            .records
            .get(name)
            .ok_or_else(|| {
                Self::err(
                    "T003_UNKNOWN_TYPE",
                    format!("Unknown record '{name}'"),
                    span,
                )
            })?
            .clone();
        if let Some(base_ast) = spread {
            return self.check_record_spread(name, &rdef, fields, base_ast, span);
        }
        let mut provided = self.check_record_fields(name, &rdef, fields)?;
        let mut ordered = Vec::with_capacity(rdef.fields.len());
        let mut flags = (false, false, false, false);
        for (fname, _) in &rdef.fields {
            let Some(out) = provided.remove(fname) else {
                return Err(Self::err(
                    "T009_MISSING_FIELD",
                    format!("Missing field '{fname}' in {name}"),
                    span,
                ));
            };
            flags.0 |= out.untrusted_taint;
            flags.1 |= out.pii_taint;
            flags.2 |= out.did_spend;
            flags.3 |= out.used_privileged_sink;
            ordered.push((fname.clone(), out.ir));
        }
        let ir = IrExpr::new(
            Ty::Record(name.to_string()),
            IrKind::RecordLit {
                name: name.to_string(),
                fields: ordered,
            },
            span,
        );
        Ok(CheckOutcome {
            ir,
            untrusted_taint: flags.0,
            pii_taint: flags.1,
            did_spend: flags.2,
            used_privileged_sink: flags.3,
        })
    }

    fn check_spread_overrides(
        &mut self,
        name: &str,
        rdef: &RecordDef,
        fields: &[(String, ExprAst)],
    ) -> Result<BTreeMap<String, CheckOutcome>, MirageError> {
        let mut provided: BTreeMap<String, CheckOutcome> = BTreeMap::new();
        for (fname, fexpr) in fields {
            let fty = rdef.field_ty(fname).ok_or_else(|| {
                Self::err(
                    "T007_UNKNOWN_FIELD",
                    format!("Unknown field '{name}.{fname}'"),
                    fexpr.span,
                )
            })?;
            if provided.contains_key(fname) {
                return Err(Self::err(
                    "T008_DUP_FIELD",
                    format!("Duplicate field '{fname}' in {name}"),
                    fexpr.span,
                ));
            }
            if fty.contains_budget(self.schema) {
                return Err(Self::err(
                    "L002_BUDGET_LEAKED",
                    format!(
                        "Cannot overwrite linear Budget field '{name}.{fname}' via record spread; destructure or construct explicitly"
                    ),
                    fexpr.span,
                ));
            }
            let out = self.check_expr(fexpr, Some(fty))?;
            self.check_assignable(&out.ir.ty, fty, fexpr.span)?;
            provided.insert(fname.clone(), out);
        }
        Ok(provided)
    }

    fn assemble_spread_fields(
        &self,
        rdef: &RecordDef,
        rec_ty: &Ty,
        mut provided: BTreeMap<String, CheckOutcome>,
        base_span: Span,
        span: Span,
    ) -> (Vec<(String, IrExpr)>, [bool; 4], [bool; 3]) {
        let mut ordered = Vec::with_capacity(rdef.fields.len());
        let mut flags = [false; 4];
        let mut inherited = [false; 3];
        for (fname, fty) in &rdef.fields {
            if let Some(out) = provided.remove(fname) {
                flags[0] |= out.untrusted_taint;
                flags[1] |= out.pii_taint;
                flags[2] |= out.did_spend;
                flags[3] |= out.used_privileged_sink;
                ordered.push((fname.clone(), out.ir));
            } else {
                inherited[0] = true;
                inherited[1] |= fty.contains_untrusted(self.schema);
                inherited[2] |= fty.contains_pii(self.schema);
                let base_var = Box::new(IrExpr::new(rec_ty.clone(), IrKind::Var(0), base_span));
                let fa = IrExpr::new(
                    fty.clone(),
                    IrKind::FieldAccess {
                        base: base_var,
                        field: fname.clone(),
                    },
                    span,
                );
                ordered.push((fname.clone(), fa));
            }
        }
        (ordered, flags, inherited)
    }

    fn check_record_spread(
        &mut self,
        name: &str,
        rdef: &RecordDef,
        fields: &[(String, ExprAst)],
        base_ast: &ExprAst,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let rec_ty = Ty::Record(name.to_string());
        let base_out = self.check_expr(base_ast, Some(&rec_ty))?;
        self.check_assignable(&base_out.ir.ty, &rec_ty, base_ast.span)?;
        self.push_local_binding(
            "$spread".to_string(),
            rec_ty.clone(),
            base_out.untrusted_taint,
            base_out.pii_taint,
        );
        let provided_res = self.check_spread_overrides(name, rdef, fields);
        self.stack.pop();
        let (ordered, flags, inherited) =
            self.assemble_spread_fields(rdef, &rec_ty, provided_res?, base_ast.span, span);
        let rec_ir = IrExpr::new(
            rec_ty.clone(),
            IrKind::RecordLit {
                name: name.to_string(),
                fields: ordered,
            },
            span,
        );
        let ir = IrExpr::new(
            rec_ty,
            IrKind::Let {
                value: Box::new(base_out.ir),
                body: Box::new(rec_ir),
            },
            span,
        );
        Ok(CheckOutcome {
            ir,
            untrusted_taint: flags[0]
                || (inherited[0] && (base_out.untrusted_taint || inherited[1])),
            pii_taint: flags[1] || (inherited[0] && (base_out.pii_taint || inherited[2])),
            did_spend: base_out.did_spend || flags[2],
            used_privileged_sink: base_out.used_privileged_sink || flags[3],
        })
    }

    fn check_field_access(
        &mut self,
        base: &ExprAst,
        field: &str,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let b = self.check_expr(base, None)?;
        let Ty::Record(rname) = &b.ir.ty else {
            return Err(Self::err(
                "T007_UNKNOWN_FIELD",
                format!("Field access '.{field}' requires a record"),
                span,
            ));
        };
        let rdef = self.schema.records.get(rname).ok_or_else(|| {
            Self::err(
                "T003_UNKNOWN_TYPE",
                format!("Unknown record '{rname}'"),
                span,
            )
        })?;
        let fty = rdef
            .field_ty(field)
            .ok_or_else(|| {
                Self::err(
                    "T007_UNKNOWN_FIELD",
                    format!("Unknown field '{rname}.{field}'"),
                    span,
                )
            })?
            .clone();
        Ok(CheckOutcome {
            ir: IrExpr::new(
                fty.clone(),
                IrKind::FieldAccess {
                    base: Box::new(b.ir),
                    field: field.to_string(),
                },
                span,
            ),
            untrusted_taint: b.untrusted_taint || fty.contains_untrusted(self.schema),
            pii_taint: b.pii_taint || fty.contains_pii(self.schema),
            did_spend: b.did_spend,
            used_privileged_sink: b.used_privileged_sink,
        })
    }

    fn check_enum_lit(
        &self,
        enum_name: &str,
        variant: &str,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let edef = self.schema.enums.get(enum_name).ok_or_else(|| {
            Self::err(
                "T003_UNKNOWN_TYPE",
                format!("Unknown enum '{enum_name}'"),
                span,
            )
        })?;
        if !edef.has_variant(variant) {
            return Err(Self::err(
                "T004_UNKNOWN_VARIANT",
                format!("Unknown variant '{enum_name}::{variant}'"),
                span,
            ));
        }
        Ok(CheckOutcome::pure(IrExpr::new(
            Ty::Enum(enum_name.to_string()),
            IrKind::EnumLit {
                enum_name: enum_name.to_string(),
                variant: variant.to_string(),
            },
            span,
        )))
    }

    fn check_result_ctor(
        &mut self,
        is_ok: bool,
        inner: &ExprAst,
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let Some(Ty::Result(ok_ty, err_ty)) = expected else {
            return Err(Self::err(
                "T010_RESULT_TYPE_NEEDED",
                "Ok/Err requires known Result<T, E> context",
                span,
            ));
        };
        let target = if is_ok {
            ok_ty.as_ref()
        } else {
            err_ty.as_ref()
        };
        let sub = self.check_expr(inner, Some(target))?;
        self.check_assignable(&sub.ir.ty, target, span)?;
        let kind = if is_ok {
            IrKind::ResultOk(Box::new(sub.ir.clone()))
        } else {
            IrKind::ResultErr(Box::new(sub.ir.clone()))
        };
        Ok(CheckOutcome::from_sub(
            IrExpr::new(Ty::Result(ok_ty.clone(), err_ty.clone()), kind, span),
            &sub,
        ))
    }

    fn check_option_some(
        &mut self,
        inner: &ExprAst,
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let exp_inner = match expected {
            Some(Ty::Option(t)) => Some(t.as_ref()),
            _ => None,
        };
        let sub = self.check_expr(inner, exp_inner)?;
        if let Some(t) = exp_inner {
            self.check_assignable(&sub.ir.ty, t, span)?;
        }
        let out_ty = Ty::Option(Box::new(sub.ir.ty.clone()));
        Ok(CheckOutcome::from_sub(
            IrExpr::new(out_ty, IrKind::OptionSome(Box::new(sub.ir.clone())), span),
            &sub,
        ))
    }

    fn check_option_none(
        &self,
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let Some(Ty::Option(inner)) = expected else {
            return Err(Self::err(
                "T010_RESULT_TYPE_NEEDED",
                "None requires known Option<T> context",
                span,
            ));
        };
        Ok(CheckOutcome::pure(IrExpr::new(
            Ty::Option(inner.clone()),
            IrKind::OptionNone,
            span,
        )))
    }

    fn check_call_arg_membranes(
        &self,
        callee: &str,
        out: &CheckOutcome,
        pt: &Ty,
        brick: &CanonicalBrick,
        privileged: bool,
        span: Span,
    ) -> Result<(), MirageError> {
        if out.untrusted_taint && !pt.contains_untrusted(self.schema) && privileged {
            return Err(Self::err(
                "S001_UNTRUSTED_CONTROL",
                format!("Untrusted-tainted argument cannot pass into privileged brick '{callee}'"),
                span,
            ));
        }
        if out.pii_taint
            && !pt.contains_pii(self.schema)
            && !brick.return_ty.contains_pii(self.schema)
        {
            return Err(Self::err(
                "S003_PII_LEAK",
                format!("Pii-tainted argument cannot pass into non-Pii brick '{callee}'"),
                span,
            ));
        }
        Ok(())
    }

    fn resolve_brick_callee(
        &self,
        callee: &str,
        arg_count: usize,
        span: Span,
    ) -> Result<&'a CanonicalBrick, MirageError> {
        let Some(brick) = self.bricks.get(callee) else {
            return Err(Self::err(
                "S002_CAPABILITY_VIOLATION",
                format!("Unknown or disallowed call '{callee}' (no ambient capabilities)"),
                span,
            ));
        };
        if arg_count != brick.param_types.len() {
            return Err(Self::err(
                "T011_ARITY",
                format!(
                    "Brick '{callee}' expects {} args, got {arg_count}",
                    brick.param_types.len()
                ),
                span,
            ));
        }
        Ok(brick)
    }

    fn check_call(
        &mut self,
        callee: &str,
        args: &[ExprAst],
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        if let Some(op) = lookup_builtin(callee) {
            return self.check_builtin(op, args, expected, span);
        }
        let brick = self.resolve_brick_callee(callee, args.len(), span)?;
        let callee_priv =
            brick.uses_privileged_sink || brick.return_ty.contains_trusted(self.schema);
        let callee_spends = brick.contract.spend_limit.is_some()
            || brick
                .param_types
                .iter()
                .any(|t| t.contains_budget(self.schema));
        let mut ir_args = Vec::with_capacity(args.len());
        let mut flags = (
            brick.return_ty.contains_untrusted(self.schema),
            brick.return_ty.contains_pii(self.schema),
            callee_spends,
            callee_priv,
        );
        for (a, pt) in args.iter().zip(brick.param_types.iter()) {
            let out = self.check_expr(a, Some(pt))?;
            self.check_assignable(&out.ir.ty, pt, a.span)?;
            self.check_call_arg_membranes(
                callee,
                &out,
                pt,
                brick,
                callee_priv || callee_spends,
                a.span,
            )?;
            flags.0 |= out.untrusted_taint;
            flags.1 |= out.pii_taint;
            flags.2 |= out.did_spend;
            flags.3 |= out.used_privileged_sink;
            ir_args.push(out.ir);
        }
        let kind = IrKind::CallBrick {
            callee_hash: brick.merkle_hash.clone(),
            callee_name: callee.to_string(),
            args: ir_args,
        };
        Ok(CheckOutcome {
            ir: IrExpr::new(brick.return_ty.clone(), kind, span),
            untrusted_taint: flags.0,
            pii_taint: flags.1,
            did_spend: flags.2,
            used_privileged_sink: flags.3,
        })
    }

    fn check_empty_collection_bi(
        &self,
        op: BuiltinOp,
        args: &[ExprAst],
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 0, span)?;
        let ty = match (op, expected) {
            (BuiltinOp::ListEmpty, Some(Ty::List(el))) => Ty::List(el.clone()),
            (BuiltinOp::MapEmpty, Some(Ty::Map(k, v))) => Ty::Map(k.clone(), v.clone()),
            (BuiltinOp::ListEmpty, _) => {
                return Err(Self::err(
                    "T010_RESULT_TYPE_NEEDED",
                    "list_empty() requires known List<T> type",
                    span,
                ));
            }
            _ => {
                return Err(Self::err(
                    "T010_RESULT_TYPE_NEEDED",
                    "map_empty() requires known Map<K, V> type",
                    span,
                ));
            }
        };
        Ok(CheckOutcome::pure(IrExpr::new(
            ty,
            IrKind::Builtin { op, args: vec![] },
            span,
        )))
    }

    fn check_builtin(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::BytesLen => self.unary_bi(op, args, &Ty::Bytes, Ty::Int, span),
            BuiltinOp::BytesGet => self.binary_bi(op, args, &Ty::Bytes, &Ty::Int, Ty::Int, span),
            BuiltinOp::BytesEq => self.binary_bi(op, args, &Ty::Bytes, &Ty::Bytes, Ty::Bool, span),
            BuiltinOp::StrLen => self.unary_bi(op, args, &Ty::Str, Ty::Int, span),
            BuiltinOp::StrEq
            | BuiltinOp::StrContains
            | BuiltinOp::StrStartsWith
            | BuiltinOp::StrEndsWith => {
                self.binary_bi(op, args, &Ty::Str, &Ty::Str, Ty::Bool, span)
            }
            BuiltinOp::StrConcat => self.binary_bi(op, args, &Ty::Str, &Ty::Str, Ty::Str, span),
            BuiltinOp::IntMin | BuiltinOp::IntMax => {
                self.binary_bi(op, args, &Ty::Int, &Ty::Int, Ty::Int, span)
            }
            BuiltinOp::IntClamp => {
                self.ternary_bi(op, args, [&Ty::Int, &Ty::Int, &Ty::Int], Ty::Int, span)
            }
            BuiltinOp::ListEmpty | BuiltinOp::MapEmpty => {
                self.check_empty_collection_bi(op, args, expected, span)
            }
            BuiltinOp::BudgetRemaining => self.check_budget_remaining(args, span),
            BuiltinOp::BudgetSpend => self.check_budget_spend(args, span),
            BuiltinOp::BudgetClose => self.unary_bi(op, args, &Ty::Budget, Ty::Int, span),
            BuiltinOp::ListLen
            | BuiltinOp::ListGet
            | BuiltinOp::ListGetOpt
            | BuiltinOp::ListPush
            | BuiltinOp::ListContains => self.check_list_bi(op, args, span),
            BuiltinOp::MapLen
            | BuiltinOp::MapContains
            | BuiltinOp::MapGet
            | BuiltinOp::MapLookup
            | BuiltinOp::MapPut
            | BuiltinOp::MapKeys => self.check_map_bi(op, args, span),
            BuiltinOp::OptionUnwrapOr | BuiltinOp::OptionIsSome => {
                self.check_option_bi(op, args, span)
            }
            BuiltinOp::RedactPii | BuiltinOp::PiiWrap | BuiltinOp::PiiLen | BuiltinOp::PiiEq => {
                self.check_pii_bi(op, args, span)
            }
            _ => self.check_camel_bi(op, args, span),
        }
    }

    fn check_budget_remaining(
        &mut self,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 1, span)?;
        let ExprKind::Var(vname) = &args[0].kind else {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "budget_remaining expects a Budget variable",
                span,
            ));
        };
        let Some((db_idx, b)) = self.lookup(vname) else {
            return Err(Self::err(
                "T002_UNKNOWN_VAR",
                format!("Unknown identifier '{vname}'"),
                span,
            ));
        };
        if b.ty != Ty::Budget {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "budget_remaining requires Budget",
                span,
            ));
        }
        if self.consumed_budgets.contains(&b.id) {
            return Err(Self::err(
                "L001_BUDGET_USE_AFTER_MOVE",
                format!("Budget '{vname}' already consumed"),
                span,
            ));
        }
        Ok(CheckOutcome::pure(IrExpr::new(
            Ty::Int,
            IrKind::Builtin {
                op: BuiltinOp::BudgetRemaining,
                args: vec![IrExpr::new(Ty::Budget, IrKind::Var(db_idx), args[0].span)],
            },
            span,
        )))
    }

    fn check_budget_spend(
        &mut self,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 2, span)?;
        let b = self.check_expr(&args[0], Some(&Ty::Budget))?;
        self.check_assignable(&b.ir.ty, &Ty::Budget, args[0].span)?;
        let cost = self.check_expr(&args[1], Some(&Ty::Int))?;
        self.check_assignable(&cost.ir.ty, &Ty::Int, args[1].span)?;
        if cost.untrusted_taint {
            return Err(Self::err(
                "S001_UNTRUSTED_CONTROL",
                "Untrusted value cannot control budget_spend cost",
                span,
            ));
        }
        if cost.pii_taint {
            return Err(Self::err(
                "S003_PII_LEAK",
                "Pii value cannot control budget_spend cost",
                span,
            ));
        }
        Ok(CheckOutcome {
            ir: IrExpr::new(
                Ty::Budget,
                IrKind::Builtin {
                    op: BuiltinOp::BudgetSpend,
                    args: vec![b.ir, cost.ir],
                },
                span,
            ),
            untrusted_taint: false,
            pii_taint: false,
            did_spend: true,
            used_privileged_sink: true,
        })
    }

    fn check_list_arg(
        &mut self,
        arg: &ExprAst,
        msg: &str,
        span: Span,
    ) -> Result<(CheckOutcome, Box<Ty>), MirageError> {
        let xs = self.check_expr(arg, None)?;
        let Ty::List(el) = xs.ir.ty.clone() else {
            return Err(Self::err("T001_TYPE_MISMATCH", msg, span));
        };
        Ok((xs, el))
    }

    fn check_list_val_op(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 2, span)?;
        let (xs, el) = self.check_list_arg(&args[0], "list op requires List<T>", span)?;
        let val = self.check_expr(&args[1], Some(&el))?;
        self.check_assignable(&val.ir.ty, &el, args[1].span)?;
        let out_ty = if matches!(op, BuiltinOp::ListPush) {
            Ty::List(el)
        } else {
            Ty::Bool
        };
        Ok(CheckOutcome::from_two(
            IrExpr::new(
                out_ty,
                IrKind::Builtin {
                    op,
                    args: vec![xs.ir.clone(), val.ir.clone()],
                },
                span,
            ),
            &xs,
            &val,
        ))
    }

    fn check_list_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::ListLen => {
                check_arity(args, 1, span)?;
                let (xs, _) = self.check_list_arg(&args[0], "list_len requires List<T>", span)?;
                Ok(CheckOutcome::from_sub(
                    IrExpr::new(
                        Ty::Int,
                        IrKind::Builtin {
                            op,
                            args: vec![xs.ir.clone()],
                        },
                        span,
                    ),
                    &xs,
                ))
            }
            BuiltinOp::ListGet | BuiltinOp::ListGetOpt => {
                check_arity(args, 2, span)?;
                let (xs, el) = self.check_list_arg(&args[0], "list_get requires List<T>", span)?;
                let idx = self.check_expr(&args[1], Some(&Ty::Int))?;
                self.check_assignable(&idx.ir.ty, &Ty::Int, args[1].span)?;
                let out_ty = if matches!(op, BuiltinOp::ListGetOpt) {
                    Ty::Option(el)
                } else {
                    *el
                };
                Ok(CheckOutcome::from_two(
                    IrExpr::new(
                        out_ty,
                        IrKind::Builtin {
                            op,
                            args: vec![xs.ir.clone(), idx.ir.clone()],
                        },
                        span,
                    ),
                    &xs,
                    &idx,
                ))
            }
            BuiltinOp::ListPush | BuiltinOp::ListContains => self.check_list_val_op(op, args, span),
            _ => unreachable!(),
        }
    }

    fn check_map_arg(
        &mut self,
        arg: &ExprAst,
        span: Span,
    ) -> Result<(CheckOutcome, Box<Ty>, Box<Ty>), MirageError> {
        let m = self.check_expr(arg, None)?;
        let Ty::Map(k, v) = m.ir.ty.clone() else {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "map op requires Map<K, V>",
                span,
            ));
        };
        Ok((m, k, v))
    }

    fn check_map_ternary(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 3, span)?;
        let (m, k, v) = self.check_map_arg(&args[0], span)?;
        let key = self.check_expr(&args[1], Some(&k))?;
        self.check_assignable(&key.ir.ty, &k, args[1].span)?;
        let third = self.check_expr(&args[2], Some(&v))?;
        self.check_assignable(&third.ir.ty, &v, args[2].span)?;
        let out_ty = if matches!(op, BuiltinOp::MapPut) {
            Ty::Map(k, v)
        } else {
            *v
        };
        let ir = IrExpr::new(
            out_ty,
            IrKind::Builtin {
                op,
                args: vec![m.ir.clone(), key.ir.clone(), third.ir.clone()],
            },
            span,
        );
        Ok(CheckOutcome::from_three(ir, &m, &key, &third))
    }

    fn check_map_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::MapLen | BuiltinOp::MapKeys => {
                check_arity(args, 1, span)?;
                let (m, k, _) = self.check_map_arg(&args[0], span)?;
                let out_ty = if matches!(op, BuiltinOp::MapLen) {
                    Ty::Int
                } else {
                    Ty::List(k)
                };
                Ok(CheckOutcome::from_sub(
                    IrExpr::new(
                        out_ty,
                        IrKind::Builtin {
                            op,
                            args: vec![m.ir.clone()],
                        },
                        span,
                    ),
                    &m,
                ))
            }
            BuiltinOp::MapContains | BuiltinOp::MapLookup => {
                check_arity(args, 2, span)?;
                let (m, k, v) = self.check_map_arg(&args[0], span)?;
                let key = self.check_expr(&args[1], Some(&k))?;
                self.check_assignable(&key.ir.ty, &k, args[1].span)?;
                let out_ty = if matches!(op, BuiltinOp::MapLookup) {
                    Ty::Option(v)
                } else {
                    Ty::Bool
                };
                Ok(CheckOutcome::from_two(
                    IrExpr::new(
                        out_ty,
                        IrKind::Builtin {
                            op,
                            args: vec![m.ir.clone(), key.ir.clone()],
                        },
                        span,
                    ),
                    &m,
                    &key,
                ))
            }
            BuiltinOp::MapGet | BuiltinOp::MapPut => self.check_map_ternary(op, args, span),
            _ => unreachable!(),
        }
    }

    fn check_option_arg(
        &mut self,
        arg: &ExprAst,
        msg: &str,
        bud_msg: &str,
        span: Span,
    ) -> Result<(CheckOutcome, Box<Ty>), MirageError> {
        let opt = self.check_expr(arg, None)?;
        let Ty::Option(inner) = opt.ir.ty.clone() else {
            return Err(Self::err("T001_TYPE_MISMATCH", msg, span));
        };
        if inner.contains_budget(self.schema) {
            return Err(Self::err("L002_BUDGET_LEAKED", bud_msg, span));
        }
        Ok((opt, inner))
    }

    fn check_option_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::OptionIsSome => {
                check_arity(args, 1, span)?;
                let (opt, _) = self.check_option_arg(
                    &args[0],
                    "option_is_some requires Option<T>",
                    "Use match instead of option_is_some on Option containing linear Budget",
                    span,
                )?;
                Ok(CheckOutcome::from_sub(
                    IrExpr::new(
                        Ty::Bool,
                        IrKind::Builtin {
                            op,
                            args: vec![opt.ir.clone()],
                        },
                        span,
                    ),
                    &opt,
                ))
            }
            BuiltinOp::OptionUnwrapOr => {
                check_arity(args, 2, span)?;
                let (opt, inner) = self.check_option_arg(
                    &args[0],
                    "option_unwrap_or requires Option<T>",
                    "Use match instead of option_unwrap_or on Option containing linear Budget",
                    span,
                )?;
                let def = self.check_expr(&args[1], Some(&inner))?;
                self.check_assignable(&def.ir.ty, &inner, args[1].span)?;
                Ok(CheckOutcome::from_two(
                    IrExpr::new(
                        *inner,
                        IrKind::Builtin {
                            op,
                            args: vec![opt.ir.clone(), def.ir.clone()],
                        },
                        span,
                    ),
                    &opt,
                    &def,
                ))
            }
            _ => unreachable!(),
        }
    }

    fn check_pii_len(&mut self, args: &[ExprAst], span: Span) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 1, span)?;
        let sub = self.check_expr(&args[0], None)?;
        let Ty::Pii(inner) = &sub.ir.ty else {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "pii_len requires Pii<Str|Bytes>",
                span,
            ));
        };
        if !matches!(**inner, Ty::Str | Ty::Bytes) {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "pii_len requires Pii<Str> or Pii<Bytes>",
                span,
            ));
        }
        Ok(CheckOutcome {
            ir: IrExpr::new(
                Ty::Pii(Box::new(Ty::Int)),
                IrKind::Builtin {
                    op: BuiltinOp::PiiLen,
                    args: vec![sub.ir],
                },
                span,
            ),
            untrusted_taint: sub.untrusted_taint,
            pii_taint: true,
            did_spend: sub.did_spend,
            used_privileged_sink: sub.used_privileged_sink,
        })
    }

    fn check_pii_eq(&mut self, args: &[ExprAst], span: Span) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 2, span)?;
        let a = self.check_expr(&args[0], None)?;
        let Ty::Pii(ia) = &a.ir.ty else {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "pii_eq requires Pii<T>",
                span,
            ));
        };
        if !matches!(**ia, Ty::Int | Ty::Str | Ty::Bytes | Ty::Bool) {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "pii_eq requires scalar Pii<Int|Bool|Str|Bytes>",
                span,
            ));
        }
        let b = self.check_expr(&args[1], Some(&a.ir.ty))?;
        self.check_assignable(&b.ir.ty, &a.ir.ty, args[1].span)?;
        Ok(CheckOutcome {
            ir: IrExpr::new(
                Ty::Pii(Box::new(Ty::Bool)),
                IrKind::Builtin {
                    op: BuiltinOp::PiiEq,
                    args: vec![a.ir, b.ir],
                },
                span,
            ),
            untrusted_taint: a.untrusted_taint || b.untrusted_taint,
            pii_taint: true,
            did_spend: a.did_spend || b.did_spend,
            used_privileged_sink: a.used_privileged_sink || b.used_privileged_sink,
        })
    }

    fn check_pii_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::RedactPii => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                let Ty::Pii(_) = sub.ir.ty else {
                    return Err(Self::err(
                        "T001_TYPE_MISMATCH",
                        "redact_pii requires Pii<T>",
                        span,
                    ));
                };
                Ok(CheckOutcome {
                    ir: IrExpr::new(
                        Ty::Str,
                        IrKind::Builtin {
                            op,
                            args: vec![sub.ir],
                        },
                        span,
                    ),
                    untrusted_taint: false,
                    pii_taint: false,
                    did_spend: sub.did_spend,
                    used_privileged_sink: sub.used_privileged_sink,
                })
            }
            BuiltinOp::PiiWrap => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                if sub.ir.ty.contains_pii(self.schema) || sub.ir.ty.contains_budget(self.schema) {
                    return Err(Self::err(
                        "T001_TYPE_MISMATCH",
                        "pii_wrap requires plain non-Pii non-Budget value",
                        span,
                    ));
                }
                let ty = Ty::Pii(Box::new(sub.ir.ty.clone()));
                Ok(CheckOutcome {
                    ir: IrExpr::new(
                        ty,
                        IrKind::Builtin {
                            op,
                            args: vec![sub.ir],
                        },
                        span,
                    ),
                    untrusted_taint: sub.untrusted_taint,
                    pii_taint: true,
                    did_spend: sub.did_spend,
                    used_privileged_sink: sub.used_privileged_sink,
                })
            }
            BuiltinOp::PiiLen => self.check_pii_len(args, span),
            BuiltinOp::PiiEq => self.check_pii_eq(args, span),
            _ => unreachable!(),
        }
    }

    fn check_untrusted_len(
        &mut self,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 1, span)?;
        let sub = self.check_expr(&args[0], None)?;
        let Ty::Untrusted(inner) = &sub.ir.ty else {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "untrusted_len requires Untrusted<Str|Bytes>",
                span,
            ));
        };
        if !matches!(**inner, Ty::Str | Ty::Bytes) {
            return Err(Self::err(
                "T001_TYPE_MISMATCH",
                "untrusted_len requires Untrusted<Str> or Untrusted<Bytes>",
                span,
            ));
        }
        Ok(CheckOutcome {
            ir: IrExpr::new(
                Ty::Int,
                IrKind::Builtin {
                    op: BuiltinOp::UntrustedLen,
                    args: vec![sub.ir],
                },
                span,
            ),
            untrusted_taint: true,
            pii_taint: sub.pii_taint,
            did_spend: sub.did_spend,
            used_privileged_sink: sub.used_privileged_sink,
        })
    }

    fn check_alnum_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 1, span)?;
        let want = Ty::Untrusted(Box::new(Ty::Str));
        let sub = self.check_expr(&args[0], Some(&want))?;
        self.check_assignable(&sub.ir.ty, &want, args[0].span)?;
        if sub.pii_taint {
            return Err(Self::err(
                "S003_PII_LEAK",
                format!("{} rejects Pii-tainted input", op.name()),
                span,
            ));
        }
        let ret_ty = if matches!(op, BuiltinOp::ValidateAlnum) {
            Ty::Option(Box::new(Ty::Trusted(Box::new(Ty::Str))))
        } else {
            Ty::Trusted(Box::new(Ty::Str))
        };
        Ok(CheckOutcome {
            ir: IrExpr::new(
                ret_ty,
                IrKind::Builtin {
                    op,
                    args: vec![sub.ir],
                },
                span,
            ),
            untrusted_taint: false,
            pii_taint: false,
            did_spend: sub.did_spend,
            used_privileged_sink: sub.used_privileged_sink,
        })
    }

    fn check_camel_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::TrustLiteral => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                if sub.untrusted_taint || sub.ir.ty.contains_untrusted(self.schema) {
                    return Err(Self::err(
                        "S001_UNTRUSTED_CONTROL",
                        "trust_literal rejects Untrusted input",
                        span,
                    ));
                }
                if sub.pii_taint || sub.ir.ty.contains_pii(self.schema) {
                    return Err(Self::err(
                        "S003_PII_LEAK",
                        "trust_literal rejects Pii input",
                        span,
                    ));
                }
                let ty = Ty::Trusted(Box::new(sub.ir.ty.clone()));
                Ok(CheckOutcome {
                    ir: IrExpr::new(
                        ty,
                        IrKind::Builtin {
                            op,
                            args: vec![sub.ir],
                        },
                        span,
                    ),
                    untrusted_taint: false,
                    pii_taint: false,
                    did_spend: sub.did_spend,
                    used_privileged_sink: true,
                })
            }
            BuiltinOp::UnwrapTrusted => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                let Ty::Trusted(inner) = &sub.ir.ty else {
                    return Err(Self::err(
                        "S001_UNTRUSTED_CONTROL",
                        "unwrap_trusted requires Trusted<T>",
                        span,
                    ));
                };
                let ir = IrExpr::new(
                    (**inner).clone(),
                    IrKind::Builtin {
                        op,
                        args: vec![sub.ir.clone()],
                    },
                    span,
                );
                Ok(CheckOutcome::from_sub(ir, &sub))
            }
            BuiltinOp::UntrustedLen => self.check_untrusted_len(args, span),
            BuiltinOp::SanitizeAlnum | BuiltinOp::ValidateAlnum => {
                self.check_alnum_bi(op, args, span)
            }
            BuiltinOp::SanitizeIntRange | BuiltinOp::ValidateIntRange => {
                self.check_sanitize_int_range(op, args, span)
            }
            _ => unreachable!(),
        }
    }

    fn check_sanitize_int_range(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 3, span)?;
        let sub = self.check_expr(&args[0], Some(&Ty::Untrusted(Box::new(Ty::Int))))?;
        self.check_assignable(&sub.ir.ty, &Ty::Untrusted(Box::new(Ty::Int)), args[0].span)?;
        let lo = self.check_expr(&args[1], Some(&Ty::Int))?;
        let hi = self.check_expr(&args[2], Some(&Ty::Int))?;
        self.check_assignable(&lo.ir.ty, &Ty::Int, args[1].span)?;
        self.check_assignable(&hi.ir.ty, &Ty::Int, args[2].span)?;
        if lo.untrusted_taint || hi.untrusted_taint {
            return Err(Self::err(
                "S001_UNTRUSTED_CONTROL",
                format!("{} bounds cannot be Untrusted-tainted", op.name()),
                span,
            ));
        }
        if sub.pii_taint || lo.pii_taint || hi.pii_taint {
            return Err(Self::err(
                "S003_PII_LEAK",
                format!("{} rejects Pii-tainted input or bounds", op.name()),
                span,
            ));
        }
        let ret_ty = if matches!(op, BuiltinOp::ValidateIntRange) {
            Ty::Option(Box::new(Ty::Trusted(Box::new(Ty::Int))))
        } else {
            Ty::Trusted(Box::new(Ty::Int))
        };
        Ok(CheckOutcome {
            ir: IrExpr::new(
                ret_ty,
                IrKind::Builtin {
                    op,
                    args: vec![sub.ir, lo.ir, hi.ir],
                },
                span,
            ),
            untrusted_taint: false,
            pii_taint: false,
            did_spend: sub.did_spend || lo.did_spend || hi.did_spend,
            used_privileged_sink: sub.used_privileged_sink
                || lo.used_privileged_sink
                || hi.used_privileged_sink,
        })
    }

    fn unary_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        arg_ty: &Ty,
        ret_ty: Ty,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 1, span)?;
        let a = self.check_expr(&args[0], Some(arg_ty))?;
        self.check_assignable(&a.ir.ty, arg_ty, args[0].span)?;
        Ok(CheckOutcome::from_sub(
            IrExpr::new(
                ret_ty,
                IrKind::Builtin {
                    op,
                    args: vec![a.ir.clone()],
                },
                span,
            ),
            &a,
        ))
    }

    fn binary_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        t1: &Ty,
        t2: &Ty,
        ret_ty: Ty,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 2, span)?;
        let a = self.check_expr(&args[0], Some(t1))?;
        self.check_assignable(&a.ir.ty, t1, args[0].span)?;
        let b = self.check_expr(&args[1], Some(t2))?;
        self.check_assignable(&b.ir.ty, t2, args[1].span)?;
        Ok(CheckOutcome::from_two(
            IrExpr::new(
                ret_ty,
                IrKind::Builtin {
                    op,
                    args: vec![a.ir.clone(), b.ir.clone()],
                },
                span,
            ),
            &a,
            &b,
        ))
    }

    fn ternary_bi(
        &mut self,
        op: BuiltinOp,
        args: &[ExprAst],
        tys: [&Ty; 3],
        ret_ty: Ty,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let [t1, t2, t3] = tys;
        check_arity(args, 3, span)?;
        let a = self.check_expr(&args[0], Some(t1))?;
        self.check_assignable(&a.ir.ty, t1, args[0].span)?;
        let b = self.check_expr(&args[1], Some(t2))?;
        self.check_assignable(&b.ir.ty, t2, args[1].span)?;
        let c = self.check_expr(&args[2], Some(t3))?;
        self.check_assignable(&c.ir.ty, t3, args[2].span)?;
        Ok(CheckOutcome::from_three(
            IrExpr::new(
                ret_ty,
                IrKind::Builtin {
                    op,
                    args: vec![a.ir.clone(), b.ir.clone(), c.ir.clone()],
                },
                span,
            ),
            &a,
            &b,
            &c,
        ))
    }
}

fn check_arity(args: &[ExprAst], expected: usize, span: Span) -> Result<(), MirageError> {
    if args.len() != expected {
        Err(MirageError::new(
            "T011_ARITY",
            format!("Expected {expected} arguments, got {}", args.len()),
        )
        .with_span(span.line, span.col))
    } else {
        Ok(())
    }
}

fn lookup_builtin(name: &str) -> Option<BuiltinOp> {
    match name {
        "bytes_len" => Some(BuiltinOp::BytesLen),
        "bytes_get" => Some(BuiltinOp::BytesGet),
        "bytes_eq" => Some(BuiltinOp::BytesEq),
        "str_len" => Some(BuiltinOp::StrLen),
        "str_eq" => Some(BuiltinOp::StrEq),
        "str_concat" => Some(BuiltinOp::StrConcat),
        "str_contains" => Some(BuiltinOp::StrContains),
        "list_empty" => Some(BuiltinOp::ListEmpty),
        "list_len" => Some(BuiltinOp::ListLen),
        "list_get" => Some(BuiltinOp::ListGet),
        "list_push" => Some(BuiltinOp::ListPush),
        "list_contains" => Some(BuiltinOp::ListContains),
        "map_empty" => Some(BuiltinOp::MapEmpty),
        "map_len" => Some(BuiltinOp::MapLen),
        "map_contains" => Some(BuiltinOp::MapContains),
        "map_get" => Some(BuiltinOp::MapGet),
        "map_put" => Some(BuiltinOp::MapPut),
        "map_keys" => Some(BuiltinOp::MapKeys),
        "trust_literal" => Some(BuiltinOp::TrustLiteral),
        "unwrap_trusted" => Some(BuiltinOp::UnwrapTrusted),
        "untrusted_len" => Some(BuiltinOp::UntrustedLen),
        "sanitize_alnum" => Some(BuiltinOp::SanitizeAlnum),
        "sanitize_int_range" => Some(BuiltinOp::SanitizeIntRange),
        "validate_alnum" => Some(BuiltinOp::ValidateAlnum),
        "validate_int_range" => Some(BuiltinOp::ValidateIntRange),
        "redact_pii" => Some(BuiltinOp::RedactPii),
        "pii_wrap" => Some(BuiltinOp::PiiWrap),
        "pii_len" => Some(BuiltinOp::PiiLen),
        "pii_eq" => Some(BuiltinOp::PiiEq),
        "budget_remaining" => Some(BuiltinOp::BudgetRemaining),
        "budget_spend" => Some(BuiltinOp::BudgetSpend),
        "budget_close" => Some(BuiltinOp::BudgetClose),
        "int_min" => Some(BuiltinOp::IntMin),
        "int_max" => Some(BuiltinOp::IntMax),
        "int_clamp" => Some(BuiltinOp::IntClamp),
        "str_starts_with" => Some(BuiltinOp::StrStartsWith),
        "str_ends_with" => Some(BuiltinOp::StrEndsWith),
        "map_lookup" => Some(BuiltinOp::MapLookup),
        "list_get_opt" => Some(BuiltinOp::ListGetOpt),
        "option_unwrap_or" => Some(BuiltinOp::OptionUnwrapOr),
        "option_is_some" => Some(BuiltinOp::OptionIsSome),
        _ => None,
    }
}

pub fn resolve_ty(ast: &TyAst, schema: &Schema, span: Span) -> Result<Ty, MirageError> {
    match ast {
        TyAst::Named(n) => match n.as_str() {
            "Int" => Ok(Ty::Int),
            "Bool" => Ok(Ty::Bool),
            "Str" => Ok(Ty::Str),
            "Bytes" => Ok(Ty::Bytes),
            "Budget" => Ok(Ty::Budget),
            other => {
                if schema.records.contains_key(other) {
                    Ok(Ty::Record(other.to_string()))
                } else if schema.enums.contains_key(other) {
                    Ok(Ty::Enum(other.to_string()))
                } else {
                    Err(
                        MirageError::new("T003_UNKNOWN_TYPE", format!("Unknown type '{other}'"))
                            .with_span(span.line, span.col),
                    )
                }
            }
        },
        TyAst::Generic { name, args } => match (name.as_str(), args.as_slice()) {
            ("Option", [a]) => Ok(Ty::Option(Box::new(resolve_ty(a, schema, span)?))),
            ("Result", [a, b]) => Ok(Ty::Result(
                Box::new(resolve_ty(a, schema, span)?),
                Box::new(resolve_ty(b, schema, span)?),
            )),
            ("List", [a]) => Ok(Ty::List(Box::new(resolve_ty(a, schema, span)?))),
            ("Map", [k, v]) => Ok(Ty::Map(
                Box::new(resolve_ty(k, schema, span)?),
                Box::new(resolve_ty(v, schema, span)?),
            )),
            ("Trusted", [a]) => Ok(Ty::Trusted(Box::new(resolve_ty(a, schema, span)?))),
            ("Untrusted", [a]) => Ok(Ty::Untrusted(Box::new(resolve_ty(a, schema, span)?))),
            ("Pii", [a]) => Ok(Ty::Pii(Box::new(resolve_ty(a, schema, span)?))),
            _ => Err(MirageError::new(
                "T003_UNKNOWN_TYPE",
                format!("Invalid generic type '{name}'"),
            )
            .with_span(span.line, span.col)),
        },
    }
}

pub fn build_schema(ast: &ModuleAst, base: Option<&Schema>) -> Result<Schema, MirageError> {
    let mut schema = base.cloned().unwrap_or_default();
    for en in &ast.enums {
        schema.add_enum(EnumDef::new(en.name.clone(), en.variants.clone()));
    }
    for rec in &ast.records {
        schema.add_record(RecordDef::new(rec.name.clone(), Vec::new()));
    }
    for rec in &ast.records {
        let mut resolved = Vec::with_capacity(rec.fields.len());
        for (fname, fty) in &rec.fields {
            let rty = resolve_ty(fty, &schema, rec.span)?;
            if let Some((lo, hi)) = rec.field_bounds.get(fname)
                && (!matches!(rty, Ty::Int) || lo > hi)
            {
                return Err(MirageError::new(
                    "T012_INVALID_RANGE",
                    format!("Invalid Int range on '{}.{fname}'", rec.name),
                )
                .with_span(rec.span.line, rec.span.col));
            }
            resolved.push((fname.clone(), rty));
        }
        schema.add_record(RecordDef::with_bounds(
            rec.name.clone(),
            resolved,
            rec.field_bounds.clone(),
        ));
    }
    Ok(schema)
}

fn check_requires_clauses(
    checker: &mut BrickChecker<'_>,
    requires: &[ExprAst],
) -> Result<Vec<IrExpr>, MirageError> {
    let mut req_irs = Vec::new();
    for r in requires {
        let saved = checker.consumed_budgets.clone();
        let ro = checker.check_expr(r, Some(&Ty::Bool))?;
        checker.check_assignable(&ro.ir.ty, &Ty::Bool, r.span)?;
        checker.consumed_budgets = saved;
        req_irs.push(ro.ir);
    }
    Ok(req_irs)
}

fn check_ensures_clauses(
    checker: &mut BrickChecker<'_>,
    ensures: &[ExprAst],
    return_ty: &Ty,
    schema: &Schema,
) -> Result<Vec<IrExpr>, MirageError> {
    let mut ens_irs = Vec::new();
    if !ensures.is_empty() {
        let saved = checker.consumed_budgets.clone();
        checker.push_binding(
            "result".to_string(),
            return_ty.clone(),
            false,
            return_ty.contains_pii(schema),
        );
        for e in ensures {
            let eo = checker.check_expr(e, Some(&Ty::Bool))?;
            checker.check_assignable(&eo.ir.ty, &Ty::Bool, e.span)?;
            ens_irs.push(eo.ir);
        }
        checker.stack.pop();
        checker.consumed_budgets = saved;
    }
    Ok(ens_irs)
}

pub fn check_brick_ast(
    brick: &BrickAst,
    schema: &Schema,
    existing_bricks: &BTreeMap<String, CanonicalBrick>,
    opts: &CheckOptions,
) -> Result<(CanonicalBrick, Vec<HoleInfo>), MirageError> {
    let mut param_names = Vec::with_capacity(brick.params.len());
    let mut param_types = Vec::with_capacity(brick.params.len());
    for (pname, pty_ast) in &brick.params {
        param_names.push(pname.clone());
        param_types.push(resolve_ty(pty_ast, schema, brick.span)?);
    }
    let return_ty = resolve_ty(&brick.return_ty, schema, brick.span)?;
    let mut checker = BrickChecker::new(schema, existing_bricks, opts);
    let mut param_budget_ids = Vec::new();
    for (pname, pty) in param_names.iter().zip(param_types.iter()) {
        let id = checker.push_binding(
            pname.clone(),
            pty.clone(),
            pty.contains_untrusted(schema),
            pty.contains_pii(schema),
        );
        if pty.contains_budget(schema) {
            param_budget_ids.push((id, pname.clone()));
        }
    }
    let req_irs = check_requires_clauses(&mut checker, &brick.requires)?;
    let body_out = checker.check_expr(&brick.body, Some(&return_ty))?;
    checker.check_assignable(&body_out.ir.ty, &return_ty, brick.span)?;
    if body_out.pii_taint && !return_ty.contains_pii(schema) {
        return Err(BrickChecker::err(
            "S003_PII_LEAK",
            "Pii-derived result requires a Pii return type",
            brick.span,
        ));
    }
    for (bid, bname) in param_budget_ids {
        if !checker.consumed_budgets.contains(&bid) {
            return Err(MirageError::new(
                "L002_BUDGET_LEAKED",
                format!("Linear Budget parameter '{bname}' was never returned or closed"),
            )
            .with_span(brick.span.line, brick.span.col));
        }
    }
    let ens_irs = check_ensures_clauses(&mut checker, &brick.ensures, &return_ty, schema)?;
    let uses_priv =
        body_out.used_privileged_sink || body_out.did_spend || return_ty.contains_trusted(schema);
    let contract = BrickContract {
        requires: req_irs,
        ensures: ens_irs,
        spend_limit: brick.spend_limit,
    };
    let cb = CanonicalBrick::finalize(
        brick.name.clone(),
        param_names,
        param_types,
        return_ty,
        contract,
        body_out.ir,
    )
    .with_local_names(checker.local_names)
    .with_privileged_sink(uses_priv);
    Ok((cb, checker.holes))
}

pub fn check_source(
    src: &str,
    base_schema: Option<&Schema>,
    base_bricks: Option<&BTreeMap<String, CanonicalBrick>>,
    opts: &CheckOptions,
) -> Result<CheckedModule, MirageError> {
    let ast = parse_module(src)?;
    let schema = build_schema(&ast, base_schema)?;
    let mut bricks = base_bricks.cloned().unwrap_or_default();
    let mut brick_order = Vec::with_capacity(ast.bricks.len());
    let mut all_holes = Vec::new();
    for b in &ast.bricks {
        let (cb, holes) = check_brick_ast(b, &schema, &bricks, opts)?;
        all_holes.extend(holes);
        brick_order.push(cb.name.clone());
        bricks.insert(cb.name.clone(), cb);
    }
    Ok(CheckedModule {
        schema,
        bricks,
        brick_order,
        holes: all_holes,
    })
}
