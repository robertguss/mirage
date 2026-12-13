use crate::commands::{cmd_world_admit_scar, cmd_world_fuzz, cmd_world_rollback, cmd_world_swap};
use crate::http::{HttpRequest, HttpResponse, parse_http_request, write_http_response};
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_world::organism::{CallRequest, OrganismRuntime};
use std::net::TcpListener;
use std::path::{Path, PathBuf};

fn json_resp(status: u16, body: JsonVal) -> HttpResponse {
    HttpResponse {
        status,
        body: body.to_compact_string(),
    }
}

fn err_resp(err: MirageError) -> HttpResponse {
    let status = match err.code.as_str() {
        "E020_REVOKED_CREDENTIAL" => 403,
        "E021_BUDGET_QUOTA" => 429,
        "W007_UNKNOWN_BOX" | "W011_EXCISE_SEQ" => 404,
        _ => 400,
    };
    json_resp(status, err.to_json())
}

fn str_list(jv: &JsonVal, key: &str) -> Vec<String> {
    jv.get(key)
        .and_then(|v| v.as_arr())
        .map(|a| {
            a.iter()
                .filter_map(|x| x.as_str().map(String::from))
                .collect()
        })
        .unwrap_or_default()
}

fn parse_call_req(slot_id: &str, req: &HttpRequest) -> Result<CallRequest, MirageError> {
    let jv = if req.body.trim().is_empty() {
        JsonVal::obj(vec![])
    } else {
        parse_json(&req.body)?
    };
    if let Some(arr) = jv.as_arr() {
        let cred_id = req.headers.get("x-cred-id").cloned();
        return Ok(CallRequest {
            slot_id: slot_id.to_string(),
            args: arr.to_vec(),
            cred_id,
            budget_cost: 0,
            state_key: None,
            read_keys: Vec::new(),
            write_keys: Vec::new(),
            state_arg_index: None,
            record_wal: true,
        });
    }
    let args = jv
        .get("args")
        .and_then(|v| v.as_arr())
        .map(|a| a.to_vec())
        .unwrap_or_default();
    let cred_id = jv
        .get("cred_id")
        .and_then(|v| v.as_str())
        .map(String::from)
        .or_else(|| req.headers.get("x-cred-id").cloned());
    let state_arg_index = jv
        .get("state_arg_index")
        .and_then(|v| v.as_i64())
        .and_then(|n| usize::try_from(n).ok());
    Ok(CallRequest {
        slot_id: slot_id.to_string(),
        args,
        cred_id,
        budget_cost: jv.get("budget_cost").and_then(|v| v.as_i64()).unwrap_or(0),
        state_key: jv
            .get("state_key")
            .and_then(|v| v.as_str())
            .map(String::from),
        read_keys: str_list(&jv, "read_keys"),
        write_keys: str_list(&jv, "write_keys"),
        state_arg_index,
        record_wal: jv
            .get("record_wal")
            .and_then(|v| v.as_bool())
            .unwrap_or(true),
    })
}

fn handle_slot_call(rt: &mut OrganismRuntime, slot_id: &str, req: &HttpRequest) -> HttpResponse {
    let call = match parse_call_req(slot_id, req) {
        Ok(c) => c,
        Err(e) => return err_resp(e),
    };
    match rt.call_slot(&call) {
        Ok(out) => json_resp(
            200,
            JsonVal::obj(vec![
                ("ok", JsonVal::Bool(true)),
                (
                    "seq",
                    out.seq
                        .map(|s| JsonVal::Int(s as i64))
                        .unwrap_or(JsonVal::Null),
                ),
                ("output", out.output),
                ("fuel_used", JsonVal::Int(out.fuel_used as i64)),
                ("elapsed_us", JsonVal::Int(out.elapsed_us as i64)),
            ]),
        ),
        Err(e) => err_resp(e),
    }
}

fn handle_state_endpoint(rt: &mut OrganismRuntime, req: &HttpRequest) -> HttpResponse {
    if req.method == "GET" {
        return json_resp(200, JsonVal::Obj(rt.biz_state.clone()));
    }
    let jv = match parse_json(&req.body) {
        Ok(v) => v,
        Err(e) => return err_resp(e),
    };
    if jv.get("reset").and_then(|v| v.as_bool()) == Some(true) {
        let next = jv
            .get("state")
            .and_then(|v| v.as_obj())
            .cloned()
            .unwrap_or_default();
        return match rt.reset_biz_state(next) {
            Ok(()) => json_resp(200, JsonVal::obj(vec![("ok", JsonVal::Bool(true))])),
            Err(e) => err_resp(e),
        };
    }
    let Some(key) = jv.get("key").and_then(|v| v.as_str()) else {
        return err_resp(MirageError::new(
            "SRV001_ARG",
            "Missing 'key' or 'reset: true'",
        ));
    };
    let val = jv.get("value").cloned().unwrap_or(JsonVal::Null);
    match rt.set_state_key(key.to_string(), val) {
        Ok(()) => json_resp(
            200,
            JsonVal::obj(vec![
                ("ok", JsonVal::Bool(true)),
                ("key", JsonVal::Str(key.to_string())),
            ]),
        ),
        Err(e) => err_resp(e),
    }
}

fn body_json(req: &HttpRequest) -> JsonVal {
    parse_json(&req.body).unwrap_or_else(|_| JsonVal::obj(vec![]))
}

fn res_resp(res: Result<JsonVal, MirageError>) -> HttpResponse {
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => err_resp(e),
    }
}

fn handle_swap_and_fuzz(
    rt: &mut OrganismRuntime,
    world_dir: &Path,
    req: &HttpRequest,
) -> Option<HttpResponse> {
    match (req.method.as_str(), req.path.as_str()) {
        ("POST", "/api/_mirage/swap") => {
            let jv = body_json(req);
            let box_id = jv.get("box").and_then(|v| v.as_str()).unwrap_or("");
            let source = jv.get("source").and_then(|v| v.as_str()).unwrap_or("");
            let z3 = jv.get("z3").and_then(|v| v.as_bool()).unwrap_or(true);
            Some(match cmd_world_swap(world_dir, box_id, source, z3) {
                Ok(res) => {
                    let _ = rt.emit_trace(
                        "STAGE",
                        JsonVal::obj(vec![("box", JsonVal::Str(box_id.to_string()))]),
                    );
                    json_resp(200, res)
                }
                Err(e) => err_resp(e),
            })
        }
        ("POST", "/api/_mirage/fuzz") => {
            let jv = body_json(req);
            let seeds = jv
                .get("seeds")
                .and_then(|v| v.as_i64())
                .and_then(|n| usize::try_from(n).ok());
            let box_f = jv.get("box").and_then(|v| v.as_str());
            Some(match cmd_world_fuzz(world_dir, seeds, box_f) {
                Ok(res) => {
                    let ok = res.get("ok").and_then(|v| v.as_bool()).unwrap_or(false);
                    if ok {
                        let _ = rt.emit_trace("FUZZ_PASS", JsonVal::obj(vec![]));
                    }
                    json_resp(if ok { 200 } else { 400 }, res)
                }
                Err(e) => err_resp(e),
            })
        }
        _ => None,
    }
}

fn handle_lifecycle_control(
    rt: &mut OrganismRuntime,
    world_dir: &Path,
    req: &HttpRequest,
) -> Option<HttpResponse> {
    if let Some(resp) = handle_swap_and_fuzz(rt, world_dir, req) {
        return Some(resp);
    }
    match (req.method.as_str(), req.path.as_str()) {
        ("POST", "/api/_mirage/commit") => Some(res_resp(rt.commit_live())),
        ("POST", "/api/_mirage/rollback") => Some(match cmd_world_rollback(world_dir) {
            Ok(res) => {
                let _ = rt.emit_trace("ROLLBACK_DRAFT", JsonVal::obj(vec![]));
                json_resp(200, res)
            }
            Err(e) => err_resp(e),
        }),
        ("POST", "/api/_mirage/rewind") => Some(res_resp(rt.rewind_live())),
        ("POST", "/api/_mirage/admit_scar") => {
            Some(match cmd_world_admit_scar(world_dir, &req.body) {
                Ok(res) => {
                    let sid = res
                        .get("scar_id")
                        .and_then(|v| v.as_str())
                        .unwrap_or("")
                        .to_string();
                    let _ = rt.emit_trace(
                        "ADMIT_SCAR",
                        JsonVal::obj(vec![("scar_id", JsonVal::Str(sid))]),
                    );
                    json_resp(200, res)
                }
                Err(e) => err_resp(e),
            })
        }
        _ => None,
    }
}

fn handle_admin_routes(rt: &mut OrganismRuntime, req: &HttpRequest) -> Option<HttpResponse> {
    match (req.method.as_str(), req.path.as_str()) {
        ("GET", "/api/_mirage/status") => Some(res_resp(rt.status_json())),
        (_, "/api/_mirage/state") => Some(handle_state_endpoint(rt, req)),
        ("POST", "/api/_mirage/revoke") => {
            let jv = body_json(req);
            let cid = jv.get("cred_id").and_then(|v| v.as_str()).unwrap_or("");
            Some(res_resp(rt.revoke_cred(cid)))
        }
        ("POST", "/api/_mirage/excise") => {
            let jv = body_json(req);
            let seq = jv
                .get("seq")
                .and_then(|v| v.as_i64())
                .and_then(|n| u64::try_from(n).ok())
                .unwrap_or(0);
            Some(res_resp(rt.excise_event(seq)))
        }
        ("POST", "/api/_mirage/check_noninterference") => {
            let jv = body_json(req);
            let slot = jv.get("slot").and_then(|v| v.as_str()).unwrap_or("");
            let a1 = jv
                .get("args_real")
                .and_then(|v| v.as_arr())
                .map(|a| a.to_vec())
                .unwrap_or_default();
            let a2 = jv
                .get("args_scrubbed")
                .and_then(|v| v.as_arr())
                .map(|a| a.to_vec())
                .unwrap_or_default();
            Some(res_resp(rt.check_noninterference(slot, &a1, &a2)))
        }
        _ => None,
    }
}

fn handle_request(
    rt: &mut OrganismRuntime,
    world_dir: &Path,
    req: &HttpRequest,
) -> (HttpResponse, bool) {
    if req.method == "POST" && req.path == "/api/_mirage/shutdown" {
        let body = JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("shutdown", JsonVal::Bool(true)),
        ]);
        return (json_resp(200, body), true);
    }
    if let Some(resp) = handle_admin_routes(rt, req) {
        return (resp, false);
    }
    if let Some(resp) = handle_lifecycle_control(rt, world_dir, req) {
        return (resp, false);
    }
    if req.method == "POST"
        && let Some(slot_id) = req.path.strip_prefix("/api/call/")
    {
        return (handle_slot_call(rt, slot_id, req), false);
    }
    let err = MirageError::new(
        "SRV404_ROUTE",
        format!("Unknown route {} {}", req.method, req.path),
    );
    (json_resp(404, err.to_json()), false)
}

pub fn run_serve(
    world_dir: &Path,
    host: &str,
    port: u16,
    max_budget: i64,
    trace_path: Option<PathBuf>,
) -> Result<(), MirageError> {
    let mut rt = OrganismRuntime::open(world_dir, max_budget, trace_path)?;
    let listener = TcpListener::bind(format!("{host}:{port}"))
        .map_err(|e| MirageError::new("SRV002_BIND", format!("Bind {host}:{port} failed: {e}")))?;
    let local = listener
        .local_addr()
        .map_err(|e| MirageError::new("SRV002_BIND", format!("local_addr failed: {e}")))?;
    println!("MIRAGE_DAEMON_READY http://{}:{}", host, local.port());
    for stream in listener.incoming().flatten() {
        let mut s = stream;
        let Some(req) = parse_http_request(&mut s) else {
            continue;
        };
        let (resp, stop) = handle_request(&mut rt, world_dir, &req);
        write_http_response(&mut s, &resp);
        if stop {
            break;
        }
    }
    Ok(())
}
