use mirage_core::bounds::{SOURCE_BYTES_MAX, TOKENS_MAX};
use mirage_core::error::{MirageError, Span};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TokKind {
    Ident(String),
    Hole(String),
    Int(u64),
    Str(String),
    Bytes(Vec<u8>),
    KwRecord,
    KwEnum,
    KwBrick,
    KwLet,
    KwGuard,
    KwIf,
    KwElse,
    KwMatch,
    KwFor,
    KwIn,
    KwWith,
    KwMax,
    KwTrue,
    KwFalse,
    KwOk,
    KwErr,
    KwSome,
    KwNone,
    KwRequires,
    KwEnsures,
    KwSpendLimit,
    LBrace,
    RBrace,
    LParen,
    RParen,
    LBracket,
    RBracket,
    Comma,
    Colon,
    ColonColon,
    Semi,
    Dot,
    DotDot,
    DotDotEq,
    Arrow,
    FatArrow,
    Eq,
    EqEq,
    BangEq,
    Lt,
    Le,
    Gt,
    Ge,
    Plus,
    Minus,
    Star,
    Slash,
    Percent,
    AndAnd,
    OrOr,
    Bang,
    Eof,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Token {
    pub kind: TokKind,
    pub span: Span,
}

struct Lexer<'a> {
    bytes: &'a [u8],
    pos: usize,
    line: usize,
    col: usize,
}

impl<'a> Lexer<'a> {
    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn peek2(&self) -> Option<u8> {
        self.bytes.get(self.pos + 1).copied()
    }

    fn bump(&mut self) -> Option<u8> {
        let b = self.peek()?;
        self.pos += 1;
        if b == b'\n' {
            self.line += 1;
            self.col = 1;
        } else {
            self.col += 1;
        }
        Some(b)
    }

    fn span(&self) -> Span {
        Span {
            line: self.line,
            col: self.col,
        }
    }

    fn skip_ws(&mut self) {
        while let Some(b) = self.peek() {
            if matches!(b, b' ' | b'\t' | b'\r' | b'\n') {
                self.bump();
            } else {
                break;
            }
        }
    }

    fn lex_quoted(&mut self, start_span: Span) -> Result<String, MirageError> {
        self.bump();
        let mut out = String::new();
        while let Some(b) = self.bump() {
            if b == b'"' {
                return Ok(out);
            }
            if b == b'\\' {
                let esc = self.bump().ok_or_else(|| {
                    MirageError::new("P001_LEX", "Unterminated escape")
                        .with_span(start_span.line, start_span.col)
                })?;
                match esc {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    _ => {
                        return Err(MirageError::new("P001_LEX", "Unsupported string escape")
                            .with_span(self.line, self.col));
                    }
                }
            } else {
                let idx = self.pos - 1;
                let rest = &self.bytes[idx..];
                let ch = std::str::from_utf8(rest)
                    .ok()
                    .and_then(|s| s.chars().next())
                    .ok_or_else(|| {
                        MirageError::new("P001_LEX", "Invalid UTF-8 in string")
                            .with_span(self.line, self.col)
                    })?;
                let extra = ch.len_utf8() - 1;
                for _ in 0..extra {
                    self.bump();
                }
                out.push(ch);
            }
        }
        Err(MirageError::new("P001_LEX", "Unterminated string literal")
            .with_span(start_span.line, start_span.col))
    }

    fn lex_ident_raw(&mut self) -> String {
        let start = self.pos;
        while let Some(b) = self.peek() {
            if b.is_ascii_alphanumeric() || b == b'_' {
                self.bump();
            } else {
                break;
            }
        }
        std::str::from_utf8(&self.bytes[start..self.pos])
            .expect("ascii ident")
            .to_string()
    }

    fn lex_int(&mut self, sp: Span) -> Result<Token, MirageError> {
        let start = self.pos;
        while let Some(b) = self.peek() {
            if b.is_ascii_digit() {
                self.bump();
            } else {
                break;
            }
        }
        let raw = std::str::from_utf8(&self.bytes[start..self.pos]).expect("ascii int");
        let val = raw
            .parse::<u64>()
            .ok()
            .filter(|v| *v <= 9_223_372_036_854_775_808_u64)
            .ok_or_else(|| {
                MirageError::new("P002_INT_OVERFLOW", "Integer literal exceeds i64")
                    .with_span(sp.line, sp.col)
            })?;
        Ok(Token {
            kind: TokKind::Int(val),
            span: sp,
        })
    }

    fn lex_two_char_punct(&mut self, b: u8) -> Option<TokKind> {
        let kind = match (b, self.peek()) {
            (b':', Some(b':')) => TokKind::ColonColon,
            (b'.', Some(b'.')) => {
                self.bump();
                return Some(if self.peek() == Some(b'=') {
                    self.bump();
                    TokKind::DotDotEq
                } else {
                    TokKind::DotDot
                });
            }
            (b'-', Some(b'>')) => TokKind::Arrow,
            (b'=', Some(b'>')) => TokKind::FatArrow,
            (b'=', Some(b'=')) => TokKind::EqEq,
            (b'!', Some(b'=')) => TokKind::BangEq,
            (b'<', Some(b'=')) => TokKind::Le,
            (b'>', Some(b'=')) => TokKind::Ge,
            (b'&', Some(b'&')) => TokKind::AndAnd,
            (b'|', Some(b'|')) => TokKind::OrOr,
            _ => return None,
        };
        self.bump();
        Some(kind)
    }

    fn lex_punct(&mut self, sp: Span) -> Result<Token, MirageError> {
        let b = self.bump().expect("punct present");
        if let Some(kind) = self.lex_two_char_punct(b) {
            return Ok(Token { kind, span: sp });
        }
        let kind = match b {
            b'{' => TokKind::LBrace,
            b'}' => TokKind::RBrace,
            b'(' => TokKind::LParen,
            b')' => TokKind::RParen,
            b'[' => TokKind::LBracket,
            b']' => TokKind::RBracket,
            b',' => TokKind::Comma,
            b':' => TokKind::Colon,
            b';' => TokKind::Semi,
            b'.' => TokKind::Dot,
            b'=' => TokKind::Eq,
            b'<' => TokKind::Lt,
            b'>' => TokKind::Gt,
            b'+' => TokKind::Plus,
            b'-' => TokKind::Minus,
            b'*' => TokKind::Star,
            b'/' => TokKind::Slash,
            b'%' => TokKind::Percent,
            b'!' => TokKind::Bang,
            _ => {
                return Err(MirageError::new(
                    "P001_LEX",
                    format!("Unexpected character '{}'", b as char),
                )
                .with_span(sp.line, sp.col));
            }
        };
        Ok(Token { kind, span: sp })
    }

    fn next_token(&mut self) -> Result<Token, MirageError> {
        self.skip_ws();
        let sp = self.span();
        let Some(b) = self.peek() else {
            return Ok(Token {
                kind: TokKind::Eof,
                span: sp,
            });
        };
        if b == b'b' && self.peek2() == Some(b'"') {
            self.bump();
            let s = self.lex_quoted(sp)?;
            return Ok(Token {
                kind: TokKind::Bytes(s.into_bytes()),
                span: sp,
            });
        }
        if b == b'"' {
            let s = self.lex_quoted(sp)?;
            return Ok(Token {
                kind: TokKind::Str(s),
                span: sp,
            });
        }
        if b == b'?' {
            self.bump();
            let name = self.lex_ident_raw();
            if name.is_empty() {
                return Err(MirageError::new("P001_LEX", "Expected hole name after '?'")
                    .with_span(sp.line, sp.col));
            }
            return Ok(Token {
                kind: TokKind::Hole(name),
                span: sp,
            });
        }
        if b.is_ascii_digit() {
            return self.lex_int(sp);
        }
        if b.is_ascii_alphabetic() || b == b'_' {
            let w = self.lex_ident_raw();
            let kind = keyword_or_ident(w);
            return Ok(Token { kind, span: sp });
        }
        self.lex_punct(sp)
    }
}

fn keyword_or_ident(w: String) -> TokKind {
    match w.as_str() {
        "record" => TokKind::KwRecord,
        "enum" => TokKind::KwEnum,
        "brick" => TokKind::KwBrick,
        "let" => TokKind::KwLet,
        "guard" => TokKind::KwGuard,
        "if" => TokKind::KwIf,
        "else" => TokKind::KwElse,
        "match" => TokKind::KwMatch,
        "for" => TokKind::KwFor,
        "in" => TokKind::KwIn,
        "with" => TokKind::KwWith,
        "max" => TokKind::KwMax,
        "true" => TokKind::KwTrue,
        "false" => TokKind::KwFalse,
        "Ok" => TokKind::KwOk,
        "Err" => TokKind::KwErr,
        "Some" => TokKind::KwSome,
        "None" => TokKind::KwNone,
        "requires" => TokKind::KwRequires,
        "ensures" => TokKind::KwEnsures,
        "spend_limit" => TokKind::KwSpendLimit,
        _ => TokKind::Ident(w),
    }
}

pub fn tokenize(src: &str) -> Result<Vec<Token>, MirageError> {
    if src.len() > SOURCE_BYTES_MAX {
        return Err(MirageError::new(
            "P004_BOUND_EXCEEDED",
            "Source exceeds SOURCE_BYTES_MAX",
        ));
    }
    let mut lex = Lexer {
        bytes: src.as_bytes(),
        pos: 0,
        line: 1,
        col: 1,
    };
    let mut out = Vec::new();
    loop {
        if out.len() >= TOKENS_MAX {
            return Err(MirageError::new(
                "P004_BOUND_EXCEEDED",
                "Token count exceeds TOKENS_MAX",
            ));
        }
        let tok = lex.next_token()?;
        let is_eof = tok.kind == TokKind::Eof;
        out.push(tok);
        if is_eof {
            break;
        }
    }
    assert!(!out.is_empty());
    Ok(out)
}
