use crate::ast::{
    BrickAst, EnumAst, ExprAst, ExprKind, MatchArmAst, MatchPatAst, ModuleAst, RecordAst, TyAst,
};
use crate::lexer::{TokKind, Token, tokenize};
use mirage_core::bounds::{
    ARMS_MAX, AST_NODES_MAX, EXPR_DEPTH_MAX, FIELDS_MAX, PARAMS_MAX, VARIANTS_MAX,
};
use mirage_core::error::{MirageError, Span};
use mirage_ir::ir::{BinOp, UnOp};
use std::collections::BTreeMap;

const STMT_CHAIN_MAX: usize = 128;

enum ChainStep {
    Let {
        name: String,
        ann: Option<TyAst>,
        value: ExprAst,
        span: Span,
    },
    Guard {
        cond: ExprAst,
        fallback: ExprAst,
        span: Span,
    },
}
struct Parser {
    tokens: Vec<Token>,
    pos: usize,
    nodes: usize,
}

impl Parser {
    fn peek(&self) -> &Token {
        self.tokens
            .get(self.pos)
            .unwrap_or_else(|| self.tokens.last().expect("eof present"))
    }

    fn peek2_kind(&self) -> Option<&TokKind> {
        self.tokens.get(self.pos + 1).map(|t| &t.kind)
    }

    fn bump(&mut self) -> Token {
        let tok = self.peek().clone();
        if self.pos + 1 < self.tokens.len() {
            self.pos += 1;
        }
        tok
    }

    fn err_here(&self, code: &str, msg: impl Into<String>) -> MirageError {
        let sp = self.peek().span;
        MirageError::new(code, msg).with_span(sp.line, sp.col)
    }

    fn expect(&mut self, expected: &TokKind) -> Result<Span, MirageError> {
        if &self.peek().kind == expected {
            Ok(self.bump().span)
        } else {
            Err(self.err_here(
                "P003_PARSE",
                format!("Expected {expected:?}, got {:?}", self.peek().kind),
            ))
        }
    }

    fn expect_ident(&mut self) -> Result<(String, Span), MirageError> {
        let tok = self.peek().clone();
        if let TokKind::Ident(name) = tok.kind {
            self.bump();
            Ok((name, tok.span))
        } else {
            Err(self.err_here(
                "P003_PARSE",
                format!("Expected identifier, got {:?}", tok.kind),
            ))
        }
    }

    fn count_node(&mut self) -> Result<(), MirageError> {
        self.nodes += 1;
        if self.nodes > AST_NODES_MAX {
            Err(self.err_here(
                "P004_BOUND_EXCEEDED",
                "AST node count exceeds AST_NODES_MAX",
            ))
        } else {
            Ok(())
        }
    }

    fn parse_ty(&mut self, depth: usize) -> Result<TyAst, MirageError> {
        if depth > 16 {
            return Err(self.err_here("P004_BOUND_EXCEEDED", "Type nesting depth exceeded"));
        }
        let (name, _) = self.expect_ident()?;
        if self.peek().kind == TokKind::Lt {
            self.bump();
            let mut args = Vec::new();
            loop {
                args.push(self.parse_ty(depth + 1)?);
                if self.peek().kind == TokKind::Comma {
                    self.bump();
                } else {
                    break;
                }
            }
            self.expect(&TokKind::Gt)?;
            Ok(TyAst::Generic { name, args })
        } else {
            Ok(TyAst::Named(name))
        }
    }

    fn parse_signed_i64(&mut self) -> Result<i64, MirageError> {
        let sp = self.peek().span;
        if self.peek().kind == TokKind::Minus {
            self.bump();
            if let TokKind::Int(n) = self.peek().kind {
                self.bump();
                if n == 9_223_372_036_854_775_808_u64 {
                    return Ok(i64::MIN);
                }
                let pos = i64::try_from(n).map_err(|_| {
                    MirageError::new("P002_INT_OVERFLOW", "Integer bound exceeds i64")
                        .with_span(sp.line, sp.col)
                })?;
                return Ok(-pos);
            }
            return Err(self.err_here("P003_PARSE", "Expected integer after '-' in range bound"));
        }
        if let TokKind::Int(n) = self.peek().kind {
            self.bump();
            return i64::try_from(n).map_err(|_| {
                MirageError::new("P002_INT_OVERFLOW", "Integer bound exceeds i64")
                    .with_span(sp.line, sp.col)
            });
        }
        Err(self.err_here("P003_PARSE", "Expected integer literal in range bound"))
    }

    fn parse_field_bounds(
        &mut self,
        fty: &TyAst,
        fspan: Span,
    ) -> Result<Option<(i64, i64)>, MirageError> {
        if self.peek().kind != TokKind::LBracket {
            return Ok(None);
        }
        if !matches!(fty, TyAst::Named(n) if n == "Int") {
            return Err(MirageError::new(
                "T012_INVALID_RANGE",
                "Field range bounds [LO..=HI] require Int field type",
            )
            .with_span(fspan.line, fspan.col));
        }
        self.bump();
        let lo = self.parse_signed_i64()?;
        self.expect(&TokKind::DotDotEq)?;
        let hi = self.parse_signed_i64()?;
        self.expect(&TokKind::RBracket)?;
        if lo > hi {
            return Err(MirageError::new(
                "T012_INVALID_RANGE",
                format!("Invalid field range [{lo}..={hi}]: lower bound exceeds upper bound"),
            )
            .with_span(fspan.line, fspan.col));
        }
        Ok(Some((lo, hi)))
    }

    fn parse_record(&mut self) -> Result<RecordAst, MirageError> {
        let span = self.expect(&TokKind::KwRecord)?;
        let (name, _) = self.expect_ident()?;
        self.expect(&TokKind::LBrace)?;
        let mut fields = Vec::new();
        let mut field_bounds = BTreeMap::new();
        while self.peek().kind != TokKind::RBrace {
            if fields.len() >= FIELDS_MAX {
                return Err(self.err_here("P004_BOUND_EXCEEDED", "Record field limit exceeded"));
            }
            let (fname, fspan) = self.expect_ident()?;
            self.expect(&TokKind::Colon)?;
            let fty = self.parse_ty(0)?;
            if let Some(bounds) = self.parse_field_bounds(&fty, fspan)? {
                field_bounds.insert(fname.clone(), bounds);
            }
            fields.push((fname, fty));
            if self.peek().kind == TokKind::Comma {
                self.bump();
            } else {
                break;
            }
        }
        self.expect(&TokKind::RBrace)?;
        Ok(RecordAst {
            name,
            fields,
            field_bounds,
            span,
        })
    }

    fn parse_enum(&mut self) -> Result<EnumAst, MirageError> {
        let span = self.expect(&TokKind::KwEnum)?;
        let (name, _) = self.expect_ident()?;
        self.expect(&TokKind::LBrace)?;
        let mut variants = Vec::new();
        while self.peek().kind != TokKind::RBrace {
            if variants.len() >= VARIANTS_MAX {
                return Err(self.err_here("P004_BOUND_EXCEEDED", "Enum variant limit exceeded"));
            }
            let (v, _) = self.expect_ident()?;
            variants.push(v);
            if self.peek().kind == TokKind::Comma {
                self.bump();
            } else {
                break;
            }
        }
        self.expect(&TokKind::RBrace)?;
        Ok(EnumAst {
            name,
            variants,
            span,
        })
    }

    fn parse_brick(&mut self) -> Result<BrickAst, MirageError> {
        let span = self.expect(&TokKind::KwBrick)?;
        let (mut name, _) = self.expect_ident()?;
        if self.peek().kind == TokKind::Dot {
            self.bump();
            let (action, _) = self.expect_ident()?;
            name = format!("{name}.{action}");
        }
        self.expect(&TokKind::LParen)?;
        let mut params = Vec::new();
        while self.peek().kind != TokKind::RParen {
            if params.len() >= PARAMS_MAX {
                return Err(self.err_here("P004_BOUND_EXCEEDED", "Brick param limit exceeded"));
            }
            let (pname, _) = self.expect_ident()?;
            self.expect(&TokKind::Colon)?;
            let pty = self.parse_ty(0)?;
            params.push((pname, pty));
            if self.peek().kind == TokKind::Comma {
                self.bump();
            } else {
                break;
            }
        }
        self.expect(&TokKind::RParen)?;
        self.expect(&TokKind::Arrow)?;
        let return_ty = self.parse_ty(0)?;
        let mut requires = Vec::new();
        let mut ensures = Vec::new();
        let mut spend_limit = None;
        loop {
            match self.peek().kind {
                TokKind::KwRequires => {
                    self.bump();
                    requires.push(self.parse_expr(0)?);
                }
                TokKind::KwEnsures => {
                    self.bump();
                    ensures.push(self.parse_expr(0)?);
                }
                TokKind::KwSpendLimit => {
                    self.bump();
                    if let TokKind::Int(n) = self.peek().kind {
                        let lim = i64::try_from(n).map_err(|_| {
                            self.err_here("P002_INT_OVERFLOW", "spend_limit exceeds i64")
                        })?;
                        self.bump();
                        spend_limit = Some(lim);
                    } else {
                        return Err(
                            self.err_here("P003_PARSE", "Expected integer after spend_limit")
                        );
                    }
                }
                _ => break,
            }
        }
        let body = self.parse_block(0)?;
        Ok(BrickAst {
            name,
            params,
            return_ty,
            requires,
            ensures,
            spend_limit,
            body,
            span,
        })
    }

    fn parse_block(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        self.expect(&TokKind::LBrace)?;
        let expr = self.parse_expr(depth + 1)?;
        self.expect(&TokKind::RBrace)?;
        Ok(expr)
    }

    fn parse_expr(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        if depth > EXPR_DEPTH_MAX {
            return Err(self.err_here("P004_BOUND_EXCEEDED", "Expression nesting depth exceeded"));
        }
        match self.peek().kind {
            TokKind::KwLet | TokKind::KwGuard => self.parse_stmt_chain(depth),
            TokKind::KwIf => self.parse_if(depth),
            TokKind::KwMatch => self.parse_match(depth),
            TokKind::KwFor => self.parse_for(depth),
            _ => self.parse_or(depth),
        }
    }

    fn parse_let_step(&mut self, depth: usize) -> Result<ChainStep, MirageError> {
        let span = self.expect(&TokKind::KwLet)?;
        self.count_node()?;
        let (name, _) = self.expect_ident()?;
        let ann = if self.peek().kind == TokKind::Colon {
            self.bump();
            Some(self.parse_ty(0)?)
        } else {
            None
        };
        self.expect(&TokKind::Eq)?;
        let value = self.parse_expr(depth + 1)?;
        self.expect(&TokKind::Semi)?;
        Ok(ChainStep::Let {
            name,
            ann,
            value,
            span,
        })
    }

    fn parse_guard_step(&mut self, depth: usize) -> Result<ChainStep, MirageError> {
        let span = self.expect(&TokKind::KwGuard)?;
        self.count_node()?;
        let cond = self.parse_or(depth + 1)?;
        self.expect(&TokKind::KwElse)?;
        let fallback = self.parse_block(depth + 1)?;
        self.expect(&TokKind::Semi)?;
        Ok(ChainStep::Guard {
            cond,
            fallback,
            span,
        })
    }

    fn parse_stmt_chain(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let mut steps = Vec::new();
        while matches!(self.peek().kind, TokKind::KwLet | TokKind::KwGuard) {
            if steps.len() >= STMT_CHAIN_MAX {
                return Err(self.err_here(
                    "P004_BOUND_EXCEEDED",
                    "Sequential statement chain exceeds STMT_CHAIN_MAX",
                ));
            }
            let step = match self.peek().kind {
                TokKind::KwLet => self.parse_let_step(depth)?,
                TokKind::KwGuard => self.parse_guard_step(depth)?,
                _ => unreachable!(),
            };
            steps.push(step);
        }
        assert!(!steps.is_empty());
        let mut tail = self.parse_expr(depth + 1)?;
        for step in steps.into_iter().rev() {
            tail = match step {
                ChainStep::Let {
                    name,
                    ann,
                    value,
                    span,
                } => ExprAst {
                    kind: ExprKind::Let {
                        name,
                        ann,
                        value: Box::new(value),
                        body: Box::new(tail),
                    },
                    span,
                },
                ChainStep::Guard {
                    cond,
                    fallback,
                    span,
                } => ExprAst {
                    kind: ExprKind::If {
                        cond: Box::new(cond),
                        then_br: Box::new(tail),
                        else_br: Box::new(fallback),
                    },
                    span,
                },
            };
        }
        Ok(tail)
    }

    fn parse_if(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let span = self.expect(&TokKind::KwIf)?;
        self.count_node()?;
        let cond = if self.peek().kind == TokKind::LParen {
            self.bump();
            let c = self.parse_expr(depth + 1)?;
            self.expect(&TokKind::RParen)?;
            c
        } else {
            self.parse_or(depth + 1)?
        };
        let then_br = self.parse_block(depth + 1)?;
        self.expect(&TokKind::KwElse)?;
        let else_br = if self.peek().kind == TokKind::KwIf {
            self.parse_if(depth + 1)?
        } else {
            self.parse_block(depth + 1)?
        };
        Ok(ExprAst {
            kind: ExprKind::If {
                cond: Box::new(cond),
                then_br: Box::new(then_br),
                else_br: Box::new(else_br),
            },
            span,
        })
    }

    fn parse_match(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let span = self.expect(&TokKind::KwMatch)?;
        self.count_node()?;
        let scrutinee = self.parse_or(depth + 1)?;
        self.expect(&TokKind::LBrace)?;
        let mut arms = Vec::new();
        while self.peek().kind != TokKind::RBrace {
            if arms.len() >= ARMS_MAX {
                return Err(self.err_here("P004_BOUND_EXCEEDED", "Match arms limit exceeded"));
            }
            let arm_span = self.peek().span;
            let pat = self.parse_match_pat()?;
            self.expect(&TokKind::FatArrow)?;
            let body = if self.peek().kind == TokKind::LBrace {
                self.parse_block(depth + 1)?
            } else {
                self.parse_expr(depth + 1)?
            };
            arms.push(MatchArmAst {
                pat,
                body,
                span: arm_span,
            });
            if self.peek().kind == TokKind::Comma {
                self.bump();
            } else {
                break;
            }
        }
        self.expect(&TokKind::RBrace)?;
        Ok(ExprAst {
            kind: ExprKind::Match {
                scrutinee: Box::new(scrutinee),
                arms,
            },
            span,
        })
    }

    fn parse_match_pat(&mut self) -> Result<MatchPatAst, MirageError> {
        match self.peek().kind {
            TokKind::KwOk => {
                self.bump();
                self.expect(&TokKind::LParen)?;
                let (b, _) = self.expect_ident()?;
                self.expect(&TokKind::RParen)?;
                Ok(MatchPatAst::Ok(b))
            }
            TokKind::KwErr => {
                self.bump();
                self.expect(&TokKind::LParen)?;
                let (b, _) = self.expect_ident()?;
                self.expect(&TokKind::RParen)?;
                Ok(MatchPatAst::Err(b))
            }
            TokKind::KwSome => {
                self.bump();
                self.expect(&TokKind::LParen)?;
                let (b, _) = self.expect_ident()?;
                self.expect(&TokKind::RParen)?;
                Ok(MatchPatAst::Some(b))
            }
            TokKind::KwNone => {
                self.bump();
                Ok(MatchPatAst::None)
            }
            TokKind::Ident(_) => {
                let (enum_name, _) = self.expect_ident()?;
                self.expect(&TokKind::ColonColon)?;
                let (variant, _) = self.expect_ident()?;
                Ok(MatchPatAst::EnumVariant { enum_name, variant })
            }
            _ => Err(self.err_here(
                "P003_PARSE",
                "Expected Enum::Variant, Ok(x), Err(e), Some(x), or None pattern",
            )),
        }
    }

    fn parse_for(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let span = self.expect(&TokKind::KwFor)?;
        self.count_node()?;
        let (idx_name, _) = self.expect_ident()?;
        self.expect(&TokKind::KwIn)?;
        let start = self.parse_add(depth + 1)?;
        self.expect(&TokKind::DotDot)?;
        let end = self.parse_add(depth + 1)?;
        let fuel_max = if self.peek().kind == TokKind::KwMax {
            self.bump();
            if let TokKind::Int(n) = self.peek().kind {
                let lim = i64::try_from(n)
                    .map_err(|_| self.err_here("P002_INT_OVERFLOW", "max fuel exceeds i64"))?;
                self.bump();
                Some(lim)
            } else {
                return Err(self.err_here("P003_PARSE", "Expected integer after max"));
            }
        } else {
            None
        };
        self.expect(&TokKind::KwWith)?;
        let (acc_name, _) = self.expect_ident()?;
        self.expect(&TokKind::Eq)?;
        let init = self.parse_or(depth + 1)?;
        let step = self.parse_block(depth + 1)?;
        Ok(ExprAst {
            kind: ExprKind::ForFold {
                idx_name,
                start: Box::new(start),
                end: Box::new(end),
                fuel_max,
                acc_name,
                init: Box::new(init),
                step: Box::new(step),
            },
            span,
        })
    }

    fn parse_or(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let mut left = self.parse_and(depth)?;
        while self.peek().kind == TokKind::OrOr {
            let sp = self.bump().span;
            self.count_node()?;
            let right = self.parse_and(depth + 1)?;
            left = ExprAst {
                kind: ExprKind::Binary {
                    op: BinOp::Or,
                    left: Box::new(left),
                    right: Box::new(right),
                },
                span: sp,
            };
        }
        Ok(left)
    }

    fn parse_and(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let mut left = self.parse_cmp(depth)?;
        while self.peek().kind == TokKind::AndAnd {
            let sp = self.bump().span;
            self.count_node()?;
            let right = self.parse_cmp(depth + 1)?;
            left = ExprAst {
                kind: ExprKind::Binary {
                    op: BinOp::And,
                    left: Box::new(left),
                    right: Box::new(right),
                },
                span: sp,
            };
        }
        Ok(left)
    }

    fn parse_cmp(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let left = self.parse_add(depth)?;
        let op = match self.peek().kind {
            TokKind::EqEq => Some(BinOp::Eq),
            TokKind::BangEq => Some(BinOp::Ne),
            TokKind::Lt => Some(BinOp::Lt),
            TokKind::Le => Some(BinOp::Le),
            TokKind::Gt => Some(BinOp::Gt),
            TokKind::Ge => Some(BinOp::Ge),
            _ => None,
        };
        if let Some(bop) = op {
            let sp = self.bump().span;
            self.count_node()?;
            let right = self.parse_add(depth + 1)?;
            Ok(ExprAst {
                kind: ExprKind::Binary {
                    op: bop,
                    left: Box::new(left),
                    right: Box::new(right),
                },
                span: sp,
            })
        } else {
            Ok(left)
        }
    }

    fn parse_add(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let mut left = self.parse_mul(depth)?;
        loop {
            let op = match self.peek().kind {
                TokKind::Plus => BinOp::Add,
                TokKind::Minus => BinOp::Sub,
                _ => break,
            };
            let sp = self.bump().span;
            self.count_node()?;
            let right = self.parse_mul(depth + 1)?;
            left = ExprAst {
                kind: ExprKind::Binary {
                    op,
                    left: Box::new(left),
                    right: Box::new(right),
                },
                span: sp,
            };
        }
        Ok(left)
    }

    fn parse_mul(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let mut left = self.parse_unary(depth)?;
        loop {
            let op = match self.peek().kind {
                TokKind::Star => BinOp::Mul,
                TokKind::Slash => BinOp::Div,
                TokKind::Percent => BinOp::Mod,
                _ => break,
            };
            let sp = self.bump().span;
            self.count_node()?;
            let right = self.parse_unary(depth + 1)?;
            left = ExprAst {
                kind: ExprKind::Binary {
                    op,
                    left: Box::new(left),
                    right: Box::new(right),
                },
                span: sp,
            };
        }
        Ok(left)
    }

    fn parse_unary(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        match self.peek().kind {
            TokKind::Minus => {
                let sp = self.bump().span;
                self.count_node()?;
                if let TokKind::Int(9_223_372_036_854_775_808_u64) = self.peek().kind {
                    self.bump();
                    return Ok(ExprAst {
                        kind: ExprKind::IntLit(i64::MIN),
                        span: sp,
                    });
                }
                let e = self.parse_unary(depth + 1)?;
                Ok(ExprAst {
                    kind: ExprKind::Unary {
                        op: UnOp::Neg,
                        expr: Box::new(e),
                    },
                    span: sp,
                })
            }
            TokKind::Bang => {
                let sp = self.bump().span;
                self.count_node()?;
                let e = self.parse_unary(depth + 1)?;
                Ok(ExprAst {
                    kind: ExprKind::Unary {
                        op: UnOp::Not,
                        expr: Box::new(e),
                    },
                    span: sp,
                })
            }
            _ => self.parse_postfix(depth),
        }
    }

    fn parse_postfix(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        let mut expr = self.parse_primary(depth)?;
        while self.peek().kind == TokKind::Dot {
            let sp = self.bump().span;
            self.count_node()?;
            let (field, _) = self.expect_ident()?;
            if self.peek().kind == TokKind::LParen
                && let ExprKind::Var(cell_name) = expr.kind
            {
                self.bump();
                let mut args = Vec::new();
                while self.peek().kind != TokKind::RParen {
                    args.push(self.parse_expr(depth + 1)?);
                    if self.peek().kind == TokKind::Comma {
                        self.bump();
                    } else {
                        break;
                    }
                }
                self.expect(&TokKind::RParen)?;
                expr = ExprAst {
                    kind: ExprKind::Call {
                        callee: format!("{cell_name}.{field}"),
                        args,
                    },
                    span: sp,
                };
                continue;
            }
            expr = ExprAst {
                kind: ExprKind::FieldAccess {
                    base: Box::new(expr),
                    field,
                },
                span: sp,
            };
        }
        Ok(expr)
    }

    fn parse_ident_expr(
        &mut self,
        name: String,
        sp: Span,
        depth: usize,
    ) -> Result<ExprAst, MirageError> {
        match self.peek().kind {
            TokKind::ColonColon => {
                self.bump();
                let (variant, _) = self.expect_ident()?;
                Ok(ExprAst {
                    kind: ExprKind::EnumLit {
                        enum_name: name,
                        variant,
                    },
                    span: sp,
                })
            }
            TokKind::LParen => {
                self.bump();
                let mut args = Vec::new();
                while self.peek().kind != TokKind::RParen {
                    args.push(self.parse_expr(depth + 1)?);
                    if self.peek().kind == TokKind::Comma {
                        self.bump();
                    } else {
                        break;
                    }
                }
                self.expect(&TokKind::RParen)?;
                Ok(ExprAst {
                    kind: ExprKind::Call { callee: name, args },
                    span: sp,
                })
            }
            TokKind::LBrace if name.chars().next().is_some_and(|c| c.is_ascii_uppercase()) => {
                self.parse_record_lit(name, sp, depth)
            }
            _ => Ok(ExprAst {
                kind: ExprKind::Var(name),
                span: sp,
            }),
        }
    }

    fn parse_record_lit(
        &mut self,
        name: String,
        sp: Span,
        depth: usize,
    ) -> Result<ExprAst, MirageError> {
        self.bump();
        let mut fields = Vec::new();
        let mut spread: Option<Box<ExprAst>> = None;
        while self.peek().kind != TokKind::RBrace {
            if self.peek().kind == TokKind::DotDot {
                if spread.is_some() {
                    return Err(
                        self.err_here("P003_PARSE", "Duplicate '..' spread in record literal")
                    );
                }
                self.bump();
                let base = self.parse_expr(depth + 1)?;
                spread = Some(Box::new(base));
            } else {
                if fields.len() >= FIELDS_MAX {
                    return Err(
                        self.err_here("P004_BOUND_EXCEEDED", "Record literal field limit exceeded")
                    );
                }
                let (fname, _) = self.expect_ident()?;
                self.expect(&TokKind::Colon)?;
                let fval = self.parse_expr(depth + 1)?;
                fields.push((fname, fval));
            }
            if self.peek().kind == TokKind::Comma {
                self.bump();
            } else {
                break;
            }
        }
        self.expect(&TokKind::RBrace)?;
        Ok(ExprAst {
            kind: ExprKind::RecordLit {
                name,
                fields,
                spread,
            },
            span: sp,
        })
    }

    fn parse_wrapped_expr(
        &mut self,
        depth: usize,
        span: Span,
        wrap: fn(Box<ExprAst>) -> ExprKind,
    ) -> Result<ExprAst, MirageError> {
        self.bump();
        self.expect(&TokKind::LParen)?;
        let e = self.parse_expr(depth + 1)?;
        self.expect(&TokKind::RParen)?;
        Ok(ExprAst {
            kind: wrap(Box::new(e)),
            span,
        })
    }

    fn parse_literal(&mut self, tok: Token) -> Result<Option<ExprAst>, MirageError> {
        let kind = match tok.kind {
            TokKind::Int(v) => {
                let n = i64::try_from(v).map_err(|_| {
                    MirageError::new("P002_INT_OVERFLOW", "Integer literal exceeds i64::MAX")
                        .with_span(tok.span.line, tok.span.col)
                })?;
                ExprKind::IntLit(n)
            }
            TokKind::KwTrue => ExprKind::BoolLit(true),
            TokKind::KwFalse => ExprKind::BoolLit(false),
            TokKind::Str(s) => ExprKind::StrLit(s),
            TokKind::Bytes(b) => ExprKind::BytesLit(b),
            TokKind::Hole(h) => ExprKind::Hole(h),
            TokKind::KwNone => ExprKind::OptionNone,
            _ => return Ok(None),
        };
        self.bump();
        Ok(Some(ExprAst {
            kind,
            span: tok.span,
        }))
    }

    fn parse_primary(&mut self, depth: usize) -> Result<ExprAst, MirageError> {
        self.count_node()?;
        let tok = self.peek().clone();
        if let Some(lit) = self.parse_literal(tok.clone())? {
            return Ok(lit);
        }
        match tok.kind {
            TokKind::KwOk => self.parse_wrapped_expr(depth, tok.span, ExprKind::ResultOk),
            TokKind::KwErr => self.parse_wrapped_expr(depth, tok.span, ExprKind::ResultErr),
            TokKind::KwSome => self.parse_wrapped_expr(depth, tok.span, ExprKind::OptionSome),
            TokKind::LParen => {
                self.bump();
                let e = self.parse_expr(depth + 1)?;
                self.expect(&TokKind::RParen)?;
                Ok(e)
            }
            TokKind::LBrace => self.parse_block(depth),
            TokKind::Ident(name) => {
                self.bump();
                let _ = self.peek2_kind();
                self.parse_ident_expr(name, tok.span, depth)
            }
            _ => Err(self.err_here(
                "P003_PARSE",
                format!("Unexpected token in expression: {:?}", tok.kind),
            )),
        }
    }
}

pub fn parse_module(src: &str) -> Result<ModuleAst, MirageError> {
    let tokens = tokenize(src)?;
    let mut parser = Parser {
        tokens,
        pos: 0,
        nodes: 0,
    };
    let mut module = ModuleAst::default();
    while parser.peek().kind != TokKind::Eof {
        match parser.peek().kind {
            TokKind::KwRecord => module.records.push(parser.parse_record()?),
            TokKind::KwEnum => module.enums.push(parser.parse_enum()?),
            TokKind::KwBrick => module.bricks.push(parser.parse_brick()?),
            _ => {
                return Err(
                    parser.err_here("P003_PARSE", "Expected record, enum, or brick declaration")
                );
            }
        }
    }
    Ok(module)
}
