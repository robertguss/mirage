use mirage_cli::mcp::handle_mcp_request;
use mirage_core::json::{JsonVal, parse_json};
use std::fs;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

static SEQ: AtomicU64 = AtomicU64::new(1);

fn temp_dir(tag: &str) -> PathBuf {
    let n = SEQ.fetch_add(1, Ordering::Relaxed);
    let dir =
        std::env::temp_dir().join(format!("mirage_cli_mem_{tag}_{}_{}", std::process::id(), n));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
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
        .expect("mcp content text");
    parse_json(text).unwrap()
}

fn run_bin_stdin(args: &[&str], stdin_data: &str) -> JsonVal {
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
        "mirage {:?} failed: {}",
        args,
        String::from_utf8_lossy(&out.stdout)
    );
    parse_json(&String::from_utf8_lossy(&out.stdout)).unwrap()
}

#[test]
fn cli_and_mcp_memory_lifecycle_standalone_without_mir_files() {
    let dir = temp_dir("standalone");
    fs::write(dir.join("app.py"), "def score(x): return x + 1\n").unwrap();
    let dstr = dir.to_str().unwrap();
    let bin = env!("CARGO_BIN_EXE_mirage");

    let help = Command::new(bin)
        .args(["memory", "--help"])
        .output()
        .unwrap();
    assert!(help.status.success());
    assert!(String::from_utf8_lossy(&help.stdout).contains("mirage memory"));

    let put_help = Command::new(bin)
        .args(["memory", "put", "--help"])
        .output()
        .unwrap();
    assert!(put_help.status.success());
    let put_help_str = String::from_utf8_lossy(&put_help.stdout);
    assert!(put_help_str.contains("assert_node"));
    assert!(put_help_str.contains("supersede"));

    let init = Command::new(bin)
        .args(["memory", "init", dstr])
        .output()
        .unwrap();
    assert!(init.status.success());

    let batch = r#"[
      {"op":"assert_node","id":"ent_order","kind":"entity","authority":"authorized","payload":{"name":"Order","summary":"Coffee order with pickup ticket"}},
      {"op":"assert_node","id":"cap_recall","kind":"capability","authority":"authorized","payload":{"name":"RecallOrder","summary":"Move ready drink back to preparing"}},
      {"op":"assert_node","id":"q_recall_slot","kind":"question","authority":"provisional","payload":{"prompt":"Does a recalled drink keep its place in line?","status":"open"}},
      {"op":"assert_node","id":"impl_app","kind":"impl_link","authority":"observed","payload":{"path":"app.py","role":"module"}},
      {"op":"assert_edge","from_id":"cap_recall","rel":"writes","to_id":"ent_order"},
      {"op":"assert_edge","from_id":"cap_recall","rel":"raises","to_id":"q_recall_slot"},
      {"op":"assert_edge","from_id":"cap_recall","rel":"implemented_by","to_id":"impl_app"}
    ]"#;
    let put_res = run_bin_stdin(&["memory", "put", dstr, "--stdin"], batch);
    assert_eq!(put_res.get("appended_count"), Some(&JsonVal::Int(7)));

    let lock = Command::new(bin)
        .args(["memory", "lock-owner", dstr, "--owner-token", "tok123"])
        .output()
        .unwrap();
    assert!(lock.status.success());

    let resolve = Command::new(bin)
        .args([
            "memory",
            "resolve",
            dstr,
            "q_recall_slot",
            "--choice",
            "Keep front-of-line priority",
            "--rationale",
            "Customer already waited",
            "--owner-token",
            "tok123",
        ])
        .output()
        .unwrap();
    assert!(resolve.status.success());

    let ctx = mcp_call(
        "mirage_memory_context",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dstr.to_string())),
            ("focus", JsonVal::Str("recall".to_string())),
        ]),
    );
    assert_eq!(ctx.get("ok"), Some(&JsonVal::Bool(true)));
    let nodes = ctx.get("nodes").and_then(JsonVal::as_arr).unwrap();
    assert!(
        nodes
            .iter()
            .any(|n| n.get("id").and_then(JsonVal::as_str) == Some("dec_q_recall_slot"))
    );

    fs::write(dir.join("app.py"), "def score(x): return x + 2\n").unwrap();
    let drift = mcp_call(
        "mirage_memory_drift",
        JsonVal::obj(vec![("world_dir", JsonVal::Str(dstr.to_string()))]),
    );
    assert_eq!(drift.get("drifted_count"), Some(&JsonVal::Int(1)));

    let spec = mcp_call(
        "mirage_memory_speculate",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dstr.to_string())),
            (
                "events_json",
                JsonVal::Str(r#"{"op":"assert_node","id":"prom_fast","kind":"promise","authority":"provisional","payload":{"title":"Fast","statement":"Under 50ms"}}"#.to_string()),
            ),
        ]),
    );
    assert_eq!(spec.get("speculative_only"), Some(&JsonVal::Bool(true)));
    assert_eq!(
        spec.get("added_nodes"),
        Some(&JsonVal::Arr(vec![JsonVal::Str("prom_fast".to_string())]))
    );

    let mcp_put = mcp_call(
        "mirage_memory_put",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dstr.to_string())),
            (
                "events_json",
                JsonVal::Str(r#"{"op":"assert_node","id":"obs_mcp","kind":"observation","authority":"observed","payload":{"title":"Live","evidence":"Verified via MCP"}}"#.to_string()),
            ),
        ]),
    );
    assert_eq!(mcp_put.get("ok"), Some(&JsonVal::Bool(true)));

    let compact_cli = Command::new(bin)
        .args(["memory", "context", dstr, "--focus", "recall", "--compact"])
        .output()
        .unwrap();
    assert!(compact_cli.status.success());
    let compact_stdout = String::from_utf8_lossy(&compact_cli.stdout);
    assert!(!compact_stdout.contains("recorded_at_ms"));

    let _ = fs::remove_dir_all(&dir);
}
