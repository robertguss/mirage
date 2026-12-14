use mirage_core::json::{JsonVal, parse_json};
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

static SEQ: AtomicU64 = AtomicU64::new(1);

fn temp_dir(tag: &str) -> PathBuf {
    let n = SEQ.fetch_add(1, Ordering::Relaxed);
    let dir = std::env::temp_dir().join(format!("mirage_ui_{tag}_{}_{}", std::process::id(), n));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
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

fn spawn_ui(dir: &Path, extra_args: &[&str]) -> UiProc {
    let bin = env!("CARGO_BIN_EXE_mirage");
    let mut cmd = Command::new(bin);
    cmd.args(["ui", dir.to_str().unwrap(), "--port", "0"])
        .args(extra_args)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = cmd.spawn().unwrap();
    let stdout = child.stdout.take().unwrap();
    let mut reader = BufReader::new(stdout);
    let mut line = String::new();
    reader.read_line(&mut line).unwrap();
    assert!(
        line.starts_with("MIRAGE_UI_READY http://"),
        "unexpected stdout: {line}"
    );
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
) -> (u16, String, String) {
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
    (status, head.to_string(), resp_body.to_string())
}

fn run_cli_stdin(args: &[&str], stdin_data: &str) {
    let bin = env!("CARGO_BIN_EXE_mirage");
    let mut child = Command::new(bin)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .as_mut()
        .unwrap()
        .write_all(stdin_data.as_bytes())
        .unwrap();
    let out = child.wait_with_output().unwrap();
    assert!(
        out.status.success(),
        "cli {:?} failed: {}",
        args,
        String::from_utf8_lossy(&out.stdout)
    );
}

#[test]
fn ui_serves_assets_wal_updates_owner_resolve_undo_drift_and_proposals() {
    let dir = temp_dir("full");
    let dstr = dir.to_str().unwrap();
    let bin = env!("CARGO_BIN_EXE_mirage");
    fs::write(dir.join("library.py"), "def renew(): return 14\n").unwrap();

    assert!(
        Command::new(bin)
            .args(["memory", "init", dstr])
            .status()
            .unwrap()
            .success()
    );
    let seed = r#"[
      {"op":"assert_node","id":"ent_loan","kind":"entity","authority":"authorized","payload":{"name":"Loan","summary":"Active book loan","fields":[{"name":"due_day","ty":"Int","required":true}]}},
      {"op":"assert_node","id":"cap_renew","kind":"capability","authority":"authorized","payload":{"name":"RenewLoan","summary":"Extend active loan"}},
      {"op":"assert_node","id":"dec_14d","kind":"decision","authority":"authorized","payload":{"title":"14-day loans","choice":"Standard loans are 14 days","rationale":"Higher turnover"}},
      {"op":"assert_node","id":"q_base","kind":"question","authority":"provisional","payload":{"prompt":"Renew from today or due_day?","example_case":"Day 110 due, renewed Day 101 -> 115 vs 124","options":[{"label":"from_today_floor","consequence":"Day 115"},{"label":"extend_from_due","consequence":"Day 124"}],"status":"open"}},
      {"op":"assert_node","id":"impl_missing","kind":"impl_link","authority":"observed","payload":{"path":"legacy.rb","role":"module","sha256":"deadbeef"}},
      {"op":"assert_node","id":"impl_py","kind":"impl_link","authority":"observed","payload":{"path":"library.py","role":"module"}},
      {"op":"assert_edge","from_id":"cap_renew","rel":"writes","to_id":"ent_loan"},
      {"op":"assert_edge","from_id":"cap_renew","rel":"raises","to_id":"q_base"}
    ]"#;
    run_cli_stdin(&["memory", "put", dstr, "--stdin"], seed);
    assert!(
        Command::new(bin)
            .args(["memory", "lock-owner", dstr, "--owner-token", "owner-pw"])
            .status()
            .unwrap()
            .success()
    );

    let pdir = dir.join(".mirage/proposals");
    fs::create_dir_all(&pdir).unwrap();
    fs::write(
        pdir.join("add_grace.jsonl"),
        r#"{"op":"assert_node","id":"prom_grace","kind":"promise","authority":"provisional","payload":{"title":"Grace day","statement":"One day grace on returns"}}
"#,
    )
    .unwrap();

    let ui = spawn_ui(&dir, &[]);

    let (st, head, html) = raw_http(&ui.addr, "GET", "/", &[], "");
    assert_eq!(st, 200);
    assert!(head.contains("text/html"));
    assert!(head.contains("Content-Security-Policy"));
    assert!(head.contains("X-Content-Type-Options: nosniff"));
    assert!(html.contains("Mirage"));

    let (st_css, head_css, _) = raw_http(&ui.addr, "GET", "/app.css", &[], "");
    assert_eq!(st_css, 200);
    assert!(head_css.contains("text/css"));
    let (st_js, head_js, _) = raw_http(&ui.addr, "GET", "/app.js", &[], "");
    assert_eq!(st_js, 200);
    assert!(head_js.contains("application/javascript"));

    let (st_snap, _, snap_raw) = raw_http(&ui.addr, "GET", "/api/snapshot", &[], "");
    assert_eq!(st_snap, 200);
    let snap = parse_json(&snap_raw).unwrap();
    assert_eq!(
        snap.get("status").and_then(|s| s.get("latest_tx")),
        Some(&JsonVal::Int(8))
    );
    assert_eq!(
        snap.get("proposals")
            .and_then(JsonVal::as_arr)
            .map(<[_]>::len),
        Some(1)
    );

    run_cli_stdin(
        &["memory", "put", dstr, "--stdin"],
        r#"{"op":"assert_node","id":"obs_live","kind":"observation","authority":"observed","payload":{"title":"Concurrent","evidence":"Written while UI running"}}"#,
    );
    let (st_h, _, health_raw) = raw_http(&ui.addr, "GET", "/api/health", &[], "");
    assert_eq!(st_h, 200);
    assert_eq!(
        parse_json(&health_raw).unwrap().get("latest_tx"),
        Some(&JsonVal::Int(9))
    );

    let (st_ct, _, _) = raw_http(
        &ui.addr,
        "POST",
        "/api/questions/resolve",
        &[],
        r#"{"question_id":"q_base","choice":"from_today_floor","rationale":"safe"}"#,
    );
    assert_eq!(st_ct, 400);

    let (st_no_auth, _, no_auth_body) = raw_http(
        &ui.addr,
        "POST",
        "/api/questions/resolve",
        &[("Content-Type", "application/json")],
        r#"{"question_id":"q_base","choice":"from_today_floor","rationale":"safe"}"#,
    );
    assert_eq!(st_no_auth, 403);
    assert_eq!(
        parse_json(&no_auth_body).unwrap().get("code"),
        Some(&JsonVal::Str("W020_OWNER_REQUIRED".to_string()))
    );

    let (st_res, _, res_body) = raw_http(
        &ui.addr,
        "POST",
        "/api/questions/resolve",
        &[
            ("Content-Type", "application/json"),
            ("X-Mirage-Owner-Token", "owner-pw"),
        ],
        r#"{"question_id":"q_base","choice":"from_today_floor","rationale":"Prevent stacking"}"#,
    );
    assert_eq!(st_res, 200);
    let resolve_tx = parse_json(&res_body)
        .unwrap()
        .get("latest_tx")
        .and_then(JsonVal::as_i64)
        .unwrap();

    let (st_reopen, _, _) = raw_http(
        &ui.addr,
        "POST",
        "/api/questions/reopen",
        &[
            ("Content-Type", "application/json"),
            ("X-Mirage-Owner-Token", "owner-pw"),
        ],
        r#"{"question_id":"q_base","rationale":"Undo test"}"#,
    );
    assert_eq!(st_reopen, 200);

    let (_, _, hist_raw) = raw_http(
        &ui.addr,
        "GET",
        &format!("/api/snapshot?as_of={resolve_tx}"),
        &[],
        "",
    );
    let hist_json = parse_json(&hist_raw).unwrap();
    let hist_nodes = hist_json
        .get("context")
        .and_then(|c| c.get("nodes"))
        .and_then(JsonVal::as_arr)
        .unwrap();
    assert!(
        hist_nodes
            .iter()
            .any(|n| n.get("id").and_then(JsonVal::as_str) == Some("dec_q_base"))
    );

    let (st_trav, _, _) = raw_http(
        &ui.addr,
        "POST",
        "/api/speculate",
        &[("Content-Type", "application/json")],
        r#"{"proposal_name":"../facts.jsonl"}"#,
    );
    assert_eq!(st_trav, 400);

    let (_, _, h_before) = raw_http(&ui.addr, "GET", "/api/health", &[], "");
    let sha_before = parse_json(&h_before)
        .unwrap()
        .get("facts_sha256")
        .and_then(JsonVal::as_str)
        .unwrap()
        .to_string();
    let (st_spec, _, spec_raw) = raw_http(
        &ui.addr,
        "POST",
        "/api/speculate",
        &[("Content-Type", "application/json")],
        r#"{"proposal_name":"add_grace.jsonl"}"#,
    );
    assert_eq!(st_spec, 200);
    let spec_json = parse_json(&spec_raw).unwrap();
    assert_eq!(
        spec_json
            .get("added_node_details")
            .and_then(JsonVal::as_arr)
            .map(<[_]>::len),
        Some(1)
    );
    let (_, _, h_after) = raw_http(&ui.addr, "GET", "/api/health", &[], "");
    assert_eq!(
        parse_json(&h_after)
            .unwrap()
            .get("facts_sha256")
            .and_then(JsonVal::as_str),
        Some(sha_before.as_str())
    );

    let (st_apply, _, _) = raw_http(
        &ui.addr,
        "POST",
        "/api/proposals/apply",
        &[("Content-Type", "application/json")],
        r#"{"proposal_name":"add_grace.jsonl"}"#,
    );
    assert_eq!(st_apply, 200);
    assert!(!pdir.join("add_grace.jsonl").exists());

    let (st_retire, _, _) = raw_http(
        &ui.addr,
        "POST",
        "/api/impl-links/retire",
        &[("Content-Type", "application/json")],
        r#"{"id":"impl_missing"}"#,
    );
    assert_eq!(st_retire, 200);
    let (_, _, final_snap) = raw_http(&ui.addr, "GET", "/api/snapshot", &[], "");
    assert_eq!(
        parse_json(&final_snap)
            .unwrap()
            .get("drift")
            .and_then(|d| d.get("drifted_count")),
        Some(&JsonVal::Int(0))
    );

    drop(ui);
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn ui_auth_guard_and_world_obligation_overlay() {
    let dir = temp_dir("world_auth");
    let dstr = dir.to_str().unwrap();
    let bin = env!("CARGO_BIN_EXE_mirage");

    assert!(
        Command::new(bin)
            .args(["init", "--template", "policy", dstr])
            .status()
            .unwrap()
            .success()
    );
    let prov = r#"{"id":"ob_ui_prov","title":"UI provisional check","status":"provisional","rationale":"Drafted by agent","scope":{"slots":["Policy.step"]},"kind":"capability","trajectory":{"initial_state":{},"steps":[{"box":"Policy.step","args":[10,true]}]},"expected_assertion":{"step":0,"json_path_eq":{"path":"allow","value":true}}}"#;
    run_cli_stdin(&["obligate", "add", dstr, "--stdin"], prov);

    let bad_bind = Command::new(bin)
        .args(["ui", dstr, "--host", "0.0.0.0", "--port", "0"])
        .output()
        .unwrap();
    assert!(!bad_bind.status.success());
    assert!(String::from_utf8_lossy(&bad_bind.stderr).contains("SRV003_AUTH_REQUIRED"));

    let ui = spawn_ui(&dir, &["--admin-token", "adm-secret"]);
    let (st_html, _, _) = raw_http(&ui.addr, "GET", "/", &[], "");
    assert_eq!(st_html, 200);

    let (st_401, _, _) = raw_http(&ui.addr, "GET", "/api/snapshot", &[], "");
    assert_eq!(st_401, 401);

    let (st_200, _, snap_raw) = raw_http(
        &ui.addr,
        "GET",
        "/api/snapshot",
        &[("X-Mirage-Admin-Token", "adm-secret")],
        "",
    );
    assert_eq!(st_200, 200);
    let snap = parse_json(&snap_raw).unwrap();
    let pending = snap
        .get("world")
        .and_then(|w| w.get("review"))
        .and_then(|r| r.get("items"))
        .and_then(JsonVal::as_arr)
        .unwrap();
    assert_eq!(pending.len(), 1);

    let (st_app, _, app_raw) = raw_http(
        &ui.addr,
        "POST",
        "/api/obligations/approve",
        &[
            ("Content-Type", "application/json"),
            ("X-Mirage-Admin-Token", "adm-secret"),
        ],
        r#"{"all_provisional":true,"rationale":"Approved from UI"}"#,
    );
    assert_eq!(st_app, 200);
    assert_eq!(
        parse_json(&app_raw).unwrap().get("approved_count"),
        Some(&JsonVal::Int(1))
    );

    drop(ui);
    let _ = fs::remove_dir_all(&dir);
}
