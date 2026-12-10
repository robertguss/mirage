use crate::commands::{
    cmd_check, cmd_spec_probe, cmd_world_commit, cmd_world_rewind, cmd_world_scope,
    cmd_world_status, cmd_world_swap,
};
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use std::io::{self, BufRead, Write};
use std::path::Path;

fn tool_defs() -> JsonVal {
    let mk = |name: &str, desc: &str| {
        JsonVal::obj(vec![
            ("name", JsonVal::Str(name.to_string())),
            ("description", JsonVal::Str(desc.to_string())),
            ("inputSchema", JsonVal::obj(vec![("type", JsonVal::Str("object".to_string()))])),
        ])
    };
    JsonVal::Arr(vec![
        mk("mirage_check", "Check Mirage R4-E2 source (Layer-1 types/CaMeL/PII/Budget + optional Layer-2 Z3)"),
        mk("mirage_spec_probe", "Probe Loose-Spec JSON (or dual-translator union) via Z3 o1!=o2"),
        mk("mirage_world_status", "Inspect durable Mirage World status, hashes, and Scars"),
        mk("mirage_world_scope", "Pull minimal transitive schema scope for one World Box"),
        mk("mirage_world_swap", "Compile, Z3-check, CAS-store, and stage a candidate Box swap"),
        mk("mirage_world_commit", "Atomically commit verified candidate World hashes"),
        mk("mirage_world_rewind", "Bit-for-bit instant rewind to previous committed World checkpoint"),
    ])
}

fn dispatch_tool(name: &str, args: &JsonVal) -> Result<JsonVal, MirageError> {
    let gs = |k: &str| {
        args.get(k)
            .and_then(|v| v.as_str())
            .ok_or_else(|| MirageError::new("MCP001_ARG", format!("Missing string arg '{k}'")))
    };
    match name {
        "mirage_check" => cmd_check(
            gs("source")?,
            args.get("z3").and_then(|v| v.as_bool()).unwrap_or(false),
            args.get("audit_rules").and_then(|v| v.as_bool()).unwrap_or(false),
            args.get("allow_holes").and_then(|v| v.as_bool()).unwrap_or(false),
        ),
        "mirage_spec_probe" => cmd_spec_probe(gs("spec_a")?, args.get("spec_b").and_then(|v| v.as_str())),
        "mirage_world_status" => cmd_world_status(Path::new(gs("world_dir")?)),
        "mirage_world_scope" => cmd_world_scope(Path::new(gs("world_dir")?), gs("box")?),
        "mirage_world_swap" => cmd_world_swap(
            Path::new(gs("world_dir")?),
            gs("box")?,
            gs("source")?,
            args.get("z3").and_then(|v| v.as_bool()).unwrap_or(true),
        ),
        "mirage_world_commit" => cmd_world_commit(Path::new(gs("world_dir")?)),
        "mirage_world_rewind" => cmd_world_rewind(Path::new(gs("world_dir")?)),
        _ => Err(MirageError::new("MCP002_TOOL", format!("Unknown MCP tool '{name}'"))),
    }
}

pub fn handle_mcp_request(raw_line: &str) -> JsonVal {
    let req = match parse_json(raw_line) {
        Ok(v) => v,
        Err(e) => {
            return JsonVal::obj(vec![
                ("jsonrpc", JsonVal::Str("2.0".to_string())),
                ("id", JsonVal::Null),
                ("error", e.to_json()),
            ]);
        }
    };
    let id = req.get("id").cloned().unwrap_or(JsonVal::Null);
    let method = req.get("method").and_then(|v| v.as_str()).unwrap_or("");
    let result = match method {
        "initialize" => JsonVal::obj(vec![
            ("protocolVersion", JsonVal::Str("2025-03-26".to_string())),
            ("serverInfo", JsonVal::obj(vec![("name", JsonVal::Str("mirage".to_string())), ("version", JsonVal::Str("0.1.0".to_string()))])),
            ("capabilities", JsonVal::obj(vec![("tools", JsonVal::obj(vec![]))])),
        ]),
        "tools/list" => JsonVal::obj(vec![("tools", tool_defs())]),
        "tools/call" => {
            let params = req.get("params").cloned().unwrap_or(JsonVal::Null);
            let tname = params.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let targs = params.get("arguments").cloned().unwrap_or(JsonVal::obj(vec![]));
            let body = match dispatch_tool(tname, &targs) {
                Ok(v) => v,
                Err(e) => e.to_json(),
            };
            JsonVal::obj(vec![(
                "content",
                JsonVal::Arr(vec![JsonVal::obj(vec![
                    ("type", JsonVal::Str("text".to_string())),
                    ("text", JsonVal::Str(body.to_compact_string())),
                ])]),
            )])
        }
        _ => {
            return JsonVal::obj(vec![
                ("jsonrpc", JsonVal::Str("2.0".to_string())),
                ("id", id),
                ("error", MirageError::new("MCP003_METHOD", format!("Unknown method '{method}'")).to_json()),
            ]);
        }
    };
    JsonVal::obj(vec![
        ("jsonrpc", JsonVal::Str("2.0".to_string())),
        ("id", id),
        ("result", result),
    ])
}

pub fn run_mcp_stdio() -> i32 {
    let stdin = io::stdin();
    let mut stdout = io::stdout();
    for line_res in stdin.lock().lines() {
        let Ok(line) = line_res else { break; };
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let resp = handle_mcp_request(trimmed);
        if writeln!(stdout, "{}", resp.to_compact_string()).is_err() {
            return 1;
        }
        let _ = stdout.flush();
    }
    0
}
