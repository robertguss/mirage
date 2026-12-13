use mirage_core::error::MirageError;
use mirage_core::fs_lock::{append_jsonl, now_unix_ms};
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::sha256_hex;
use std::collections::{BTreeMap, VecDeque};
use std::fs;
use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::Path;
use std::time::Duration;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CableRecord {
    pub cable_id: String,
    pub method: String,
    pub path: String,
    pub req_body: String,
    pub status: i64,
    pub resp_body: String,
}

impl CableRecord {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("cable_id", JsonVal::Str(self.cable_id.clone())),
            ("method", JsonVal::Str(self.method.clone())),
            ("path", JsonVal::Str(self.path.clone())),
            ("req_body", JsonVal::Str(self.req_body.clone())),
            ("status", JsonVal::Int(self.status)),
            ("resp_body", JsonVal::Str(self.resp_body.clone())),
            ("ts_ms", JsonVal::Int(now_unix_ms())),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let g = |k: &str| {
            jv.get(k).and_then(|v| v.as_str()).ok_or_else(|| {
                MirageError::new("C001_CABLE_DECODE", format!("Cable missing '{k}'"))
            })
        };
        let status = jv
            .get("status")
            .and_then(|v| v.as_i64())
            .ok_or_else(|| MirageError::new("C001_CABLE_DECODE", "Cable missing 'status'"))?;
        Ok(Self {
            cable_id: g("cable_id")?.to_string(),
            method: g("method")?.to_string(),
            path: g("path")?.to_string(),
            req_body: g("req_body")?.to_string(),
            status,
            resp_body: g("resp_body")?.to_string(),
        })
    }
}

pub fn live_http_record(
    cable_id: &str,
    host_port: &str,
    method: &str,
    path: &str,
    req_body: &str,
    journal_path: &Path,
) -> Result<CableRecord, MirageError> {
    let mut stream = TcpStream::connect(host_port).map_err(|e| {
        MirageError::new(
            "C002_HTTP_CONNECT",
            format!("TCP connect {host_port} failed: {e}"),
        )
    })?;
    let _ = stream.set_read_timeout(Some(Duration::from_secs(5)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(5)));
    let req = format!(
        "{method} {path} HTTP/1.1\r\nHost: {host_port}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{req_body}",
        req_body.len()
    );
    stream
        .write_all(req.as_bytes())
        .map_err(|e| MirageError::new("C003_HTTP_WRITE", format!("HTTP write failed: {e}")))?;
    let mut raw = String::new();
    stream
        .read_to_string(&mut raw)
        .map_err(|e| MirageError::new("C004_HTTP_READ", format!("HTTP read failed: {e}")))?;
    let (head, body) = raw
        .split_once("\r\n\r\n")
        .ok_or_else(|| MirageError::new("C005_HTTP_PARSE", "Malformed HTTP response"))?;
    let status = head
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse::<i64>().ok())
        .ok_or_else(|| MirageError::new("C005_HTTP_PARSE", "Invalid HTTP status line"))?;
    let rec = CableRecord {
        cable_id: cable_id.to_string(),
        method: method.to_string(),
        path: path.to_string(),
        req_body: req_body.to_string(),
        status,
        resp_body: body.to_string(),
    };
    append_jsonl(journal_path, &rec.to_json())?;
    Ok(rec)
}

type CableKey = (String, String, String, String);

pub struct CableReplayer {
    entries: BTreeMap<CableKey, VecDeque<CableRecord>>,
    pub replay_hits: usize,
    pub live_network_calls: usize,
}

impl CableReplayer {
    pub fn from_jsonl(path: &Path) -> Result<Self, MirageError> {
        let mut entries: BTreeMap<CableKey, VecDeque<CableRecord>> = BTreeMap::new();
        if path.exists() {
            let raw = fs::read_to_string(path).map_err(|e| {
                MirageError::new(
                    "C001_CABLE_DECODE",
                    format!("Read cables.jsonl failed: {e}"),
                )
            })?;
            for line in raw.lines() {
                let t = line.trim();
                if t.is_empty() {
                    continue;
                }
                let rec = CableRecord::from_json(&parse_json(t)?)?;
                let key = (
                    rec.cable_id.clone(),
                    rec.method.clone(),
                    rec.path.clone(),
                    sha256_hex(rec.req_body.as_bytes()),
                );
                entries.entry(key).or_default().push_back(rec);
            }
        }
        Ok(Self {
            entries,
            replay_hits: 0,
            live_network_calls: 0,
        })
    }

    pub fn replay_call(
        &mut self,
        cable_id: &str,
        method: &str,
        path: &str,
        req_body: &str,
    ) -> Result<CableRecord, MirageError> {
        let key = (
            cable_id.to_string(),
            method.to_string(),
            path.to_string(),
            sha256_hex(req_body.as_bytes()),
        );
        let queue = self.entries.get_mut(&key).ok_or_else(|| {
            MirageError::new(
                "C006_REPLAY_MISS",
                format!("No recorded cable for ({cable_id}, {method}, {path})"),
            )
        })?;
        let rec = if queue.len() > 1 {
            queue.pop_front().expect("non-empty queue")
        } else if method == "GET" {
            queue
                .front()
                .cloned()
                .ok_or_else(|| MirageError::new("C006_REPLAY_MISS", "Empty GET replay queue"))?
        } else {
            queue.pop_front().ok_or_else(|| {
                MirageError::new(
                    "C006_REPLAY_MISS",
                    format!("Replay sequence exhausted for ({cable_id}, {method}, {path})"),
                )
            })?
        };
        self.replay_hits += 1;
        assert!(self.live_network_calls == 0);
        Ok(rec)
    }
}
