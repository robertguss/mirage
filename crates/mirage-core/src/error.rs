use crate::json::JsonVal;
use std::collections::BTreeMap;
use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Span {
    pub line: usize,
    pub col: usize,
}

impl Span {
    pub fn is_known(self) -> bool {
        self.line >= 1 && self.col >= 1
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MirageError {
    pub code: String,
    pub message: String,
    pub span: Option<Span>,
    pub details: Option<JsonVal>,
}

impl MirageError {
    pub fn new(code: impl Into<String>, message: impl Into<String>) -> Self {
        let code_str = code.into();
        let msg_str = message.into();
        assert!(!code_str.is_empty());
        assert!(!msg_str.is_empty());
        Self {
            code: code_str,
            message: msg_str,
            span: None,
            details: None,
        }
    }

    pub fn with_span(mut self, line: usize, col: usize) -> Self {
        assert!(line >= 1);
        assert!(col >= 1);
        self.span = Some(Span { line, col });
        self
    }

    pub fn with_details(mut self, details: JsonVal) -> Self {
        self.details = Some(details);
        self
    }

    pub fn to_json(&self) -> JsonVal {
        let mut m = BTreeMap::new();
        m.insert("ok".to_string(), JsonVal::Bool(false));
        m.insert("code".to_string(), JsonVal::Str(self.code.clone()));
        m.insert("message".to_string(), JsonVal::Str(self.message.clone()));
        if let Some(sp) = self.span {
            let mut sm = BTreeMap::new();
            sm.insert("line".to_string(), JsonVal::Int(sp.line as i64));
            sm.insert("col".to_string(), JsonVal::Int(sp.col as i64));
            m.insert("span".to_string(), JsonVal::Obj(sm));
        }
        if let Some(det) = &self.details {
            m.insert("details".to_string(), det.clone());
        }
        JsonVal::Obj(m)
    }
}

impl fmt::Display for MirageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self.span {
            Some(sp) => write!(
                f,
                "{} ({}:{}): {}",
                self.code, sp.line, sp.col, self.message
            ),
            None => write!(f, "{}: {}", self.code, self.message),
        }
    }
}

impl std::error::Error for MirageError {}
