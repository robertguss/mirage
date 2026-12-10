use crate::solver::{Z3Status, run_z3_smt2};
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_ir::ir::{BinOp, BuiltinOp, CanonicalBrick, IrExpr, IrKind, MatchPatIr, UnOp};
use mirage_ir::types::{Schema, Ty};
use std::collections::BTreeMap;
use std::time::Instant;

#[derive(Debug, Clone)]
pub struct Obligation {
    pub code: String,
    pub desc: String,
    pub path_cond: String,
    pub goal: String,
}

#[derive(Debug, Clone)]
pub struct VerifyReport {
    pub ok: bool,
    pub obligations_checked: usize,
    pub elapsed_ms: i64,
    pub failed_code: Option<String>,
    pub failed_desc: Option<String>,
    pub counterexample: BTreeMap<String, JsonVal>,
}

impl VerifyReport {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(self.ok)),
            ("obligations_checked", JsonVal::Int(self.obligations_checked as i64)),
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
            ("counterexample", JsonVal::Obj(self.counterexample.clone())),
        ])
    }
}

#[derive(Debug, Clone)]
enum SmtVal {
    Atom(String),
    Rec(BTreeMap<String, SmtVal>),
    Res { is_ok: String, ok_v: Box<SmtVal>, err_v: Box<SmtVal> },
    Opaque,
}

impl SmtVal {
    fn as_atom(&self) -> Option<&str> {
        match self {
            Self::Atom(s) => Some(s.as_str()),
            _ => None,
        }
    }
}

struct SmtCtx<'a> {
    schema: &'a Schema,
    bricks_by_hash: BTreeMap<String, &'a CanonicalBrick>,
    decls: Vec<String>,
    assumes: Vec<String>,
    obligations: Vec<Obligation>,
    env: Vec<SmtVal>,
    fresh_id: usize,
    spend_terms: Vec<String>,
}

impl<'a> SmtCtx<'a> {
    fn new(schema: &'a Schema, all_bricks: &'a BTreeMap<String, CanonicalBrick>) -> Self {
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
        }
    }

    fn fresh_name(&mut self, prefix: &str) -> String {
        let id = self.fresh_id;
        self.fresh_id += 1;
        format!("{prefix}_{id}")
    }

    fn declare_ty(&mut self, name: &str, ty: &Ty) -> SmtVal {
        match ty {
            Ty::Int => {
                self.decls.push(format!("(declare-const {name} Int)"));
                SmtVal::Atom(name.to_string())
            }
            Ty::Bool => {
                self.decls.push(format!("(declare-const {name} Bool)"));
                SmtVal::Atom(name.to_string())
            }
            Ty::Budget => {
                self.decls.push(format!("(declare-const {name} Int)"));
                self.assumes.push(format!("(>= {name} 0)"));
                SmtVal::Atom(name.to_string())
            }
            Ty::Enum(ename) => {
                self.decls.push(format!("(declare-const {name} Int)"));
                if let Some(ed) = self.schema.enums.get(ename) {
                    let hi = ed.variants.len() as i64;
                    self.assumes.push(format!("(and (>= {name} 0) (< {name} {hi}))"));
                }
                SmtVal::Atom(name.to_string())
            }
            Ty::Trusted(inner) | Ty::Untrusted(inner) | Ty::Pii(inner) => self.declare_ty(name, inner),
            Ty::Record(rname) => {
                let mut m = BTreeMap::new();
                if let Some(rd) = self.schema.records.get(rname) {
                    for (fname, fty) in &rd.fields {
                        let sym = format!("{name}__{fname}");
                        m.insert(fname.clone(), self.declare_ty(&sym, fty));
                    }
                }
                SmtVal::Rec(m)
            }
            Ty::Result(ok_t, err_t) => {
                let is_ok = format!("{name}__is_ok");
                self.decls.push(format!("(declare-const {is_ok} Bool)"));
                let ov = self.declare_ty(&format!("{name}__ok"), ok_t);
                let ev = self.declare_ty(&format!("{name}__err"), err_t);
                SmtVal::Res { is_ok, ok_v: Box::new(ov), err_v: Box::new(ev) }
            }
            Ty::Str | Ty::Bytes | Ty::List(_) | Ty::Map(_, _) => SmtVal::Opaque,
        }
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

    fn encode(&mut self, expr: &IrExpr, pc: &str) -> SmtVal {
        match &expr.kind {
            IrKind::IntLit(n) => SmtVal::Atom(if *n < 0 { format!("(- {})", -(*n as i128)) } else { n.to_string() }),
            IrKind::BoolLit(b) => SmtVal::Atom(if *b { "true" } else { "false" }.to_string()),
            IrKind::Var(idx) => self.lookup_db(*idx),
            IrKind::EnumLit { enum_name, variant } => SmtVal::Atom(self.enum_tag(enum_name, variant).to_string()),
            IrKind::Unary { op, expr: sub } => {
                let sv = self.encode(sub, pc);
                let Some(a) = sv.as_atom() else { return SmtVal::Opaque; };
                match op {
                    UnOp::Neg => SmtVal::Atom(format!("(- {a})")),
                    UnOp::Not => SmtVal::Atom(format!("(not {a})")),
                }
            }
            IrKind::Binary { op, left, right } => self.encode_binary(*op, left, right, pc),
            IrKind::Let { value, body } => {
                let v = self.encode(value, pc);
                self.env.push(v);
                let out = self.encode(body, pc);
                self.env.pop();
                out
            }
            IrKind::If { cond, then_br, else_br } => self.encode_if(cond, then_br, else_br, pc),
            IrKind::Match { scrutinee, arms } => self.encode_match(scrutinee, arms, pc),
            IrKind::ForFold { start, end, fuel_max, init, .. } => self.encode_for(start, end, *fuel_max, init, &expr.ty, pc),
            IrKind::RecordLit { fields, .. } => {
                let mut m = BTreeMap::new();
                for (fname, fexpr) in fields {
                    m.insert(fname.clone(), self.encode(fexpr, pc));
                }
                SmtVal::Rec(m)
            }
            IrKind::FieldAccess { base, field } => {
                let bv = self.encode(base, pc);
                match bv {
                    SmtVal::Rec(mut m) => m.remove(field).unwrap_or(SmtVal::Opaque),
                    _ => SmtVal::Opaque,
                }
            }
            IrKind::ResultOk(inner) => {
                let ov = self.encode(inner, pc);
                let ev = self.fresh_dummy(&expr.ty, false);
                SmtVal::Res { is_ok: "true".to_string(), ok_v: Box::new(ov), err_v: Box::new(ev) }
            }
            IrKind::ResultErr(inner) => {
                let ev = self.encode(inner, pc);
                let ov = self.fresh_dummy(&expr.ty, true);
                SmtVal::Res { is_ok: "false".to_string(), ok_v: Box::new(ov), err_v: Box::new(ev) }
            }
            IrKind::Builtin { op, args } => self.encode_builtin(*op, args, &expr.ty, pc),
            IrKind::CallBrick { callee_hash, args, .. } => self.encode_modular_call(callee_hash, args, &expr.ty, pc),
            IrKind::StrLit(_) | IrKind::BytesLit(_) | IrKind::Hole { .. } => SmtVal::Opaque,
        }
    }

    fn fresh_dummy(&mut self, res_ty: &Ty, want_ok: bool) -> SmtVal {
        let Ty::Result(ok_t, err_t) = res_ty else { return SmtVal::Opaque; };
        let sym = self.fresh_name("dummy");
        self.declare_ty(&sym, if want_ok { ok_t } else { err_t })
    }

    fn encode_binary(&mut self, op: BinOp, left: &IrExpr, right: &IrExpr, pc: &str) -> SmtVal {
        let lv = self.encode(left, pc);
        let rv = self.encode(right, pc);
        let (Some(a), Some(b)) = (lv.as_atom(), rv.as_atom()) else {
            return SmtVal::Opaque;
        };
        if matches!(op, BinOp::Div | BinOp::Mod) {
            self.obligations.push(Obligation {
                code: "Z002_DIV_ZERO".to_string(),
                desc: "Divisor/modulo operand must be non-zero".to_string(),
                path_cond: pc.to_string(),
                goal: format!("(not (= {b} 0))"),
            });
        }
        let s = match op {
            BinOp::Add => format!("(+ {a} {b})"),
            BinOp::Sub => format!("(- {a} {b})"),
            BinOp::Mul => format!("(* {a} {b})"),
            BinOp::Div => format!("(div {a} {b})"),
            BinOp::Mod => format!("(mod {a} {b})"),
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

    fn encode_if(&mut self, cond: &IrExpr, then_br: &IrExpr, else_br: &IrExpr, pc: &str) -> SmtVal {
        let cv = self.encode(cond, pc);
        let Some(ca) = cv.as_atom() else {
            let sym = self.fresh_name("if_opaque");
            return self.declare_ty(&sym, &then_br.ty);
        };
        let tpc = format!("(and {pc} {ca})");
        let epc = format!("(and {pc} (not {ca}))");
        let tv = self.encode(then_br, &tpc);
        let ev = self.encode(else_br, &epc);
        ite_smt(ca, &tv, &ev)
    }

    fn encode_match(&mut self, scrutinee: &IrExpr, arms: &[mirage_ir::ir::MatchArmIr], pc: &str) -> SmtVal {
        let sv = self.encode(scrutinee, pc);
        let mut pairs: Vec<(String, SmtVal)> = Vec::new();
        for arm in arms {
            let (guard, pushed) = match (&arm.pat, &sv) {
                (MatchPatIr::EnumVariant { enum_name, variant }, SmtVal::Atom(a)) => {
                    (format!("(= {a} {})", self.enum_tag(enum_name, variant)), false)
                }
                (MatchPatIr::Ok, SmtVal::Res { is_ok, ok_v, .. }) => {
                    self.env.push((**ok_v).clone());
                    (is_ok.clone(), true)
                }
                (MatchPatIr::Err, SmtVal::Res { is_ok, err_v, .. }) => {
                    self.env.push((**err_v).clone());
                    (format!("(not {is_ok})"), true)
                }
                _ => {
                    let sym = self.fresh_name("match_opaque");
                    return self.declare_ty(&sym, &arms[0].body.ty);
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

    fn encode_for(&mut self, start: &IrExpr, end: &IrExpr, fuel_max: i64, init: &IrExpr, ret_ty: &Ty, pc: &str) -> SmtVal {
        let sv = self.encode(start, pc);
        let ev = self.encode(end, pc);
        let _ = self.encode(init, pc);
        if let (Some(sa), Some(ea)) = (sv.as_atom(), ev.as_atom()) {
            self.obligations.push(Obligation {
                code: "Z003_LOOP_BOUNDS".to_string(),
                desc: format!("Loop span must satisfy 0 <= end - start <= {fuel_max}"),
                path_cond: pc.to_string(),
                goal: format!("(and (<= {sa} {ea}) (<= (- {ea} {sa}) {fuel_max}))"),
            });
        }
        let sym = self.fresh_name("for_out");
        self.declare_ty(&sym, ret_ty)
    }

    fn encode_builtin(&mut self, op: BuiltinOp, args: &[IrExpr], ret_ty: &Ty, pc: &str) -> SmtVal {
        match op {
            BuiltinOp::BudgetRemaining | BuiltinOp::BudgetClose | BuiltinOp::TrustLiteral | BuiltinOp::UnwrapTrusted => {
                self.encode(&args[0], pc)
            }
            BuiltinOp::BudgetSpend => {
                let bv = self.encode(&args[0], pc);
                let cv = self.encode(&args[1], pc);
                let (Some(ba), Some(ca)) = (bv.as_atom(), cv.as_atom()) else { return SmtVal::Opaque; };
                self.obligations.push(Obligation {
                    code: "Z010_SPEND_LIMIT".to_string(),
                    desc: "budget_spend requires 0 <= cost <= remaining budget".to_string(),
                    path_cond: pc.to_string(),
                    goal: format!("(and (>= {ca} 0) (<= {ca} {ba}))"),
                });
                self.spend_terms.push(format!("(ite {pc} {ca} 0)"));
                SmtVal::Atom(format!("(- {ba} {ca})"))
            }
            BuiltinOp::SanitizeIntRange => {
                let uv = self.encode(&args[0], pc);
                let lo = self.encode(&args[1], pc);
                let hi = self.encode(&args[2], pc);
                if let (Some(u), Some(l), Some(h)) = (uv.as_atom(), lo.as_atom(), hi.as_atom()) {
                    return SmtVal::Atom(format!("(ite (< {u} {l}) {l} (ite (> {u} {h}) {h} {u}))"));
                }
                SmtVal::Opaque
            }
            _ => {
                for a in args {
                    let _ = self.encode(a, pc);
                }
                let sym = self.fresh_name("bi_out");
                self.declare_ty(&sym, ret_ty)
            }
        }
    }

    fn encode_modular_call(&mut self, callee_hash: &str, args: &[IrExpr], ret_ty: &Ty, pc: &str) -> SmtVal {
        let arg_vals: Vec<SmtVal> = args.iter().map(|a| self.encode(a, pc)).collect();
        let sym = self.fresh_name("call_ret");
        let ret_val = self.declare_ty(&sym, ret_ty);
        if let Some(callee) = self.bricks_by_hash.get(callee_hash).copied() {
            let saved_env = std::mem::replace(&mut self.env, arg_vals);
            for req in &callee.contract.requires {
                let rv = self.encode(req, pc);
                if let Some(ra) = rv.as_atom() {
                    self.obligations.push(Obligation {
                        code: "Z022_CALLEE_PRECONDITION".to_string(),
                        desc: format!("Callee '{}' requires precondition", callee.name),
                        path_cond: pc.to_string(),
                        goal: ra.to_string(),
                    });
                }
            }
            self.env.push(ret_val.clone());
            for ens in &callee.contract.ensures {
                let ev = self.encode(ens, "true");
                if let Some(ea) = ev.as_atom() {
                    self.assumes.push(ea.to_string());
                }
            }
            self.env = saved_env;
        }
        ret_val
    }
}

fn ite_smt(cond: &str, a: &SmtVal, b: &SmtVal) -> SmtVal {
    match (a, b) {
        (SmtVal::Atom(x), SmtVal::Atom(y)) => SmtVal::Atom(format!("(ite {cond} {x} {y})")),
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
            SmtVal::Res { is_ok: ix, ok_v: ox, err_v: ex },
            SmtVal::Res { is_ok: iy, ok_v: oy, err_v: ey },
        ) => SmtVal::Res {
            is_ok: format!("(ite {cond} {ix} {iy})"),
            ok_v: Box::new(ite_smt(cond, ox, oy)),
            err_v: Box::new(ite_smt(cond, ex, ey)),
        },
        _ => SmtVal::Opaque,
    }
}

pub fn verify_brick_z3(
    brick: &CanonicalBrick,
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    timeout_ms: Option<u64>,
) -> Result<VerifyReport, MirageError> {
    let t0 = Instant::now();
    let mut ctx = SmtCtx::new(schema, all_bricks);
    for (pname, pty) in brick.param_names.iter().zip(brick.param_types.iter()) {
        let sv = ctx.declare_ty(pname, pty);
        ctx.env.push(sv);
    }
    for req in &brick.contract.requires {
        let rv = ctx.encode(req, "true");
        if let Some(ra) = rv.as_atom() {
            ctx.assumes.push(ra.to_string());
        }
    }
    let result_val = ctx.encode(&brick.body, "true");
    if let Some(limit) = brick.contract.spend_limit {
        if !ctx.spend_terms.is_empty() {
            let sum = if ctx.spend_terms.len() == 1 {
                ctx.spend_terms[0].clone()
            } else {
                format!("(+ {})", ctx.spend_terms.join(" "))
            };
            ctx.obligations.push(Obligation {
                code: "Z010_SPEND_LIMIT".to_string(),
                desc: format!("Total budget spend must stay <= spend_limit {limit}"),
                path_cond: "true".to_string(),
                goal: format!("(<= {sum} {limit})"),
            });
        }
    }
    if !brick.contract.ensures.is_empty() {
        ctx.env.push(result_val);
        for ens in &brick.contract.ensures {
            let ev = ctx.encode(ens, "true");
            if let Some(ea) = ev.as_atom() {
                ctx.obligations.push(Obligation {
                    code: "Z020_POSTCONDITION".to_string(),
                    desc: format!("Postcondition on brick '{}' must hold for all inputs", brick.name),
                    path_cond: "true".to_string(),
                    goal: ea.to_string(),
                });
            }
        }
        ctx.env.pop();
    }
    solve_obligations(&ctx, t0, timeout_ms)
}

fn solve_obligations(ctx: &SmtCtx<'_>, t0: Instant, timeout_ms: Option<u64>) -> Result<VerifyReport, MirageError> {
    let total = ctx.obligations.len();
    for ob in &ctx.obligations {
        let mut script = String::new();
        for d in &ctx.decls {
            script.push_str(d);
            script.push('\n');
        }
        for a in &ctx.assumes {
            script.push_str(&format!("(assert {a})\n"));
        }
        script.push_str(&format!("(assert (and {} (not {})))\n(check-sat)\n(get-model)\n", ob.path_cond, ob.goal));
        let resp = run_z3_smt2(&script, timeout_ms)?;
        match resp.status {
            Z3Status::Unsat => {}
            Z3Status::Sat => {
                return Ok(VerifyReport {
                    ok: false,
                    obligations_checked: total,
                    elapsed_ms: t0.elapsed().as_millis() as i64,
                    failed_code: Some(ob.code.clone()),
                    failed_desc: Some(ob.desc.clone()),
                    counterexample: resp.model,
                });
            }
            Z3Status::Unknown => {
                return Ok(VerifyReport {
                    ok: false,
                    obligations_checked: total,
                    elapsed_ms: t0.elapsed().as_millis() as i64,
                    failed_code: Some("Z009_SOLVER_TIMEOUT".to_string()),
                    failed_desc: Some(format!("Z3 returned unknown/timeout for {}", ob.code)),
                    counterexample: BTreeMap::new(),
                });
            }
        }
    }
    Ok(VerifyReport {
        ok: true,
        obligations_checked: total,
        elapsed_ms: t0.elapsed().as_millis() as i64,
        failed_code: None,
        failed_desc: None,
        counterexample: BTreeMap::new(),
    })
}
