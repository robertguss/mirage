use crate::ir::{CanonicalBrick, IrExpr, IrKind, MatchPatIr, UnOp};

struct R4Projector<'a> {
    locals: &'a [String],
    local_cursor: usize,
    env: Vec<String>,
    fresh_id: usize,
}

impl<'a> R4Projector<'a> {
    fn new(param_names: &[String], locals: &'a [String]) -> Self {
        Self {
            locals,
            local_cursor: 0,
            env: param_names.to_vec(),
            fresh_id: 0,
        }
    }

    fn alloc_name(&mut self, fallback: &str) -> String {
        let desired = if self.local_cursor < self.locals.len() {
            let n = self.locals[self.local_cursor].clone();
            self.local_cursor += 1;
            n
        } else {
            let id = self.fresh_id;
            self.fresh_id += 1;
            format!("{fallback}_{id}")
        };
        let base = if is_valid_ident(&desired) {
            desired
        } else {
            format!("{fallback}_{}", self.fresh_id)
        };
        if !self.env.iter().any(|x| x == &base) {
            return base;
        }
        loop {
            self.fresh_id += 1;
            let cand = format!("{base}_{}", self.fresh_id);
            if !self.env.iter().any(|x| x == &cand) {
                return cand;
            }
        }
    }

    fn lookup(&self, idx: usize) -> String {
        let len = self.env.len();
        if idx < len {
            self.env[len - 1 - idx].clone()
        } else {
            format!("v_oob_{idx}")
        }
    }

    fn render_expr(&mut self, expr: &IrExpr, indent: usize) -> String {
        match &expr.kind {
            IrKind::IntLit(n) => n.to_string(),
            IrKind::BoolLit(b) => if *b { "true" } else { "false" }.to_string(),
            IrKind::StrLit(s) => format!("\"{}\"", escape_str(s)),
            IrKind::BytesLit(bs) => format!("b\"{}\"", escape_bytes(bs)),
            IrKind::Var(idx) => self.lookup(*idx),
            IrKind::Hole { name } => format!("?{name}"),
            IrKind::EnumLit { enum_name, variant } => format!("{enum_name}::{variant}"),
            IrKind::OptionNone => "None".to_string(),
            IrKind::OptionSome(inner) => format!("Some({})", self.render_expr(inner, indent)),
            IrKind::ResultOk(inner) => format!("Ok({})", self.render_expr(inner, indent)),
            IrKind::ResultErr(inner) => format!("Err({})", self.render_expr(inner, indent)),
            IrKind::Unary { op, expr: sub } => {
                let sym = match op {
                    UnOp::Neg => "-",
                    UnOp::Not => "!",
                };
                format!("({sym}({}))", self.render_expr(sub, indent))
            }
            IrKind::Binary { op, left, right } => {
                let l = self.render_expr(left, indent);
                let r = self.render_expr(right, indent);
                format!("({l} {} {r})", op.symbol())
            }
            IrKind::FieldAccess { base, field } => {
                let b = self.render_expr(base, indent);
                if matches!(base.kind, IrKind::Var(_) | IrKind::FieldAccess { .. }) {
                    format!("{b}.{field}")
                } else {
                    format!("({b}).{field}")
                }
            }
            other => self.render_compound(other, indent),
        }
    }

    fn render_compound(&mut self, kind: &IrKind, indent: usize) -> String {
        let pad = " ".repeat(indent);
        match kind {
            IrKind::Let { value, body } => {
                let v = self.render_expr(value, indent);
                let vty = value.ty.canonical_str();
                let name = self.alloc_name("v");
                self.env.push(name.clone());
                let b = self.render_expr(body, indent);
                self.env.pop();
                format!("let {name}: {vty} = {v};\n{pad}{b}")
            }
            IrKind::If {
                cond,
                then_br,
                else_br,
            } => {
                let c = self.render_expr(cond, indent);
                let ip = " ".repeat(indent + 4);
                let t = self.render_expr(then_br, indent + 4);
                let e = self.render_expr(else_br, indent + 4);
                format!("if ({c}) {{\n{ip}{t}\n{pad}}} else {{\n{ip}{e}\n{pad}}}")
            }
            IrKind::Match { scrutinee, arms } => self.render_match(scrutinee, arms, indent),
            IrKind::ForFold {
                start,
                end,
                fuel_max,
                init,
                step,
            } => {
                let s = self.render_expr(start, indent);
                let e = self.render_expr(end, indent);
                let iv = self.render_expr(init, indent);
                let idx_name = self.alloc_name("i");
                let acc_name = self.alloc_name("acc");
                self.env.push(idx_name.clone());
                self.env.push(acc_name.clone());
                let ip = " ".repeat(indent + 4);
                let st = self.render_expr(step, indent + 4);
                self.env.pop();
                self.env.pop();
                format!(
                    "for {idx_name} in {s}..{e} max {fuel_max} with {acc_name} = {iv} {{\n{ip}{st}\n{pad}}}"
                )
            }
            IrKind::RecordLit { name, fields } => {
                let parts: Vec<String> = fields
                    .iter()
                    .map(|(k, v)| format!("{k}: {}", self.render_expr(v, indent)))
                    .collect();
                format!("{name} {{ {} }}", parts.join(", "))
            }
            IrKind::Builtin { op, args } => {
                let parts: Vec<String> = args.iter().map(|a| self.render_expr(a, indent)).collect();
                format!("{}({})", op.name(), parts.join(", "))
            }
            IrKind::CallBrick {
                callee_name, args, ..
            } => {
                let parts: Vec<String> = args.iter().map(|a| self.render_expr(a, indent)).collect();
                format!("{callee_name}({})", parts.join(", "))
            }
            _ => unreachable!(),
        }
    }

    fn render_match(
        &mut self,
        scrutinee: &IrExpr,
        arms: &[crate::ir::MatchArmIr],
        indent: usize,
    ) -> String {
        let pad = " ".repeat(indent);
        let ap = " ".repeat(indent + 4);
        let sc = self.render_expr(scrutinee, indent);
        let mut lines = Vec::with_capacity(arms.len());
        for arm in arms {
            let (pat_str, pushed) = match &arm.pat {
                MatchPatIr::EnumVariant { enum_name, variant } => {
                    (format!("{enum_name}::{variant}"), false)
                }
                MatchPatIr::Ok => {
                    let n = self.alloc_name("ok_v");
                    self.env.push(n.clone());
                    (format!("Ok({n})"), true)
                }
                MatchPatIr::Err => {
                    let n = self.alloc_name("err_v");
                    self.env.push(n.clone());
                    (format!("Err({n})"), true)
                }
                MatchPatIr::Some => {
                    let n = self.alloc_name("val");
                    self.env.push(n.clone());
                    (format!("Some({n})"), true)
                }
                MatchPatIr::None => ("None".to_string(), false),
            };
            let body = self.render_expr(&arm.body, indent + 8);
            if pushed {
                self.env.pop();
            }
            let bp = " ".repeat(indent + 8);
            lines.push(format!("{ap}{pat_str} => {{\n{bp}{body}\n{ap}}}"));
        }
        format!("match {sc} {{\n{}\n{pad}}}", lines.join(",\n"))
    }
}

fn is_valid_ident(s: &str) -> bool {
    let mut chars = s.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    if !(first.is_ascii_alphabetic() || first == '_') {
        return false;
    }
    if !chars.all(|c| c.is_ascii_alphanumeric() || c == '_') {
        return false;
    }
    !matches!(
        s,
        "record"
            | "enum"
            | "brick"
            | "let"
            | "guard"
            | "if"
            | "else"
            | "match"
            | "for"
            | "in"
            | "with"
            | "max"
            | "true"
            | "false"
            | "Ok"
            | "Err"
            | "Some"
            | "None"
            | "requires"
            | "ensures"
            | "spend_limit"
    )
}

fn escape_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c => out.push(c),
        }
    }
    out
}

fn escape_bytes(bs: &[u8]) -> String {
    escape_str(&String::from_utf8_lossy(bs))
}

pub fn project_brick_signature_r4(brick: &CanonicalBrick) -> String {
    let params: Vec<String> = brick
        .param_names
        .iter()
        .zip(brick.param_types.iter())
        .map(|(n, t)| format!("{n}: {}", t.canonical_str()))
        .collect();
    format!(
        "brick {}({}) -> {}",
        brick.name,
        params.join(", "),
        brick.return_ty.canonical_str()
    )
}

pub fn project_brick_r4(brick: &CanonicalBrick) -> String {
    let mut out = project_brick_signature_r4(brick);
    let mut proj = R4Projector::new(&brick.param_names, &brick.local_names);
    for req in &brick.contract.requires {
        let r = proj.render_expr(req, 4);
        out.push_str(&format!("\n    requires {r}"));
    }
    let body = proj.render_expr(&brick.body, 4);
    if !brick.contract.ensures.is_empty() {
        proj.env.push("result".to_string());
        for ens in &brick.contract.ensures {
            let e = proj.render_expr(ens, 4);
            out.push_str(&format!("\n    ensures {e}"));
        }
        proj.env.pop();
    }
    if let Some(lim) = brick.contract.spend_limit {
        out.push_str(&format!("\n    spend_limit {lim}"));
    }
    out.push_str(&format!("\n{{\n    {body}\n}}"));
    out
}
