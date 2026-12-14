use crate::commands::cmd_world_status;
use crate::compare::safe_compare_name;
use crate::http::{HttpRequest, HttpResponse, query_param};
use crate::memory::{
    cmd_memory_context, cmd_memory_drift, cmd_memory_put, cmd_memory_reopen, cmd_memory_resolve,
    cmd_memory_speculate, cmd_memory_status, parse_events_input,
};
use crate::phase2::{
    cmd_world_obligate_approve, cmd_world_obligate_review, cmd_world_obligate_verify,
};
use mirage_core::error::MirageError;
use mirage_core::fs_lock::atomic_write_json;
use mirage_core::json::{JsonVal, parse_json};
use mirage_memory::log::MemoryStore;
use mirage_memory::model::{Authority, FactEvent, FactOp, NodeKind, mem_err};
use mirage_memory::query::ContextOptions;
use std::fs;
use std::path::{Path, PathBuf};

pub fn json_resp(status: u16, body: JsonVal) -> HttpResponse {
    HttpResponse::json(status, body.to_compact_string())
}

pub fn api_err(err: MirageError) -> HttpResponse {
    let status = match err.code.as_str() {
        "SRV401_UNAUTHORIZED" => 401,
        "W020_OWNER_REQUIRED" => 403,
        "M003_NOT_INITIALIZED" => 404,
        _ => 400,
    };
    json_resp(status, err.to_json())
}

fn owner_token(req: &HttpRequest) -> Option<&str> {
    req.headers
        .get("x-mirage-owner-token")
        .map(String::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
}

fn parse_body(req: &HttpRequest) -> Result<JsonVal, MirageError> {
    if req.body.trim().is_empty() {
        return Ok(JsonVal::obj(vec![]));
    }
    parse_json(&req.body)
}

fn req_str<'a>(jv: &'a JsonVal, key: &str) -> Result<&'a str, MirageError> {
    jv.get(key)
        .and_then(JsonVal::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .ok_or_else(|| mem_err(format!("Missing required string field '{key}'")))
}

fn safe_proposal_path(dir: &Path, raw: &str) -> Result<(String, PathBuf), MirageError> {
    let name = raw.trim();
    let valid_ext = name.ends_with(".jsonl") || name.ends_with(".json");
    let has_sep = name.contains('/') || name.contains('\\') || name.contains("..");
    if name.is_empty() || !valid_ext || has_sep || name.starts_with('.') {
        return Err(mem_err(format!("Invalid proposal filename '{raw}'")));
    }
    let path = dir.join(".mirage").join("proposals").join(name);
    Ok((name.to_string(), path))
}

fn list_staged_proposals(dir: &Path) -> Vec<JsonVal> {
    let pdir = dir.join(".mirage").join("proposals");
    let Ok(entries) = fs::read_dir(&pdir) else {
        return Vec::new();
    };
    let mut names = Vec::new();
    for entry in entries.flatten() {
        if let Some(name) = entry.file_name().to_str()
            && (name.ends_with(".jsonl") || name.ends_with(".json"))
            && !name.starts_with('.')
        {
            names.push(name.to_string());
        }
    }
    names.sort();
    names
        .into_iter()
        .filter_map(|name| {
            let raw = fs::read_to_string(pdir.join(&name)).ok()?;
            let count = parse_events_input(&raw)
                .map(|v| v.len() as i64)
                .unwrap_or(0);
            Some(JsonVal::obj(vec![
                ("name", JsonVal::Str(name)),
                ("event_count", JsonVal::Int(count)),
                ("events_json", JsonVal::Str(raw)),
            ]))
        })
        .collect()
}

fn list_comparisons(dir: &Path) -> Vec<JsonVal> {
    let cdir = dir.join(".mirage").join("comparisons");
    let Ok(entries) = fs::read_dir(&cdir) else {
        return Vec::new();
    };
    let mut names = Vec::new();
    for entry in entries.flatten() {
        if let Some(name) = entry.file_name().to_str()
            && name.ends_with(".json")
            && !name.starts_with('.')
        {
            names.push(name.to_string());
        }
    }
    names.sort();
    names
        .into_iter()
        .filter_map(|fname| {
            let raw = fs::read_to_string(cdir.join(&fname)).ok()?;
            let mut jv = parse_json(&raw).ok()?;
            let stem = fname.trim_end_matches(".json").to_string();
            if let JsonVal::Obj(map) = &mut jv
                && map.get("name").and_then(JsonVal::as_str).is_none()
            {
                map.insert("name".to_string(), JsonVal::Str(stem));
            }
            Some(jv)
        })
        .collect()
}

fn load_world_overlay(dir: &Path) -> JsonVal {
    if !dir.join(".mirage").join("world.json").exists() {
        return JsonVal::Null;
    }
    let status = cmd_world_status(dir).unwrap_or_else(|e| e.to_json());
    let review = cmd_world_obligate_review(dir, None).unwrap_or_else(|e| e.to_json());
    let verify = cmd_world_obligate_verify(dir, None, None).unwrap_or_else(|e| e.to_json());
    JsonVal::obj(vec![
        ("status", status),
        ("review", review),
        ("verify", verify),
    ])
}

fn project_name(dir: &Path) -> String {
    let resolved = dir.canonicalize().unwrap_or_else(|_| dir.to_path_buf());
    resolved
        .file_name()
        .and_then(|n| n.to_str())
        .filter(|s| !s.is_empty())
        .unwrap_or("mirage-app")
        .to_string()
}

fn handle_health(dir: &Path) -> HttpResponse {
    match cmd_memory_status(dir) {
        Ok(st) => json_resp(
            200,
            JsonVal::obj(vec![
                ("ok", JsonVal::Bool(true)),
                (
                    "facts_sha256",
                    st.get("facts_sha256").cloned().unwrap_or(JsonVal::Null),
                ),
                (
                    "latest_tx",
                    st.get("latest_tx").cloned().unwrap_or(JsonVal::Int(0)),
                ),
            ]),
        ),
        Err(e) => api_err(e),
    }
}

fn handle_snapshot(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let include_superseded = query_param(&req.query, "include_superseded")
        .is_some_and(|v| v == "1" || v.eq_ignore_ascii_case("true"));
    let as_of = query_param(&req.query, "as_of").and_then(|s| s.parse::<i64>().ok());
    let opts = ContextOptions {
        focus: None,
        depth: 2,
        as_of,
        valid_at: None,
        include_superseded,
        compact: false,
    };
    let status = match cmd_memory_status(dir) {
        Ok(v) => v,
        Err(e) => return api_err(e),
    };
    let ctx = match cmd_memory_context(dir, &opts) {
        Ok(v) => v,
        Err(e) => return api_err(e),
    };
    let drift = match cmd_memory_drift(dir) {
        Ok(v) => v,
        Err(e) => return api_err(e),
    };
    let proposals = list_staged_proposals(dir);
    let comparisons = list_comparisons(dir);
    let world = load_world_overlay(dir);
    json_resp(
        200,
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("project_name", JsonVal::Str(project_name(dir))),
            ("status", status),
            ("context", ctx),
            ("drift", drift),
            ("proposals", JsonVal::Arr(proposals)),
            ("comparisons", JsonVal::Arr(comparisons)),
            ("world", world),
        ]),
    )
}

fn handle_resolve(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let qid = req_str(&jv, "question_id")?;
        let choice = req_str(&jv, "choice")?;
        let rationale = req_str(&jv, "rationale")?;
        let dec_id = jv.get("decision_id").and_then(JsonVal::as_str);
        cmd_memory_resolve(dir, qid, dec_id, choice, rationale, owner_token(req))
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

fn handle_reopen(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let qid = req_str(&jv, "question_id")?;
        let dec_id = jv.get("decision_id").and_then(JsonVal::as_str);
        let rationale = jv
            .get("rationale")
            .and_then(JsonVal::as_str)
            .unwrap_or("Reopened from Mirage UI");
        cmd_memory_reopen(dir, qid, dec_id, rationale, owner_token(req))
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

fn handle_retire_impl(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let id = req_str(&jv, "id")?;
        let reason = jv
            .get("reason")
            .and_then(JsonVal::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .unwrap_or("Retired missing implementation link from Mirage UI");
        let ev = FactEvent {
            tx: 0,
            recorded_at_ms: 0,
            valid_from_ms: 0,
            valid_to_ms: None,
            actor: "owner".to_string(),
            op: FactOp::Retract {
                target_kind: "node".to_string(),
                target_id: id.to_string(),
                reason: reason.to_string(),
            },
        };
        let committed = MemoryStore::open(dir).append_events(vec![ev], owner_token(req))?;
        let tx = committed.last().map(|e| e.tx).unwrap_or(0);
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("retired_id", JsonVal::Str(id.to_string())),
            ("latest_tx", JsonVal::Int(tx)),
        ]))
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

fn load_events_payload(dir: &Path, jv: &JsonVal) -> Result<(String, Option<PathBuf>), MirageError> {
    if let Some(raw) = jv
        .get("events_json")
        .and_then(JsonVal::as_str)
        .filter(|s| !s.trim().is_empty())
    {
        let staged = match jv.get("proposal_name").and_then(JsonVal::as_str) {
            Some(name) if !name.trim().is_empty() => Some(safe_proposal_path(dir, name)?.1),
            _ => None,
        };
        return Ok((raw.to_string(), staged));
    }
    let name = req_str(jv, "proposal_name")?;
    let (_, path) = safe_proposal_path(dir, name)?;
    let raw = fs::read_to_string(&path)
        .map_err(|e| mem_err(format!("Read proposal '{name}' failed: {e}")))?;
    Ok((raw, Some(path)))
}

fn handle_speculate(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let (raw, _) = load_events_payload(dir, &jv)?;
        cmd_memory_speculate(dir, &raw)
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

fn handle_apply_proposal(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let (raw, staged_path) = load_events_payload(dir, &jv)?;
        let out = cmd_memory_put(dir, &raw, owner_token(req))?;
        if let Some(path) = staged_path
            && path.exists()
        {
            let _ = fs::remove_file(path);
        }
        Ok(out)
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

fn handle_discard_proposal(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let raw_name = req_str(&jv, "proposal_name")?;
        let (name, path) = safe_proposal_path(dir, raw_name)?;
        if !path.exists() {
            return Err(mem_err(format!("Proposal '{name}' not found")));
        }
        fs::remove_file(&path)
            .map_err(|e| MirageError::new("IO010_WRITE", format!("Remove proposal failed: {e}")))?;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("discarded", JsonVal::Str(name)),
        ]))
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

fn handle_approve_obligations(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let rationale = req_str(&jv, "rationale")?;
        let all = jv
            .get("all_provisional")
            .and_then(JsonVal::as_bool)
            .unwrap_or(false);
        let ids: Vec<String> = jv
            .get("ids")
            .and_then(JsonVal::as_arr)
            .map(|arr| {
                arr.iter()
                    .filter_map(JsonVal::as_str)
                    .map(String::from)
                    .collect()
            })
            .unwrap_or_default();
        let target = if all || ids.is_empty() {
            None
        } else {
            Some(ids.as_slice())
        };
        cmd_world_obligate_approve(dir, target, rationale, owner_token(req))
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

fn comparison_decision_op(safe: &str, title: String, choice: String, rationale: &str) -> FactOp {
    FactOp::AssertNode {
        id: format!("dec_cmp_{safe}"),
        kind: NodeKind::Decision,
        authority: Authority::Authorized,
        payload: JsonVal::obj(vec![
            ("title", JsonVal::Str(title)),
            ("choice", JsonVal::Str(choice)),
            ("rationale", JsonVal::Str(rationale.to_string())),
            ("comparison", JsonVal::Str(safe.to_string())),
        ]),
    }
}

fn build_comparison_event(
    safe: &str,
    verdict: &str,
    rationale: &str,
    report: &JsonVal,
) -> Result<(FactEvent, &'static str), MirageError> {
    let cand = report
        .get("candidate")
        .and_then(JsonVal::as_str)
        .unwrap_or("candidate");
    let matched = report
        .get("matched_cases")
        .and_then(JsonVal::as_i64)
        .unwrap_or(0);
    let total = report
        .get("total_cases")
        .and_then(JsonVal::as_i64)
        .unwrap_or(0);
    let (op, next_status) = match verdict {
        "approve_swap" => (
            comparison_decision_op(
                safe,
                format!("Approved swap for comparison '{safe}'"),
                format!("Promote {cand} ({matched}/{total} matched)"),
                rationale,
            ),
            "approved",
        ),
        "accept_change" => (
            comparison_decision_op(
                safe,
                format!("Accepted behavioral change in '{safe}'"),
                format!("Accept {cand} behavior over baseline"),
                rationale,
            ),
            "accepted",
        ),
        "flag_bug" => (
            FactOp::AssertNode {
                id: format!("obs_cmp_{safe}"),
                kind: NodeKind::Observation,
                authority: Authority::Observed,
                payload: JsonVal::obj(vec![
                    (
                        "title",
                        JsonVal::Str(format!("Shadow mismatch flagged in '{safe}'")),
                    ),
                    ("evidence", JsonVal::Str(rationale.to_string())),
                    ("comparison", JsonVal::Str(safe.to_string())),
                ]),
            },
            "flagged_bug",
        ),
        _ => return Err(mem_err(format!("Unknown comparison verdict '{verdict}'"))),
    };
    Ok((
        FactEvent {
            tx: 0,
            recorded_at_ms: 0,
            valid_from_ms: 0,
            valid_to_ms: None,
            actor: "owner".to_string(),
            op,
        },
        next_status,
    ))
}

fn handle_comparison_decide(dir: &Path, req: &HttpRequest) -> HttpResponse {
    let res = (|| -> Result<JsonVal, MirageError> {
        let jv = parse_body(req)?;
        let safe = safe_compare_name(req_str(&jv, "name")?)?;
        let verdict = req_str(&jv, "verdict")?;
        let rationale = req_str(&jv, "rationale")?;
        let path = dir
            .join(".mirage")
            .join("comparisons")
            .join(format!("{safe}.json"));
        let raw = fs::read_to_string(&path)
            .map_err(|_| mem_err(format!("Comparison '{safe}' not found")))?;
        let mut report = parse_json(&raw)?;
        let (ev, next_status) = build_comparison_event(&safe, verdict, rationale, &report)?;
        let committed = MemoryStore::open(dir).append_events(vec![ev], owner_token(req))?;
        if let JsonVal::Obj(map) = &mut report {
            map.insert(
                "review_status".to_string(),
                JsonVal::Str(next_status.to_string()),
            );
            map.insert(
                "review_rationale".to_string(),
                JsonVal::Str(rationale.to_string()),
            );
        }
        atomic_write_json(&path, &report)?;
        let tx = committed.last().map(|e| e.tx).unwrap_or(0);
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("name", JsonVal::Str(safe)),
            ("review_status", JsonVal::Str(next_status.to_string())),
            ("latest_tx", JsonVal::Int(tx)),
        ]))
    })();
    match res {
        Ok(v) => json_resp(200, v),
        Err(e) => api_err(e),
    }
}

pub fn dispatch_api(dir: &Path, req: &HttpRequest) -> Option<HttpResponse> {
    match (req.method.as_str(), req.path.as_str()) {
        ("GET", "/api/health") => Some(handle_health(dir)),
        ("GET", "/api/snapshot") => Some(handle_snapshot(dir, req)),
        ("POST", "/api/questions/resolve") => Some(handle_resolve(dir, req)),
        ("POST", "/api/questions/reopen") => Some(handle_reopen(dir, req)),
        ("POST", "/api/impl-links/retire") => Some(handle_retire_impl(dir, req)),
        ("POST", "/api/speculate") => Some(handle_speculate(dir, req)),
        ("POST", "/api/proposals/apply") => Some(handle_apply_proposal(dir, req)),
        ("POST", "/api/proposals/discard") => Some(handle_discard_proposal(dir, req)),
        ("POST", "/api/obligations/approve") => Some(handle_approve_obligations(dir, req)),
        ("POST", "/api/comparisons/decide") => Some(handle_comparison_decide(dir, req)),
        _ => None,
    }
}
