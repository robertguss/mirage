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

pub fn run_z3_smt2(script: &str, timeout_ms: Option<u64>) -> Result<Z3Response, MirageError> {
    assert!(!script.is_empty());
    let limit_ms = timeout_ms.unwrap_or(Z3_TIMEOUT_MS_DEFAULT);
    assert!(limit_ms >= 50 && limit_ms <= 60_000);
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
        stdin
            .write_all(script.as_bytes())
            .map_err(|e| MirageError::new("Z000_Z3_IO", format!("Failed to write SMT2 to z3: {e}")))?;
    }
    let out = child
        .wait_with_output()
        .map_err(|e| MirageError::new("Z000_Z3_WAIT", format!("Failed waiting on z3: {e}")))?;
    let elapsed_ms = t0.elapsed().as_millis() as i64;
    let raw = String::from_utf8_lossy(&out.stdout).to_string();
    let status = parse_z3_status(&raw);
    let model = if status == Z3Status::Sat { parse_z3_model(&raw) } else { BTreeMap::new() };
    Ok(Z3Response { status, model, elapsed_ms, raw })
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

fn parse_z3_model(raw: &str) -> BTreeMap<String, JsonVal> {
    let mut model = BTreeMap::new();
    let lines: Vec<&str> = raw.lines().collect();
    let mut i = 0;
    while i < lines.len() {
        let l = lines[i].trim();
        if let Some(rest) = l.strip_prefix("(define-fun ") {
            let parts: Vec<&str> = rest.split_whitespace().collect();
            if parts.len() >= 3 {
                let name = parts[0].to_string();
                let mut val_line = String::new();
                if i + 1 < lines.len() {
                    val_line = lines[i + 1].trim().trim_end_matches(')').trim().to_string();
                }
                if let Some(jv) = parse_smt_atom(&val_line) {
                    model.insert(name, jv);
                }
            }
        }
        i += 1;
    }
    model
}

fn parse_smt_atom(raw: &str) -> Option<JsonVal> {
    let s = raw.trim();
    if s == "true" {
        return Some(JsonVal::Bool(true));
    }
    if s == "false" {
        return Some(JsonVal::Bool(false));
    }
    if let Ok(n) = s.parse::<i64>() {
        return Some(JsonVal::Int(n));
    }
    if let Some(inner) = s.strip_prefix("(- ").and_then(|x| x.strip_suffix(')')) {
        if let Ok(n) = inner.trim().parse::<i64>() {
            return Some(JsonVal::Int(-n));
        }
    }
    None
}
