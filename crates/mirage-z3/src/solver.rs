use mirage_core::bounds::Z3_TIMEOUT_MS_DEFAULT;
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use std::collections::BTreeMap;
use std::io::Write;
use std::process::{Command, Stdio};
use std::time::Instant;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Z3Status {
    Sat,
    Unsat,
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Z3Response {
    pub status: Z3Status,
    pub model: BTreeMap<String, JsonVal>,
    pub elapsed_ms: i64,
    pub raw: String,
}

#[derive(Debug, Clone)]
enum SExpr {
    Atom(String),
    List(Vec<SExpr>),
}

pub fn run_z3_smt2(script: &str, timeout_ms: Option<u64>) -> Result<Z3Response, MirageError> {
    assert!(!script.is_empty());
    let limit_ms = timeout_ms.unwrap_or(Z3_TIMEOUT_MS_DEFAULT);
    assert!((50..=60_000).contains(&limit_ms));
    let secs = limit_ms.div_ceil(1000).max(1);
    let t0 = Instant::now();
    let mut child = Command::new("z3")
        .arg("-in")
        .arg("-smt2")
        .arg(format!("-T:{secs}"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| MirageError::new("Z000_Z3_EXEC", format!("Failed to spawn z3: {e}")))?;
    if let Some(mut stdin) = child.stdin.take() {
        stdin.write_all(script.as_bytes()).map_err(|e| {
            MirageError::new("Z000_Z3_IO", format!("Failed to write SMT2 to z3: {e}"))
        })?;
    }
    let out = child
        .wait_with_output()
        .map_err(|e| MirageError::new("Z000_Z3_WAIT", format!("Failed waiting on z3: {e}")))?;
    let elapsed_ms = t0.elapsed().as_millis() as i64;
    let raw = String::from_utf8_lossy(&out.stdout).to_string();
    let stderr_str = String::from_utf8_lossy(&out.stderr).to_string();
    check_z3_script_errors(&raw, &stderr_str)?;
    let status = parse_z3_status(&raw);
    let model = if status == Z3Status::Sat {
        parse_z3_model(&raw)
    } else {
        BTreeMap::new()
    };
    Ok(Z3Response {
        status,
        model,
        elapsed_ms,
        raw,
    })
}

fn check_z3_script_errors(stdout: &str, stderr: &str) -> Result<(), MirageError> {
    for src in [stdout, stderr] {
        for line in src.lines() {
            let trimmed = line.trim();
            if trimmed.starts_with("(error ") && !trimmed.contains("model is not available") {
                return Err(MirageError::new(
                    "Z000_Z3_SCRIPT",
                    format!("Z3 script error: {trimmed}"),
                ));
            }
        }
    }
    Ok(())
}

fn parse_z3_status(raw: &str) -> Z3Status {
    for line in raw.lines() {
        let trimmed = line.trim();
        if trimmed == "unsat" {
            return Z3Status::Unsat;
        }
        if trimmed == "sat" {
            return Z3Status::Sat;
        }
        if trimmed == "unknown" || trimmed == "timeout" {
            return Z3Status::Unknown;
        }
    }
    Z3Status::Unknown
}

fn tokenize_sexpr(raw: &str) -> Vec<String> {
    let mut toks = Vec::new();
    let bytes = raw.as_bytes();
    let mut i = 0;
    while i < bytes.len() {
        let b = bytes[i];
        if b.is_ascii_whitespace() {
            i += 1;
            continue;
        }
        if b == b'(' || b == b')' {
            toks.push((b as char).to_string());
            i += 1;
            continue;
        }
        if b == b'"' {
            let start = i;
            i += 1;
            while i < bytes.len() {
                if bytes[i] == b'"' {
                    i += 1;
                    if i < bytes.len() && bytes[i] == b'"' {
                        i += 1;
                    } else {
                        break;
                    }
                } else {
                    i += 1;
                }
            }
            toks.push(raw[start..i].to_string());
            continue;
        }
        let start = i;
        while i < bytes.len()
            && !bytes[i].is_ascii_whitespace()
            && bytes[i] != b'('
            && bytes[i] != b')'
        {
            i += 1;
        }
        toks.push(raw[start..i].to_string());
    }
    toks
}

fn parse_sexpr_node(toks: &[String], pos: &mut usize, depth: usize) -> Option<SExpr> {
    if depth > 64 || *pos >= toks.len() {
        return None;
    }
    let tok = &toks[*pos];
    *pos += 1;
    if tok == "(" {
        let mut items = Vec::new();
        while *pos < toks.len() && toks[*pos] != ")" {
            items.push(parse_sexpr_node(toks, pos, depth + 1)?);
        }
        if *pos < toks.len() && toks[*pos] == ")" {
            *pos += 1;
        }
        Some(SExpr::List(items))
    } else if tok == ")" {
        None
    } else {
        Some(SExpr::Atom(tok.clone()))
    }
}

fn decode_smt_string(mut body: &str) -> Option<String> {
    let mut bytes = Vec::with_capacity(body.len());
    while !body.is_empty() {
        if let Some(rest) = body.strip_prefix(r"\u{") {
            let (hex, tail) = rest.split_once('}')?;
            bytes.push(u8::from_str_radix(hex, 16).ok()?);
            body = tail;
        } else if let Some(rest) = body.strip_prefix("\"\"") {
            bytes.push(b'"');
            body = rest;
        } else {
            let ch = body.chars().next()?;
            bytes.push(u8::try_from(ch).ok()?);
            body = &body[ch.len_utf8()..];
        }
    }
    String::from_utf8(bytes).ok()
}

fn sexpr_to_json(node: &SExpr) -> Option<JsonVal> {
    match node {
        SExpr::Atom(s) if s == "true" => Some(JsonVal::Bool(true)),
        SExpr::Atom(s) if s == "false" => Some(JsonVal::Bool(false)),
        SExpr::Atom(s) if s.len() >= 2 && s.starts_with('"') && s.ends_with('"') => {
            decode_smt_string(&s[1..s.len() - 1]).map(JsonVal::Str)
        }
        SExpr::Atom(s) => s.parse::<i64>().ok().map(JsonVal::Int),
        SExpr::List(items) if items.len() == 2 => {
            if let (SExpr::Atom(op), SExpr::Atom(num)) = (&items[0], &items[1])
                && op == "-"
                && let Ok(u) = num.parse::<u64>()
            {
                if u == 9_223_372_036_854_775_808_u64 {
                    return Some(JsonVal::Int(i64::MIN));
                }
                if let Ok(n) = i64::try_from(u) {
                    return Some(JsonVal::Int(-n));
                }
            }
            None
        }
        _ => None,
    }
}

fn collect_define_funs(node: &SExpr, out: &mut BTreeMap<String, JsonVal>) {
    let SExpr::List(items) = node else {
        return;
    };
    if items.len() >= 5
        && let (SExpr::Atom(head), SExpr::Atom(name), SExpr::List(params)) =
            (&items[0], &items[1], &items[2])
        && head == "define-fun"
        && params.is_empty()
    {
        if let Some(jv) = sexpr_to_json(&items[4]) {
            out.insert(name.clone(), jv);
        }
        return;
    }
    for child in items {
        collect_define_funs(child, out);
    }
}

pub fn parse_z3_model(raw: &str) -> BTreeMap<String, JsonVal> {
    let mut model = BTreeMap::new();
    let toks = tokenize_sexpr(raw);
    let mut pos = 0;
    while pos < toks.len() {
        if toks[pos] == "(" {
            if let Some(tree) = parse_sexpr_node(&toks, &mut pos, 0) {
                collect_define_funs(&tree, &mut model);
            }
        } else {
            pos += 1;
        }
    }
    model
}
