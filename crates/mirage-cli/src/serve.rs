use crate::commands::{cmd_world_admit_scar, cmd_world_fuzz, cmd_world_rollback, cmd_world_swap};
use crate::http::{HttpRequest, HttpResponse, parse_http_request, write_http_response};
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_world::organism::{CallRequest, OrganismRuntime, StateInput};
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
        "W012_RECOVERY" => 503,
        "E020_REVOKED_CREDENTIAL" => 403,
        "E021_BUDGET_QUOTA" => 429,
        "W007_UNKNOWN_BOX" | "W011_EXCISE_SEQ" => 404,
        _ => 400,
    };
    json_resp(status, err.to_json())
}

fn invalid_dependency(key: &str) -> MirageError {
    MirageError::new("W014_DEPENDENCY", format!("Invalid {key}"))
}

fn key_list(jv: &JsonVal, key: &str) -> Result<Vec<String>, MirageError> {
    let Some(raw) = jv.get(key) else {
        return Ok(Vec::new());
    };
    raw.as_arr()
        .ok_or_else(|| invalid_dependency(key))?
        .iter()
        .map(|x| {
            x.as_str()
                .map(String::from)
                .ok_or_else(|| invalid_dependency(key))
        })
        .collect()
}

fn input_index(v: &JsonVal) -> Result<usize, MirageError> {
    v.as_i64()
        .and_then(|n| usize::try_from(n).ok())
        .ok_or_else(|| invalid_dependency("state argument index"))
}

fn state_inputs(jv: &JsonVal) -> Result<Vec<StateInput>, MirageError> {
    let Some(raw) = jv.get("state_inputs") else {
        return Ok(Vec::new());
    };
    let invalid = || invalid_dependency("state_inputs");
    raw.as_arr()
        .ok_or_else(invalid)?
        .iter()
        .map(|binding| {
            Ok(StateInput {
                index: input_index(binding.get("index").ok_or_else(invalid)?)?,
                key: binding
                    .get("key")
                    .and_then(JsonVal::as_str)
                    .ok_or_else(invalid)?
                    .to_string(),
            })
        })
        .collect()
}

fn parse_call_req(
    slot_id: &str,
    req: &HttpRequest,
) -> Result<(CallRequest, Vec<StateInput>), MirageError> {
    let jv = if req.body.trim().is_empty() {
        JsonVal::obj(vec![])
    } else {
        parse_json(&req.body)?
    };
    let args = jv
        .as_arr()
        .or_else(|| jv.get("args").and_then(JsonVal::as_arr))
        .unwrap_or_default();
    let cred_id = jv
        .get("cred_id")
        .and_then(JsonVal::as_str)
        .map(String::from)
        .or_else(|| req.headers.get("x-cred-id").cloned());
    let state_key = match jv.get("state_key") {
        None | Some(JsonVal::Null) => None,
        Some(v) => Some(
            v.as_str()
                .ok_or_else(|| invalid_dependency("state_key"))?
                .to_string(),
        ),
    };
    let state_arg_index = match jv.get("state_arg_index") {
        None | Some(JsonVal::Null) => None,
        Some(v) => Some(input_index(v)?),
    };
    let call = CallRequest {
        slot_id: slot_id.to_string(),
        args: args.to_vec(),
        cred_id,
        budget_cost: jv.get("budget_cost").and_then(|v| v.as_i64()).unwrap_or(0),
        state_key,
        read_keys: key_list(&jv, "read_keys")?,
        write_keys: key_list(&jv, "write_keys")?,
        state_arg_index,
        record_wal: jv
            .get("record_wal")
            .and_then(|v| v.as_bool())
            .unwrap_or(true),
    };
    Ok((call, state_inputs(&jv)?))
}

fn handle_slot_call(rt: &mut OrganismRuntime, slot_id: &str, req: &HttpRequest) -> HttpResponse {
    let (call, inputs) = match parse_call_req(slot_id, req) {
        Ok(c) => c,
        Err(e) => return err_resp(e),
    };
    match rt.call_slot_with_inputs(&call, &inputs) {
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
                ("dependencies", out.dependencies),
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
                    if let Err(e) = rt.emit_trace(
                        "STAGE",
                        JsonVal::obj(vec![("box", JsonVal::Str(box_id.to_string()))]),
                    ) {
                        return Some(err_resp(e));
                    }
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
                    if ok && let Err(e) = rt.emit_trace("FUZZ_PASS", JsonVal::obj(vec![])) {
                        return Some(err_resp(e));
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
                if let Err(e) = rt.emit_trace("ROLLBACK_DRAFT", JsonVal::obj(vec![])) {
                    return Some(err_resp(e));
                }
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
                    if let Err(e) = rt.emit_trace(
                        "ADMIT_SCAR",
                        JsonVal::obj(vec![("scar_id", JsonVal::Str(sid))]),
                    ) {
                        return Some(err_resp(e));
                    }
                    json_resp(200, res)
                }
                Err(e) => err_resp(e),
            })
        }
        _ => None,
    }
}

fn handle_admin_routes(
    rt: &mut OrganismRuntime,
    req: &HttpRequest,
) -> Option<(HttpResponse, bool)> {
    match (req.method.as_str(), req.path.as_str()) {
        ("GET", "/api/_mirage/status") => Some((res_resp(rt.status_json()), false)),
        (_, "/api/_mirage/state") => Some((handle_state_endpoint(rt, req), false)),
        ("POST", "/api/_mirage/revoke") => {
            let jv = body_json(req);
            let cid = jv.get("cred_id").and_then(|v| v.as_str()).unwrap_or("");
            Some((res_resp(rt.revoke_cred(cid)), false))
        }
        ("POST", "/api/_mirage/excise") => {
            let jv = body_json(req);
            let seq = jv
                .get("seq")
                .and_then(|v| v.as_i64())
                .and_then(|n| u64::try_from(n).ok())
                .unwrap_or(0);
            Some(
                match rt.excise_with_assertion(seq, jv.get("forbidden_assertion")) {
                    Ok(v) => (json_resp(200, v), false),
                    Err(e) => {
                        let stop = e.code == "W012_RECOVERY";
                        (err_resp(e), stop)
                    }
                },
            )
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
            Some((res_resp(rt.check_noninterference(slot, &a1, &a2)), false))
        }
        _ => None,
    }
}

pub fn is_loopback_host(host: &str) -> bool {
    matches!(host, "127.0.0.1" | "localhost" | "::1" | "[::1]")
}

pub fn validate_bind_auth(host: &str, admin_token: Option<&str>) -> Result<(), MirageError> {
    if !is_loopback_host(host) && admin_token.is_none_or(str::is_empty) {
        return Err(MirageError::new(
            "SRV003_AUTH_REQUIRED",
            format!("Non-loopback bind '{host}' requires --admin-token or MIRAGE_ADMIN_TOKEN"),
        ));
    }
    Ok(())
}

fn ct_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (&x, &y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
}

fn authorize_admin(req: &HttpRequest, admin_token: Option<&str>) -> Option<HttpResponse> {
    if !req.path.starts_with("/api/_mirage/") {
        return None;
    }
    let expected = admin_token.filter(|t| !t.is_empty())?;
    let provided = req.headers.get("x-mirage-admin-token").map(String::as_str);
    if provided.is_some_and(|tok| ct_eq(tok.as_bytes(), expected.as_bytes())) {
        return None;
    }
    Some(json_resp(
        401,
        MirageError::new(
            "SRV401_UNAUTHORIZED",
            "Missing or invalid X-Mirage-Admin-Token header",
        )
        .to_json(),
    ))
}

fn handle_request(
    rt: &mut OrganismRuntime,
    world_dir: &Path,
    req: &HttpRequest,
    admin_token: Option<&str>,
) -> (HttpResponse, bool) {
    if let Some(resp) = authorize_admin(req, admin_token) {
        return (resp, false);
    }
    if req.method == "POST" && req.path == "/api/_mirage/shutdown" {
        return (
            json_resp(
                200,
                JsonVal::obj(vec![
                    ("ok", JsonVal::Bool(true)),
                    ("shutdown", JsonVal::Bool(true)),
                ]),
            ),
            true,
        );
    }
    if let Some(res) = handle_admin_routes(rt, req) {
        return res;
    }
    if let Some(resp) = handle_lifecycle_control(rt, world_dir, req) {
        let stop = resp.status == 503;
        return (resp, stop);
    }
    if req.method == "POST"
        && let Some(slot_id) = req.path.strip_prefix("/api/call/")
    {
        return (handle_slot_call(rt, slot_id, req), false);
    }
    (
        json_resp(
            404,
            MirageError::new(
                "SRV404_ROUTE",
                format!("Unknown route {} {}", req.method, req.path),
            )
            .to_json(),
        ),
        false,
    )
}

pub fn run_serve(
    world_dir: &Path,
    host: &str,
    port: u16,
    max_budget: i64,
    trace_path: Option<PathBuf>,
) -> Result<(), MirageError> {
    run_serve_with_auth(world_dir, host, port, max_budget, trace_path, None)
}

pub fn run_serve_with_auth(
    world_dir: &Path,
    host: &str,
    port: u16,
    max_budget: i64,
    trace_path: Option<PathBuf>,
    admin_token: Option<String>,
) -> Result<(), MirageError> {
    validate_bind_auth(host, admin_token.as_deref())?;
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
        let (resp, stop) = handle_request(&mut rt, world_dir, &req, admin_token.as_deref());
        write_http_response(&mut s, &resp);
        if stop {
            break;
        }
    }
    Ok(())
}
