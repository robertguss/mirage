use crate::hash::compute_brick_hash;
use crate::types::Ty;
use mirage_core::error::{MirageError, Span};
use mirage_core::json::JsonVal;
use std::collections::BTreeMap;
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(kani, derive(kani::Arbitrary))]
pub enum BinOp {
    Add,
    Sub,
    Mul,
    Div,
    Mod,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    And,
    Or,
}

impl BinOp {
    pub fn tag(self) -> u8 {
        match self {
            Self::Add => 1,
            Self::Sub => 2,
            Self::Mul => 3,
            Self::Div => 4,
            Self::Mod => 5,
            Self::Eq => 6,
            Self::Ne => 7,
            Self::Lt => 8,
            Self::Le => 9,
            Self::Gt => 10,
            Self::Ge => 11,
            Self::And => 12,
            Self::Or => 13,
        }
    }

    pub fn from_tag(tag: u8) -> Option<Self> {
        match tag {
            1 => Some(Self::Add),
            2 => Some(Self::Sub),
            3 => Some(Self::Mul),
            4 => Some(Self::Div),
            5 => Some(Self::Mod),
            6 => Some(Self::Eq),
            7 => Some(Self::Ne),
            8 => Some(Self::Lt),
            9 => Some(Self::Le),
            10 => Some(Self::Gt),
            11 => Some(Self::Ge),
            12 => Some(Self::And),
            13 => Some(Self::Or),
            _ => None,
        }
    }

    pub fn symbol(self) -> &'static str {
        match self {
            Self::Add => "+",
            Self::Sub => "-",
            Self::Mul => "*",
            Self::Div => "/",
            Self::Mod => "%",
            Self::Eq => "==",
            Self::Ne => "!=",
            Self::Lt => "<",
            Self::Le => "<=",
            Self::Gt => ">",
            Self::Ge => ">=",
            Self::And => "&&",
            Self::Or => "||",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(kani, derive(kani::Arbitrary))]
pub enum UnOp {
    Neg,
    Not,
}

impl UnOp {
    pub fn tag(self) -> u8 {
        match self {
            Self::Neg => 1,
            Self::Not => 2,
        }
    }

    pub fn from_tag(tag: u8) -> Option<Self> {
        match tag {
            1 => Some(Self::Neg),
            2 => Some(Self::Not),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(kani, derive(kani::Arbitrary))]
pub enum BuiltinOp {
    BytesLen,
    BytesGet,
    BytesEq,
    StrLen,
    StrEq,
    StrConcat,
    StrContains,
    ListEmpty,
    ListLen,
    ListGet,
    ListPush,
    ListContains,
    MapEmpty,
    MapLen,
    MapContains,
    MapGet,
    MapPut,
    MapKeys,
    TrustLiteral,
    UnwrapTrusted,
    UntrustedLen,
    SanitizeAlnum,
    SanitizeIntRange,
    RedactPii,
    PiiWrap,
    PiiLen,
    PiiEq,
    BudgetRemaining,
    BudgetSpend,
    BudgetClose,
    IntMin,
    IntMax,
    IntClamp,
    StrStartsWith,
    StrEndsWith,
    MapLookup,
    ListGetOpt,
    OptionUnwrapOr,
    OptionIsSome,
    ValidateAlnum,
    ValidateIntRange,
}
impl BuiltinOp {
    pub fn tag(self) -> u8 {
        match self {
            Self::BytesLen => 1,
            Self::BytesGet => 2,
            Self::BytesEq => 3,
            Self::StrLen => 4,
            Self::StrEq => 5,
            Self::StrConcat => 6,
            Self::StrContains => 7,
            Self::ListEmpty => 8,
            Self::ListLen => 9,
            Self::ListGet => 10,
            Self::ListPush => 11,
            Self::ListContains => 12,
            Self::MapEmpty => 13,
            Self::MapLen => 14,
            Self::MapContains => 15,
            Self::MapGet => 16,
            Self::MapPut => 17,
            Self::MapKeys => 18,
            Self::TrustLiteral => 19,
            Self::UnwrapTrusted => 20,
            Self::UntrustedLen => 21,
            Self::SanitizeAlnum => 22,
            Self::SanitizeIntRange => 23,
            Self::RedactPii => 24,
            Self::BudgetRemaining => 25,
            Self::BudgetSpend => 26,
            Self::BudgetClose => 27,
            Self::PiiWrap => 28,
            Self::PiiLen => 29,
            Self::PiiEq => 30,
            Self::IntMin => 31,
            Self::IntMax => 32,
            Self::IntClamp => 33,
            Self::StrStartsWith => 34,
            Self::StrEndsWith => 35,
            Self::MapLookup => 36,
            Self::ListGetOpt => 37,
            Self::OptionUnwrapOr => 38,
            Self::OptionIsSome => 39,
            Self::ValidateAlnum => 40,
            Self::ValidateIntRange => 41,
        }
    }

    pub fn from_tag(tag: u8) -> Option<Self> {
        match tag {
            1 => Some(Self::BytesLen),
            2 => Some(Self::BytesGet),
            3 => Some(Self::BytesEq),
            4 => Some(Self::StrLen),
            5 => Some(Self::StrEq),
            6 => Some(Self::StrConcat),
            7 => Some(Self::StrContains),
            8 => Some(Self::ListEmpty),
            9 => Some(Self::ListLen),
            10 => Some(Self::ListGet),
            11 => Some(Self::ListPush),
            12 => Some(Self::ListContains),
            13 => Some(Self::MapEmpty),
            14 => Some(Self::MapLen),
            15 => Some(Self::MapContains),
            16 => Some(Self::MapGet),
            17 => Some(Self::MapPut),
            18 => Some(Self::MapKeys),
            19 => Some(Self::TrustLiteral),
            20 => Some(Self::UnwrapTrusted),
            21 => Some(Self::UntrustedLen),
            22 => Some(Self::SanitizeAlnum),
            23 => Some(Self::SanitizeIntRange),
            24 => Some(Self::RedactPii),
            25 => Some(Self::BudgetRemaining),
            26 => Some(Self::BudgetSpend),
            27 => Some(Self::BudgetClose),
            28 => Some(Self::PiiWrap),
            29 => Some(Self::PiiLen),
            30 => Some(Self::PiiEq),
            31 => Some(Self::IntMin),
            32 => Some(Self::IntMax),
            33 => Some(Self::IntClamp),
            34 => Some(Self::StrStartsWith),
            35 => Some(Self::StrEndsWith),
            36 => Some(Self::MapLookup),
            37 => Some(Self::ListGetOpt),
            38 => Some(Self::OptionUnwrapOr),
            39 => Some(Self::OptionIsSome),
            40 => Some(Self::ValidateAlnum),
            41 => Some(Self::ValidateIntRange),
            _ => None,
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Self::BytesLen => "bytes_len",
            Self::BytesGet => "bytes_get",
            Self::BytesEq => "bytes_eq",
            Self::StrLen => "str_len",
            Self::StrEq => "str_eq",
            Self::StrConcat => "str_concat",
            Self::StrContains => "str_contains",
            Self::ListEmpty => "list_empty",
            Self::ListLen => "list_len",
            Self::ListGet => "list_get",
            Self::ListPush => "list_push",
            Self::ListContains => "list_contains",
            Self::MapEmpty => "map_empty",
            Self::MapLen => "map_len",
            Self::MapContains => "map_contains",
            Self::MapGet => "map_get",
            Self::MapPut => "map_put",
            Self::MapKeys => "map_keys",
            Self::TrustLiteral => "trust_literal",
            Self::UnwrapTrusted => "unwrap_trusted",
            Self::UntrustedLen => "untrusted_len",
            Self::SanitizeAlnum => "sanitize_alnum",
            Self::SanitizeIntRange => "sanitize_int_range",
            Self::RedactPii => "redact_pii",
            Self::BudgetRemaining => "budget_remaining",
            Self::BudgetSpend => "budget_spend",
            Self::BudgetClose => "budget_close",
            Self::PiiWrap => "pii_wrap",
            Self::PiiLen => "pii_len",
            Self::PiiEq => "pii_eq",
            Self::IntMin => "int_min",
            Self::IntMax => "int_max",
            Self::IntClamp => "int_clamp",
            Self::StrStartsWith => "str_starts_with",
            Self::StrEndsWith => "str_ends_with",
            Self::MapLookup => "map_lookup",
            Self::ListGetOpt => "list_get_opt",
            Self::OptionUnwrapOr => "option_unwrap_or",
            Self::OptionIsSome => "option_is_some",
            Self::ValidateAlnum => "validate_alnum",
            Self::ValidateIntRange => "validate_int_range",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MatchPatIr {
    EnumVariant { enum_name: String, variant: String },
    Ok,
    Err,
    Some,
    None,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MatchArmIr {
    pub pat: MatchPatIr,
    pub body: IrExpr,
}

#[derive(Debug, Clone)]
pub struct IrExpr {
    pub ty: Ty,
    pub kind: IrKind,
    pub span: Span,
}

impl PartialEq for IrExpr {
    fn eq(&self, other: &Self) -> bool {
        self.ty == other.ty && self.kind == other.kind
    }
}

impl Eq for IrExpr {}

impl IrExpr {
    pub fn new(ty: Ty, kind: IrKind, span: Span) -> Self {
        Self { ty, kind, span }
    }

    pub fn synth(ty: Ty, kind: IrKind) -> Self {
        Self {
            ty,
            kind,
            span: Span::default(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum IrKind {
    IntLit(i64),
    BoolLit(bool),
    StrLit(String),
    BytesLit(Vec<u8>),
    Var(usize),
    Unary {
        op: UnOp,
        expr: Box<IrExpr>,
    },
    Binary {
        op: BinOp,
        left: Box<IrExpr>,
        right: Box<IrExpr>,
    },
    Let {
        value: Box<IrExpr>,
        body: Box<IrExpr>,
    },
    If {
        cond: Box<IrExpr>,
        then_br: Box<IrExpr>,
        else_br: Box<IrExpr>,
    },
    Match {
        scrutinee: Box<IrExpr>,
        arms: Vec<MatchArmIr>,
    },
    ForFold {
        start: Box<IrExpr>,
        end: Box<IrExpr>,
        fuel_max: i64,
        init: Box<IrExpr>,
        step: Box<IrExpr>,
    },
    RecordLit {
        name: String,
        fields: Vec<(String, IrExpr)>,
    },
    FieldAccess {
        base: Box<IrExpr>,
        field: String,
    },
    EnumLit {
        enum_name: String,
        variant: String,
    },
    ResultOk(Box<IrExpr>),
    ResultErr(Box<IrExpr>),
    OptionSome(Box<IrExpr>),
    OptionNone,
    Builtin {
        op: BuiltinOp,
        args: Vec<IrExpr>,
    },
    CallBrick {
        callee_hash: String,
        callee_name: String,
        args: Vec<IrExpr>,
    },
    Hole {
        name: String,
    },
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct BrickContract {
    pub requires: Vec<IrExpr>,
    pub ensures: Vec<IrExpr>,
    pub spend_limit: Option<i64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BrickLabels {
    pub name: String,
    pub param_names: Vec<String>,
    pub local_names: Vec<String>,
    pub callee_names: BTreeMap<String, String>,
    pub uses_privileged_sink: bool,
}

impl BrickLabels {
    pub fn from_brick(brick: &CanonicalBrick) -> Self {
        let mut callee_names = BTreeMap::new();
        for r in &brick.contract.requires {
            collect_callees_ir(r, &mut callee_names);
        }
        for e in &brick.contract.ensures {
            collect_callees_ir(e, &mut callee_names);
        }
        collect_callees_ir(&brick.body, &mut callee_names);
        Self {
            name: brick.name.clone(),
            param_names: brick.param_names.clone(),
            local_names: brick.local_names.clone(),
            callee_names,
            uses_privileged_sink: brick.uses_privileged_sink,
        }
    }

    pub fn to_json(&self) -> JsonVal {
        let mut cm = BTreeMap::new();
        for (k, v) in &self.callee_names {
            cm.insert(k.clone(), JsonVal::Str(v.clone()));
        }
        JsonVal::obj(vec![
            ("name", JsonVal::Str(self.name.clone())),
            (
                "param_names",
                JsonVal::Arr(self.param_names.iter().cloned().map(JsonVal::Str).collect()),
            ),
            (
                "local_names",
                JsonVal::Arr(self.local_names.iter().cloned().map(JsonVal::Str).collect()),
            ),
            ("callee_names", JsonVal::Obj(cm)),
            (
                "uses_privileged_sink",
                JsonVal::Bool(self.uses_privileged_sink),
            ),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err =
            |k: &str| MirageError::new("C011_LABEL_DECODE", format!("Label sidecar missing '{k}'"));
        let name = jv
            .get("name")
            .and_then(|v| v.as_str())
            .ok_or_else(|| err("name"))?
            .to_string();
        let param_names =
            decode_str_list(jv.get("param_names").ok_or_else(|| err("param_names"))?)?;
        let local_names = match jv.get("local_names") {
            Some(v) => decode_str_list(v)?,
            None => Vec::new(),
        };
        let mut callee_names = BTreeMap::new();
        if let Some(obj) = jv.get("callee_names").and_then(|v| v.as_obj()) {
            for (k, v) in obj {
                let s = v.as_str().ok_or_else(|| {
                    MirageError::new("C011_LABEL_DECODE", "callee_names must be strings")
                })?;
                callee_names.insert(k.clone(), s.to_string());
            }
        }
        let uses_privileged_sink = jv
            .get("uses_privileged_sink")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);
        Ok(Self {
            name,
            param_names,
            local_names,
            callee_names,
            uses_privileged_sink,
        })
    }
}

fn decode_str_list(jv: &JsonVal) -> Result<Vec<String>, MirageError> {
    let arr = jv
        .as_arr()
        .ok_or_else(|| MirageError::new("C011_LABEL_DECODE", "Expected string array"))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item
            .as_str()
            .ok_or_else(|| MirageError::new("C011_LABEL_DECODE", "Expected string entry"))?;
        out.push(s.to_string());
    }
    Ok(out)
}

pub fn collect_callees_ir(expr: &IrExpr, out: &mut BTreeMap<String, String>) {
    match &expr.kind {
        IrKind::Unary { expr: sub, .. }
        | IrKind::FieldAccess { base: sub, .. }
        | IrKind::ResultOk(sub)
        | IrKind::ResultErr(sub)
        | IrKind::OptionSome(sub) => {
            collect_callees_ir(sub, out);
        }
        IrKind::Binary { left, right, .. }
        | IrKind::Let {
            value: left,
            body: right,
        } => {
            collect_callees_ir(left, out);
            collect_callees_ir(right, out);
        }
        IrKind::If {
            cond,
            then_br,
            else_br,
        } => {
            collect_callees_ir(cond, out);
            collect_callees_ir(then_br, out);
            collect_callees_ir(else_br, out);
        }
        IrKind::Match { scrutinee, arms } => {
            collect_callees_ir(scrutinee, out);
            for a in arms {
                collect_callees_ir(&a.body, out);
            }
        }
        IrKind::ForFold {
            start,
            end,
            init,
            step,
            ..
        } => {
            collect_callees_ir(start, out);
            collect_callees_ir(end, out);
            collect_callees_ir(init, out);
            collect_callees_ir(step, out);
        }
        IrKind::RecordLit { fields, .. } => {
            for (_, f) in fields {
                collect_callees_ir(f, out);
            }
        }
        IrKind::Builtin { args, .. } => {
            for a in args {
                collect_callees_ir(a, out);
            }
        }
        IrKind::CallBrick {
            callee_hash,
            callee_name,
            args,
        } => {
            out.insert(callee_hash.clone(), callee_name.clone());
            for a in args {
                collect_callees_ir(a, out);
            }
        }
        _ => {}
    }
}

pub fn relink_ir_callees(expr: &IrExpr, name_to_hash: &BTreeMap<String, String>) -> (IrExpr, bool) {
    let mut changed = false;
    let kind = match &expr.kind {
        IrKind::Unary { op, expr: sub } => {
            let (s, c) = relink_ir_callees(sub, name_to_hash);
            changed |= c;
            IrKind::Unary {
                op: *op,
                expr: Box::new(s),
            }
        }
        IrKind::Binary { op, left, right } => {
            let (l, cl) = relink_ir_callees(left, name_to_hash);
            let (r, cr) = relink_ir_callees(right, name_to_hash);
            changed |= cl || cr;
            IrKind::Binary {
                op: *op,
                left: Box::new(l),
                right: Box::new(r),
            }
        }
        IrKind::Let { value, body } => {
            let (v, cv) = relink_ir_callees(value, name_to_hash);
            let (b, cb) = relink_ir_callees(body, name_to_hash);
            changed |= cv || cb;
            IrKind::Let {
                value: Box::new(v),
                body: Box::new(b),
            }
        }
        IrKind::If {
            cond,
            then_br,
            else_br,
        } => {
            let (c0, cc) = relink_ir_callees(cond, name_to_hash);
            let (t, ct) = relink_ir_callees(then_br, name_to_hash);
            let (e, ce) = relink_ir_callees(else_br, name_to_hash);
            changed |= cc || ct || ce;
            IrKind::If {
                cond: Box::new(c0),
                then_br: Box::new(t),
                else_br: Box::new(e),
            }
        }
        IrKind::Match { scrutinee, arms } => {
            let (sc, cs) = relink_ir_callees(scrutinee, name_to_hash);
            changed |= cs;
            let mut new_arms = Vec::with_capacity(arms.len());
            for a in arms {
                let (ab, ca) = relink_ir_callees(&a.body, name_to_hash);
                changed |= ca;
                new_arms.push(MatchArmIr {
                    pat: a.pat.clone(),
                    body: ab,
                });
            }
            IrKind::Match {
                scrutinee: Box::new(sc),
                arms: new_arms,
            }
        }
        other => relink_ir_compound(other, name_to_hash, &mut changed),
    };
    (IrExpr::new(expr.ty.clone(), kind, expr.span), changed)
}

fn relink_args(
    args: &[IrExpr],
    name_to_hash: &BTreeMap<String, String>,
    changed: &mut bool,
) -> Vec<IrExpr> {
    let mut out = Vec::with_capacity(args.len());
    for a in args {
        let (aa, ca) = relink_ir_callees(a, name_to_hash);
        *changed |= ca;
        out.push(aa);
    }
    out
}

fn relink_one(
    sub: &IrExpr,
    name_to_hash: &BTreeMap<String, String>,
    changed: &mut bool,
) -> Box<IrExpr> {
    let (s, c) = relink_ir_callees(sub, name_to_hash);
    *changed |= c;
    Box::new(s)
}

fn relink_ir_compound(
    kind: &IrKind,
    name_to_hash: &BTreeMap<String, String>,
    changed: &mut bool,
) -> IrKind {
    match kind {
        IrKind::ForFold {
            start,
            end,
            fuel_max,
            init,
            step,
        } => IrKind::ForFold {
            start: relink_one(start, name_to_hash, changed),
            end: relink_one(end, name_to_hash, changed),
            fuel_max: *fuel_max,
            init: relink_one(init, name_to_hash, changed),
            step: relink_one(step, name_to_hash, changed),
        },
        IrKind::RecordLit { name, fields } => {
            let mut nf = Vec::with_capacity(fields.len());
            for (k, v) in fields {
                let (nv, cv) = relink_ir_callees(v, name_to_hash);
                *changed |= cv;
                nf.push((k.clone(), nv));
            }
            IrKind::RecordLit {
                name: name.clone(),
                fields: nf,
            }
        }
        IrKind::FieldAccess { base, field } => IrKind::FieldAccess {
            base: relink_one(base, name_to_hash, changed),
            field: field.clone(),
        },
        IrKind::ResultOk(sub) => IrKind::ResultOk(relink_one(sub, name_to_hash, changed)),
        IrKind::ResultErr(sub) => IrKind::ResultErr(relink_one(sub, name_to_hash, changed)),
        IrKind::OptionSome(sub) => IrKind::OptionSome(relink_one(sub, name_to_hash, changed)),
        IrKind::Builtin { op, args } => IrKind::Builtin {
            op: *op,
            args: relink_args(args, name_to_hash, changed),
        },
        IrKind::CallBrick {
            callee_hash,
            callee_name,
            args,
        } => {
            let na = relink_args(args, name_to_hash, changed);
            let next_hash = name_to_hash
                .get(callee_name)
                .cloned()
                .unwrap_or_else(|| callee_hash.clone());
            if next_hash != *callee_hash {
                *changed = true;
            }
            IrKind::CallBrick {
                callee_hash: next_hash,
                callee_name: callee_name.clone(),
                args: na,
            }
        }
        other => other.clone(),
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CanonicalBrick {
    pub name: String,
    pub param_names: Vec<String>,
    pub local_names: Vec<String>,
    pub param_types: Vec<Ty>,
    pub return_ty: Ty,
    pub contract: BrickContract,
    pub body: IrExpr,
    pub merkle_hash: String,
    pub canonical_bytes_len: usize,
    pub uses_privileged_sink: bool,
}

impl CanonicalBrick {
    pub fn finalize(
        name: String,
        param_names: Vec<String>,
        param_types: Vec<Ty>,
        return_ty: Ty,
        contract: BrickContract,
        body: IrExpr,
    ) -> Self {
        assert!(!name.is_empty());
        assert!(param_names.len() == param_types.len());
        let (merkle_hash, canonical_bytes_len) =
            compute_brick_hash(&param_types, &return_ty, &contract, &body);
        assert!(merkle_hash.len() == 64);
        assert!(canonical_bytes_len > 0);
        Self {
            name,
            param_names,
            local_names: Vec::new(),
            param_types,
            return_ty,
            contract,
            body,
            merkle_hash,
            canonical_bytes_len,
            uses_privileged_sink: false,
        }
    }

    pub fn with_local_names(mut self, local_names: Vec<String>) -> Self {
        self.local_names = local_names;
        self
    }

    pub fn with_privileged_sink(mut self, uses_privileged_sink: bool) -> Self {
        self.uses_privileged_sink = uses_privileged_sink;
        self
    }

    pub fn relink_callees(&self, name_to_hash: &BTreeMap<String, String>) -> Option<Self> {
        let mut changed = false;
        let mut reqs = Vec::with_capacity(self.contract.requires.len());
        for r in &self.contract.requires {
            let (nr, c) = relink_ir_callees(r, name_to_hash);
            changed |= c;
            reqs.push(nr);
        }
        let mut enss = Vec::with_capacity(self.contract.ensures.len());
        for e in &self.contract.ensures {
            let (ne, c) = relink_ir_callees(e, name_to_hash);
            changed |= c;
            enss.push(ne);
        }
        let (body, cb) = relink_ir_callees(&self.body, name_to_hash);
        changed |= cb;
        if !changed {
            return None;
        }
        let contract = BrickContract {
            requires: reqs,
            ensures: enss,
            spend_limit: self.contract.spend_limit,
        };
        Some(
            Self::finalize(
                self.name.clone(),
                self.param_names.clone(),
                self.param_types.clone(),
                self.return_ty.clone(),
                contract,
                body,
            )
            .with_local_names(self.local_names.clone())
            .with_privileged_sink(self.uses_privileged_sink),
        )
    }

    pub fn short_hash(&self) -> &str {
        &self.merkle_hash[..16]
    }

    pub fn summary_json(&self) -> JsonVal {
        let params: Vec<JsonVal> = self
            .param_names
            .iter()
            .zip(self.param_types.iter())
            .map(|(n, t)| {
                JsonVal::obj(vec![
                    ("name", JsonVal::Str(n.clone())),
                    ("ty", JsonVal::Str(t.canonical_str())),
                ])
            })
            .collect();
        JsonVal::obj(vec![
            ("name", JsonVal::Str(self.name.clone())),
            ("merkle_hash", JsonVal::Str(self.merkle_hash.clone())),
            ("short_hash", JsonVal::Str(self.short_hash().to_string())),
            ("params", JsonVal::Arr(params)),
            ("return_ty", JsonVal::Str(self.return_ty.canonical_str())),
            (
                "canonical_bytes",
                JsonVal::Int(self.canonical_bytes_len as i64),
            ),
            (
                "requires_count",
                JsonVal::Int(self.contract.requires.len() as i64),
            ),
            (
                "ensures_count",
                JsonVal::Int(self.contract.ensures.len() as i64),
            ),
            (
                "spend_limit",
                match self.contract.spend_limit {
                    Some(v) => JsonVal::Int(v),
                    None => JsonVal::Null,
                },
            ),
        ])
    }
}
