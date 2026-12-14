use crate::solver::{Z3Status, run_z3_smt2};
use mirage_core::error::{MirageError, Span};
use mirage_core::json::JsonVal;
use mirage_ir::ir::{BinOp, BuiltinOp, CanonicalBrick, IrExpr, IrKind, MatchPatIr, UnOp};
use mirage_ir::types::{Schema, Ty};
use std::collections::BTreeMap;
use std::time::Instant;

const SMT_PRELUDE: &str = "\
(define-const MIRAGE_I64_MIN Int (- 9223372036854775808))\n\
(define-const MIRAGE_I64_MAX Int 9223372036854775807)\n\
(define-fun mirage_in_i64 ((x Int)) Bool (and (>= x MIRAGE_I64_MIN) (<= x MIRAGE_I64_MAX)))\n\
(define-fun mirage_tdiv ((a Int) (b Int)) Int (let ((q (div (abs a) (abs b)))) (ite (= (< a 0) (< b 0)) q (- q))))\n\
(define-fun mirage_tmod ((a Int) (b Int)) Int (- a (* b (mirage_tdiv a b))))\n";

const MAX_STATIC_UNROLL: i64 = 16;

struct ForFoldIr<'a> {
    start: &'a IrExpr,
    end: &'a IrExpr,
    fuel_max: i64,
    init: &'a IrExpr,
    step: &'a IrExpr,
    ret_ty: &'a Ty,
    span: Span,
}

#[derive(Debug, Clone)]
pub struct Obligation {
    pub code: String,
    pub desc: String,
    pub path_cond: String,
    pub goal: String,
    pub span: Span,
}

#[derive(Debug, Clone)]
pub struct VerifyReport {
    pub ok: bool,
    pub obligations_checked: usize,
    pub elapsed_ms: i64,
    pub failed_code: Option<String>,
    pub failed_desc: Option<String>,
    pub failed_span: Option<Span>,
    pub counterexample: BTreeMap<String, JsonVal>,
}

impl VerifyReport {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(self.ok)),
            (
                "obligations_checked",
                JsonVal::Int(self.obligations_checked as i64),
            ),
            ("elapsed_ms", JsonVal::Int(self.elapsed_ms)),
            (
                "failed_code",
                match &self.failed_code {
                    Some(c) => JsonVal::Str(c.clone()),
                    None => JsonVal::Null,
                },
            ),
            (
                "failed_desc",
                match &self.failed_desc {
                    Some(d) => JsonVal::Str(d.clone()),
                    None => JsonVal::Null,
                },
            ),
            (
                "failed_span",
                match self.failed_span {
                    Some(sp) if sp.is_known() => JsonVal::obj(vec![
                        ("line", JsonVal::Int(sp.line as i64)),
                        ("col", JsonVal::Int(sp.col as i64)),
                    ]),
                    _ => JsonVal::Null,
                },
            ),
            ("counterexample", JsonVal::Obj(self.counterexample.clone())),
        ])
    }
}

#[derive(Debug, Clone)]
pub(crate) enum SmtVal {
    Atom(String),
    Str(String),
    Seq {
        len_sym: String,
    },
    Rec(BTreeMap<String, SmtVal>),
    Opt {
        is_some: String,
        val: Box<SmtVal>,
    },
    Res {
        is_ok: String,
        ok_v: Box<SmtVal>,
        err_v: Box<SmtVal>,
    },
    Opaque,
}

impl SmtVal {
    pub(crate) fn as_atom(&self) -> Option<&str> {
        match self {
            Self::Atom(s) => Some(s.as_str()),
            _ => None,
        }
    }

    fn as_str(&self) -> Option<&str> {
        match self {
            Self::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    fn as_seq_len(&self) -> Option<String> {
        match self {
            Self::Str(s) => Some(format!("(str.len {s})")),
            Self::Seq { len_sym } => Some(len_sym.clone()),
            _ => None,
        }
    }
}

pub(crate) struct SmtCtx<'a> {
    pub(crate) schema: &'a Schema,
    pub(crate) bricks_by_hash: BTreeMap<String, &'a CanonicalBrick>,
    pub(crate) decls: Vec<String>,
    pub(crate) assumes: Vec<String>,
    pub(crate) obligations: Vec<Obligation>,
    pub(crate) env: Vec<SmtVal>,
    fresh_id: usize,
    spend_terms: Vec<String>,
    pub(crate) mangled_to_orig: BTreeMap<String, String>,
}

impl<'a> SmtCtx<'a> {
    pub(crate) fn new(
        schema: &'a Schema,
        all_bricks: &'a BTreeMap<String, CanonicalBrick>,
    ) -> Self {
        let mut by_hash = BTreeMap::new();
        for b in all_bricks.values() {
            by_hash.insert(b.merkle_hash.clone(), b);
        }
        Self {
            schema,
            bricks_by_hash: by_hash,
            decls: Vec::new(),
            assumes: Vec::new(),
            obligations: Vec::new(),
            env: Vec::new(),
            fresh_id: 0,
            spend_terms: Vec::new(),
            mangled_to_orig: BTreeMap::new(),
        }
    }

    fn fresh_name(&mut self, prefix: &str) -> String {
        let id = self.fresh_id;
        self.fresh_id += 1;
        format!("mf_{prefix}_{id}")
    }

    fn add_guarded_assume(&mut self, pc: &str, fact: String) {
        if pc == "true" {
            self.assumes.push(fact);
        } else if pc != "false" {
            self.assumes.push(format!("(=> {pc} {fact})"));
        }
    }

    pub(crate) fn declare_ty(&mut self, name: &str, ty: &Ty, pc: &str) -> SmtVal {
        match ty {
            Ty::Int => {
                self.decls.push(format!("(declare-const {name} Int)"));
                self.add_guarded_assume(pc, format!("(mirage_in_i64 {name})"));
                SmtVal::Atom(name.to_string())
            }
            Ty::Bool => {
                self.decls.push(format!("(declare-const {name} Bool)"));
                SmtVal::Atom(name.to_string())
            }
            Ty::Budget => {
                self.decls.push(format!("(declare-const {name} Int)"));
                self.add_guarded_assume(
                    pc,
                    format!("(and (>= {name} 0) (<= {name} MIRAGE_I64_MAX))"),
                );
                SmtVal::Atom(name.to_string())
            }
            Ty::Enum(ename) => {
                self.decls.push(format!("(declare-const {name} Int)"));
                if let Some(ed) = self.schema.enums.get(ename) {
                    let hi = ed.variants.len() as i64;
                    self.add_guarded_assume(pc, format!("(and (>= {name} 0) (< {name} {hi}))"));
                }
                SmtVal::Atom(name.to_string())
            }
            Ty::Str => {
                self.decls.push(format!("(declare-const {name} String)"));
                self.add_guarded_assume(
                    pc,
                    format!("(and (mirage_utf8 {name}) (<= (str.len {name}) MIRAGE_I64_MAX))"),
                );
                SmtVal::Str(name.to_string())
            }
            Ty::Bytes | Ty::List(_) => {
                let len_sym = format!("{name}__len");
                self.decls.push(format!("(declare-const {len_sym} Int)"));
                self.add_guarded_assume(
                    pc,
                    format!("(and (>= {len_sym} 0) (<= {len_sym} MIRAGE_I64_MAX))"),
                );
                SmtVal::Seq { len_sym }
            }
            Ty::Option(inner) => {
                let is_some = format!("{name}__is_some");
                self.decls.push(format!("(declare-const {is_some} Bool)"));
                let val = self.declare_ty(&format!("{name}__val"), inner, pc);
                SmtVal::Opt {
                    is_some,
                    val: Box::new(val),
                }
            }
            Ty::Trusted(inner) | Ty::Untrusted(inner) | Ty::Pii(inner) => {
                self.declare_ty(name, inner, pc)
            }
            Ty::Record(rname) => self.declare_record(name, rname, pc),
            Ty::Result(ok_t, err_t) => self.declare_result(name, ok_t, err_t, pc),
            Ty::Map(_, _) => SmtVal::Opaque,
        }
    }

    fn declare_result(&mut self, name: &str, ok_t: &Ty, err_t: &Ty, pc: &str) -> SmtVal {
        let is_ok = format!("{name}__is_ok");
        self.decls.push(format!("(declare-const {is_ok} Bool)"));
        let ov = self.declare_ty(&format!("{name}__ok"), ok_t, pc);
        let ev = self.declare_ty(&format!("{name}__err"), err_t, pc);
        SmtVal::Res {
            is_ok,
            ok_v: Box::new(ov),
            err_v: Box::new(ev),
        }
    }

    fn declare_record(&mut self, name: &str, rname: &str, pc: &str) -> SmtVal {
        let mut m = BTreeMap::new();
        if let Some(rd) = self.schema.records.get(rname) {
            for (fname, fty) in &rd.fields {
                let sym = format!("{name}__{fname}");
                let fval = self.declare_ty(&sym, fty, pc);
                if let Some((lo, hi)) = rd.field_bound(fname)
                    && let Some(atom) = fval.as_atom()
                {
                    self.add_guarded_assume(
                        pc,
                        format!(
                            "(and (>= {atom} {}) (<= {atom} {}))",
                            smt_int(lo),
                            smt_int(hi)
                        ),
                    );
                }
                m.insert(fname.clone(), fval);
            }
        }
        SmtVal::Rec(m)
    }

    fn lookup_db(&self, idx: usize) -> SmtVal {
        let len = self.env.len();
        assert!(idx < len);
        self.env[len - 1 - idx].clone()
    }

    fn enum_tag(&self, enum_name: &str, variant: &str) -> i64 {
        self.schema
            .enums
            .get(enum_name)
            .and_then(|e| e.variants.iter().position(|v| v == variant))
            .map(|i| i as i64)
            .unwrap_or(0)
    }

    fn encode_wrapper(&mut self, expr: &IrExpr, pc: &str) -> SmtVal {
        match &expr.kind {
            IrKind::ResultOk(inner) => {
                let ov = self.encode(inner, pc);
                let ev = self.fresh_dummy(&expr.ty, false);
                SmtVal::Res {
                    is_ok: "true".to_string(),
                    ok_v: Box::new(ov),
                    err_v: Box::new(ev),
                }
            }
            IrKind::ResultErr(inner) => {
                let ev = self.encode(inner, pc);
                let ov = self.fresh_dummy(&expr.ty, true);
                SmtVal::Res {
                    is_ok: "false".to_string(),
                    ok_v: Box::new(ov),
                    err_v: Box::new(ev),
                }
            }
            IrKind::OptionSome(inner) => SmtVal::Opt {
                is_some: "true".to_string(),
                val: Box::new(self.encode(inner, pc)),
            },
            IrKind::OptionNone => {
                let val = match &expr.ty {
                    Ty::Option(inner) => {
                        let sym = self.fresh_name("none_dummy");
                        self.declare_ty(&sym, inner, "false")
                    }
                    _ => SmtVal::Opaque,
                };
                SmtVal::Opt {
                    is_some: "false".to_string(),
                    val: Box::new(val),
                }
            }
            _ => unreachable!(),
        }
    }

    pub(crate) fn encode(&mut self, expr: &IrExpr, pc: &str) -> SmtVal {
        match &expr.kind {
            IrKind::IntLit(n) => SmtVal::Atom(smt_int(*n)),
            IrKind::BoolLit(b) => SmtVal::Atom(if *b { "true" } else { "false" }.to_string()),
            IrKind::StrLit(s) => SmtVal::Str(smt_str_lit(s)),
            IrKind::BytesLit(bs) => SmtVal::Seq {
                len_sym: bs.len().to_string(),
            },
            IrKind::Var(idx) => self.lookup_db(*idx),
            IrKind::EnumLit { enum_name, variant } => {
                SmtVal::Atom(self.enum_tag(enum_name, variant).to_string())
            }
            IrKind::Unary { op, expr: sub } => self.encode_unary(*op, sub, expr.span, pc),
            IrKind::Binary { op, left, right } => {
                self.encode_binary(*op, left, right, expr.span, pc)
            }
            IrKind::Let { value, body } => {
                let v = self.encode(value, pc);
                self.env.push(v);
                let out = self.encode(body, pc);
                self.env.pop();
                out
            }
            IrKind::If {
                cond,
                then_br,
                else_br,
            } => self.encode_if(cond, then_br, else_br, pc),
            IrKind::Match { scrutinee, arms } => self.encode_match(scrutinee, arms, pc),
            IrKind::ForFold {
                start,
                end,
                fuel_max,
                init,
                step,
            } => self.encode_for(
                ForFoldIr {
                    start,
                    end,
                    fuel_max: *fuel_max,
                    init,
                    step,
                    ret_ty: &expr.ty,
                    span: expr.span,
                },
                pc,
            ),
            IrKind::RecordLit { name, fields } => self.encode_record_lit(name, fields, pc),
            IrKind::FieldAccess { base, field } => match self.encode(base, pc) {
                SmtVal::Rec(mut m) => m.remove(field).unwrap_or(SmtVal::Opaque),
                _ => SmtVal::Opaque,
            },
            IrKind::ResultOk(_)
            | IrKind::ResultErr(_)
            | IrKind::OptionSome(_)
            | IrKind::OptionNone => self.encode_wrapper(expr, pc),
            IrKind::Builtin { op, args } => self.encode_builtin(*op, args, &expr.ty, expr.span, pc),
            IrKind::CallBrick {
                callee_hash, args, ..
            } => self.encode_modular_call(callee_hash, args, &expr.ty, expr.span, pc),
            IrKind::Hole { .. } => SmtVal::Opaque,
        }
    }

    fn encode_record_lit(&mut self, name: &str, fields: &[(String, IrExpr)], pc: &str) -> SmtVal {
        let mut m = BTreeMap::new();
        let bounds = self
            .schema
            .records
            .get(name)
            .map(|rd| rd.field_bounds.clone())
            .unwrap_or_default();
        for (fname, fexpr) in fields {
            let fv = self.encode(fexpr, pc);
            if let Some((lo, hi)) = bounds.get(fname)
                && let Some(a) = fv.as_atom()
            {
                self.obligations.push(Obligation {
                    code: "Z023_FIELD_RANGE".to_string(),
                    desc: format!("Field '{name}.{fname}' must satisfy {lo} <= val <= {hi}"),
                    path_cond: pc.to_string(),
                    goal: format!("(and (>= {a} {}) (<= {a} {}))", smt_int(*lo), smt_int(*hi)),
                    span: fexpr.span,
                });
            }
            m.insert(fname.clone(), fv);
        }
        SmtVal::Rec(m)
    }

    fn fresh_dummy(&mut self, res_ty: &Ty, want_ok: bool) -> SmtVal {
        let Ty::Result(ok_t, err_t) = res_ty else {
            return SmtVal::Opaque;
        };
        let sym = self.fresh_name("dummy");
        self.declare_ty(&sym, if want_ok { ok_t } else { err_t }, "false")
    }

    fn encode_unary(&mut self, op: UnOp, sub: &IrExpr, span: Span, pc: &str) -> SmtVal {
        let sv = self.encode(sub, pc);
        let Some(a) = sv.as_atom() else {
            return SmtVal::Opaque;
        };
        match op {
            UnOp::Neg => {
                self.obligations.push(Obligation {
                    code: "Z001_INT_OVERFLOW".to_string(),
                    desc: "Unary negation cannot negate i64::MIN".to_string(),
                    path_cond: pc.to_string(),
                    goal: format!("(not (= {a} MIRAGE_I64_MIN))"),
                    span,
                });
                SmtVal::Atom(format!("(- {a})"))
            }
            UnOp::Not => SmtVal::Atom(format!("(not {a})")),
        }
    }

    fn encode_smt_eq(&mut self, lv: &SmtVal, rv: &SmtVal) -> String {
        match (lv, rv) {
            (SmtVal::Atom(a), SmtVal::Atom(b)) | (SmtVal::Str(a), SmtVal::Str(b)) => {
                format!("(= {a} {b})")
            }
            (
                SmtVal::Opt {
                    is_some: ia,
                    val: va,
                },
                SmtVal::Opt {
                    is_some: ib,
                    val: vb,
                },
            ) => {
                let veq = self.encode_smt_eq(va, vb);
                format!("(and (= {ia} {ib}) (=> {ia} {veq}))")
            }
            (
                SmtVal::Res {
                    is_ok: ia,
                    ok_v: oa,
                    err_v: ea,
                },
                SmtVal::Res {
                    is_ok: ib,
                    ok_v: ob,
                    err_v: eb,
                },
            ) => {
                let oeq = self.encode_smt_eq(oa, ob);
                let eeq = self.encode_smt_eq(ea, eb);
                format!("(and (= {ia} {ib}) (ite {ia} {oeq} {eeq}))")
            }
            (SmtVal::Rec(ma), SmtVal::Rec(mb)) => {
                let mut parts = Vec::new();
                for (k, va) in ma {
                    if let Some(vb) = mb.get(k) {
                        parts.push(self.encode_smt_eq(va, vb));
                    }
                }
                if parts.is_empty() {
                    "true".to_string()
                } else if parts.len() == 1 {
                    parts.remove(0)
                } else {
                    format!("(and {})", parts.join(" "))
                }
            }
            _ => {
                let sym = self.fresh_name("eq_opaque");
                self.decls.push(format!("(declare-const {sym} Bool)"));
                sym
            }
        }
    }

    fn push_div_obs(&mut self, a: &str, b: &str, span: Span, pc: &str) {
        self.obligations.push(Obligation {
            code: "Z002_DIV_ZERO".to_string(),
            desc: "Divisor/modulo operand must be non-zero".to_string(),
            path_cond: pc.to_string(),
            goal: format!("(not (= {b} 0))"),
            span,
        });
        self.obligations.push(Obligation {
            code: "Z001_INT_OVERFLOW".to_string(),
            desc: "Signed i64 division/modulo cannot divide i64::MIN by -1".to_string(),
            path_cond: pc.to_string(),
            goal: format!("(not (and (= {a} MIRAGE_I64_MIN) (= {b} (- 1))))"),
            span,
        });
    }

    fn encode_binary(
        &mut self,
        op: BinOp,
        left: &IrExpr,
        right: &IrExpr,
        span: Span,
        pc: &str,
    ) -> SmtVal {
        let lv = self.encode(left, pc);
        let right_pc = match (op, lv.as_atom()) {
            (BinOp::And, Some(a)) => format!("(and {pc} {a})"),
            (BinOp::Or, Some(a)) => format!("(and {pc} (not {a}))"),
            _ => pc.to_string(),
        };
        let rv = self.encode(right, &right_pc);
        if matches!(op, BinOp::Eq | BinOp::Ne) {
            let eq = self.encode_smt_eq(&lv, &rv);
            return SmtVal::Atom(if matches!(op, BinOp::Eq) {
                eq
            } else {
                format!("(not {eq})")
            });
        }
        let (Some(a), Some(b)) = (lv.as_atom(), rv.as_atom()) else {
            return SmtVal::Opaque;
        };
        if matches!(op, BinOp::Div | BinOp::Mod) {
            self.push_div_obs(a, b, span, pc);
        }
        let s = match op {
            BinOp::Add => {
                let expr = format!("(+ {a} {b})");
                self.push_overflow_ob(pc, "i64 addition overflow", &expr, span);
                expr
            }
            BinOp::Sub => {
                let expr = format!("(- {a} {b})");
                self.push_overflow_ob(pc, "i64 subtraction overflow", &expr, span);
                expr
            }
            BinOp::Mul => {
                let expr = format!("(* {a} {b})");
                self.push_overflow_ob(pc, "i64 multiplication overflow", &expr, span);
                expr
            }
            BinOp::Div => format!("(mirage_tdiv {a} {b})"),
            BinOp::Mod => format!("(mirage_tmod {a} {b})"),
            BinOp::Eq => format!("(= {a} {b})"),
            BinOp::Ne => format!("(not (= {a} {b}))"),
            BinOp::Lt => format!("(< {a} {b})"),
            BinOp::Le => format!("(<= {a} {b})"),
            BinOp::Gt => format!("(> {a} {b})"),
            BinOp::Ge => format!("(>= {a} {b})"),
            BinOp::And => format!("(and {a} {b})"),
            BinOp::Or => format!("(or {a} {b})"),
        };
        SmtVal::Atom(s)
    }

    fn push_overflow_ob(&mut self, pc: &str, desc: &str, expr: &str, span: Span) {
        self.obligations.push(Obligation {
            code: "Z001_INT_OVERFLOW".to_string(),
            desc: desc.to_string(),
            path_cond: pc.to_string(),
            goal: format!("(mirage_in_i64 {expr})"),
            span,
        });
    }

    fn encode_if(&mut self, cond: &IrExpr, then_br: &IrExpr, else_br: &IrExpr, pc: &str) -> SmtVal {
        let cv = self.encode(cond, pc);
        let ca = match cv.as_atom() {
            Some(a) => a.to_string(),
            None => {
                let sym = self.fresh_name("if_cond");
                self.decls.push(format!("(declare-const {sym} Bool)"));
                sym
            }
        };
        let tpc = format!("(and {pc} {ca})");
        let epc = format!("(and {pc} (not {ca}))");
        let tv = self.encode(then_br, &tpc);
        let ev = self.encode(else_br, &epc);
        ite_smt(&ca, &tv, &ev)
    }

    fn encode_match(
        &mut self,
        scrutinee: &IrExpr,
        arms: &[mirage_ir::ir::MatchArmIr],
        pc: &str,
    ) -> SmtVal {
        let sv = self.encode(scrutinee, pc);
        let mut pairs: Vec<(String, SmtVal)> = Vec::new();
        for arm in arms {
            let (guard, pushed) = match (&arm.pat, &sv) {
                (MatchPatIr::EnumVariant { enum_name, variant }, SmtVal::Atom(a)) => (
                    format!("(= {a} {})", self.enum_tag(enum_name, variant)),
                    false,
                ),
                (MatchPatIr::Ok, SmtVal::Res { is_ok, ok_v, .. }) => {
                    self.env.push((**ok_v).clone());
                    (is_ok.clone(), true)
                }
                (MatchPatIr::Err, SmtVal::Res { is_ok, err_v, .. }) => {
                    self.env.push((**err_v).clone());
                    (format!("(not {is_ok})"), true)
                }
                (MatchPatIr::Some, SmtVal::Opt { is_some, val }) => {
                    self.env.push((**val).clone());
                    (is_some.clone(), true)
                }
                (MatchPatIr::None, SmtVal::Opt { is_some, .. }) => {
                    (format!("(not {is_some})"), false)
                }
                _ => {
                    let sym = self.fresh_name("match_opaque");
                    return self.declare_ty(&sym, &arms[0].body.ty, pc);
                }
            };
            let apc = format!("(and {pc} {guard})");
            let av = self.encode(&arm.body, &apc);
            if pushed {
                self.env.pop();
            }
            pairs.push((guard, av));
        }
        let mut acc = pairs.pop().expect("non-empty match").1;
        while let Some((g, v)) = pairs.pop() {
            acc = ite_smt(&g, &v, &acc);
        }
        acc
    }

    fn encode_for(&mut self, spec: ForFoldIr<'_>, pc: &str) -> SmtVal {
        let ForFoldIr {
            start,
            end,
            fuel_max,
            init,
            step,
            ret_ty,
            span,
        } = spec;
        let sv = self.encode(start, pc);
        let ev = self.encode(end, pc);
        let init_v = self.encode(init, pc);
        if let (Some(sa), Some(ea)) = (sv.as_atom(), ev.as_atom()) {
            self.obligations.push(Obligation {
                code: "Z003_LOOP_BOUNDS".to_string(),
                desc: format!("Loop span must satisfy 0 <= end - start <= {fuel_max}"),
                path_cond: pc.to_string(),
                goal: format!("(and (<= {sa} {ea}) (<= (- {ea} {sa}) {fuel_max}))"),
                span,
            });
            if let (IrKind::IntLit(lo), IrKind::IntLit(hi)) = (&start.kind, &end.kind)
                && *lo <= *hi
                && (*hi - *lo) <= MAX_STATIC_UNROLL
                && (*hi - *lo) <= fuel_max
            {
                let mut acc = init_v;
                for i in *lo..*hi {
                    self.env.push(SmtVal::Atom(smt_int(i)));
                    self.env.push(acc);
                    acc = self.encode(step, pc);
                    self.env.pop();
                    self.env.pop();
                }
                return acc;
            }
            let idx_sym = self.fresh_name("loop_idx");
            self.decls.push(format!("(declare-const {idx_sym} Int)"));
            let acc_sym = self.fresh_name("loop_acc");
            let loop_pc =
                format!("(and {pc} (< {sa} {ea}) (<= {sa} {idx_sym}) (< {idx_sym} {ea}))");
            let acc_v = self.declare_ty(&acc_sym, ret_ty, &loop_pc);
            self.env.push(SmtVal::Atom(idx_sym));
            self.env.push(acc_v);
            let _ = self.encode(step, &loop_pc);
            self.env.pop();
            self.env.pop();
            let out_sym = self.fresh_name("for_out");
            let out_v = self.declare_ty(&out_sym, ret_ty, pc);
            return ite_smt(&format!("(= {sa} {ea})"), &init_v, &out_v);
        }
        let out_sym = self.fresh_name("for_out");
        self.declare_ty(&out_sym, ret_ty, pc)
    }

    fn encode_seq_len(&mut self, arg: &IrExpr, pc: &str) -> SmtVal {
        match self.encode(arg, pc).as_seq_len() {
            Some(l) => SmtVal::Atom(l.to_string()),
            None => {
                let sym = self.fresh_name("len");
                self.declare_ty(&sym, &Ty::Int, pc)
            }
        }
    }

    fn encode_list_push(&mut self, args: &[IrExpr], ret_ty: &Ty, pc: &str) -> SmtVal {
        let xs = self.encode(&args[0], pc);
        let _ = self.encode(&args[1], pc);
        match xs.as_seq_len() {
            Some(l) => SmtVal::Seq {
                len_sym: format!("(+ {l} 1)"),
            },
            None => {
                let sym = self.fresh_name("list");
                self.declare_ty(&sym, ret_ty, pc)
            }
        }
    }

    fn encode_builtin(
        &mut self,
        op: BuiltinOp,
        args: &[IrExpr],
        ret_ty: &Ty,
        span: Span,
        pc: &str,
    ) -> SmtVal {
        match op {
            BuiltinOp::BudgetRemaining
            | BuiltinOp::BudgetClose
            | BuiltinOp::TrustLiteral
            | BuiltinOp::UnwrapTrusted
            | BuiltinOp::PiiWrap => self.encode(&args[0], pc),
            BuiltinOp::BytesLen
            | BuiltinOp::StrLen
            | BuiltinOp::ListLen
            | BuiltinOp::UntrustedLen
            | BuiltinOp::PiiLen => self.encode_seq_len(&args[0], pc),
            BuiltinOp::ListEmpty => SmtVal::Seq {
                len_sym: "0".to_string(),
            },
            BuiltinOp::ListPush => self.encode_list_push(args, ret_ty, pc),
            BuiltinOp::BytesGet | BuiltinOp::ListGet => {
                self.encode_index_get(op, args, ret_ty, span, pc)
            }
            BuiltinOp::ListGetOpt => self.encode_list_get_opt(args, ret_ty, pc),
            BuiltinOp::StrEq | BuiltinOp::PiiEq => {
                self.encode_binary(BinOp::Eq, &args[0], &args[1], span, pc)
            }
            BuiltinOp::StrConcat
            | BuiltinOp::StrContains
            | BuiltinOp::StrStartsWith
            | BuiltinOp::StrEndsWith => self.encode_str_builtin(op, args, ret_ty, pc),
            BuiltinOp::OptionIsSome | BuiltinOp::OptionUnwrapOr => {
                self.encode_option_builtin(op, args, ret_ty, pc)
            }
            BuiltinOp::BudgetSpend => self.encode_budget_spend(args, span, pc),
            BuiltinOp::SanitizeIntRange | BuiltinOp::IntClamp => {
                self.encode_clamp(op, args, span, pc)
            }
            BuiltinOp::ValidateIntRange => self.encode_validate_int_range(args, span, pc),
            BuiltinOp::ValidateAlnum => self.encode_validate_alnum(args, pc),
            BuiltinOp::IntMin => self.encode_min_max(true, args, pc),
            BuiltinOp::IntMax => self.encode_min_max(false, args, pc),
            _ => {
                for a in args {
                    let _ = self.encode(a, pc);
                }
                let sym = self.fresh_name("bi_out");
                self.declare_ty(&sym, ret_ty, pc)
            }
        }
    }

    fn encode_str_builtin(
        &mut self,
        op: BuiltinOp,
        args: &[IrExpr],
        ret_ty: &Ty,
        pc: &str,
    ) -> SmtVal {
        let av = self.encode(&args[0], pc);
        let bv = self.encode(&args[1], pc);
        if let (Some(a), Some(b)) = (av.as_str(), bv.as_str()) {
            return match op {
                BuiltinOp::StrConcat => SmtVal::Str(format!("(str.++ {a} {b})")),
                BuiltinOp::StrContains => SmtVal::Atom(format!("(str.contains {a} {b})")),
                BuiltinOp::StrStartsWith => SmtVal::Atom(format!("(str.prefixof {b} {a})")),
                BuiltinOp::StrEndsWith => SmtVal::Atom(format!("(str.suffixof {b} {a})")),
                _ => unreachable!(),
            };
        }
        let sym = self.fresh_name("str_bi");
        self.declare_ty(&sym, ret_ty, pc)
    }

    fn encode_option_builtin(
        &mut self,
        op: BuiltinOp,
        args: &[IrExpr],
        ret_ty: &Ty,
        pc: &str,
    ) -> SmtVal {
        let ov = self.encode(&args[0], pc);
        match op {
            BuiltinOp::OptionIsSome => match ov {
                SmtVal::Opt { is_some, .. } => SmtVal::Atom(is_some),
                _ => {
                    let sym = self.fresh_name("is_some");
                    self.declare_ty(&sym, &Ty::Bool, pc)
                }
            },
            BuiltinOp::OptionUnwrapOr => {
                let def = self.encode(&args[1], pc);
                match ov {
                    SmtVal::Opt { is_some, val } => ite_smt(&is_some, &val, &def),
                    _ => {
                        let sym = self.fresh_name("unwrap_or");
                        self.declare_ty(&sym, ret_ty, pc)
                    }
                }
            }
            _ => unreachable!(),
        }
    }

    fn encode_list_get_opt(&mut self, args: &[IrExpr], ret_ty: &Ty, pc: &str) -> SmtVal {
        let seq = self.encode(&args[0], pc);
        let idx = self.encode(&args[1], pc);
        let inner_ty = match ret_ty {
            Ty::Option(t) => t.as_ref(),
            _ => return SmtVal::Opaque,
        };
        let is_some = match (seq.as_seq_len(), idx.as_atom()) {
            (Some(l), Some(i)) => format!("(and (>= {i} 0) (< {i} {l}))"),
            _ => {
                let s = self.fresh_name("list_opt_some");
                self.decls.push(format!("(declare-const {s} Bool)"));
                s
            }
        };
        let sym = self.fresh_name("list_opt_elem");
        let val = self.declare_ty(&sym, inner_ty, pc);
        SmtVal::Opt {
            is_some,
            val: Box::new(val),
        }
    }

    fn encode_min_max(&mut self, is_min: bool, args: &[IrExpr], pc: &str) -> SmtVal {
        let av = self.encode(&args[0], pc);
        let bv = self.encode(&args[1], pc);
        if let (Some(a), Some(b)) = (av.as_atom(), bv.as_atom()) {
            let cmp = if is_min { "<" } else { ">" };
            return SmtVal::Atom(format!("(ite ({cmp} {a} {b}) {a} {b})"));
        }
        SmtVal::Opaque
    }

    fn encode_index_get(
        &mut self,
        op: BuiltinOp,
        args: &[IrExpr],
        ret_ty: &Ty,
        span: Span,
        pc: &str,
    ) -> SmtVal {
        let seq = self.encode(&args[0], pc);
        let idx = self.encode(&args[1], pc);
        if let (Some(l), Some(i)) = (seq.as_seq_len(), idx.as_atom()) {
            self.obligations.push(Obligation {
                code: "Z004_INDEX_BOUNDS".to_string(),
                desc: "Sequence index must satisfy 0 <= idx < len".to_string(),
                path_cond: pc.to_string(),
                goal: format!("(and (>= {i} 0) (< {i} {l}))"),
                span,
            });
        }
        let sym = self.fresh_name("elem");
        let val = self.declare_ty(&sym, ret_ty, pc);
        if matches!(op, BuiltinOp::BytesGet)
            && let Some(a) = val.as_atom()
        {
            self.add_guarded_assume(pc, format!("(and (>= {a} 0) (<= {a} 255))"));
        }
        val
    }

    fn encode_budget_spend(&mut self, args: &[IrExpr], span: Span, pc: &str) -> SmtVal {
        let bv = self.encode(&args[0], pc);
        let cv = self.encode(&args[1], pc);
        let (Some(ba), Some(ca)) = (bv.as_atom(), cv.as_atom()) else {
            return SmtVal::Opaque;
        };
        self.obligations.push(Obligation {
            code: "Z010_SPEND_LIMIT".to_string(),
            desc: "budget_spend requires 0 <= cost <= remaining budget".to_string(),
            path_cond: pc.to_string(),
            goal: format!("(and (>= {ca} 0) (<= {ca} {ba}))"),
            span,
        });
        self.spend_terms.push(format!("(ite {pc} {ca} 0)"));
        SmtVal::Atom(format!("(- {ba} {ca})"))
    }

    fn encode_clamp(&mut self, op: BuiltinOp, args: &[IrExpr], span: Span, pc: &str) -> SmtVal {
        let uv = self.encode(&args[0], pc);
        let lo = self.encode(&args[1], pc);
        let hi = self.encode(&args[2], pc);
        if let (Some(u), Some(l), Some(h)) = (uv.as_atom(), lo.as_atom(), hi.as_atom()) {
            let name = op.name();
            self.obligations.push(Obligation {
                code: "Z023_CLAMP_RANGE".to_string(),
                desc: format!("{name} requires lo <= hi"),
                path_cond: pc.to_string(),
                goal: format!("(<= {l} {h})"),
                span,
            });
            return SmtVal::Atom(format!("(ite (< {u} {l}) {l} (ite (> {u} {h}) {h} {u}))"));
        }
        SmtVal::Opaque
    }

    fn encode_validate_int_range(&mut self, args: &[IrExpr], span: Span, pc: &str) -> SmtVal {
        let uv = self.encode(&args[0], pc);
        let lo = self.encode(&args[1], pc);
        let hi = self.encode(&args[2], pc);
        if let (Some(u), Some(l), Some(h)) = (uv.as_atom(), lo.as_atom(), hi.as_atom()) {
            self.obligations.push(Obligation {
                code: "Z023_CLAMP_RANGE".to_string(),
                desc: "validate_int_range requires lo <= hi".to_string(),
                path_cond: pc.to_string(),
                goal: format!("(<= {l} {h})"),
                span,
            });
            return SmtVal::Opt {
                is_some: format!("(and (<= {l} {u}) (<= {u} {h}))"),
                val: Box::new(SmtVal::Atom(u.to_string())),
            };
        }
        SmtVal::Opaque
    }

    fn encode_validate_alnum(&mut self, args: &[IrExpr], pc: &str) -> SmtVal {
        let uv = self.encode(&args[0], pc);
        let is_some = self.fresh_name("val_alnum_ok");
        self.decls.push(format!("(declare-const {is_some} Bool)"));
        SmtVal::Opt {
            is_some,
            val: Box::new(uv),
        }
    }

    fn encode_modular_call(
        &mut self,
        callee_hash: &str,
        args: &[IrExpr],
        ret_ty: &Ty,
        span: Span,
        pc: &str,
    ) -> SmtVal {
        let arg_vals: Vec<SmtVal> = args.iter().map(|a| self.encode(a, pc)).collect();
        let sym = self.fresh_name("call_ret");
        let ret_val = self.declare_ty(&sym, ret_ty, pc);
        if let Some(callee) = self.bricks_by_hash.get(callee_hash).copied() {
            if let Some(callee_lim) = callee.contract.spend_limit {
                self.spend_terms
                    .push(format!("(ite {pc} {} 0)", smt_int(callee_lim)));
            }
            let saved_env = std::mem::replace(&mut self.env, arg_vals);
            for req in &callee.contract.requires {
                let rv = self.encode(req, pc);
                if let Some(ra) = rv.as_atom() {
                    self.obligations.push(Obligation {
                        code: "Z022_CALLEE_PRECONDITION".to_string(),
                        desc: format!("Callee '{}' requires precondition", callee.name),
                        path_cond: pc.to_string(),
                        goal: ra.to_string(),
                        span,
                    });
                }
            }
            self.env.push(ret_val.clone());
            for ens in &callee.contract.ensures {
                let ev = self.encode(ens, pc);
                if let Some(ea) = ev.as_atom() {
                    self.add_guarded_assume(pc, ea.to_string());
                }
            }
            self.env = saved_env;
        }
        ret_val
    }
}

pub(crate) fn smt_int(n: i64) -> String {
    if n < 0 {
        format!("(- {})", -(n as i128))
    } else {
        n.to_string()
    }
}

pub(crate) fn smt_str_lit(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for byte in s.bytes() {
        let ch = char::from(byte);
        if ch == '"' {
            out.push_str("\"\"");
        } else if (ch.is_ascii_graphic() && ch != '\\') || ch == ' ' {
            out.push(ch);
        } else {
            out.push_str(&format!("\\u{{{byte:x}}}"));
        }
    }
    out.push('"');
    out
}

pub(crate) fn mangle_param(idx: usize, name: &str) -> String {
    let clean: String = name
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || c == '_' {
                c
            } else {
                '_'
            }
        })
        .collect();
    format!("mp_{idx}_{clean}")
}

fn ite_smt(cond: &str, a: &SmtVal, b: &SmtVal) -> SmtVal {
    match (a, b) {
        (SmtVal::Atom(x), SmtVal::Atom(y)) => SmtVal::Atom(format!("(ite {cond} {x} {y})")),
        (SmtVal::Str(x), SmtVal::Str(y)) => SmtVal::Str(format!("(ite {cond} {x} {y})")),
        (SmtVal::Seq { len_sym: x }, SmtVal::Seq { len_sym: y }) => SmtVal::Seq {
            len_sym: format!("(ite {cond} {x} {y})"),
        },
        (SmtVal::Rec(mx), SmtVal::Rec(my)) => {
            let mut out = BTreeMap::new();
            for (k, vx) in mx {
                if let Some(vy) = my.get(k) {
                    out.insert(k.clone(), ite_smt(cond, vx, vy));
                }
            }
            SmtVal::Rec(out)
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
        ) => SmtVal::Opt {
            is_some: format!("(ite {cond} {ix} {iy})"),
            val: Box::new(ite_smt(cond, vx, vy)),
        },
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
        ) => SmtVal::Res {
            is_ok: format!("(ite {cond} {ix} {iy})"),
            ok_v: Box::new(ite_smt(cond, ox, oy)),
            err_v: Box::new(ite_smt(cond, ex, ey)),
        },
        _ => SmtVal::Opaque,
    }
}

pub(crate) fn remap_model(
    raw: BTreeMap<String, JsonVal>,
    map: &BTreeMap<String, String>,
) -> BTreeMap<String, JsonVal> {
    let mut out = BTreeMap::new();
    for (k, v) in raw {
        let mut renamed = k.clone();
        for (mangled, orig) in map {
            if k == *mangled {
                renamed = orig.clone();
                break;
            }
            if let Some(rest) = k.strip_prefix(&format!("{mangled}__")) {
                renamed = format!("{orig}__{rest}");
                break;
            }
        }
        out.insert(renamed, v);
    }
    out
}

pub fn verify_brick_z3(
    brick: &CanonicalBrick,
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    timeout_ms: Option<u64>,
) -> Result<VerifyReport, MirageError> {
    let t0 = Instant::now();
    let mut ctx = SmtCtx::new(schema, all_bricks);
    for (idx, (pname, pty)) in brick
        .param_names
        .iter()
        .zip(brick.param_types.iter())
        .enumerate()
    {
        let sym = mangle_param(idx, pname);
        ctx.mangled_to_orig.insert(sym.clone(), pname.clone());
        let sv = ctx.declare_ty(&sym, pty, "true");
        ctx.env.push(sv);
    }
    for req in &brick.contract.requires {
        let rv = ctx.encode(req, "true");
        if let Some(ra) = rv.as_atom() {
            ctx.assumes.push(ra.to_string());
        }
    }
    let result_val = ctx.encode(&brick.body, "true");
    if let Some(limit) = brick.contract.spend_limit
        && !ctx.spend_terms.is_empty()
    {
        let sum = if ctx.spend_terms.len() == 1 {
            ctx.spend_terms[0].clone()
        } else {
            format!("(+ {})", ctx.spend_terms.join(" "))
        };
        ctx.obligations.push(Obligation {
            code: "Z010_SPEND_LIMIT".to_string(),
            desc: format!("Total budget spend must stay <= spend_limit {limit}"),
            path_cond: "true".to_string(),
            goal: format!("(<= {sum} {})", smt_int(limit)),
            span: brick.body.span,
        });
    }
    if !brick.contract.ensures.is_empty() {
        ctx.env.push(result_val);
        for ens in &brick.contract.ensures {
            let ev = ctx.encode(ens, "true");
            let goal = match ev.as_atom() {
                Some(ea) => ea.to_string(),
                None => "false".to_string(),
            };
            ctx.obligations.push(Obligation {
                code: "Z020_POSTCONDITION".to_string(),
                desc: format!(
                    "Postcondition on brick '{}' must hold for all inputs",
                    brick.name
                ),
                path_cond: "true".to_string(),
                goal,
                span: ens.span,
            });
        }
        ctx.env.pop();
    }
    solve_obligations(&ctx, t0, timeout_ms)
}

pub(crate) fn build_base_smt(ctx: &SmtCtx<'_>) -> String {
    let mut script = String::from(SMT_PRELUDE);
    script.push_str(include_str!("utf8.smt2"));
    for d in &ctx.decls {
        script.push_str(d);
        script.push('\n');
    }
    for a in &ctx.assumes {
        script.push_str(&format!("(assert {a})\n"));
    }
    script
}

fn ok_report(total: usize, t0: Instant) -> VerifyReport {
    VerifyReport {
        ok: true,
        obligations_checked: total,
        elapsed_ms: t0.elapsed().as_millis() as i64,
        failed_code: None,
        failed_desc: None,
        failed_span: None,
        counterexample: BTreeMap::new(),
    }
}

fn fail_report(
    ob: &Obligation,
    total: usize,
    t0: Instant,
    code: String,
    desc: String,
    counterexample: BTreeMap<String, JsonVal>,
) -> VerifyReport {
    let failed_span = if ob.span.is_known() {
        Some(ob.span)
    } else {
        None
    };
    let failed_desc = match failed_span {
        Some(sp) => format!("{desc} at line {}:{}", sp.line, sp.col),
        None => desc,
    };
    VerifyReport {
        ok: false,
        obligations_checked: total,
        elapsed_ms: t0.elapsed().as_millis() as i64,
        failed_code: Some(code),
        failed_desc: Some(failed_desc),
        failed_span,
        counterexample,
    }
}

pub(crate) fn solve_obligations(
    ctx: &SmtCtx<'_>,
    t0: Instant,
    timeout_ms: Option<u64>,
) -> Result<VerifyReport, MirageError> {
    let total = ctx.obligations.len();
    if total == 0 {
        return Ok(ok_report(0, t0));
    }
    let base_smt = build_base_smt(ctx);
    if total > 1 {
        let mut batch = base_smt.clone();
        batch.push_str("(assert (or");
        for ob in &ctx.obligations {
            batch.push_str(&format!(" (and {} (not {}))", ob.path_cond, ob.goal));
        }
        batch.push_str("))\n(check-sat)\n");
        if run_z3_smt2(&batch, timeout_ms)?.status == Z3Status::Unsat {
            return Ok(ok_report(total, t0));
        }
    }
    for ob in &ctx.obligations {
        let mut script = base_smt.clone();
        script.push_str(&format!(
            "(assert (and {} (not {})))\n(check-sat)\n(get-model)\n",
            ob.path_cond, ob.goal
        ));
        let resp = run_z3_smt2(&script, timeout_ms)?;
        match resp.status {
            Z3Status::Unsat => {}
            Z3Status::Sat => {
                let model = remap_model(resp.model, &ctx.mangled_to_orig);
                return Ok(fail_report(
                    ob,
                    total,
                    t0,
                    ob.code.clone(),
                    ob.desc.clone(),
                    model,
                ));
            }
            Z3Status::Unknown => {
                let desc = format!("Z3 returned unknown/timeout for {}", ob.code);
                return Ok(fail_report(
                    ob,
                    total,
                    t0,
                    "Z009_SOLVER_TIMEOUT".to_string(),
                    desc,
                    BTreeMap::new(),
                ));
            }
        }
    }
    Ok(ok_report(total, t0))
}
