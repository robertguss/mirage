use crate::bounds::{JSON_BYTES_MAX, JSON_DEPTH_MAX};
use crate::error::MirageError;
use std::collections::BTreeMap;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum JsonVal {
    Null,
    Bool(bool),
    Int(i64),
    Str(String),
    Arr(Vec<JsonVal>),
    Obj(BTreeMap<String, JsonVal>),
}

impl JsonVal {
    pub fn obj(entries: Vec<(&str, JsonVal)>) -> Self {
        let mut m = BTreeMap::new();
        for (k, v) in entries {
            m.insert(k.to_string(), v);
        }
        Self::Obj(m)
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            Self::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            Self::Int(n) => Some(*n),
            _ => None,
        }
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Self::Bool(b) => Some(*b),
            _ => None,
        }
    }

    pub fn as_arr(&self) -> Option<&[JsonVal]> {
        match self {
            Self::Arr(a) => Some(a.as_slice()),
            _ => None,
        }
    }

    pub fn as_obj(&self) -> Option<&BTreeMap<String, JsonVal>> {
        match self {
            Self::Obj(m) => Some(m),
            _ => None,
        }
    }

    pub fn get(&self, key: &str) -> Option<&JsonVal> {
        self.as_obj().and_then(|m| m.get(key))
    }

    pub fn to_compact_string(&self) -> String {
        let mut out = String::new();
        encode_json(self, &mut out, None, 0);
        out
    }

    pub fn to_pretty_string(&self) -> String {
        let mut out = String::new();
        encode_json(self, &mut out, Some(2), 0);
        out
    }
}

fn push_escaped_str(s: &str, out: &mut String) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                out.push_str(&format!("\\u{:04x}", c as u32));
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

fn push_indent(out: &mut String, indent: Option<usize>, depth: usize) {
    if let Some(step) = indent {
        out.push('\n');
        for _ in 0..(step * depth) {
            out.push(' ');
        }
    }
}

fn encode_json(val: &JsonVal, out: &mut String, indent: Option<usize>, depth: usize) {
    assert!(depth <= JSON_DEPTH_MAX);
    match val {
        JsonVal::Null => out.push_str("null"),
        JsonVal::Bool(true) => out.push_str("true"),
        JsonVal::Bool(false) => out.push_str("false"),
        JsonVal::Int(n) => out.push_str(&n.to_string()),
        JsonVal::Str(s) => push_escaped_str(s, out),
        JsonVal::Arr(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                push_indent(out, indent, depth + 1);
                encode_json(item, out, indent, depth + 1);
            }
            if !items.is_empty() {
                push_indent(out, indent, depth);
            }
            out.push(']');
        }
        JsonVal::Obj(map) => {
            out.push('{');
            for (i, (k, v)) in map.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                push_indent(out, indent, depth + 1);
                push_escaped_str(k, out);
                out.push(':');
                if indent.is_some() {
                    out.push(' ');
                }
                encode_json(v, out, indent, depth + 1);
            }
            if !map.is_empty() {
                push_indent(out, indent, depth);
            }
            out.push('}');
        }
    }
}

struct JsonParser<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> JsonParser<'a> {
    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() {
            match self.bytes[self.pos] {
                b' ' | b'\t' | b'\r' | b'\n' => self.pos += 1,
                _ => break,
            }
        }
    }

    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn consume_literal(&mut self, lit: &[u8]) -> Result<(), MirageError> {
        if self.bytes[self.pos..].starts_with(lit) {
            self.pos += lit.len();
            Ok(())
        } else {
            Err(MirageError::new("J001_JSON_PARSE", "Invalid JSON literal"))
        }
    }

    fn parse_str(&mut self) -> Result<String, MirageError> {
        if self.peek() != Some(b'"') {
            return Err(MirageError::new("J001_JSON_PARSE", "Expected string quote"));
        }
        self.pos += 1;
        let mut out = String::new();
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            self.pos += 1;
            if b == b'"' {
                return Ok(out);
            }
            if b == b'\\' {
                if self.pos >= self.bytes.len() {
                    return Err(MirageError::new(
                        "J001_JSON_PARSE",
                        "Truncated string escape",
                    ));
                }
                let esc = self.bytes[self.pos];
                self.pos += 1;
                match esc {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'/' => out.push('/'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    b'u' => {
                        if self.pos + 4 > self.bytes.len() {
                            return Err(MirageError::new(
                                "J001_JSON_PARSE",
                                "Truncated \\u escape",
                            ));
                        }
                        let hex = std::str::from_utf8(&self.bytes[self.pos..self.pos + 4])
                            .map_err(|_| MirageError::new("J001_JSON_PARSE", "Bad \\u UTF-8"))?;
                        let code = u32::from_str_radix(hex, 16)
                            .map_err(|_| MirageError::new("J001_JSON_PARSE", "Bad \\u hex"))?;
                        let ch = char::from_u32(code).ok_or_else(|| {
                            MirageError::new("J001_JSON_PARSE", "Invalid Unicode scalar")
                        })?;
                        out.push(ch);
                        self.pos += 4;
                    }
                    _ => {
                        return Err(MirageError::new(
                            "J001_JSON_PARSE",
                            "Unknown escape character",
                        ));
                    }
                }
            } else {
                let start = self.pos - 1;
                let rest = &self.bytes[start..];
                let ch_str = std::str::from_utf8(rest)
                    .ok()
                    .and_then(|s| s.chars().next())
                    .ok_or_else(|| {
                        MirageError::new("J001_JSON_PARSE", "Invalid UTF-8 in JSON string")
                    })?;
                out.push(ch_str);
                self.pos = start + ch_str.len_utf8();
            }
        }
        Err(MirageError::new(
            "J001_JSON_PARSE",
            "Unterminated JSON string",
        ))
    }

    fn parse_int(&mut self) -> Result<i64, MirageError> {
        let start = self.pos;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        let digit_start = self.pos;
        while let Some(b) = self.peek() {
            if b.is_ascii_digit() {
                self.pos += 1;
            } else {
                break;
            }
        }
        if self.pos == digit_start {
            return Err(MirageError::new(
                "J001_JSON_PARSE",
                "Expected integer digits",
            ));
        }
        let raw = std::str::from_utf8(&self.bytes[start..self.pos])
            .map_err(|_| MirageError::new("J001_JSON_PARSE", "Invalid number UTF-8"))?;
        raw.parse::<i64>()
            .map_err(|_| MirageError::new("J002_JSON_INT_OVERFLOW", "Integer out of i64 range"))
    }

    fn parse_arr(&mut self, depth: usize) -> Result<JsonVal, MirageError> {
        self.pos += 1;
        self.skip_ws();
        let mut items = Vec::new();
        if self.peek() == Some(b']') {
            self.pos += 1;
            return Ok(JsonVal::Arr(items));
        }
        loop {
            items.push(self.parse_value(depth + 1)?);
            self.skip_ws();
            match self.peek() {
                Some(b',') => {
                    self.pos += 1;
                    self.skip_ws();
                }
                Some(b']') => {
                    self.pos += 1;
                    return Ok(JsonVal::Arr(items));
                }
                _ => {
                    return Err(MirageError::new(
                        "J001_JSON_PARSE",
                        "Expected ',' or ']' in array",
                    ));
                }
            }
        }
    }

    fn parse_obj(&mut self, depth: usize) -> Result<JsonVal, MirageError> {
        self.pos += 1;
        self.skip_ws();
        let mut map = BTreeMap::new();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            return Ok(JsonVal::Obj(map));
        }
        loop {
            let key = self.parse_str()?;
            self.skip_ws();
            if self.peek() != Some(b':') {
                return Err(MirageError::new(
                    "J001_JSON_PARSE",
                    "Expected ':' after object key",
                ));
            }
            self.pos += 1;
            let val = self.parse_value(depth + 1)?;
            map.insert(key, val);
            self.skip_ws();
            match self.peek() {
                Some(b',') => {
                    self.pos += 1;
                    self.skip_ws();
                }
                Some(b'}') => {
                    self.pos += 1;
                    return Ok(JsonVal::Obj(map));
                }
                _ => {
                    return Err(MirageError::new(
                        "J001_JSON_PARSE",
                        "Expected ',' or '}' in object",
                    ));
                }
            }
        }
    }

    fn parse_value(&mut self, depth: usize) -> Result<JsonVal, MirageError> {
        if depth > JSON_DEPTH_MAX {
            return Err(MirageError::new(
                "J003_JSON_DEPTH",
                "JSON nesting depth exceeded",
            ));
        }
        self.skip_ws();
        match self.peek() {
            Some(b'n') => {
                self.consume_literal(b"null")?;
                Ok(JsonVal::Null)
            }
            Some(b't') => {
                self.consume_literal(b"true")?;
                Ok(JsonVal::Bool(true))
            }
            Some(b'f') => {
                self.consume_literal(b"false")?;
                Ok(JsonVal::Bool(false))
            }
            Some(b'"') => Ok(JsonVal::Str(self.parse_str()?)),
            Some(b'[') => self.parse_arr(depth),
            Some(b'{') => self.parse_obj(depth),
            Some(b'-') | Some(b'0'..=b'9') => Ok(JsonVal::Int(self.parse_int()?)),
            _ => Err(MirageError::new("J001_JSON_PARSE", "Unexpected JSON token")),
        }
    }
}

pub fn parse_json(input: &str) -> Result<JsonVal, MirageError> {
    if input.len() > JSON_BYTES_MAX {
        return Err(MirageError::new(
            "J004_JSON_SIZE",
            "JSON payload exceeds max size",
        ));
    }
    let mut parser = JsonParser {
        bytes: input.as_bytes(),
        pos: 0,
    };
    let val = parser.parse_value(0)?;
    parser.skip_ws();
    if parser.pos != parser.bytes.len() {
        return Err(MirageError::new(
            "J001_JSON_PARSE",
            "Trailing tokens after JSON value",
        ));
    }
    Ok(val)
}
