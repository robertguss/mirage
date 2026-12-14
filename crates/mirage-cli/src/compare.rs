use crate::compare_diff::{
    CaseMismatch, DiffFinding, build_ignore_set, diff_response, group_mismatches,
};
use mirage_core::error::MirageError;
use mirage_core::fs_lock::atomic_write_json;
use mirage_core::json::{JsonVal, parse_json};
use std::collections::BTreeMap;
use std::fs;
use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};

const MAX_COMPARE_BYTES: usize = 2 * 1024 * 1024;

#[derive(Debug, Clone)]
pub enum CompareTarget {
    Http(String),
    Command(Vec<String>),
    Recorded,
}

#[derive(Debug, Clone)]
pub struct CompareOptions {
    pub corpus_path: PathBuf,
    pub baseline: CompareTarget,
    pub candidate: CompareTarget,
    pub ignore_paths: Vec<String>,
    pub timeout_ms: u64,
    pub save_name: Option<String>,
}

#[derive(Debug, Clone)]
struct CorpusCase {
    id: String,
    method: String,
    path: String,
    headers: BTreeMap<String, String>,
    body: String,
    args: Vec<String>,
    expected_status: Option<i64>,
    expected_body: Option<String>,
    recorded_baseline_ms: Option<i64>,
}

struct ExecOutcome {
    status: i64,
    body: String,
    elapsed_ms: i64,
}

fn cmp_err(msg: impl Into<String>) -> MirageError {
    MirageError::new("CMP001_COMPARE", msg)
}

pub fn split_cmd_line(raw: &str) -> Result<Vec<String>, MirageError> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut quote: Option<char> = None;
    let mut chars = raw.chars().peekable();
    while let Some(c) = chars.next() {
        match quote {
            Some(q) if c == q => quote = None,
            Some(_) => cur.push(c),
            None if c == '\'' || c == '\x22' => quote = Some(c),
            None if c.is_whitespace() => {
                if !cur.is_empty() {
                    out.push(std::mem::take(&mut cur));
                }
            }
            None if c == '\\' => {
                if let Some(next) = chars.next() {
                    cur.push(next);
                }
            }
            None => cur.push(c),
        }
    }
    if quote.is_some() {
        return Err(cmp_err("Unclosed quote in command string"));
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    if out.is_empty() {
        return Err(cmp_err("Command string cannot be empty"));
    }
    Ok(out)
}

pub fn safe_compare_name(raw: &str) -> Result<String, MirageError> {
    let trimmed = raw.trim().trim_end_matches(".json");
    let bad = trimmed.is_empty()
        || trimmed.starts_with('.')
        || trimmed.contains('/')
        || trimmed.contains('\\')
        || trimmed.contains("..")
        || !trimmed
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_');
    if bad {
        return Err(cmp_err(format!("Invalid comparison name '{raw}'")));
    }
    Ok(trimmed.to_string())
}

fn body_as_string(v: Option<&JsonVal>) -> String {
    match v {
        None | Some(JsonVal::Null) => String::new(),
        Some(JsonVal::Str(s)) => s.clone(),
        Some(other) => other.to_compact_string(),
    }
}

fn parse_case(idx: usize, jv: &JsonVal) -> CorpusCase {
    let id = jv
        .get("id")
        .and_then(JsonVal::as_str)
        .map(String::from)
        .unwrap_or_else(|| format!("case_{}", idx + 1));
    let method = jv
        .get("method")
        .and_then(JsonVal::as_str)
        .unwrap_or("POST")
        .to_ascii_uppercase();
    let path = jv
        .get("path")
        .and_then(JsonVal::as_str)
        .unwrap_or("/")
        .to_string();
    let mut headers = BTreeMap::new();
    if let Some(obj) = jv.get("headers").and_then(JsonVal::as_obj) {
        for (k, v) in obj {
            if let Some(s) = v.as_str() {
                headers.insert(k.clone(), s.to_string());
            }
        }
    }
    let body = if jv.get("input").is_some() {
        body_as_string(jv.get("input"))
    } else {
        body_as_string(jv.get("body"))
    };
    let args = jv
        .get("args")
        .and_then(JsonVal::as_arr)
        .map(|arr| {
            arr.iter()
                .filter_map(JsonVal::as_str)
                .map(String::from)
                .collect()
        })
        .unwrap_or_default();
    let expected_status = jv.get("expected_status").and_then(JsonVal::as_i64);
    let expected_body = jv
        .get("expected_body")
        .filter(|v| !matches!(v, JsonVal::Null))
        .map(|v| body_as_string(Some(v)));
    let recorded_baseline_ms = jv.get("baseline_ms").and_then(JsonVal::as_i64);
    CorpusCase {
        id,
        method,
        path,
        headers,
        body,
        args,
        expected_status,
        expected_body,
        recorded_baseline_ms,
    }
}

fn load_corpus(path: &Path) -> Result<Vec<CorpusCase>, MirageError> {
    let raw = fs::read_to_string(path).map_err(|e| {
        MirageError::new(
            "IO009_READ",
            format!("Read corpus '{}' failed: {e}", path.display()),
        )
    })?;
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err(cmp_err("Corpus file is empty"));
    }
    if let Ok(JsonVal::Arr(arr)) = parse_json(trimmed) {
        return Ok(arr
            .iter()
            .enumerate()
            .map(|(i, v)| parse_case(i, v))
            .collect());
    }
    let mut cases = Vec::new();
    for (idx, line) in trimmed.lines().enumerate() {
        let l = line.trim();
        if l.is_empty() {
            continue;
        }
        let jv = parse_json(l)
            .map_err(|e| cmp_err(format!("Invalid corpus line {}: {}", idx + 1, e.message)))?;
        cases.push(parse_case(idx, &jv));
    }
    if cases.is_empty() {
        return Err(cmp_err("Corpus contains no request cases"));
    }
    Ok(cases)
}

fn parse_base_url(base: &str) -> Result<(String, u16, String), MirageError> {
    let rest = base
        .trim()
        .trim_end_matches('/')
        .strip_prefix("http://")
        .ok_or_else(|| cmp_err("HTTP compare target requires an http:// URL"))?;
    let (host_port, prefix) = match rest.split_once('/') {
        Some((hp, tail)) => (hp, format!("/{tail}")),
        None => (rest, String::new()),
    };
    let (host, port) = match host_port.rsplit_once(':') {
        Some((h, p)) => (
            h.to_string(),
            p.parse::<u16>()
                .map_err(|_| cmp_err("Invalid HTTP target port"))?,
        ),
        None => (host_port.to_string(), 80),
    };
    Ok((host, port, prefix))
}

fn decode_chunked(raw: &str) -> String {
    let mut out = String::new();
    let mut rest = raw;
    while let Some((sz, tail)) = rest.split_once("\r\n") {
        let hex = sz.split(';').next().unwrap_or("").trim();
        let Ok(len) = usize::from_str_radix(hex, 16) else {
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

fn parse_http_reply(buf: &[u8], elapsed_ms: i64) -> Result<ExecOutcome, String> {
    let text = String::from_utf8_lossy(buf);
    let (head, body_raw) = text
        .split_once("\r\n\r\n")
        .ok_or_else(|| "Malformed HTTP response".to_string())?;
    let status = head
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse::<i64>().ok())
        .ok_or_else(|| "Missing HTTP status".to_string())?;
    let chunked = head.lines().skip(1).any(|l| {
        let low = l.to_ascii_lowercase();
        low.starts_with("transfer-encoding:") && low.contains("chunked")
    });
    let body = if chunked {
        decode_chunked(body_raw)
    } else {
        body_raw.to_string()
    };
    Ok(ExecOutcome {
        status,
        body,
        elapsed_ms,
    })
}

fn run_http_case(
    base_url: &str,
    case: &CorpusCase,
    timeout_ms: u64,
) -> Result<ExecOutcome, String> {
    let (host, port, prefix) = parse_base_url(base_url).map_err(|e| e.message)?;
    let req_path = if case.path.starts_with('/') {
        format!("{prefix}{}", case.path)
    } else {
        format!("{prefix}/{}", case.path)
    };
    let addr = format!("{host}:{port}")
        .to_socket_addrs()
        .map_err(|e| format!("DNS error: {e}"))?
        .next()
        .ok_or_else(|| "No resolved address".to_string())?;
    let timeout = Duration::from_millis(timeout_ms);
    let started = Instant::now();
    let mut stream =
        TcpStream::connect_timeout(&addr, timeout).map_err(|e| format!("Connect failed: {e}"))?;
    let _ = stream.set_read_timeout(Some(timeout));
    let _ = stream.set_write_timeout(Some(timeout));
    let mut req = format!(
        "{} {} HTTP/1.1\r\nHost: {}:{}\r\nConnection: close\r\nContent-Length: {}\r\n",
        case.method,
        req_path,
        host,
        port,
        case.body.len()
    );
    let mut has_ct = false;
    for (k, v) in &case.headers {
        if k.eq_ignore_ascii_case("content-type") {
            has_ct = true;
        }
        req.push_str(&format!("{k}: {v}\r\n"));
    }
    if !case.body.is_empty() && !has_ct {
        req.push_str("Content-Type: application/json\r\n");
    }
    req.push_str("\r\n");
    req.push_str(&case.body);
    stream
        .write_all(req.as_bytes())
        .map_err(|e| format!("Write failed: {e}"))?;
    let mut buf = Vec::new();
    stream
        .take((MAX_COMPARE_BYTES + 1) as u64)
        .read_to_end(&mut buf)
        .map_err(|e| format!("Read failed: {e}"))?;
    parse_http_reply(&buf, started.elapsed().as_millis() as i64)
}

fn read_capped<R: Read + Send + 'static>(pipe: Option<R>) -> thread::JoinHandle<Vec<u8>> {
    thread::spawn(move || {
        let mut out = Vec::new();
        if let Some(p) = pipe {
            let _ = p.take(MAX_COMPARE_BYTES as u64).read_to_end(&mut out);
        }
        out
    })
}

fn run_cmd_case(
    argv: &[String],
    cwd: Option<&Path>,
    case: &CorpusCase,
    timeout_ms: u64,
) -> Result<ExecOutcome, String> {
    let mut cmd = Command::new(&argv[0]);
    cmd.args(&argv[1..])
        .args(&case.args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(dir) = cwd {
        cmd.current_dir(dir);
    }
    let started = Instant::now();
    let mut child = cmd.spawn().map_err(|e| format!("Spawn failed: {e}"))?;
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(case.body.as_bytes());
    }
    let out_h = read_capped(child.stdout.take());
    let err_h = read_capped(child.stderr.take());
    let deadline = Instant::now() + Duration::from_millis(timeout_ms);
    let status = loop {
        match child.try_wait() {
            Ok(Some(st)) => break st.code().unwrap_or(-1) as i64,
            Ok(None) if Instant::now() >= deadline => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("Command timed out after {timeout_ms}ms"));
            }
            Ok(None) => thread::sleep(Duration::from_millis(5)),
            Err(e) => return Err(format!("Wait failed: {e}")),
        }
    };
    let elapsed_ms = started.elapsed().as_millis() as i64;
    let stdout = String::from_utf8_lossy(&out_h.join().unwrap_or_default()).to_string();
    let stderr = String::from_utf8_lossy(&err_h.join().unwrap_or_default()).to_string();
    let body = if stdout.trim().is_empty() && status != 0 {
        stderr
    } else {
        stdout
    };
    Ok(ExecOutcome {
        status,
        body,
        elapsed_ms,
    })
}

fn run_target(
    target: &CompareTarget,
    cwd: Option<&Path>,
    case: &CorpusCase,
    timeout_ms: u64,
) -> Result<ExecOutcome, String> {
    match target {
        CompareTarget::Http(url) => run_http_case(url, case, timeout_ms),
        CompareTarget::Command(argv) => run_cmd_case(argv, cwd, case, timeout_ms),
        CompareTarget::Recorded => Ok(ExecOutcome {
            status: case.expected_status.unwrap_or(0),
            body: case
                .expected_body
                .clone()
                .ok_or_else(|| format!("Case '{}' missing expected_body", case.id))?,
            elapsed_ms: case.recorded_baseline_ms.unwrap_or(0),
        }),
    }
}

fn is_reliquefy(body: &str) -> bool {
    parse_json(body)
        .ok()
        .and_then(|v| {
            v.get("mode")
                .and_then(JsonVal::as_str)
                .map(|s| s == "reliquefy")
        })
        .unwrap_or(false)
}

fn median_ms(mut samples: Vec<i64>) -> i64 {
    if samples.is_empty() {
        return 0;
    }
    samples.sort_unstable();
    samples[samples.len() / 2]
}

fn endpoint_label(target: &CompareTarget, case: &CorpusCase) -> String {
    match target {
        CompareTarget::Http(_) => format!("{} {}", case.method, case.path),
        CompareTarget::Command(_) | CompareTarget::Recorded => {
            if case.path != "/" {
                case.path.clone()
            } else {
                "cli".to_string()
            }
        }
    }
}

fn target_desc(t: &CompareTarget) -> String {
    match t {
        CompareTarget::Http(u) => format!("http:{u}"),
        CompareTarget::Command(a) => format!("cmd:{}", a.join(" ")),
        CompareTarget::Recorded => "recorded_baseline".to_string(),
    }
}

fn preview_case(case: &CorpusCase) -> String {
    let raw = if !case.body.trim().is_empty() {
        case.body.trim()
    } else {
        case.path.as_str()
    };
    if raw.chars().count() <= 160 {
        raw.to_string()
    } else {
        format!("{}...", raw.chars().take(160).collect::<String>())
    }
}

struct RunAccumulator {
    matched: usize,
    mismatched: usize,
    fallback_ids: Vec<String>,
    base_lat: Vec<i64>,
    cand_lat: Vec<i64>,
    mismatches: Vec<CaseMismatch>,
}

fn eval_one_case(
    dir: Option<&Path>,
    opts: &CompareOptions,
    case: &CorpusCase,
    ignores: &std::collections::BTreeSet<String>,
    timeout: u64,
    acc: &mut RunAccumulator,
) {
    let ep = endpoint_label(&opts.candidate, case);
    let prev = preview_case(case);
    let base_res = run_target(&opts.baseline, dir, case, timeout);
    let cand_res = run_target(&opts.candidate, dir, case, timeout);
    match (base_res, cand_res) {
        (Ok(b), Ok(c)) => {
            acc.base_lat.push(b.elapsed_ms);
            acc.cand_lat.push(c.elapsed_ms);
            if is_reliquefy(&c.body) {
                acc.fallback_ids.push(case.id.clone());
                return;
            }
            let diffs = diff_response(b.status, c.status, &b.body, &c.body, ignores);
            if diffs.is_empty() {
                acc.matched += 1;
            } else {
                acc.mismatched += 1;
                for finding in diffs {
                    acc.mismatches.push(CaseMismatch {
                        case_id: case.id.clone(),
                        endpoint: ep.clone(),
                        request_preview: prev.clone(),
                        finding,
                    });
                }
            }
        }
        (b, c) => {
            acc.mismatched += 1;
            acc.mismatches.push(CaseMismatch {
                case_id: case.id.clone(),
                endpoint: ep,
                request_preview: prev,
                finding: DiffFinding {
                    path: "$exec".to_string(),
                    kind: "execution_error",
                    baseline: JsonVal::Str(b.err().unwrap_or_else(|| "ok".to_string())),
                    candidate: JsonVal::Str(c.err().unwrap_or_else(|| "ok".to_string())),
                },
            });
        }
    }
}

pub fn cmd_compare(dir: Option<&Path>, opts: &CompareOptions) -> Result<JsonVal, MirageError> {
    let cases = load_corpus(&opts.corpus_path)?;
    let ignores = build_ignore_set(&opts.ignore_paths);
    let timeout = opts.timeout_ms.clamp(100, 30_000);
    let mut acc = RunAccumulator {
        matched: 0,
        mismatched: 0,
        fallback_ids: Vec::new(),
        base_lat: Vec::with_capacity(cases.len()),
        cand_lat: Vec::with_capacity(cases.len()),
        mismatches: Vec::new(),
    };
    for case in &cases {
        eval_one_case(dir, opts, case, &ignores, timeout, &mut acc);
    }
    let buckets = group_mismatches(&acc.mismatches);
    let report = build_compare_report(opts, cases.len(), &acc, &buckets);
    if let (Some(root), Some(raw_name)) = (dir, opts.save_name.as_deref()) {
        let safe = safe_compare_name(raw_name)?;
        let out_dir = root.join(".mirage").join("comparisons");
        fs::create_dir_all(&out_dir)
            .map_err(|e| MirageError::new("IO010_WRITE", format!("mkdir comparisons: {e}")))?;
        atomic_write_json(&out_dir.join(format!("{safe}.json")), &report)?;
    }
    Ok(report)
}

fn build_compare_report(
    opts: &CompareOptions,
    total: usize,
    acc: &RunAccumulator,
    buckets: &[crate::compare_diff::DiffBucket],
) -> JsonVal {
    let solid_total = total.saturating_sub(acc.fallback_ids.len());
    JsonVal::obj(vec![
        ("ok", JsonVal::Bool(acc.mismatched == 0)),
        ("review_status", JsonVal::Str("pending".to_string())),
        (
            "name",
            opts.save_name
                .clone()
                .map(JsonVal::Str)
                .unwrap_or(JsonVal::Null),
        ),
        ("baseline", JsonVal::Str(target_desc(&opts.baseline))),
        ("candidate", JsonVal::Str(target_desc(&opts.candidate))),
        ("total_cases", JsonVal::Int(total as i64)),
        ("matched_cases", JsonVal::Int(acc.matched as i64)),
        ("mismatched_cases", JsonVal::Int(acc.mismatched as i64)),
        (
            "fallback_count",
            JsonVal::Int(acc.fallback_ids.len() as i64),
        ),
        ("solid_cases", JsonVal::Int(solid_total as i64)),
        (
            "fallback_case_ids",
            JsonVal::Arr(acc.fallback_ids.iter().cloned().map(JsonVal::Str).collect()),
        ),
        (
            "baseline_median_ms",
            JsonVal::Int(median_ms(acc.base_lat.clone())),
        ),
        (
            "candidate_median_ms",
            JsonVal::Int(median_ms(acc.cand_lat.clone())),
        ),
        ("bucket_count", JsonVal::Int(buckets.len() as i64)),
        (
            "buckets",
            JsonVal::Arr(buckets.iter().map(|b| b.to_json()).collect()),
        ),
    ])
}

fn compare_tool_props() -> JsonVal {
    let prop = |ty: &str, desc: &str| {
        JsonVal::obj(vec![
            ("type", JsonVal::Str(ty.to_string())),
            ("description", JsonVal::Str(desc.to_string())),
        ])
    };
    let str_arr = |desc: &str| {
        JsonVal::obj(vec![
            ("type", JsonVal::Str("array".to_string())),
            ("description", JsonVal::Str(desc.to_string())),
            (
                "items",
                JsonVal::obj(vec![("type", JsonVal::Str("string".to_string()))]),
            ),
        ])
    };
    JsonVal::obj(vec![
        ("world_dir", prop("string", "Repository directory path")),
        (
            "corpus_path",
            prop("string", "Path to recorded requests JSONL file"),
        ),
        (
            "baseline_url",
            prop("string", "Optional baseline http:// URL"),
        ),
        (
            "baseline_cmd",
            prop("string", "Optional baseline CLI command"),
        ),
        (
            "recorded_baseline",
            prop(
                "boolean",
                "Use expected_status/expected_body from corpus as baseline",
            ),
        ),
        (
            "candidate_url",
            prop("string", "Optional candidate http:// URL"),
        ),
        (
            "candidate_cmd",
            prop("string", "Optional candidate CLI command"),
        ),
        (
            "ignore_paths",
            str_arr("Dot-paths normalized to shape tags (e.g. request_id, items[].ts)"),
        ),
        (
            "timeout_ms",
            prop("integer", "Per-request timeout ms (default 5000)"),
        ),
        (
            "save",
            prop(
                "string",
                "Optional comparison name to save in .mirage/comparisons/",
            ),
        ),
    ])
}

pub fn compare_tool_def() -> JsonVal {
    JsonVal::obj(vec![
        ("name", JsonVal::Str("mirage_compare".to_string())),
        (
            "description",
            JsonVal::Str(
                "Replay recorded HTTP/CLI requests side-by-side against baseline and candidate targets with shape-preserving volatile masking, cause-grouped diffs, latency comparison, and optional save for mirage ui review".to_string(),
            ),
        ),
        (
            "inputSchema",
            JsonVal::obj(vec![
                ("type", JsonVal::Str("object".to_string())),
                ("properties", compare_tool_props()),
                (
                    "required",
                    JsonVal::Arr(vec![
                        JsonVal::Str("world_dir".to_string()),
                        JsonVal::Str("corpus_path".to_string()),
                    ]),
                ),
                ("additionalProperties", JsonVal::Bool(false)),
            ]),
        ),
    ])
}

pub fn dispatch_compare_tool(name: &str, args: &JsonVal) -> Option<Result<JsonVal, MirageError>> {
    if name != "mirage_compare" {
        return None;
    }
    Some((|| {
        let dir_s = args
            .get("world_dir")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| MirageError::new("MCP001_ARG", "Missing 'world_dir'"))?;
        let corpus_s = args
            .get("corpus_path")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| MirageError::new("MCP001_ARG", "Missing 'corpus_path'"))?;
        let baseline = if args
            .get("recorded_baseline")
            .and_then(JsonVal::as_bool)
            .unwrap_or(false)
        {
            CompareTarget::Recorded
        } else if let Some(u) = args.get("baseline_url").and_then(JsonVal::as_str) {
            CompareTarget::Http(u.to_string())
        } else if let Some(c) = args.get("baseline_cmd").and_then(JsonVal::as_str) {
            CompareTarget::Command(split_cmd_line(c)?)
        } else {
            return Err(cmp_err(
                "Need baseline_url, baseline_cmd, or recorded_baseline: true",
            ));
        };
        let candidate = if let Some(u) = args.get("candidate_url").and_then(JsonVal::as_str) {
            CompareTarget::Http(u.to_string())
        } else if let Some(c) = args.get("candidate_cmd").and_then(JsonVal::as_str) {
            CompareTarget::Command(split_cmd_line(c)?)
        } else {
            return Err(cmp_err("Need candidate_url or candidate_cmd"));
        };
        let ignore_paths = args
            .get("ignore_paths")
            .and_then(JsonVal::as_arr)
            .map(|a| {
                a.iter()
                    .filter_map(JsonVal::as_str)
                    .map(String::from)
                    .collect()
            })
            .unwrap_or_default();
        let timeout_ms = args
            .get("timeout_ms")
            .and_then(JsonVal::as_i64)
            .and_then(|n| u64::try_from(n).ok())
            .unwrap_or(5000);
        let save_name = args.get("save").and_then(JsonVal::as_str).map(String::from);
        let opts = CompareOptions {
            corpus_path: PathBuf::from(corpus_s),
            baseline,
            candidate,
            ignore_paths,
            timeout_ms,
            save_name,
        };
        cmd_compare(Some(Path::new(dir_s)), &opts)
    })())
}
