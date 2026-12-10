use crate::ast::{BrickAst, ExprAst, ExprKind, MatchPatAst, ModuleAst, TyAst};
use crate::parser::parse_module;
use mirage_core::bounds::{LOOP_FUEL_DEFAULT_MAX, LOOP_FUEL_HARD_MAX};
use mirage_core::error::{MirageError, Span};
use mirage_core::json::JsonVal;
use mirage_ir::ir::{
    BinOp, BrickContract, BuiltinOp, CanonicalBrick, IrExpr, IrKind, MatchArmIr, MatchPatIr, UnOp,
};
use mirage_ir::types::{EnumDef, RecordDef, Schema, Ty};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HoleInfo {
    pub name: String,
    pub expected_ty: Ty,
    pub locals: Vec<(String, Ty)>,
    pub span: Span,
}

#[derive(Debug, Clone)]
pub struct CheckOptions {
    pub allow_holes: bool,
}

impl Default for CheckOptions {
    fn default() -> Self {
        Self { allow_holes: false }
    }
}

#[derive(Debug, Clone)]
pub struct CheckedModule {
    pub schema: Schema,
    pub bricks: BTreeMap<String, CanonicalBrick>,
    pub holes: Vec<HoleInfo>,
}

#[derive(Debug, Clone)]
struct Binding {
    id: usize,
    name: String,
    ty: Ty,
    untrusted_origin: bool,
}

#[derive(Debug, Clone)]
struct CheckOutcome {
    ir: IrExpr,
    untrusted_taint: bool,
    did_spend: bool,
}

struct BrickChecker<'a> {
    schema: &'a Schema,
    bricks: &'a BTreeMap<String, CanonicalBrick>,
    opts: &'a CheckOptions,
    stack: Vec<Binding>,
    next_binding_id: usize,
    consumed_budgets: BTreeSet<usize>,
    holes: Vec<HoleInfo>,
}

impl<'a> BrickChecker<'a> {
    fn new(schema: &'a Schema, bricks: &'a BTreeMap<String, CanonicalBrick>, opts: &'a CheckOptions) -> Self {
        Self {
            schema,
            bricks,
            opts,
            stack: Vec::new(),
            next_binding_id: 0,
            consumed_budgets: BTreeSet::new(),
            holes: Vec::new(),
        }
    }

    fn push_binding(&mut self, name: String, ty: Ty, untrusted_origin: bool) -> usize {
        let id = self.next_binding_id;
        self.next_binding_id += 1;
        self.stack.push(Binding { id, name, ty, untrusted_origin });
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
                format!("Pii value {} cannot flow into non-Pii {}", got.canonical_str(), expected.canonical_str()),
                span,
            ));
        }
        if got.contains_untrusted(self.schema) && !expected.contains_untrusted(self.schema) {
            return Err(Self::err(
                "S001_UNTRUSTED_CONTROL",
                format!("Untrusted value {} cannot flow into {}", got.canonical_str(), expected.canonical_str()),
                span,
            ));
        }
        Err(Self::err(
            "T001_TYPE_MISMATCH",
            format!("Expected {}, got {}", expected.canonical_str(), got.canonical_str()),
            span,
        ))
    }

    fn check_expr(&mut self, expr: &ExprAst, expected: Option<&Ty>) -> Result<CheckOutcome, MirageError> {
        match &expr.kind {
            ExprKind::IntLit(v) => Ok(CheckOutcome { ir: IrExpr { ty: Ty::Int, kind: IrKind::IntLit(*v) }, untrusted_taint: false, did_spend: false }),
            ExprKind::BoolLit(b) => Ok(CheckOutcome { ir: IrExpr { ty: Ty::Bool, kind: IrKind::BoolLit(*b) }, untrusted_taint: false, did_spend: false }),
            ExprKind::StrLit(s) => Ok(CheckOutcome { ir: IrExpr { ty: Ty::Str, kind: IrKind::StrLit(s.clone()) }, untrusted_taint: false, did_spend: false }),
            ExprKind::BytesLit(bs) => Ok(CheckOutcome { ir: IrExpr { ty: Ty::Bytes, kind: IrKind::BytesLit(bs.clone()) }, untrusted_taint: false, did_spend: false }),
            ExprKind::Var(name) => self.check_var(name, expr.span),
            ExprKind::Hole(name) => self.check_hole(name, expected, expr.span),
            ExprKind::Unary { op, expr: inner } => self.check_unary(*op, inner, expr.span),
            ExprKind::Binary { op, left, right } => self.check_binary(*op, left, right, expr.span),
            ExprKind::Let { name, ann, value, body } => self.check_let(name, ann.as_ref(), value, body, expected, expr.span),
            ExprKind::If { cond, then_br, else_br } => self.check_if(cond, then_br, else_br, expected, expr.span),
            ExprKind::Match { scrutinee, arms } => self.check_match(scrutinee, arms, expected, expr.span),
            ExprKind::ForFold { idx_name, start, end, fuel_max, acc_name, init, step } => {
                self.check_for(idx_name, start, end, *fuel_max, acc_name, init, step, expr.span)
            }
            ExprKind::RecordLit { name, fields } => self.check_record_lit(name, fields, expr.span),
            ExprKind::FieldAccess { base, field } => self.check_field_access(base, field, expr.span),
            ExprKind::EnumLit { enum_name, variant } => self.check_enum_lit(enum_name, variant, expr.span),
            ExprKind::ResultOk(inner) => self.check_result_ctor(true, inner, expected, expr.span),
            ExprKind::ResultErr(inner) => self.check_result_ctor(false, inner, expected, expr.span),
            ExprKind::Call { callee, args } => self.check_call(callee, args, expected, expr.span),
        }
    }

    fn check_var(&mut self, name: &str, span: Span) -> Result<CheckOutcome, MirageError> {
        let Some((db_idx, b)) = self.lookup(name) else {
            return Err(Self::err("T002_UNKNOWN_VAR", format!("Unknown identifier '{name}'"), span));
        };
        let b_id = b.id;
        let ty = b.ty.clone();
        let taint = b.untrusted_origin || ty.contains_untrusted(self.schema);
        if ty.contains_budget(self.schema) {
            if !self.consumed_budgets.insert(b_id) {
                return Err(Self::err("L001_BUDGET_USE_AFTER_MOVE", format!("Linear Budget '{name}' already consumed"), span));
            }
        }
        Ok(CheckOutcome {
            ir: IrExpr { ty, kind: IrKind::Var(db_idx) },
            untrusted_taint: taint,
            did_spend: false,
        })
    }

    fn check_hole(&mut self, name: &str, expected: Option<&Ty>, span: Span) -> Result<CheckOutcome, MirageError> {
        let exp_ty = expected
            .cloned()
            .ok_or_else(|| Self::err("H002_HOLE_NEEDS_TYPE", format!("Hole '?{name}' has no expected type"), span))?;
        let locals: Vec<(String, Ty)> = self.stack.iter().map(|b| (b.name.clone(), b.ty.clone())).collect();
        if !self.opts.allow_holes {
            let ljson: Vec<JsonVal> = locals
                .iter()
                .map(|(n, t)| JsonVal::obj(vec![("name", JsonVal::Str(n.clone())), ("ty", JsonVal::Str(t.canonical_str()))]))
                .collect();
            let det = JsonVal::obj(vec![
                ("hole", JsonVal::Str(name.to_string())),
                ("expected_ty", JsonVal::Str(exp_ty.canonical_str())),
                ("locals", JsonVal::Arr(ljson)),
            ]);
            return Err(Self::err("H001_UNFILLED_HOLE", format!("Unfilled typed hole '?{name}'"), span).with_details(det));
        }
        self.holes.push(HoleInfo { name: name.to_string(), expected_ty: exp_ty.clone(), locals, span });
        Ok(CheckOutcome {
            ir: IrExpr { ty: exp_ty, kind: IrKind::Hole { name: name.to_string() } },
            untrusted_taint: false,
            did_spend: false,
        })
    }

    fn check_unary(&mut self, op: UnOp, inner: &ExprAst, span: Span) -> Result<CheckOutcome, MirageError> {
        let want = match op {
            UnOp::Neg => Ty::Int,
            UnOp::Not => Ty::Bool,
        };
        let sub = self.check_expr(inner, Some(&want))?;
        self.check_assignable(&sub.ir.ty, &want, span)?;
        Ok(CheckOutcome {
            ir: IrExpr { ty: want, kind: IrKind::Unary { op, expr: Box::new(sub.ir) } },
            untrusted_taint: sub.untrusted_taint,
            did_spend: sub.did_spend,
        })
    }

    fn check_binary(&mut self, op: BinOp, left: &ExprAst, right: &ExprAst, span: Span) -> Result<CheckOutcome, MirageError> {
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
                    return Err(Self::err("S003_PII_LEAK", "Cannot compare Pii values directly", span));
                }
                if l.ir.ty.contains_budget(self.schema) {
                    return Err(Self::err("L001_BUDGET_USE_AFTER_MOVE", "Cannot compare Budget tokens directly", span));
                }
                Ty::Bool
            }
        };
        Ok(CheckOutcome {
            ir: IrExpr { ty: out_ty, kind: IrKind::Binary { op, left: Box::new(l.ir), right: Box::new(r.ir) } },
            untrusted_taint: l.untrusted_taint || r.untrusted_taint,
            did_spend: l.did_spend || r.did_spend,
        })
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
        let b_id = self.push_binding(name.to_string(), val.ir.ty.clone(), val.untrusted_taint);
        let res = self.check_expr(body, expected);
        self.stack.pop();
        let bod = res?;
        if is_budget && !self.consumed_budgets.contains(&b_id) {
            return Err(Self::err("L002_BUDGET_LEAKED", format!("Linear Budget '{name}' was never returned or closed"), span));
        }
        Ok(CheckOutcome {
            ir: IrExpr { ty: bod.ir.ty.clone(), kind: IrKind::Let { value: Box::new(val.ir), body: Box::new(bod.ir) } },
            untrusted_taint: bod.untrusted_taint,
            did_spend: val.did_spend || bod.did_spend,
        })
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
        let t = self.check_expr(then_br, expected)?;
        let after_then = self.consumed_budgets.clone();
        self.consumed_budgets = saved;
        let e = self.check_expr(else_br, Some(&t.ir.ty))?;
        self.check_assignable(&e.ir.ty, &t.ir.ty, span)?;
        if self.consumed_budgets != after_then {
            return Err(Self::err("L003_BUDGET_BRANCH_MISMATCH", "if/else branches must consume identical Budget bindings", span));
        }
        let privileged = matches!(t.ir.ty, Ty::Trusted(_)) || t.did_spend || e.did_spend;
        if c.untrusted_taint && privileged {
            return Err(Self::err("S001_UNTRUSTED_CONTROL", "Untrusted condition cannot control Trusted output or budget spend", span));
        }
        Ok(CheckOutcome {
            ir: IrExpr {
                ty: t.ir.ty.clone(),
                kind: IrKind::If { cond: Box::new(c.ir), then_br: Box::new(t.ir), else_br: Box::new(e.ir) },
            },
            untrusted_taint: c.untrusted_taint || t.untrusted_taint || e.untrusted_taint,
            did_spend: c.did_spend || t.did_spend || e.did_spend,
        })
    }

    fn check_match(
        &mut self,
        scrutinee: &ExprAst,
        arms: &[crate::ast::MatchArmAst],
        expected: Option<&Ty>,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        if arms.is_empty() {
            return Err(Self::err("T005_NON_EXHAUSTIVE", "match must have at least one arm", span));
        }
        let scr = self.check_expr(scrutinee, None)?;
        let saved = self.consumed_budgets.clone();
        let mut arm_irs = Vec::with_capacity(arms.len());
        let mut seen_tags: BTreeSet<String> = BTreeSet::new();
        let mut result_ty: Option<Ty> = expected.cloned();
        let mut first_consumed: Option<BTreeSet<usize>> = None;
        let mut any_taint = scr.untrusted_taint;
        let mut any_spend = scr.did_spend;
        for arm in arms {
            self.consumed_budgets = saved.clone();
            let (pat_ir, tag, pushed) = self.bind_match_pat(&scr.ir.ty, &arm.pat, scr.untrusted_taint, arm.span)?;
            if !seen_tags.insert(tag.clone()) {
                return Err(Self::err("T006_DUPLICATE_ARM", format!("Duplicate match arm '{tag}'"), arm.span));
            }
            let out = self.check_expr(&arm.body, result_ty.as_ref());
            if let Some((bid, is_bud, bname)) = pushed {
                self.stack.pop();
                if out.is_ok() && is_bud && !self.consumed_budgets.contains(&bid) {
                    return Err(Self::err("L002_BUDGET_LEAKED", format!("Linear Budget '{bname}' leaked in match arm"), arm.span));
                }
            }
            let arm_out = out?;
            if let Some(rt) = &result_ty {
                self.check_assignable(&arm_out.ir.ty, rt, arm.span)?;
            } else {
                result_ty = Some(arm_out.ir.ty.clone());
            }
            let outer_consumed: BTreeSet<usize> = self.consumed_budgets.iter().copied().filter(|id| *id < self.next_binding_id).collect();
            if let Some(fc) = &first_consumed {
                let outer_fc: BTreeSet<usize> = fc.iter().copied().filter(|id| saved.contains(id) || self.stack.iter().any(|b| b.id == *id)).collect();
                let outer_cur: BTreeSet<usize> = outer_consumed.iter().copied().filter(|id| saved.contains(id) || self.stack.iter().any(|b| b.id == *id)).collect();
                if outer_fc != outer_cur {
                    return Err(Self::err("L003_BUDGET_BRANCH_MISMATCH", "match arms must consume identical outer Budget bindings", arm.span));
                }
            } else {
                first_consumed = Some(outer_consumed);
            }
            any_taint |= arm_out.untrusted_taint;
            any_spend |= arm_out.did_spend;
            arm_irs.push(MatchArmIr { pat: pat_ir, body: arm_out.ir });
        }
        self.verify_exhaustive(&scr.ir.ty, &seen_tags, span)?;
        let out_ty = result_ty.expect("non-empty match has type");
        if scr.untrusted_taint && (matches!(out_ty, Ty::Trusted(_)) || any_spend) {
            return Err(Self::err("S001_UNTRUSTED_CONTROL", "Untrusted scrutinee cannot control Trusted output or budget spend", span));
        }
        Ok(CheckOutcome {
            ir: IrExpr { ty: out_ty, kind: IrKind::Match { scrutinee: Box::new(scr.ir), arms: arm_irs } },
            untrusted_taint: any_taint,
            did_spend: any_spend,
        })
    }

    fn bind_match_pat(
        &mut self,
        scr_ty: &Ty,
        pat: &MatchPatAst,
        taint: bool,
        span: Span,
    ) -> Result<(MatchPatIr, String, Option<(usize, bool, String)>), MirageError> {
        match (scr_ty, pat) {
            (Ty::Enum(ename), MatchPatAst::EnumVariant { enum_name, variant }) => {
                if ename != enum_name {
                    return Err(Self::err("T001_TYPE_MISMATCH", format!("Expected enum {ename}, got {enum_name}"), span));
                }
                let edef = self.schema.enums.get(ename).ok_or_else(|| Self::err("T003_UNKNOWN_TYPE", format!("Unknown enum {ename}"), span))?;
                if !edef.has_variant(variant) {
                    return Err(Self::err("T004_UNKNOWN_VARIANT", format!("Unknown variant {ename}::{variant}"), span));
                }
                Ok((MatchPatIr::EnumVariant { enum_name: ename.clone(), variant: variant.clone() }, variant.clone(), None))
            }
            (Ty::Result(ok_ty, _), MatchPatAst::Ok(bname)) => {
                let is_bud = ok_ty.contains_budget(self.schema);
                let bid = self.push_binding(bname.clone(), (**ok_ty).clone(), taint);
                Ok((MatchPatIr::Ok, "Ok".to_string(), Some((bid, is_bud, bname.clone()))))
            }
            (Ty::Result(_, err_ty), MatchPatAst::Err(bname)) => {
                let is_bud = err_ty.contains_budget(self.schema);
                let bid = self.push_binding(bname.clone(), (**err_ty).clone(), taint);
                Ok((MatchPatIr::Err, "Err".to_string(), Some((bid, is_bud, bname.clone()))))
            }
            _ => Err(Self::err("T001_TYPE_MISMATCH", "Pattern does not match scrutinee type", span)),
        }
    }

    fn verify_exhaustive(&self, scr_ty: &Ty, seen: &BTreeSet<String>, span: Span) -> Result<(), MirageError> {
        match scr_ty {
            Ty::Enum(ename) => {
                let edef = self.schema.enums.get(ename).expect("enum checked");
                for v in &edef.variants {
                    if !seen.contains(v) {
                        return Err(Self::err("T005_NON_EXHAUSTIVE", format!("Missing match arm {ename}::{v}"), span));
                    }
                }
                Ok(())
            }
            Ty::Result(_, _) => {
                if !seen.contains("Ok") || !seen.contains("Err") {
                    return Err(Self::err("T005_NON_EXHAUSTIVE", "Result match must cover both Ok and Err", span));
                }
                Ok(())
            }
            _ => Err(Self::err("T001_TYPE_MISMATCH", "match requires Enum or Result scrutinee", span)),
        }
    }

    fn check_for(
        &mut self,
        idx_name: &str,
        start: &ExprAst,
        end: &ExprAst,
        fuel_max: Option<i64>,
        acc_name: &str,
        init: &ExprAst,
        step: &ExprAst,
        span: Span,
    ) -> Result<CheckOutcome, MirageError> {
        let fuel = fuel_max.unwrap_or(LOOP_FUEL_DEFAULT_MAX);
        if fuel <= 0 || fuel > LOOP_FUEL_HARD_MAX {
            return Err(Self::err("F001_LOOP_FUEL_EXCEEDED", format!("Loop fuel {fuel} outside 1..={LOOP_FUEL_HARD_MAX}"), span));
        }
        let s = self.check_expr(start, Some(&Ty::Int))?;
        self.check_assignable(&s.ir.ty, &Ty::Int, span)?;
        let e = self.check_expr(end, Some(&Ty::Int))?;
        self.check_assignable(&e.ir.ty, &Ty::Int, span)?;
        let init_out = self.check_expr(init, None)?;
        if init_out.ir.ty.contains_budget(self.schema) {
            return Err(Self::err("L001_BUDGET_USE_AFTER_MOVE", "Linear Budget cannot be threaded through a loop accumulator", span));
        }
        let saved = self.consumed_budgets.clone();
        self.push_binding(idx_name.to_string(), Ty::Int, false);
        self.push_binding(acc_name.to_string(), init_out.ir.ty.clone(), init_out.untrusted_taint);
        let step_res = self.check_expr(step, Some(&init_out.ir.ty));
        self.stack.pop();
        self.stack.pop();
        let step_out = step_res?;
        self.check_assignable(&step_out.ir.ty, &init_out.ir.ty, span)?;
        if self.consumed_budgets != saved {
            return Err(Self::err("L001_BUDGET_USE_AFTER_MOVE", "Loop body cannot consume outer linear Budget tokens", span));
        }
        Ok(CheckOutcome {
            ir: IrExpr {
                ty: init_out.ir.ty.clone(),
                kind: IrKind::ForFold {
                    start: Box::new(s.ir),
                    end: Box::new(e.ir),
                    fuel_max: fuel,
                    init: Box::new(init_out.ir),
                    step: Box::new(step_out.ir),
                },
            },
            untrusted_taint: init_out.untrusted_taint || step_out.untrusted_taint,
            did_spend: s.did_spend || e.did_spend || init_out.did_spend || step_out.did_spend,
        })
    }

    fn check_record_lit(&mut self, name: &str, fields: &[(String, ExprAst)], span: Span) -> Result<CheckOutcome, MirageError> {
        let rdef = self
            .schema
            .records
            .get(name)
            .ok_or_else(|| Self::err("T003_UNKNOWN_TYPE", format!("Unknown record '{name}'"), span))?
            .clone();
        let mut provided: BTreeMap<String, (IrExpr, bool, bool)> = BTreeMap::new();
        for (fname, fexpr) in fields {
            let fty = rdef
                .field_ty(fname)
                .ok_or_else(|| Self::err("T007_UNKNOWN_FIELD", format!("Unknown field '{name}.{fname}'"), fexpr.span))?;
            if provided.contains_key(fname) {
                return Err(Self::err("T008_DUP_FIELD", format!("Duplicate field '{fname}' in {name}"), fexpr.span));
            }
            let out = self.check_expr(fexpr, Some(fty))?;
            self.check_assignable(&out.ir.ty, fty, fexpr.span)?;
            provided.insert(fname.clone(), (out.ir, out.untrusted_taint, out.did_spend));
        }
        let mut ordered = Vec::with_capacity(rdef.fields.len());
        let mut taint = false;
        let mut spent = false;
        for (fname, _) in &rdef.fields {
            let Some((ir, t, sp)) = provided.remove(fname) else {
                return Err(Self::err("T009_MISSING_FIELD", format!("Missing field '{fname}' in {name}"), span));
            };
            taint |= t;
            spent |= sp;
            ordered.push((fname.clone(), ir));
        }
        Ok(CheckOutcome {
            ir: IrExpr { ty: Ty::Record(name.to_string()), kind: IrKind::RecordLit { name: name.to_string(), fields: ordered } },
            untrusted_taint: taint,
            did_spend: spent,
        })
    }

    fn check_field_access(&mut self, base: &ExprAst, field: &str, span: Span) -> Result<CheckOutcome, MirageError> {
        let b = self.check_expr(base, None)?;
        let Ty::Record(rname) = &b.ir.ty else {
            return Err(Self::err("T007_UNKNOWN_FIELD", format!("Field access '.{field}' requires a record"), span));
        };
        let rdef = self.schema.records.get(rname).ok_or_else(|| Self::err("T003_UNKNOWN_TYPE", format!("Unknown record '{rname}'"), span))?;
        let fty = rdef
            .field_ty(field)
            .ok_or_else(|| Self::err("T007_UNKNOWN_FIELD", format!("Unknown field '{rname}.{field}'"), span))?
            .clone();
        Ok(CheckOutcome {
            ir: IrExpr { ty: fty.clone(), kind: IrKind::FieldAccess { base: Box::new(b.ir), field: field.to_string() } },
            untrusted_taint: b.untrusted_taint || fty.contains_untrusted(self.schema),
            did_spend: b.did_spend,
        })
    }

    fn check_enum_lit(&self, enum_name: &str, variant: &str, span: Span) -> Result<CheckOutcome, MirageError> {
        let edef = self.schema.enums.get(enum_name).ok_or_else(|| Self::err("T003_UNKNOWN_TYPE", format!("Unknown enum '{enum_name}'"), span))?;
        if !edef.has_variant(variant) {
            return Err(Self::err("T004_UNKNOWN_VARIANT", format!("Unknown variant '{enum_name}::{variant}'"), span));
        }
        Ok(CheckOutcome {
            ir: IrExpr {
                ty: Ty::Enum(enum_name.to_string()),
                kind: IrKind::EnumLit { enum_name: enum_name.to_string(), variant: variant.to_string() },
            },
            untrusted_taint: false,
            did_spend: false,
        })
    }

    fn check_result_ctor(&mut self, is_ok: bool, inner: &ExprAst, expected: Option<&Ty>, span: Span) -> Result<CheckOutcome, MirageError> {
        let Some(Ty::Result(ok_ty, err_ty)) = expected else {
            return Err(Self::err("T010_RESULT_TYPE_NEEDED", "Ok/Err requires known Result<T, E> context", span));
        };
        let target = if is_ok { ok_ty.as_ref() } else { err_ty.as_ref() };
        let sub = self.check_expr(inner, Some(target))?;
        self.check_assignable(&sub.ir.ty, target, span)?;
        let kind = if is_ok { IrKind::ResultOk(Box::new(sub.ir)) } else { IrKind::ResultErr(Box::new(sub.ir)) };
        Ok(CheckOutcome {
            ir: IrExpr { ty: Ty::Result(ok_ty.clone(), err_ty.clone()), kind },
            untrusted_taint: sub.untrusted_taint,
            did_spend: sub.did_spend,
        })
    }

    fn check_call(&mut self, callee: &str, args: &[ExprAst], expected: Option<&Ty>, span: Span) -> Result<CheckOutcome, MirageError> {
        if let Some(res) = self.try_builtin_call(callee, args, expected, span)? {
            return Ok(res);
        }
        let Some(brick) = self.bricks.get(callee) else {
            return Err(Self::err("S002_CAPABILITY_VIOLATION", format!("Unknown or disallowed call '{callee}' (no ambient capabilities)"), span));
        };
        if args.len() != brick.param_types.len() {
            return Err(Self::err("T011_ARITY", format!("Brick '{callee}' expects {} args, got {}", brick.param_types.len(), args.len()), span));
        }
        let mut ir_args = Vec::with_capacity(args.len());
        let mut taint = false;
        let mut spent = false;
        for (a, pt) in args.iter().zip(brick.param_types.iter()) {
            let out = self.check_expr(a, Some(pt))?;
            self.check_assignable(&out.ir.ty, pt, a.span)?;
            taint |= out.untrusted_taint;
            spent |= out.did_spend;
            ir_args.push(out.ir);
        }
        Ok(CheckOutcome {
            ir: IrExpr {
                ty: brick.return_ty.clone(),
                kind: IrKind::CallBrick {
                    callee_hash: brick.merkle_hash.clone(),
                    callee_name: callee.to_string(),
                    args: ir_args,
                },
            },
            untrusted_taint: taint,
            did_spend: spent,
        })
    }

    fn try_builtin_call(&mut self, name: &str, args: &[ExprAst], expected: Option<&Ty>, span: Span) -> Result<Option<CheckOutcome>, MirageError> {
        let Some(op) = lookup_builtin(name) else {
            return Ok(None);
        };
        let out = self.check_builtin(op, args, expected, span)?;
        Ok(Some(out))
    }

    fn check_builtin(&mut self, op: BuiltinOp, args: &[ExprAst], expected: Option<&Ty>, span: Span) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::BytesLen => self.unary_bi(op, args, &Ty::Bytes, Ty::Int, span),
            BuiltinOp::BytesGet => self.binary_bi(op, args, &Ty::Bytes, &Ty::Int, Ty::Int, span),
            BuiltinOp::BytesEq => self.binary_bi(op, args, &Ty::Bytes, &Ty::Bytes, Ty::Bool, span),
            BuiltinOp::StrLen => self.unary_bi(op, args, &Ty::Str, Ty::Int, span),
            BuiltinOp::StrEq | BuiltinOp::StrContains => self.binary_bi(op, args, &Ty::Str, &Ty::Str, Ty::Bool, span),
            BuiltinOp::StrConcat => self.binary_bi(op, args, &Ty::Str, &Ty::Str, Ty::Str, span),
            BuiltinOp::ListEmpty => {
                check_arity(args, 0, span)?;
                let Some(Ty::List(el)) = expected else {
                    return Err(Self::err("T010_RESULT_TYPE_NEEDED", "list_empty() requires known List<T> type", span));
                };
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::List(el.clone()), kind: IrKind::Builtin { op, args: vec![] } }, untrusted_taint: false, did_spend: false })
            }
            BuiltinOp::MapEmpty => {
                check_arity(args, 0, span)?;
                let Some(Ty::Map(k, v)) = expected else {
                    return Err(Self::err("T010_RESULT_TYPE_NEEDED", "map_empty() requires known Map<K, V> type", span));
                };
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Map(k.clone(), v.clone()), kind: IrKind::Builtin { op, args: vec![] } }, untrusted_taint: false, did_spend: false })
            }
            BuiltinOp::BudgetRemaining => self.check_budget_remaining(args, span),
            BuiltinOp::BudgetSpend => self.check_budget_spend(args, span),
            BuiltinOp::BudgetClose => self.unary_bi(op, args, &Ty::Budget, Ty::Int, span),
            _ => self.check_collection_or_security_bi(op, args, span),
        }
    }

    fn check_budget_remaining(&mut self, args: &[ExprAst], span: Span) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 1, span)?;
        let ExprKind::Var(vname) = &args[0].kind else {
            return Err(Self::err("T001_TYPE_MISMATCH", "budget_remaining expects a Budget variable", span));
        };
        let Some((db_idx, b)) = self.lookup(vname) else {
            return Err(Self::err("T002_UNKNOWN_VAR", format!("Unknown identifier '{vname}'"), span));
        };
        if b.ty != Ty::Budget {
            return Err(Self::err("T001_TYPE_MISMATCH", "budget_remaining requires Budget", span));
        }
        if self.consumed_budgets.contains(&b.id) {
            return Err(Self::err("L001_BUDGET_USE_AFTER_MOVE", format!("Budget '{vname}' already consumed"), span));
        }
        Ok(CheckOutcome {
            ir: IrExpr { ty: Ty::Int, kind: IrKind::Builtin { op: BuiltinOp::BudgetRemaining, args: vec![IrExpr { ty: Ty::Budget, kind: IrKind::Var(db_idx) }] } },
            untrusted_taint: false,
            did_spend: false,
        })
    }

    fn check_budget_spend(&mut self, args: &[ExprAst], span: Span) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 2, span)?;
        let b = self.check_expr(&args[0], Some(&Ty::Budget))?;
        self.check_assignable(&b.ir.ty, &Ty::Budget, args[0].span)?;
        let cost = self.check_expr(&args[1], Some(&Ty::Int))?;
        self.check_assignable(&cost.ir.ty, &Ty::Int, args[1].span)?;
        if cost.untrusted_taint {
            return Err(Self::err("S001_UNTRUSTED_CONTROL", "Untrusted value cannot control budget_spend cost", span));
        }
        Ok(CheckOutcome {
            ir: IrExpr { ty: Ty::Budget, kind: IrKind::Builtin { op: BuiltinOp::BudgetSpend, args: vec![b.ir, cost.ir] } },
            untrusted_taint: false,
            did_spend: true,
        })
    }

    fn check_collection_or_security_bi(&mut self, op: BuiltinOp, args: &[ExprAst], span: Span) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::ListLen => {
                check_arity(args, 1, span)?;
                let xs = self.check_expr(&args[0], None)?;
                let Ty::List(_) = xs.ir.ty else { return Err(Self::err("T001_TYPE_MISMATCH", "list_len requires List<T>", span)); };
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Int, kind: IrKind::Builtin { op, args: vec![xs.ir] } }, untrusted_taint: xs.untrusted_taint, did_spend: xs.did_spend })
            }
            BuiltinOp::ListGet => {
                check_arity(args, 2, span)?;
                let xs = self.check_expr(&args[0], None)?;
                let Ty::List(el) = xs.ir.ty.clone() else { return Err(Self::err("T001_TYPE_MISMATCH", "list_get requires List<T>", span)); };
                let idx = self.check_expr(&args[1], Some(&Ty::Int))?;
                self.check_assignable(&idx.ir.ty, &Ty::Int, args[1].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: *el, kind: IrKind::Builtin { op, args: vec![xs.ir, idx.ir] } }, untrusted_taint: xs.untrusted_taint || idx.untrusted_taint, did_spend: xs.did_spend || idx.did_spend })
            }
            BuiltinOp::ListPush => {
                check_arity(args, 2, span)?;
                let xs = self.check_expr(&args[0], None)?;
                let Ty::List(el) = xs.ir.ty.clone() else { return Err(Self::err("T001_TYPE_MISMATCH", "list_push requires List<T>", span)); };
                let val = self.check_expr(&args[1], Some(&el))?;
                self.check_assignable(&val.ir.ty, &el, args[1].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::List(el), kind: IrKind::Builtin { op, args: vec![xs.ir, val.ir] } }, untrusted_taint: xs.untrusted_taint || val.untrusted_taint, did_spend: xs.did_spend || val.did_spend })
            }
            BuiltinOp::ListContains => {
                check_arity(args, 2, span)?;
                let xs = self.check_expr(&args[0], None)?;
                let Ty::List(el) = xs.ir.ty.clone() else { return Err(Self::err("T001_TYPE_MISMATCH", "list_contains requires List<T>", span)); };
                let val = self.check_expr(&args[1], Some(&el))?;
                self.check_assignable(&val.ir.ty, &el, args[1].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Bool, kind: IrKind::Builtin { op, args: vec![xs.ir, val.ir] } }, untrusted_taint: xs.untrusted_taint || val.untrusted_taint, did_spend: xs.did_spend || val.did_spend })
            }
            BuiltinOp::MapLen | BuiltinOp::MapKeys => {
                check_arity(args, 1, span)?;
                let m = self.check_expr(&args[0], None)?;
                let Ty::Map(k, _) = m.ir.ty.clone() else { return Err(Self::err("T001_TYPE_MISMATCH", "map op requires Map<K, V>", span)); };
                let out_ty = if matches!(op, BuiltinOp::MapLen) { Ty::Int } else { Ty::List(k) };
                Ok(CheckOutcome { ir: IrExpr { ty: out_ty, kind: IrKind::Builtin { op, args: vec![m.ir] } }, untrusted_taint: m.untrusted_taint, did_spend: m.did_spend })
            }
            BuiltinOp::MapContains => {
                check_arity(args, 2, span)?;
                let m = self.check_expr(&args[0], None)?;
                let Ty::Map(k, _) = m.ir.ty.clone() else { return Err(Self::err("T001_TYPE_MISMATCH", "map_contains requires Map<K, V>", span)); };
                let key = self.check_expr(&args[1], Some(&k))?;
                self.check_assignable(&key.ir.ty, &k, args[1].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Bool, kind: IrKind::Builtin { op, args: vec![m.ir, key.ir] } }, untrusted_taint: m.untrusted_taint || key.untrusted_taint, did_spend: m.did_spend || key.did_spend })
            }
            BuiltinOp::MapGet => {
                check_arity(args, 3, span)?;
                let m = self.check_expr(&args[0], None)?;
                let Ty::Map(k, v) = m.ir.ty.clone() else { return Err(Self::err("T001_TYPE_MISMATCH", "map_get requires Map<K, V>", span)); };
                let key = self.check_expr(&args[1], Some(&k))?;
                self.check_assignable(&key.ir.ty, &k, args[1].span)?;
                let def = self.check_expr(&args[2], Some(&v))?;
                self.check_assignable(&def.ir.ty, &v, args[2].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: *v, kind: IrKind::Builtin { op, args: vec![m.ir, key.ir, def.ir] } }, untrusted_taint: m.untrusted_taint || key.untrusted_taint || def.untrusted_taint, did_spend: m.did_spend || key.did_spend || def.did_spend })
            }
            BuiltinOp::MapPut => {
                check_arity(args, 3, span)?;
                let m = self.check_expr(&args[0], None)?;
                let Ty::Map(k, v) = m.ir.ty.clone() else { return Err(Self::err("T001_TYPE_MISMATCH", "map_put requires Map<K, V>", span)); };
                let key = self.check_expr(&args[1], Some(&k))?;
                self.check_assignable(&key.ir.ty, &k, args[1].span)?;
                let val = self.check_expr(&args[2], Some(&v))?;
                self.check_assignable(&val.ir.ty, &v, args[2].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Map(k, v), kind: IrKind::Builtin { op, args: vec![m.ir, key.ir, val.ir] } }, untrusted_taint: m.untrusted_taint || key.untrusted_taint || val.untrusted_taint, did_spend: m.did_spend || key.did_spend || val.did_spend })
            }
            _ => self.check_security_bi(op, args, span),
        }
    }

    fn check_security_bi(&mut self, op: BuiltinOp, args: &[ExprAst], span: Span) -> Result<CheckOutcome, MirageError> {
        match op {
            BuiltinOp::TrustLiteral => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                if sub.untrusted_taint || sub.ir.ty.contains_untrusted(self.schema) {
                    return Err(Self::err("S001_UNTRUSTED_CONTROL", "trust_literal rejects Untrusted input", span));
                }
                if sub.ir.ty.contains_pii(self.schema) {
                    return Err(Self::err("S003_PII_LEAK", "trust_literal rejects Pii input", span));
                }
                let ty = Ty::Trusted(Box::new(sub.ir.ty.clone()));
                Ok(CheckOutcome { ir: IrExpr { ty, kind: IrKind::Builtin { op, args: vec![sub.ir] } }, untrusted_taint: false, did_spend: sub.did_spend })
            }
            BuiltinOp::UnwrapTrusted => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                let Ty::Trusted(inner) = &sub.ir.ty else {
                    return Err(Self::err("S001_UNTRUSTED_CONTROL", "unwrap_trusted requires Trusted<T>", span));
                };
                let inner_ty = (**inner).clone();
                Ok(CheckOutcome { ir: IrExpr { ty: inner_ty, kind: IrKind::Builtin { op, args: vec![sub.ir] } }, untrusted_taint: false, did_spend: sub.did_spend })
            }
            BuiltinOp::UntrustedLen => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                let Ty::Untrusted(inner) = &sub.ir.ty else {
                    return Err(Self::err("T001_TYPE_MISMATCH", "untrusted_len requires Untrusted<Str|Bytes>", span));
                };
                if !matches!(**inner, Ty::Str | Ty::Bytes) {
                    return Err(Self::err("T001_TYPE_MISMATCH", "untrusted_len requires Untrusted<Str> or Untrusted<Bytes>", span));
                }
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Int, kind: IrKind::Builtin { op, args: vec![sub.ir] } }, untrusted_taint: false, did_spend: sub.did_spend })
            }
            BuiltinOp::SanitizeAlnum => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], Some(&Ty::Untrusted(Box::new(Ty::Str))))?;
                self.check_assignable(&sub.ir.ty, &Ty::Untrusted(Box::new(Ty::Str)), args[0].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Trusted(Box::new(Ty::Str)), kind: IrKind::Builtin { op, args: vec![sub.ir] } }, untrusted_taint: false, did_spend: sub.did_spend })
            }
            BuiltinOp::SanitizeIntRange => {
                check_arity(args, 3, span)?;
                let sub = self.check_expr(&args[0], Some(&Ty::Untrusted(Box::new(Ty::Int))))?;
                self.check_assignable(&sub.ir.ty, &Ty::Untrusted(Box::new(Ty::Int)), args[0].span)?;
                let lo = self.check_expr(&args[1], Some(&Ty::Int))?;
                let hi = self.check_expr(&args[2], Some(&Ty::Int))?;
                self.check_assignable(&lo.ir.ty, &Ty::Int, args[1].span)?;
                self.check_assignable(&hi.ir.ty, &Ty::Int, args[2].span)?;
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Trusted(Box::new(Ty::Int)), kind: IrKind::Builtin { op, args: vec![sub.ir, lo.ir, hi.ir] } }, untrusted_taint: false, did_spend: sub.did_spend })
            }
            BuiltinOp::RedactPii => {
                check_arity(args, 1, span)?;
                let sub = self.check_expr(&args[0], None)?;
                let Ty::Pii(_) = sub.ir.ty else {
                    return Err(Self::err("T001_TYPE_MISMATCH", "redact_pii requires Pii<T>", span));
                };
                Ok(CheckOutcome { ir: IrExpr { ty: Ty::Str, kind: IrKind::Builtin { op, args: vec![sub.ir] } }, untrusted_taint: false, did_spend: sub.did_spend })
            }
            _ => unreachable!(),
        }
    }

    fn unary_bi(&mut self, op: BuiltinOp, args: &[ExprAst], arg_ty: &Ty, ret_ty: Ty, span: Span) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 1, span)?;
        let a = self.check_expr(&args[0], Some(arg_ty))?;
        self.check_assignable(&a.ir.ty, arg_ty, args[0].span)?;
        Ok(CheckOutcome { ir: IrExpr { ty: ret_ty, kind: IrKind::Builtin { op, args: vec![a.ir] } }, untrusted_taint: a.untrusted_taint, did_spend: a.did_spend })
    }

    fn binary_bi(&mut self, op: BuiltinOp, args: &[ExprAst], t1: &Ty, t2: &Ty, ret_ty: Ty, span: Span) -> Result<CheckOutcome, MirageError> {
        check_arity(args, 2, span)?;
        let a = self.check_expr(&args[0], Some(t1))?;
        self.check_assignable(&a.ir.ty, t1, args[0].span)?;
        let b = self.check_expr(&args[1], Some(t2))?;
        self.check_assignable(&b.ir.ty, t2, args[1].span)?;
        Ok(CheckOutcome {
            ir: IrExpr { ty: ret_ty, kind: IrKind::Builtin { op, args: vec![a.ir, b.ir] } },
            untrusted_taint: a.untrusted_taint || b.untrusted_taint,
            did_spend: a.did_spend || b.did_spend,
        })
    }
}

fn check_arity(args: &[ExprAst], expected: usize, span: Span) -> Result<(), MirageError> {
    if args.len() != expected {
        Err(MirageError::new("T011_ARITY", format!("Expected {expected} arguments, got {}", args.len())).with_span(span.line, span.col))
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
        "redact_pii" => Some(BuiltinOp::RedactPii),
        "budget_remaining" => Some(BuiltinOp::BudgetRemaining),
        "budget_spend" => Some(BuiltinOp::BudgetSpend),
        "budget_close" => Some(BuiltinOp::BudgetClose),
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
                    Err(MirageError::new("T003_UNKNOWN_TYPE", format!("Unknown type '{other}'")).with_span(span.line, span.col))
                }
            }
        },
        TyAst::Generic { name, args } => match (name.as_str(), args.as_slice()) {
            ("Result", [a, b]) => Ok(Ty::Result(Box::new(resolve_ty(a, schema, span)?), Box::new(resolve_ty(b, schema, span)?))),
            ("List", [a]) => Ok(Ty::List(Box::new(resolve_ty(a, schema, span)?))),
            ("Map", [k, v]) => Ok(Ty::Map(Box::new(resolve_ty(k, schema, span)?), Box::new(resolve_ty(v, schema, span)?))),
            ("Trusted", [a]) => Ok(Ty::Trusted(Box::new(resolve_ty(a, schema, span)?))),
            ("Untrusted", [a]) => Ok(Ty::Untrusted(Box::new(resolve_ty(a, schema, span)?))),
            ("Pii", [a]) => Ok(Ty::Pii(Box::new(resolve_ty(a, schema, span)?))),
            _ => Err(MirageError::new("T003_UNKNOWN_TYPE", format!("Invalid generic type '{name}'")).with_span(span.line, span.col)),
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
            resolved.push((fname.clone(), resolve_ty(fty, &schema, rec.span)?));
        }
        schema.add_record(RecordDef::new(rec.name.clone(), resolved));
    }
    Ok(schema)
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
        let untrusted = pty.contains_untrusted(schema);
        let id = checker.push_binding(pname.clone(), pty.clone(), untrusted);
        if pty.contains_budget(schema) {
            param_budget_ids.push((id, pname.clone()));
        }
    }
    let mut req_irs = Vec::new();
    for r in &brick.requires {
        let saved = checker.consumed_budgets.clone();
        let ro = checker.check_expr(r, Some(&Ty::Bool))?;
        checker.check_assignable(&ro.ir.ty, &Ty::Bool, r.span)?;
        checker.consumed_budgets = saved;
        req_irs.push(ro.ir);
    }
    let body_out = checker.check_expr(&brick.body, Some(&return_ty))?;
    checker.check_assignable(&body_out.ir.ty, &return_ty, brick.span)?;
    for (bid, bname) in param_budget_ids {
        if !checker.consumed_budgets.contains(&bid) {
            return Err(MirageError::new("L002_BUDGET_LEAKED", format!("Linear Budget parameter '{bname}' was never returned or closed")).with_span(brick.span.line, brick.span.col));
        }
    }
    let mut ens_irs = Vec::new();
    if !brick.ensures.is_empty() {
        let saved = checker.consumed_budgets.clone();
        checker.push_binding("result".to_string(), return_ty.clone(), false);
        for e in &brick.ensures {
            let eo = checker.check_expr(e, Some(&Ty::Bool))?;
            checker.check_assignable(&eo.ir.ty, &Ty::Bool, e.span)?;
            ens_irs.push(eo.ir);
        }
        checker.stack.pop();
        checker.consumed_budgets = saved;
    }
    let contract = BrickContract { requires: req_irs, ensures: ens_irs, spend_limit: brick.spend_limit };
    let cb = CanonicalBrick::finalize(brick.name.clone(), param_names, param_types, return_ty, contract, body_out.ir);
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
    let mut all_holes = Vec::new();
    for b in &ast.bricks {
        let (cb, holes) = check_brick_ast(b, &schema, &bricks, opts)?;
        all_holes.extend(holes);
        bricks.insert(cb.name.clone(), cb);
    }
    Ok(CheckedModule { schema, bricks, holes: all_holes })
}
