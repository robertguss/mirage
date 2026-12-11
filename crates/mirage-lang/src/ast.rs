use mirage_core::error::Span;
use mirage_ir::ir::{BinOp, UnOp};
use std::collections::BTreeMap;
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TyAst {
    Named(String),
    Generic { name: String, args: Vec<TyAst> },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecordAst {
    pub name: String,
    pub fields: Vec<(String, TyAst)>,
    pub field_bounds: BTreeMap<String, (i64, i64)>,
    pub span: Span,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EnumAst {
    pub name: String,
    pub variants: Vec<String>,
    pub span: Span,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BrickAst {
    pub name: String,
    pub params: Vec<(String, TyAst)>,
    pub return_ty: TyAst,
    pub requires: Vec<ExprAst>,
    pub ensures: Vec<ExprAst>,
    pub spend_limit: Option<i64>,
    pub body: ExprAst,
    pub span: Span,
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ModuleAst {
    pub records: Vec<RecordAst>,
    pub enums: Vec<EnumAst>,
    pub bricks: Vec<BrickAst>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MatchPatAst {
    EnumVariant { enum_name: String, variant: String },
    Ok(String),
    Err(String),
    Some(String),
    None,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MatchArmAst {
    pub pat: MatchPatAst,
    pub body: ExprAst,
    pub span: Span,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExprAst {
    pub kind: ExprKind,
    pub span: Span,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ExprKind {
    IntLit(i64),
    BoolLit(bool),
    StrLit(String),
    BytesLit(Vec<u8>),
    Var(String),
    Hole(String),
    Unary {
        op: UnOp,
        expr: Box<ExprAst>,
    },
    Binary {
        op: BinOp,
        left: Box<ExprAst>,
        right: Box<ExprAst>,
    },
    Let {
        name: String,
        ann: Option<TyAst>,
        value: Box<ExprAst>,
        body: Box<ExprAst>,
    },
    If {
        cond: Box<ExprAst>,
        then_br: Box<ExprAst>,
        else_br: Box<ExprAst>,
    },
    Match {
        scrutinee: Box<ExprAst>,
        arms: Vec<MatchArmAst>,
    },
    ForFold {
        idx_name: String,
        start: Box<ExprAst>,
        end: Box<ExprAst>,
        fuel_max: Option<i64>,
        acc_name: String,
        init: Box<ExprAst>,
        step: Box<ExprAst>,
    },
    RecordLit {
        name: String,
        fields: Vec<(String, ExprAst)>,
        spread: Option<Box<ExprAst>>,
    },
    FieldAccess {
        base: Box<ExprAst>,
        field: String,
    },
    EnumLit {
        enum_name: String,
        variant: String,
    },
    ResultOk(Box<ExprAst>),
    ResultErr(Box<ExprAst>),
    OptionSome(Box<ExprAst>),
    OptionNone,
    Call {
        callee: String,
        args: Vec<ExprAst>,
    },
}
