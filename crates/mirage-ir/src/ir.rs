use crate::hash::compute_brick_hash;
use crate::types::Ty;
use mirage_core::error::Span;
use mirage_core::json::JsonVal;
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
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
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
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
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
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
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MatchPatIr {
    EnumVariant { enum_name: String, variant: String },
    Ok,
    Err,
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
        Self { ty, kind, span: Span::default() }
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
pub struct CanonicalBrick {
    pub name: String,
    pub param_names: Vec<String>,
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
            param_types,
            return_ty,
            contract,
            body,
            merkle_hash,
            canonical_bytes_len,
            uses_privileged_sink: false,
        }
    }

    pub fn with_privileged_sink(mut self, uses_privileged_sink: bool) -> Self {
        self.uses_privileged_sink = uses_privileged_sink;
        self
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
            ("canonical_bytes", JsonVal::Int(self.canonical_bytes_len as i64)),
            ("requires_count", JsonVal::Int(self.contract.requires.len() as i64)),
            ("ensures_count", JsonVal::Int(self.contract.ensures.len() as i64)),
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
