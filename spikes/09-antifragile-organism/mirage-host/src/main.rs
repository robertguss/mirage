mod dispatch;
mod http;
mod shadow;
mod state;

use crate::dispatch::dispatch_api_ver;
use crate::http::{HttpResponse, parse_http_request, write_http_response};
use crate::shadow::{admit_exploit_scar, run_retro_wal_scan, run_shadow_verify};
use crate::state::{OrganismHost, WalEntry, compile_world_dir, genesis_state, load_scars_json, token_to_principal_id};
use mirage_core::json::{JsonVal, parse_json};
use std::net::TcpListener;
use std::path::PathBuf;
use std::process::ExitCode;
use std::time::Instant;

fn run_check_stage(args: &[String]) -> ExitCode {
    let dir = PathBuf::from(arg_val(args, "--world-dir").unwrap_or("."));
    let run_z3 = !args.iter().any(|a| a == "--no-z3");
    let seeds: usize = arg_val(args, "--seeds").and_then(|s| s.parse().ok()).unwrap_or(24);
    let t0 = Instant::now();
    let cells = match compile_world_dir(&dir, run_z3) {
        Ok(c) => c,
        Err(e) => {
            println!(
                "{}",
                JsonVal::obj(vec![
                    ("ok", JsonVal::Bool(false)),
                    ("layer", JsonVal::Str(if e.code.starts_with('Z') { "L2_Z3".into() } else { "L1_CHECK".into() })),
                    ("error", e.to_json()),
                ])
                .to_pretty_string()
            );
            return ExitCode::from(1);
        }
    };
    let scars = load_scars_json(&dir);
    let shadow = run_shadow_verify(&cells, &scars, seeds);
    let ok = shadow.get("ok").and_then(|v| v.as_bool()).unwrap_or(false);
    let mut hash_entries = Vec::new();
    for (k, v) in &cells.hashes {
        hash_entries.push((k.as_str(), JsonVal::Str(v.clone())));
    }
    let out = JsonVal::obj(vec![
        ("ok", JsonVal::Bool(ok)),
        ("hashes", JsonVal::obj(hash_entries)),
        ("shadow", shadow),
        ("total_ms", JsonVal::Int(t0.elapsed().as_millis() as i64)),
    ]);
    println!("{}", out.to_pretty_string());
    if ok { ExitCode::SUCCESS } else { ExitCode::from(1) }
}

fn handle_control(host: &mut OrganismHost, req: &http::HttpRequest) -> Option<HttpResponse> {
    if req.method == "POST" && req.path == "/api/_mirage/admit_scar" {
        let jv = parse_json(&req.body).unwrap_or_else(|_| JsonVal::obj(vec![]));
        let res = admit_exploit_scar(host, &jv);
        let status = if res.get("ok").and_then(|v| v.as_bool()) == Some(true) { 200 } else { 400 };
        return Some(HttpResponse { status, body: res.to_compact_string() });
    }
    if req.method == "POST" && req.path == "/api/_mirage/hot_swap" {
        let jv = parse_json(&req.body).unwrap_or_else(|_| JsonVal::obj(vec![]));
        let run_z3 = jv.get("z3").and_then(|v| v.as_bool()).unwrap_or(true);
        let dir = jv.get("world_dir").and_then(|v| v.as_str()).map(PathBuf::from).unwrap_or_else(|| host.world_dir.clone());
        return Some(match compile_world_dir(&dir, run_z3) {
            Ok(next_cells) => {
                host.prev_active = Some(host.active.clone());
                host.prev_state = Some(host.state.clone());
                host.active = next_cells;
                HttpResponse { status: 200, body: JsonVal::obj(vec![("ok", JsonVal::Bool(true))]).to_compact_string() }
            }
            Err(e) => HttpResponse { status: 400, body: e.to_json().to_compact_string() },
        });
    }
    if req.method == "POST" && req.path == "/api/_mirage/rewind" {
        let t0 = Instant::now();
        let Some(prev_c) = host.prev_active.clone() else {
            return Some(HttpResponse {
                status: 400,
                body: JsonVal::obj(vec![("ok", JsonVal::Bool(false)), ("reason", JsonVal::Str("no_prev_checkpoint".into()))]).to_compact_string(),
            });
        };
        host.active = prev_c;
        if let Some(ps) = host.prev_state.clone() {
            host.state = ps;
        }
        let us = t0.elapsed().as_micros();
        host.rewind_count += 1;
        host.last_rewind_us = us;
        return Some(HttpResponse {
            status: 200,
            body: JsonVal::obj(vec![
                ("ok", JsonVal::Bool(true)),
                ("rewind_us", JsonVal::Int(us as i64)),
                ("rewind_count", JsonVal::Int(host.rewind_count as i64)),
            ])
            .to_compact_string(),
        });
    }
    if req.method == "POST" && req.path == "/api/_mirage/retro_wal_scan" {
        let res = run_retro_wal_scan(host);
        return Some(HttpResponse { status: 200, body: res.to_compact_string() });
    }
    if req.method == "GET" && req.path == "/api/_mirage/status" {
        return Some(HttpResponse {
            status: 200,
            body: JsonVal::obj(vec![
                ("ok", JsonVal::Bool(true)),
                ("wal_len", JsonVal::Int(host.wal.len() as i64)),
                ("rewind_count", JsonVal::Int(host.rewind_count as i64)),
                ("last_rewind_us", JsonVal::Int(host.last_rewind_us as i64)),
                ("scars_count", JsonVal::Int(load_scars_json(&host.world_dir).len() as i64)),
            ])
            .to_compact_string(),
        });
    }
    None
}

fn check_honeytoken_tripwire(host: &mut OrganismHost, req: &http::HttpRequest, resp: &mut HttpResponse) {
    let Some(token_needle) = host.honeytoken.clone() else {
        return;
    };
    if !resp.body.contains(&token_needle) {
        return;
    }
    let tok = req.headers.get("x-token").map(String::as_str).unwrap_or("");
    let is_honey_owner = token_to_principal_id(tok).map(|(_, t)| t == "honeypot").unwrap_or(false);
    if is_honey_owner {
        return;
    }
    let t0 = Instant::now();
    if let Some(prev_c) = host.prev_active.clone() {
        host.active = prev_c;
    }
    if let Some(ps) = host.prev_state.clone() {
        host.state = ps;
    }
    let us = t0.elapsed().as_micros();
    host.rewind_count += 1;
    host.last_rewind_us = us;
    resp.status = 503;
    resp.body = JsonVal::obj(vec![
        ("ok", JsonVal::Bool(false)),
        ("tripwire", JsonVal::Str("CANARY_HONEYTOKEN_REWIND".into())),
        ("rewind_us", JsonVal::Int(us as i64)),
    ])
    .to_compact_string();
}

fn run_serve(args: &[String]) -> ExitCode {
    let dir = PathBuf::from(arg_val(args, "--world-dir").unwrap_or("."));
    let bind_host = arg_val(args, "--host").unwrap_or("127.0.0.1").to_string();
    let port: u16 = arg_val(args, "--port").and_then(|s| s.parse().ok()).unwrap_or(18901);
    let honeytoken = arg_val(args, "--honeytoken").map(String::from);
    let enable_wal = args.iter().any(|a| a == "--enable-wal") || honeytoken.is_some();
    let max_ver: i64 = arg_val(args, "--max-ver").and_then(|s| s.parse().ok()).unwrap_or(15);
    let run_z3 = !args.iter().any(|a| a == "--no-z3");
    let active = match compile_world_dir(&dir, run_z3) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("MIRAGE_HOST_COMPILE_ERR {}", e.to_json().to_compact_string());
            return ExitCode::from(1);
        }
    };
    let mut host = OrganismHost {
        world_dir: dir,
        active,
        prev_active: None,
        state: genesis_state(),
        prev_state: None,
        wal: vec![],
        honeytoken,
        rewind_count: 0,
        last_rewind_us: 0,
    };
    let listener = match TcpListener::bind(format!("{bind_host}:{port}")) {
        Ok(l) => l,
        Err(e) => {
            eprintln!("MIRAGE_HOST_BIND_ERR {e}");
            return ExitCode::from(1);
        }
    };
    let local = listener.local_addr().unwrap();
    println!("MIRAGE_HOST_READY http://{}:{}", bind_host, local.port());
    for stream in listener.incoming().flatten() {
        let mut s = stream;
        let Some(req) = parse_http_request(&mut s) else {
            continue;
        };
        if let Some(ctrl_resp) = handle_control(&mut host, &req) {
            write_http_response(&mut s, &ctrl_resp);
            continue;
        }
        if enable_wal {
            let pre_state = host.state.clone();
            let mut resp = dispatch_api_ver(&mut host.state, &host.active, &req, max_ver);
            if req.path == "/api/reset" && resp.status == 200 {
                host.wal.clear();
            } else if !req.path.starts_with("/api/_debug") {
                let ev = JsonVal::obj(vec![
                    ("method", JsonVal::Str(req.method.clone())),
                    ("path", JsonVal::Str(req.path.clone())),
                    ("token", JsonVal::Str(req.headers.get("x-token").cloned().unwrap_or_default())),
                    ("body", parse_json(&req.body).unwrap_or(JsonVal::Null)),
                ]);
                let seq = host.wal.len();
                host.wal.push(WalEntry { seq, event: ev, status: resp.status, pre_state, post_state: host.state.clone() });
            }
            check_honeytoken_tripwire(&mut host, &req, &mut resp);
            write_http_response(&mut s, &resp);
        } else {
            let resp = dispatch_api_ver(&mut host.state, &host.active, &req, max_ver);
            write_http_response(&mut s, &resp);
        }
    }
    ExitCode::SUCCESS
}

fn arg_val<'a>(args: &'a [String], flag: &str) -> Option<&'a str> {
    args.iter().position(|a| a == flag).and_then(|i| args.get(i + 1)).map(String::as_str)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("check-stage") => run_check_stage(&args[1..]),
        Some("serve") => run_serve(&args[1..]),
        _ => {
            eprintln!("Usage: mirage-host <check-stage|serve> --world-dir <dir> [--host H --port P --honeytoken T --enable-wal --max-ver N --no-z3]");
            ExitCode::from(2)
        }
    }
}
