use mirage_cli::mcp::handle_mcp_request;
use mirage_core::json::{JsonVal, parse_json};
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::Duration;

static SEQ: AtomicU64 = AtomicU64::new(1);

fn temp_dir(tag: &str) -> PathBuf {
    let n = SEQ.fetch_add(1, Ordering::Relaxed);
    let dir = std::env::temp_dir().join(format!("mirage_cmp_{tag}_{}_{}", std::process::id(), n));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

struct MiniHttp {
    url: String,
    stop: Arc<AtomicBool>,
    handle: Option<thread::JoinHandle<()>>,
}

impl Drop for MiniHttp {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(hp) = self.url.strip_prefix("http://") {
            let _ = TcpStream::connect(hp);
        }
        if let Some(h) = self.handle.take() {
            let _ = h.join();
        }
    }
}

fn spawn_mini_http<F>(handler: F) -> MiniHttp
where
    F: Fn(&str, &str) -> (u16, String) + Send + Sync + 'static,
{
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = listener.local_addr().unwrap().port();
    let stop = Arc::new(AtomicBool::new(false));
    let stop_c = Arc::clone(&stop);
    let h = thread::spawn(move || {
        for mut stream in listener.incoming().flatten() {
            if stop_c.load(Ordering::Acquire) {
                break;
            }
            let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
            let mut buf = [0u8; 4096];
            let Ok(n) = stream.read(&mut buf) else {
                continue;
            };
            if n == 0 {
                continue;
            }
            let raw = String::from_utf8_lossy(&buf[..n]);
            let (head, body) = raw.split_once("\r\n\r\n").unwrap_or((&raw, ""));
            let path = head
                .lines()
                .next()
                .and_then(|l| l.split_whitespace().nth(1))
                .unwrap_or("/");
            let (status, resp_body) = handler(path, body);
            let wire = format!(
                "HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{resp_body}",
                resp_body.len()
            );
            let _ = stream.write_all(wire.as_bytes());
            let _ = stream.flush();
        }
    });
    MiniHttp {
        url: format!("http://127.0.0.1:{port}"),
        stop,
        handle: Some(h),
    }
}

struct UiProc {
    child: Child,
    addr: String,
}

impl Drop for UiProc {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn spawn_ui(dir: &Path) -> UiProc {
    let bin = env!("CARGO_BIN_EXE_mirage");
    let mut child = Command::new(bin)
        .args(["ui", dir.to_str().unwrap(), "--port", "0"])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let stdout = child.stdout.take().unwrap();
    let mut reader = BufReader::new(stdout);
    let mut line = String::new();
    reader.read_line(&mut line).unwrap();
    let addr = line
        .trim()
        .strip_prefix("MIRAGE_UI_READY http://")
        .unwrap()
        .to_string();
    UiProc { child, addr }
}

fn raw_http(
    addr: &str,
    method: &str,
    path: &str,
    headers: &[(&str, &str)],
    body: &str,
) -> (u16, String) {
    let mut stream = TcpStream::connect(addr).unwrap();
    let mut req = format!("{method} {path} HTTP/1.1\r\nHost: {addr}\r\nConnection: close\r\n");
    for (k, v) in headers {
        req.push_str(&format!("{k}: {v}\r\n"));
    }
    if !body.is_empty() {
        req.push_str(&format!("Content-Length: {}\r\n", body.len()));
    }
    req.push_str("\r\n");
    req.push_str(body);
    stream.write_all(req.as_bytes()).unwrap();
    stream.flush().unwrap();
    let mut raw = String::new();
    stream.read_to_string(&mut raw).unwrap();
    let (head, resp_body) = raw.split_once("\r\n\r\n").unwrap();
    let status: u16 = head
        .lines()
        .next()
        .unwrap()
        .split_whitespace()
        .nth(1)
        .unwrap()
        .parse()
        .unwrap();
    (status, resp_body.to_string())
}

fn mcp_call(name: &str, args: JsonVal) -> JsonVal {
    let req = JsonVal::obj(vec![
        ("jsonrpc", JsonVal::Str("2.0".to_string())),
        ("id", JsonVal::Int(1)),
        ("method", JsonVal::Str("tools/call".to_string())),
        (
            "params",
            JsonVal::obj(vec![
                ("name", JsonVal::Str(name.to_string())),
                ("arguments", args),
            ]),
        ),
    ]);
    let resp = handle_mcp_request(&req.to_compact_string());
    let text = resp
        .get("result")
        .and_then(|r| r.get("content"))
        .and_then(JsonVal::as_arr)
        .and_then(|a| a.first())
        .and_then(|c| c.get("text"))
        .and_then(JsonVal::as_str)
        .unwrap();
    parse_json(text).unwrap()
}

#[test]
fn http_compare_shape_preserving_mask_and_cause_bucketing() {
    let dir = temp_dir("http");
    let dstr = dir.to_str().unwrap();
    let bin = env!("CARGO_BIN_EXE_mirage");
    assert!(
        Command::new(bin)
            .args(["memory", "init", dstr])
            .status()
            .unwrap()
            .success()
    );

    let base_srv = spawn_mini_http(|path, _body| match path {
        "/ok" => (
            200,
            r#"{"request_id":"req_old_1","total":1500,"currency":"USD"}"#.to_string(),
        ),
        "/null_mask" => (200, r#"{"request_id":"req_old_2","total":500}"#.to_string()),
        "/price" => (
            200,
            r#"{"request_id":"req_old_3","total":1000}"#.to_string(),
        ),
        _ => (404, r#"{"error":"not_found"}"#.to_string()),
    });
    let cand_srv = spawn_mini_http(|path, _body| match path {
        "/ok" => (
            200,
            r#"{"currency":"USD","total":1500,"request_id":"req_new_999"}"#.to_string(),
        ),
        "/null_mask" => (200, r#"{"request_id":null,"total":500}"#.to_string()),
        "/price" => (
            200,
            r#"{"request_id":"req_new_3","total":1200}"#.to_string(),
        ),
        _ => (500, r#"{"error":"crash"}"#.to_string()),
    });

    let corpus = dir.join("http_corpus.jsonl");
    fs::write(
        &corpus,
        concat!(
            r#"{"id":"c1","method":"GET","path":"/ok"}"#,
            "\n",
            r#"{"id":"c2","method":"GET","path":"/null_mask"}"#,
            "\n",
            r#"{"id":"c3","method":"GET","path":"/price"}"#,
            "\n",
            r#"{"id":"c4","method":"GET","path":"/price"}"#,
            "\n",
            r#"{"id":"c5","method":"GET","path":"/missing"}"#,
            "\n"
        ),
    )
    .unwrap();

    let out = Command::new(bin)
        .args([
            "compare",
            dstr,
            "--corpus",
            corpus.to_str().unwrap(),
            "--baseline-url",
            &base_srv.url,
            "--candidate-url",
            &cand_srv.url,
            "--ignore-path",
            "request_id",
            "--save",
            "http_rewrite",
        ])
        .output()
        .unwrap();
    assert!(!out.status.success());
    let report = parse_json(&String::from_utf8_lossy(&out.stdout)).unwrap();
    assert_eq!(report.get("total_cases"), Some(&JsonVal::Int(5)));
    assert_eq!(report.get("matched_cases"), Some(&JsonVal::Int(1)));
    assert_eq!(report.get("mismatched_cases"), Some(&JsonVal::Int(4)));

    let buckets = report.get("buckets").and_then(JsonVal::as_arr).unwrap();
    assert!(buckets.iter().any(|b| {
        b.get("endpoint").and_then(JsonVal::as_str) == Some("GET /null_mask")
            && b.get("path").and_then(JsonVal::as_str) == Some("request_id")
            && b.get("kind").and_then(JsonVal::as_str) == Some("type_changed")
    }));
    assert!(buckets.iter().any(|b| {
        b.get("endpoint").and_then(JsonVal::as_str) == Some("GET /price")
            && b.get("path").and_then(JsonVal::as_str) == Some("total")
            && b.get("count") == Some(&JsonVal::Int(2))
    }));
    assert!(buckets.iter().any(|b| {
        b.get("endpoint").and_then(JsonVal::as_str) == Some("GET /missing")
            && b.get("kind").and_then(JsonVal::as_str) == Some("status_changed")
    }));
    assert!(dir.join(".mirage/comparisons/http_rewrite.json").exists());

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn cli_recorded_baseline_reliquefy_mcp_and_ui_decide_loop() {
    let dir = temp_dir("crystal");
    let dstr = dir.to_str().unwrap();
    let bin = env!("CARGO_BIN_EXE_mirage");
    assert!(
        Command::new(bin)
            .args(["memory", "init", dstr])
            .status()
            .unwrap()
            .success()
    );
    assert!(
        Command::new(bin)
            .args(["memory", "lock-owner", dstr, "--owner-token", "pw10"])
            .status()
            .unwrap()
            .success()
    );

    let script = dir.join("cand.py");
    fs::write(
        &script,
        concat!(
            "import json, sys\n",
            "text = sys.stdin.read().strip()\n",
            "if 'damaged' in text:\n",
            "    print(json.dumps({'action': 'refund', 'priority': 'high'}))\n",
            "elif 'birthday' in text:\n",
            "    print(json.dumps({'mode': 'reliquefy', 'reason': 'novel gift scenario'}))\n",
            "else:\n",
            "    print(json.dumps({'action': 'cancel', 'priority': 'low'}))\n"
        ),
    )
    .unwrap();

    let corpus = dir.join("triage.jsonl");
    fs::write(
        &corpus,
        concat!(
            r#"{"id":"t1","input":"order arrived damaged","expected_status":0,"expected_body":{"action":"refund","priority":"high"},"baseline_ms":900}"#,
            "\n",
            r#"{"id":"t2","input":"wrong birthday gift note","expected_status":0,"expected_body":{"action":"escalate","priority":"high"},"baseline_ms":1100}"#,
            "\n",
            r#"{"id":"t3","input":"please cancel my order","expected_status":0,"expected_body":{"action":"cancel","priority":"normal"},"baseline_ms":850}"#,
            "\n"
        ),
    )
    .unwrap();

    let mcp_res = mcp_call(
        "mirage_compare",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dstr.to_string())),
            (
                "corpus_path",
                JsonVal::Str(corpus.to_str().unwrap().to_string()),
            ),
            ("recorded_baseline", JsonVal::Bool(true)),
            (
                "candidate_cmd",
                JsonVal::Str(format!("python3 {}", script.to_str().unwrap())),
            ),
            ("save", JsonVal::Str("triage_v1".to_string())),
        ]),
    );
    assert_eq!(mcp_res.get("total_cases"), Some(&JsonVal::Int(3)));
    assert_eq!(mcp_res.get("matched_cases"), Some(&JsonVal::Int(1)));
    assert_eq!(mcp_res.get("fallback_count"), Some(&JsonVal::Int(1)));
    assert_eq!(mcp_res.get("mismatched_cases"), Some(&JsonVal::Int(1)));
    assert_eq!(mcp_res.get("baseline_median_ms"), Some(&JsonVal::Int(900)));

    let ui = spawn_ui(&dir);
    let (st_snap, snap_raw) = raw_http(&ui.addr, "GET", "/api/snapshot", &[], "");
    assert_eq!(st_snap, 200);
    let snap = parse_json(&snap_raw).unwrap();
    assert_eq!(
        snap.get("comparisons")
            .and_then(JsonVal::as_arr)
            .map(<[_]>::len),
        Some(1)
    );

    let (st_403, body_403) = raw_http(
        &ui.addr,
        "POST",
        "/api/comparisons/decide",
        &[("Content-Type", "application/json")],
        r#"{"name":"triage_v1","verdict":"accept_change","rationale":"Low priority is fine for routine cancels"}"#,
    );
    assert_eq!(st_403, 403);
    assert_eq!(
        parse_json(&body_403).unwrap().get("code"),
        Some(&JsonVal::Str("W020_OWNER_REQUIRED".to_string()))
    );

    let (st_ok, ok_raw) = raw_http(
        &ui.addr,
        "POST",
        "/api/comparisons/decide",
        &[
            ("Content-Type", "application/json"),
            ("X-Mirage-Owner-Token", "pw10"),
        ],
        r#"{"name":"triage_v1","verdict":"accept_change","rationale":"Low priority is intended for routine cancels"}"#,
    );
    assert_eq!(st_ok, 200);
    assert_eq!(
        parse_json(&ok_raw).unwrap().get("review_status"),
        Some(&JsonVal::Str("accepted".to_string()))
    );

    let (_, snap_after) = raw_http(&ui.addr, "GET", "/api/snapshot", &[], "");
    let after_json = parse_json(&snap_after).unwrap();
    let nodes = after_json
        .get("context")
        .and_then(|c| c.get("nodes"))
        .and_then(JsonVal::as_arr)
        .unwrap();
    assert!(
        nodes
            .iter()
            .any(|n| n.get("id").and_then(JsonVal::as_str) == Some("dec_cmp_triage_v1"))
    );

    drop(ui);
    let _ = fs::remove_dir_all(&dir);
}
