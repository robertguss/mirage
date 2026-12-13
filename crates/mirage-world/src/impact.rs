use crate::fuzz::{TraceStep, step_matches_assertion};
use crate::obligation::ObligationReport;
use mirage_core::bounds::{
    IMPACT_CONSUMERS_MAX, IMPACT_PROBE_TIMEOUT_MS_DEFAULT, IMPACT_PROBE_TIMEOUT_MS_MAX,
    IMPACT_RESPONSE_BYTES_MAX,
};
use mirage_core::error::MirageError;
use mirage_core::fs_lock::atomic_write_json;
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::sha256_hex;
use std::collections::BTreeMap;
use std::fs;
use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};

#[derive(Debug, Clone)]
pub struct WatchedFile {
    pub path: String,
    pub sha256: Option<String>,
}

impl WatchedFile {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("path", JsonVal::Str(self.path.clone())),
            (
                "sha256",
                self.sha256
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        if let Some(p) = jv.as_str() {
            return Ok(Self {
                path: p.to_string(),
                sha256: None,
            });
        }
        let path = jv
            .get("path")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| MirageError::new("W018_IMPACT", "Watched file requires 'path'"))?
            .to_string();
        let sha256 = jv
            .get("sha256")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .map(String::from);
        Ok(Self { path, sha256 })
    }
}

#[derive(Debug, Clone)]
pub enum ProbeSpec {
    Http {
        method: String,
        url: String,
        body: Option<String>,
        headers: BTreeMap<String, String>,
        timeout_ms: u64,
    },
    Command {
        argv: Vec<String>,
        cwd: Option<String>,
        timeout_ms: u64,
    },
}

impl ProbeSpec {
    pub fn to_json(&self) -> JsonVal {
        match self {
            Self::Http {
                method,
                url,
                body,
                headers,
                timeout_ms,
            } => {
                let mut hmap = BTreeMap::new();
                for (k, v) in headers {
                    hmap.insert(k.clone(), JsonVal::Str(v.clone()));
                }
                JsonVal::obj(vec![
                    ("kind", JsonVal::Str("http".to_string())),
                    ("method", JsonVal::Str(method.clone())),
                    ("url", JsonVal::Str(url.clone())),
                    (
                        "body",
                        body.clone().map(JsonVal::Str).unwrap_or(JsonVal::Null),
                    ),
                    ("headers", JsonVal::Obj(hmap)),
                    ("timeout_ms", JsonVal::Int(*timeout_ms as i64)),
                ])
            }
            Self::Command {
                argv,
                cwd,
                timeout_ms,
            } => JsonVal::obj(vec![
                ("kind", JsonVal::Str("command".to_string())),
                (
                    "argv",
                    JsonVal::Arr(argv.iter().cloned().map(JsonVal::Str).collect()),
                ),
                (
                    "cwd",
                    cwd.clone().map(JsonVal::Str).unwrap_or(JsonVal::Null),
                ),
                ("timeout_ms", JsonVal::Int(*timeout_ms as i64)),
            ]),
        }
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W018_IMPACT", msg);
        let kind = jv
            .get("kind")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| err("Probe requires 'kind'"))?;
        let timeout_ms = jv
            .get("timeout_ms")
            .and_then(JsonVal::as_i64)
            .and_then(|n| u64::try_from(n).ok())
            .unwrap_or(IMPACT_PROBE_TIMEOUT_MS_DEFAULT)
            .clamp(100, IMPACT_PROBE_TIMEOUT_MS_MAX);
        match kind {
            "http" => {
                let method = jv
                    .get("method")
                    .and_then(JsonVal::as_str)
                    .unwrap_or("GET")
                    .to_ascii_uppercase();
                let url = jv
                    .get("url")
                    .and_then(JsonVal::as_str)
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| err("HTTP probe requires 'url'"))?
                    .to_string();
                let body = jv.get("body").and_then(JsonVal::as_str).map(String::from);
                let mut headers = BTreeMap::new();
                if let Some(obj) = jv.get("headers").and_then(JsonVal::as_obj) {
                    for (k, v) in obj {
                        if let Some(s) = v.as_str() {
                            headers.insert(k.clone(), s.to_string());
                        }
                    }
                }
                Ok(Self::Http {
                    method,
                    url,
                    body,
                    headers,
                    timeout_ms,
                })
            }
            "command" => {
                let raw = jv
                    .get("argv")
                    .and_then(JsonVal::as_arr)
                    .filter(|a| !a.is_empty())
                    .ok_or_else(|| err("Command probe requires non-empty 'argv'"))?;
                let mut argv = Vec::with_capacity(raw.len());
                for item in raw {
                    let s = item
                        .as_str()
                        .ok_or_else(|| err("Command probe 'argv' elements must be strings"))?;
                    argv.push(s.to_string());
                }
                let cwd = jv.get("cwd").and_then(JsonVal::as_str).map(String::from);
                Ok(Self::Command {
                    argv,
                    cwd,
                    timeout_ms,
                })
            }
            _ => Err(MirageError::new(
                "W018_IMPACT",
                format!("Unknown probe kind '{kind}'"),
            )),
        }
    }
}

#[derive(Debug, Clone)]
pub struct ConsumerSpec {
    pub id: String,
    pub file: String,
    pub audience: String,
    pub probe: ProbeSpec,
    pub expect: JsonVal,
}

impl ConsumerSpec {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("id", JsonVal::Str(self.id.clone())),
            ("file", JsonVal::Str(self.file.clone())),
            ("audience", JsonVal::Str(self.audience.clone())),
            ("probe", self.probe.to_json()),
            ("expect", self.expect.clone()),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W018_IMPACT", msg);
        let id = jv
            .get("id")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("Consumer requires 'id'"))?
            .to_string();
        let file = jv
            .get("file")
            .and_then(JsonVal::as_str)
            .unwrap_or("")
            .to_string();
        let audience = jv
            .get("audience")
            .and_then(JsonVal::as_str)
            .unwrap_or("unspecified")
            .to_string();
        let probe = ProbeSpec::from_json(
            jv.get("probe")
                .ok_or_else(|| err("Consumer missing 'probe'"))?,
        )?;
        let expect = jv
            .get("expect")
            .cloned()
            .ok_or_else(|| err("Consumer missing 'expect'"))?;
        Ok(Self {
            id,
            file,
            audience,
            probe,
            expect,
        })
    }
}

#[derive(Debug, Clone)]
pub struct ImpactManifest {
    pub capability: String,
    pub slot: String,
    pub proposal: String,
    pub watched_files: Vec<WatchedFile>,
    pub consumers: Vec<ConsumerSpec>,
}

impl ImpactManifest {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("capability", JsonVal::Str(self.capability.clone())),
            ("slot", JsonVal::Str(self.slot.clone())),
            ("proposal", JsonVal::Str(self.proposal.clone())),
            (
                "watched_files",
                JsonVal::Arr(
                    self.watched_files
                        .iter()
                        .map(WatchedFile::to_json)
                        .collect(),
                ),
            ),
            (
                "consumers",
                JsonVal::Arr(self.consumers.iter().map(ConsumerSpec::to_json).collect()),
            ),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W018_IMPACT", msg);
        let capability = jv
            .get("capability")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("Impact manifest requires 'capability'"))?
            .to_string();
        let slot = jv
            .get("slot")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("Impact manifest requires 'slot'"))?
            .to_string();
        let proposal = jv
            .get("proposal")
            .and_then(JsonVal::as_str)
            .unwrap_or("")
            .to_string();
        let mut watched_files = Vec::new();
        if let Some(arr) = jv.get("watched_files").and_then(JsonVal::as_arr) {
            for item in arr {
                watched_files.push(WatchedFile::from_json(item)?);
            }
        }
        let raw_consumers = jv
            .get("consumers")
            .and_then(JsonVal::as_arr)
            .ok_or_else(|| err("Impact manifest requires 'consumers' array"))?;
        if raw_consumers.len() > IMPACT_CONSUMERS_MAX {
            return Err(MirageError::new(
                "W018_IMPACT",
                format!("Consumer count exceeds IMPACT_CONSUMERS_MAX ({IMPACT_CONSUMERS_MAX})"),
            ));
        }
        let mut consumers = Vec::with_capacity(raw_consumers.len());
        for item in raw_consumers {
            consumers.push(ConsumerSpec::from_json(item)?);
        }
        Ok(Self {
            capability,
            slot,
            proposal,
            watched_files,
            consumers,
        })
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ConsumerStatus {
    Pass,
    Fail,
    Unknown,
}

impl ConsumerStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Pass => "pass",
            Self::Fail => "fail",
            Self::Unknown => "unknown",
        }
    }
}

#[derive(Debug, Clone)]
pub struct StaleFile {
    pub path: String,
    pub expected_sha256: Option<String>,
    pub actual_sha256: Option<String>,
    pub reason: String,
}

impl StaleFile {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("path", JsonVal::Str(self.path.clone())),
            (
                "expected_sha256",
                self.expected_sha256
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            (
                "actual_sha256",
                self.actual_sha256
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            ("reason", JsonVal::Str(self.reason.clone())),
        ])
    }
}

#[derive(Debug, Clone)]
pub struct ConsumerResult {
    pub id: String,
    pub file: String,
    pub audience: String,
    pub status: ConsumerStatus,
    pub detail: String,
    pub observed: JsonVal,
}

impl ConsumerResult {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("id", JsonVal::Str(self.id.clone())),
            ("file", JsonVal::Str(self.file.clone())),
            ("audience", JsonVal::Str(self.audience.clone())),
            ("status", JsonVal::Str(self.status.as_str().to_string())),
            ("detail", JsonVal::Str(self.detail.clone())),
            ("observed", self.observed.clone()),
        ])
    }
}

#[derive(Debug, Clone)]
pub struct ImpactReport {
    pub capability: String,
    pub slot: String,
    pub proposal: String,
    pub ship_ready: bool,
    pub owner_locked: bool,
    pub pending_owner_approval: bool,
    pub summary: String,
    pub z3_checked: bool,
    pub z3_ok: bool,
    pub z3: JsonVal,
    pub obligations: ObligationReport,
    pub stale_files: Vec<StaleFile>,
    pub consumers: Vec<ConsumerResult>,
}

impl ImpactReport {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(self.ship_ready)),
            ("ship_ready", JsonVal::Bool(self.ship_ready)),
            ("owner_locked", JsonVal::Bool(self.owner_locked)),
            (
                "pending_owner_approval",
                JsonVal::Bool(self.pending_owner_approval),
            ),
            ("capability", JsonVal::Str(self.capability.clone())),
            ("slot", JsonVal::Str(self.slot.clone())),
            ("proposal", JsonVal::Str(self.proposal.clone())),
            ("summary", JsonVal::Str(self.summary.clone())),
            ("z3_checked", JsonVal::Bool(self.z3_checked)),
            ("z3_ok", JsonVal::Bool(self.z3_ok)),
            ("z3", self.z3.clone()),
            ("obligations", self.obligations.to_json()),
            (
                "stale_files",
                JsonVal::Arr(self.stale_files.iter().map(StaleFile::to_json).collect()),
            ),
            (
                "consumers",
                JsonVal::Arr(self.consumers.iter().map(ConsumerResult::to_json).collect()),
            ),
        ])
    }
}

pub fn resolve_base_dir(world_dir: &Path, manifest_path: &Path) -> PathBuf {
    let mirage_dir = world_dir.join(".mirage");
    if manifest_path.parent() == Some(mirage_dir.as_path()) {
        world_dir.to_path_buf()
    } else {
        manifest_path
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_else(|| world_dir.to_path_buf())
    }
}

fn resolve_file_path(base_dir: &Path, rel_or_abs: &str) -> PathBuf {
    let p = Path::new(rel_or_abs);
    if p.is_absolute() {
        p.to_path_buf()
    } else {
        base_dir.join(p)
    }
}

pub fn check_or_record_watched_files(
    manifest: &mut ImpactManifest,
    manifest_path: &Path,
    base_dir: &Path,
    record_hashes: bool,
) -> Result<Vec<StaleFile>, MirageError> {
    let mut stale = Vec::new();
    for wf in &mut manifest.watched_files {
        let full = resolve_file_path(base_dir, &wf.path);
        match fs::read(&full) {
            Ok(bytes) => {
                let actual = sha256_hex(&bytes);
                if record_hashes {
                    wf.sha256 = Some(actual);
                } else if wf.sha256.as_deref() != Some(actual.as_str()) {
                    stale.push(StaleFile {
                        path: wf.path.clone(),
                        expected_sha256: wf.sha256.clone(),
                        actual_sha256: Some(actual),
                        reason: if wf.sha256.is_none() {
                            "missing_expected_hash".to_string()
                        } else {
                            "hash_mismatch".to_string()
                        },
                    });
                }
            }
            Err(e) => {
                if record_hashes {
                    return Err(MirageError::new(
                        "W018_IMPACT",
                        format!("Failed reading watched file '{}': {e}", wf.path),
                    ));
                }
                stale.push(StaleFile {
                    path: wf.path.clone(),
                    expected_sha256: wf.sha256.clone(),
                    actual_sha256: None,
                    reason: format!("unreadable: {e}"),
                });
            }
        }
    }
    if record_hashes {
        atomic_write_json(manifest_path, &manifest.to_json())?;
    }
    Ok(stale)
}

fn parse_http_url(url: &str) -> Result<(String, u16, String), String> {
    let rest = url.strip_prefix("http://").ok_or_else(|| {
        "Built-in HTTP probe only supports http:// URLs; use command probe for https".to_string()
    })?;
    let (host_port, path) = match rest.split_once('/') {
        Some((hp, tail)) => (hp, format!("/{tail}")),
        None => (rest, "/".to_string()),
    };
    if host_port.is_empty() {
        return Err("Empty HTTP host".to_string());
    }
    let (host, port) = match host_port.rsplit_once(':') {
        Some((h, p)) => (
            h.to_string(),
            p.parse::<u16>()
                .map_err(|_| "Invalid HTTP port".to_string())?,
        ),
        None => (host_port.to_string(), 80),
    };
    Ok((host, port, path))
}

fn decode_chunked_body(raw: &str) -> String {
    let mut out = String::new();
    let mut rest = raw;
    while let Some((size_line, tail)) = rest.split_once("\r\n") {
        let hex_part = size_line.split(';').next().unwrap_or("").trim();
        let Ok(len) = usize::from_str_radix(hex_part, 16) else {
            return raw.to_string();
        };
        if len == 0 {
            break;
        }
        if tail.len() < len {
            out.push_str(tail);
            break;
        }
        out.push_str(&tail[..len]);
        rest = tail[len..].strip_prefix("\r\n").unwrap_or(&tail[len..]);
    }
    out
}

fn parse_http_response(raw: &[u8]) -> Result<JsonVal, String> {
    let text = String::from_utf8_lossy(raw);
    let (head, body_raw) = text
        .split_once("\r\n\r\n")
        .or_else(|| text.split_once("\n\n"))
        .ok_or_else(|| "Malformed HTTP response".to_string())?;
    let status_line = head
        .lines()
        .next()
        .ok_or_else(|| "Missing HTTP status line".to_string())?;
    let code = status_line
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse::<i64>().ok())
        .ok_or_else(|| "Invalid HTTP status code".to_string())?;
    let chunked = head.lines().skip(1).any(|l| {
        l.to_ascii_lowercase().starts_with("transfer-encoding:")
            && l.to_ascii_lowercase().contains("chunked")
    });
    let body = if chunked {
        decode_chunked_body(body_raw)
    } else {
        body_raw.to_string()
    };
    Ok(JsonVal::obj(vec![
        ("http_status", JsonVal::Int(code)),
        ("body", JsonVal::Str(body)),
    ]))
}

fn run_http_probe(
    method: &str,
    url: &str,
    body: Option<&str>,
    headers: &BTreeMap<String, String>,
    timeout_ms: u64,
) -> Result<JsonVal, String> {
    let (host, port, path) = parse_http_url(url)?;
    let addr = format!("{host}:{port}")
        .to_socket_addrs()
        .map_err(|e| format!("DNS resolution failed: {e}"))?
        .next()
        .ok_or_else(|| "No socket address resolved".to_string())?;
    let timeout = Duration::from_millis(timeout_ms);
    let mut stream =
        TcpStream::connect_timeout(&addr, timeout).map_err(|e| format!("Connect failed: {e}"))?;
    stream
        .set_read_timeout(Some(timeout))
        .map_err(|e| format!("Set read timeout failed: {e}"))?;
    stream
        .set_write_timeout(Some(timeout))
        .map_err(|e| format!("Set write timeout failed: {e}"))?;
    let payload = body.unwrap_or("");
    let mut req = format!(
        "{method} {path} HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\nContent-Length: {}\r\n",
        payload.len()
    );
    for (k, v) in headers {
        req.push_str(&format!("{k}: {v}\r\n"));
    }
    req.push_str("\r\n");
    req.push_str(payload);
    stream
        .write_all(req.as_bytes())
        .map_err(|e| format!("HTTP write failed: {e}"))?;
    let mut buf = Vec::new();
    stream
        .take((IMPACT_RESPONSE_BYTES_MAX + 1) as u64)
        .read_to_end(&mut buf)
        .map_err(|e| format!("HTTP read failed: {e}"))?;
    if buf.len() > IMPACT_RESPONSE_BYTES_MAX {
        return Err(format!(
            "HTTP response exceeds IMPACT_RESPONSE_BYTES_MAX ({IMPACT_RESPONSE_BYTES_MAX})"
        ));
    }
    parse_http_response(&buf)
}

fn spawn_capped_reader<R: Read + Send + 'static>(pipe: Option<R>) -> thread::JoinHandle<Vec<u8>> {
    thread::spawn(move || {
        let mut out = Vec::new();
        if let Some(r) = pipe {
            let _ = r
                .take(IMPACT_RESPONSE_BYTES_MAX as u64)
                .read_to_end(&mut out);
        }
        out
    })
}

fn run_command_probe(
    argv: &[String],
    cwd: Option<&str>,
    base_dir: &Path,
    timeout_ms: u64,
) -> Result<JsonVal, String> {
    let mut cmd = Command::new(&argv[0]);
    cmd.args(&argv[1..])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(dir) = cwd {
        cmd.current_dir(resolve_file_path(base_dir, dir));
    } else {
        cmd.current_dir(base_dir);
    }
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("Spawn '{}' failed: {e}", argv[0]))?;
    let out_handle = spawn_capped_reader(child.stdout.take());
    let err_handle = spawn_capped_reader(child.stderr.take());
    let deadline = Instant::now() + Duration::from_millis(timeout_ms);
    let status = loop {
        match child.try_wait() {
            Ok(Some(st)) => break st,
            Ok(None) => {
                if Instant::now() >= deadline {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(format!("Command timed out after {timeout_ms}ms"));
                }
                thread::sleep(Duration::from_millis(10));
            }
            Err(e) => return Err(format!("Wait failed: {e}")),
        }
    };
    let stdout = String::from_utf8_lossy(&out_handle.join().unwrap_or_default()).to_string();
    let stderr = String::from_utf8_lossy(&err_handle.join().unwrap_or_default()).to_string();
    if !status.success() {
        let code = status.code().unwrap_or(-1);
        let preview: String = stderr.trim().chars().take(200).collect();
        return Err(format!("Command exited with code {code}: {preview}"));
    }
    let trimmed = stdout.trim();
    if let Ok(parsed) = parse_json(trimmed) {
        return Ok(parsed);
    }
    Ok(JsonVal::obj(vec![
        ("exit_code", JsonVal::Int(0)),
        ("stdout", JsonVal::Str(stdout)),
        ("stderr", JsonVal::Str(stderr)),
    ]))
}

fn evaluate_consumer(consumer: &ConsumerSpec, base_dir: &Path) -> ConsumerResult {
    let raw = match &consumer.probe {
        ProbeSpec::Http {
            method,
            url,
            body,
            headers,
            timeout_ms,
        } => run_http_probe(method, url, body.as_deref(), headers, *timeout_ms),
        ProbeSpec::Command {
            argv,
            cwd,
            timeout_ms,
        } => run_command_probe(argv, cwd.as_deref(), base_dir, *timeout_ms),
    };
    match raw {
        Err(msg) => ConsumerResult {
            id: consumer.id.clone(),
            file: consumer.file.clone(),
            audience: consumer.audience.clone(),
            status: ConsumerStatus::Unknown,
            detail: msg,
            observed: JsonVal::Null,
        },
        Ok(observed) => {
            let step = TraceStep {
                step: 0,
                box_id: consumer.id.clone(),
                input: JsonVal::Null,
                output: observed.clone(),
            };
            let matched = step_matches_assertion(&step, &consumer.expect);
            ConsumerResult {
                id: consumer.id.clone(),
                file: consumer.file.clone(),
                audience: consumer.audience.clone(),
                status: if matched {
                    ConsumerStatus::Pass
                } else {
                    ConsumerStatus::Fail
                },
                detail: if matched {
                    "expectation satisfied".to_string()
                } else {
                    "consumer output violates proposal expectation".to_string()
                },
                observed,
            }
        }
    }
}

fn format_summary(
    z3_checked: bool,
    z3_ok: bool,
    obligations: &ObligationReport,
    pending_owner_approval: bool,
    stale: &[StaleFile],
    consumers: &[ConsumerResult],
) -> String {
    let z3_part = if !z3_checked {
        "Z3 skipped"
    } else if z3_ok {
        "Z3 green"
    } else {
        "Z3 failed"
    };
    let ob_part = if obligations.ok {
        "obligations green".to_string()
    } else {
        format!(
            "{} authorized obligations failed",
            obligations.authorized_failed
        )
    };
    let owner_part = if pending_owner_approval {
        format!(
            ", {} provisional obligations awaiting owner approval",
            obligations.provisional_count
        )
    } else {
        String::new()
    };
    let stale_part = if stale.is_empty() {
        String::new()
    } else {
        format!(", {} watched files stale", stale.len())
    };
    let failed = consumers
        .iter()
        .filter(|c| c.status == ConsumerStatus::Fail)
        .count();
    let unknown = consumers
        .iter()
        .filter(|c| c.status == ConsumerStatus::Unknown)
        .count();
    let passed = consumers
        .iter()
        .filter(|c| c.status == ConsumerStatus::Pass)
        .count();
    let consumer_part = if failed > 0 && unknown > 0 {
        format!(", {failed} downstream consumers violate proposal, {unknown} unknown")
    } else if failed == 1 {
        ", 1 downstream consumer violates proposal".to_string()
    } else if failed > 1 {
        format!(", {failed} downstream consumers violate proposal")
    } else if unknown > 0 {
        format!(", {unknown} downstream consumer probes unknown")
    } else {
        format!(", {passed}/{} consumers pass", consumers.len())
    };
    format!("{z3_part}, {ob_part}{owner_part}{stale_part}{consumer_part}")
}

#[derive(Debug, Clone)]
pub struct Z3CheckOutcome {
    pub checked: bool,
    pub ok: bool,
    pub report: JsonVal,
}

pub fn evaluate_impact_manifest(
    manifest: &mut ImpactManifest,
    manifest_path: &Path,
    world_dir: &Path,
    record_hashes: bool,
    z3: Z3CheckOutcome,
    obligations: ObligationReport,
    owner_locked: bool,
) -> Result<ImpactReport, MirageError> {
    let base_dir = resolve_base_dir(world_dir, manifest_path);
    let stale_files =
        check_or_record_watched_files(manifest, manifest_path, &base_dir, record_hashes)?;
    let consumers: Vec<ConsumerResult> = manifest
        .consumers
        .iter()
        .map(|c| evaluate_consumer(c, &base_dir))
        .collect();
    let all_consumers_pass = consumers.iter().all(|c| c.status == ConsumerStatus::Pass);
    let pending_owner_approval = owner_locked && obligations.provisional_count > 0;
    let ship_ready = z3.ok
        && obligations.ok
        && !pending_owner_approval
        && stale_files.is_empty()
        && all_consumers_pass;
    let summary = format_summary(
        z3.checked,
        z3.ok,
        &obligations,
        pending_owner_approval,
        &stale_files,
        &consumers,
    );
    Ok(ImpactReport {
        capability: manifest.capability.clone(),
        slot: manifest.slot.clone(),
        proposal: manifest.proposal.clone(),
        ship_ready,
        owner_locked,
        pending_owner_approval,
        summary,
        z3_checked: z3.checked,
        z3_ok: z3.ok,
        z3: z3.report,
        obligations,
        stale_files,
        consumers,
    })
}
