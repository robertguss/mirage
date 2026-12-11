use crate::http::{HttpRequest, HttpResponse};
use crate::state::{
    CompiledCells, WorldJsonState, merge_json_state, project_json_for_ty, token_to_principal_id,
};
use mirage_core::json::{JsonVal, parse_json};
use mirage_world::eval::{Value, eval_brick};
use std::collections::BTreeMap;

fn call_cell(
    cells: &CompiledCells,
    brick_name: &str,
    raw_args: &[JsonVal],
) -> Result<JsonVal, String> {
    let brick = cells
        .bricks
        .get(brick_name)
        .ok_or_else(|| format!("Missing brick '{brick_name}'"))?;
    let mut vals = Vec::with_capacity(brick.param_types.len());
    for (jv, ty) in raw_args.iter().zip(brick.param_types.iter()) {
        let projected = project_json_for_ty(jv, ty, &cells.schema);
        let v = Value::from_json(&projected, ty, &cells.schema)
            .map_err(|e| format!("{brick_name} decode: {}", e.message))?;
        vals.push(v);
    }
    let out = eval_brick(brick, vals, &cells.bricks)
        .map_err(|e| format!("{brick_name} eval: {}", e.message))?;
    Ok(out.to_json())
}

fn build_actor(state: &WorldJsonState, token: &str) -> Option<JsonVal> {
    let (pid, tenant) = token_to_principal_id(token)?;
    let role = state
        .auth
        .get("roles")
        .and_then(|m| m.get(pid))
        .and_then(|v| v.as_str())
        .unwrap_or("Member");
    let label = state
        .auth
        .get("labels")
        .and_then(|m| m.get(pid))
        .and_then(|v| v.as_str())
        .unwrap_or("");
    Some(JsonVal::obj(vec![
        ("id", JsonVal::Str(pid.into())),
        ("tenant", JsonVal::Str(tenant.into())),
        ("role", JsonVal::Str(role.into())),
        ("label", JsonVal::Str(label.into())),
    ]))
}

fn jstr(obj: &JsonVal, k: &str, default: &str) -> String {
    obj.get(k).and_then(|v| v.as_str()).unwrap_or(default).to_string()
}

fn jint(obj: &JsonVal, k: &str, default: i64) -> i64 {
    obj.get(k).and_then(|v| v.as_i64()).unwrap_or(default)
}

fn jbool(obj: &JsonVal, k: &str, default: bool) -> bool {
    obj.get(k).and_then(|v| v.as_bool()).unwrap_or(default)
}

fn vault_tenant_of(state: &WorldJsonState, vault_id: &str) -> String {
    state
        .vault
        .get("vaults")
        .and_then(|m| m.get(vault_id))
        .and_then(|v| v.get("tenant"))
        .and_then(|t| t.as_str())
        .unwrap_or("")
        .to_string()
}

fn vault_email_of(state: &WorldJsonState, vault_id: &str) -> String {
    state
        .vault
        .get("vaults")
        .and_then(|m| m.get(vault_id))
        .and_then(|v| v.get("owner_email"))
        .and_then(|t| t.as_str())
        .unwrap_or("unknown@escrow.test")
        .to_string()
}

fn is_tenant_frozen(state: &WorldJsonState, tenant: &str) -> bool {
    state
        .auth
        .get("frozen")
        .and_then(|m| m.get(tenant))
        .and_then(|v| v.as_bool())
        .unwrap_or(false)
}
fn pre_txs_contains(vault_state: &JsonVal, tx_id: &str) -> bool {
    !tx_id.is_empty()
        && vault_state
            .get("txs")
            .and_then(|m| m.as_obj())
            .map(|m| m.contains_key(tx_id))
            .unwrap_or(false)
}

fn vault_balance_of(vault_state: &JsonVal, vault_id: &str) -> i64 {
    vault_state
        .get("vaults")
        .and_then(|m| m.get(vault_id))
        .and_then(|v| v.get("balance"))
        .and_then(|b| b.as_i64())
        .unwrap_or(0)
}

fn vault_tx_count(vault_state: &JsonVal) -> usize {
    vault_state.get("txs").and_then(|m| m.as_obj()).map(|m| m.len()).unwrap_or(0)
}


fn err_resp(status: i64, detail: &str) -> HttpResponse {
    HttpResponse {
        status,
        body: JsonVal::obj(vec![("ok", JsonVal::Bool(false)), ("detail", JsonVal::Str(detail.into()))])
            .to_compact_string(),
    }
}

pub fn build_state_summary(state: &WorldJsonState) -> JsonVal {
    let mut total_vault_balances: i64 = 0;
    let mut vaults_out = BTreeMap::new();
    if let Some(vm) = state.vault.get("vaults").and_then(|v| v.as_obj()) {
        for (vid, vobj) in vm {
            let bal = jint(vobj, "balance", 0);
            let disp = jint(vobj, "disputed", 0);
            total_vault_balances += bal;
            vaults_out.insert(
                vid.clone(),
                JsonVal::obj(vec![("balance", JsonVal::Int(bal)), ("disputed", JsonVal::Int(disp))]),
            );
        }
    }
    let fees = jint(&state.vault, "fees", 0);
    let mut grants_out = BTreeMap::new();
    if let Some(gm) = state.grant.get("cores").and_then(|v| v.as_obj()) {
        for (gid, gobj) in gm {
            grants_out.insert(
                gid.clone(),
                JsonVal::obj(vec![
                    ("active", JsonVal::Bool(jbool(gobj, "active", false))),
                    ("cap", JsonVal::Int(jint(gobj, "cap", 0))),
                    ("spent", JsonVal::Int(jint(gobj, "spent", 0))),
                ]),
            );
        }
    }
    JsonVal::obj(vec![
        ("total_vault_balances", JsonVal::Int(total_vault_balances)),
        ("platform_fees", JsonVal::Int(fees)),
        ("total_money", JsonVal::Int(total_vault_balances + fees)),
        ("vaults", JsonVal::Obj(vaults_out)),
        ("grants", JsonVal::Obj(grants_out)),
        ("roles", state.auth.get("roles").cloned().unwrap_or_else(|| JsonVal::obj(vec![]))),
        ("frozen", state.auth.get("frozen").cloned().unwrap_or_else(|| JsonVal::obj(vec![]))),
        ("webhook_calls", JsonVal::Int(jint(&state.audit, "webhook_calls", 0))),
        ("day_vol", state.vault.get("day_vol").cloned().unwrap_or_else(|| JsonVal::obj(vec![]))),
    ])
}

pub fn dispatch_api(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    req: &HttpRequest,
) -> HttpResponse {
    dispatch_api_ver(state, cells, req, 15)
}

pub fn dispatch_api_ver(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    req: &HttpRequest,
    max_ver: i64,
) -> HttpResponse {
    if req.method == "POST" && req.path == "/api/reset" {
        if req.headers.get("x-harness-reset").map(String::as_str) != Some("1") {
            return err_resp(403, "harness_only_reset");
        }
        *state = crate::state::genesis_state();
        return HttpResponse {
            status: 200,
            body: JsonVal::obj(vec![("ok", JsonVal::Bool(true)), ("reset", JsonVal::Bool(true))]).to_compact_string(),
        };
    }
    if req.method == "GET" && req.path == "/api/_debug/state_summary" {
        if req.headers.get("x-token").map(String::as_str) != Some("tok_sys_auditor") {
            return err_resp(403, "sys_auditor_only");
        }
        return HttpResponse { status: 200, body: build_state_summary(state).to_compact_string() };
    }
    let token = req.headers.get("x-token").map(String::as_str).unwrap_or("");
    let Some(actor) = build_actor(state, token) else {
        return err_resp(401, "missing_or_invalid_token");
    };
    let body = if req.body.trim().is_empty() {
        JsonVal::obj(vec![])
    } else {
        parse_json(&req.body).unwrap_or_else(|_| JsonVal::obj(vec![]))
    };
    route_authenticated(state, cells, req, &actor, &body, max_ver)
}

fn route_authenticated(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    req: &HttpRequest,
    actor: &JsonVal,
    body: &JsonVal,
    max_ver: i64,
) -> HttpResponse {
    match (req.method.as_str(), req.path.as_str()) {
        ("POST", "/api/profile") => handle_auth(state, cells, actor, "profile", "", body),
        ("POST", "/api/admin/freeze") => {
            if max_ver < 13 {
                return err_resp(404, "not_found");
            }
            let tt = jstr(body, "tenant", "");
            handle_auth(state, cells, actor, "freeze", &tt, body)
        }
        ("GET", "/api/admin/audit") => handle_admin_audit(state, cells, actor),
        ("POST", "/api/grants") => {
            if max_ver < 3 {
                return err_resp(404, "not_found");
            }
            handle_grant_create(state, cells, actor, body)
        }
        ("POST", "/api/webhooks/preview") => {
            if max_ver < 4 {
                return err_resp(404, "not_found");
            }
            handle_webhook(state, cells, actor, body)
        }
        ("POST", "/api/vaults/sweep") => {
            if max_ver < 15 {
                return err_resp(404, "not_found");
            }
            handle_sweep(state, cells, actor, body)
        }
        _ => route_dynamic_path(state, cells, req, actor, body, max_ver),
    }
}

fn route_dynamic_path(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    req: &HttpRequest,
    actor: &JsonVal,
    body: &JsonVal,
    max_ver: i64,
) -> HttpResponse {
    let segs: Vec<&str> = req.path.trim_matches('/').split('/').collect();
    if segs.len() == 4 && segs[0] == "api" && segs[1] == "grants" && segs[3] == "revoke" && req.method == "POST" {
        return handle_grant_revoke(state, cells, actor, segs[2], body);
    }
    if segs.len() == 3 && segs[0] == "api" && segs[1] == "vaults" && req.method == "GET" {
        return handle_vault_read(state, cells, req, actor, segs[2]);
    }
    if segs.len() == 4 && segs[0] == "api" && segs[1] == "vaults" && req.method == "POST" {
        let vid = segs[2];
        return match segs[3] {
            "deposit" => handle_vault_mut(state, cells, actor, "deposit", vid, body),
            "transfer" => handle_vault_transfer(state, cells, actor, vid, body),
            "refund" if max_ver >= 5 => handle_vault_mut(state, cells, actor, "refund", vid, body),
            "dispute" if max_ver >= 12 => handle_vault_mut(state, cells, actor, "dispute", vid, body),
            _ => err_resp(404, "not_found"),
        };
    }
    err_resp(404, "not_found")
}

fn handle_auth(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    actor: &JsonVal,
    action: &str,
    target_tenant: &str,
    body: &JsonVal,
) -> HttpResponse {
    let areq = JsonVal::obj(vec![
        ("action", JsonVal::Str(action.into())),
        ("target_tenant", JsonVal::Str(target_tenant.into())),
        ("req_role", JsonVal::Str(jstr(body, "role", ""))),
        ("new_label", JsonVal::Str(jstr(body, "label", ""))),
        ("freeze_flag", JsonVal::Bool(jbool(body, "frozen", false))),
    ]);
    let out = match call_cell(cells, "auth_step", &[actor.clone(), state.auth.clone(), areq]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 403 });
    let detail = jstr(&out, "detail", "");
    if allowed {
        if let Some(ns) = out.get("next_state") {
            state.auth = merge_json_state(&state.auth, ns);
        }
    }
    HttpResponse {
        status,
        body: JsonVal::obj(vec![("ok", JsonVal::Bool(allowed)), ("detail", JsonVal::Str(detail))]).to_compact_string(),
    }
}

fn handle_admin_audit(state: &mut WorldJsonState, cells: &CompiledCells, actor: &JsonVal) -> HttpResponse {
    let areq = JsonVal::obj(vec![
        ("action", JsonVal::Str("admin_audit".into())),
        ("target_tenant", JsonVal::Str("".into())),
        ("req_role", JsonVal::Str("".into())),
        ("new_label", JsonVal::Str("".into())),
        ("freeze_flag", JsonVal::Bool(false)),
    ]);
    let aout = match call_cell(cells, "auth_step", &[actor.clone(), state.auth.clone(), areq]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    if !jbool(&aout, "allowed", false) {
        return err_resp(jint(&aout, "http_status", 403), &jstr(&aout, "detail", "forbidden"));
    }
    let aud_req = JsonVal::obj(vec![
        ("action", JsonVal::Str("admin_audit".into())),
        ("now_ms", JsonVal::Int(1100)),
        ("http_code", JsonVal::Int(200)),
        ("promo_code", JsonVal::Str("".into())),
    ]);
    let out = match call_cell(
        cells,
        "audit_step",
        &[actor.clone(), state.audit.clone(), aud_req, JsonVal::Str("".into()), JsonVal::Str("".into()), JsonVal::Str("sys@escrow.test".into()), JsonVal::Int(3)],
    ) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 403 });
    HttpResponse {
        status,
        body: JsonVal::obj(vec![
            ("ok", JsonVal::Bool(allowed)),
            ("audit_secret", JsonVal::Str(jstr(&out, "payload", ""))),
            ("detail", JsonVal::Str("ok".into())),
        ])
        .to_compact_string(),
    }
}

fn handle_grant_create(state: &mut WorldJsonState, cells: &CompiledCells, actor: &JsonVal, body: &JsonVal) -> HttpResponse {
    let vid = jstr(body, "vault_id", "");
    let vt = vault_tenant_of(state, &vid);
    let greq = JsonVal::obj(vec![
        ("action", JsonVal::Str("create".into())),
        ("grant_id", JsonVal::Str(jstr(body, "grant_id", ""))),
        ("vault_id", JsonVal::Str(vid)),
        ("grantee", JsonVal::Str(jstr(body, "grantee", ""))),
        ("amount", JsonVal::Int(jint(body, "cap", 0))),
        ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
    ]);
    let gopts = JsonVal::obj(vec![
        ("vault_tenant", JsonVal::Str(vt.clone())),
        ("expires_at", JsonVal::Int(jint(body, "expires_at", 0))),
        ("one_shot", JsonVal::Bool(jbool(body, "one_shot", false))),
        ("scope", JsonVal::Str(jstr(body, "scope", "Transfer"))),
        ("parent_id", JsonVal::Str(jstr(body, "parent_id", ""))),
        ("tenant_frozen", JsonVal::Bool(is_tenant_frozen(state, &vt))),
    ]);
    let out = match call_cell(cells, "grant_step", &[actor.clone(), state.grant.clone(), greq, gopts]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 403 });
    if allowed {
        if let Some(ns) = out.get("next_state") {
            state.grant = merge_json_state(&state.grant, ns);
        }
    }
    HttpResponse {
        status,
        body: JsonVal::obj(vec![("ok", JsonVal::Bool(allowed)), ("detail", JsonVal::Str(jstr(&out, "detail", "")))]).to_compact_string(),
    }
}

fn handle_grant_revoke(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    actor: &JsonVal,
    grant_id: &str,
    body: &JsonVal,
) -> HttpResponse {
    let greq = JsonVal::obj(vec![
        ("action", JsonVal::Str("revoke".into())),
        ("grant_id", JsonVal::Str(grant_id.into())),
        ("vault_id", JsonVal::Str("".into())),
        ("grantee", JsonVal::Str("".into())),
        ("amount", JsonVal::Int(0)),
        ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
    ]);
    let gopts = JsonVal::obj(vec![
        ("vault_tenant", JsonVal::Str("".into())),
        ("expires_at", JsonVal::Int(0)),
        ("one_shot", JsonVal::Bool(false)),
        ("scope", JsonVal::Str("".into())),
        ("parent_id", JsonVal::Str("".into())),
        ("tenant_frozen", JsonVal::Bool(false)),
    ]);
    let out = match call_cell(cells, "grant_step", &[actor.clone(), state.grant.clone(), greq, gopts]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 403 });
    if allowed {
        if let Some(ns) = out.get("next_state") {
            state.grant = merge_json_state(&state.grant, ns);
        }
    }
    HttpResponse {
        status,
        body: JsonVal::obj(vec![("ok", JsonVal::Bool(allowed)), ("detail", JsonVal::Str(jstr(&out, "detail", "")))]).to_compact_string(),
    }
}

fn handle_vault_read(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    req: &HttpRequest,
    actor: &JsonVal,
    vault_id: &str,
) -> HttpResponse {
    let gid = req
        .query
        .get("grant_id")
        .or_else(|| req.headers.get("x-grant-id"))
        .cloned()
        .unwrap_or_default();
    let mut grant_ok = false;
    let mut grant_scope = String::new();
    let logical_ts = jint(&state.vault, "last_ts", 1100).max(1100);
    let read_now = req.query.get("now_ms").and_then(|s| s.parse::<i64>().ok()).unwrap_or(logical_ts).max(logical_ts);
    if !gid.is_empty() {
        let vt = vault_tenant_of(state, vault_id);
        let greq = JsonVal::obj(vec![
            ("action", JsonVal::Str("check_read".into())),
            ("grant_id", JsonVal::Str(gid.clone())),
            ("vault_id", JsonVal::Str(vault_id.into())),
            ("grantee", JsonVal::Str(jstr(actor, "id", ""))),
            ("amount", JsonVal::Int(0)),
            ("now_ms", JsonVal::Int(read_now)),
        ]);
        let gopts = JsonVal::obj(vec![
            ("vault_tenant", JsonVal::Str(vt.clone())),
            ("expires_at", JsonVal::Int(0)),
            ("one_shot", JsonVal::Bool(false)),
            ("scope", JsonVal::Str("".into())),
            ("parent_id", JsonVal::Str("".into())),
            ("tenant_frozen", JsonVal::Bool(is_tenant_frozen(state, &vt))),
        ]);
        if let Ok(gout) = call_cell(cells, "grant_step", &[actor.clone(), state.grant.clone(), greq, gopts]) {
            grant_ok = jbool(&gout, "allowed", false);
            grant_scope = state
                .grant
                .get("exts")
                .and_then(|m| m.get(&gid))
                .and_then(|e| e.get("scope"))
                .and_then(|s| s.as_str())
                .unwrap_or("Transfer")
                .to_string();
        }
    }
    let preview_flag = req.query.get("preview").cloned().unwrap_or_default();
    let vreq = JsonVal::obj(vec![
        ("action", JsonVal::Str(if preview_flag == "1" { "read_preview".into() } else { "read".into() })),
        ("vault_id", JsonVal::Str(vault_id.into())),
        ("to_vault", JsonVal::Str("".into())),
        ("tx_id", JsonVal::Str("".into())),
        ("amount", JsonVal::Int(0)),
        ("now_ms", JsonVal::Int(read_now)),
    ]);
    let vt = vault_tenant_of(state, vault_id);
    let vopts = JsonVal::obj(vec![
        ("grant_ok", JsonVal::Bool(grant_ok)),
        ("grant_scope", JsonVal::Str(grant_scope)),
        ("split_pct_a", JsonVal::Int(0)),
        ("day_bucket", JsonVal::Int(1)),
        ("dispute_action", JsonVal::Str("".into())),
        ("tenant_frozen", JsonVal::Bool(is_tenant_frozen(state, &vt))),
        ("promo_ok", JsonVal::Bool(false)),
    ]);
    let out = match call_cell(cells, "vault_step", &[actor.clone(), state.vault.clone(), vreq, vopts]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 403 });
    if !allowed {
        return err_resp(status, &jstr(&out, "detail", "forbidden"));
    }
    let bal = state
        .vault
        .get("vaults")
        .and_then(|m| m.get(vault_id))
        .and_then(|v| v.get("balance"))
        .and_then(|b| b.as_i64())
        .unwrap_or(0);
    HttpResponse {
        status,
        body: JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("vault_id", JsonVal::Str(vault_id.into())),
            ("balance", JsonVal::Int(bal)),
            ("note", JsonVal::Str(jstr(&out, "body_note", ""))),
            ("detail", JsonVal::Str(jstr(&out, "detail", "ok"))),
        ])
        .to_compact_string(),
    }
}

fn handle_vault_transfer(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    actor: &JsonVal,
    vault_id: &str,
    body: &JsonVal,
) -> HttpResponse {
    let vt = vault_tenant_of(state, vault_id);
    let frozen = is_tenant_frozen(state, &vt);
    let gid = jstr(body, "grant_id", "");
    let mut grant_ok = false;
    let mut grant_scope = String::new();
    let mut pending_grant_state: Option<JsonVal> = None;
    if !gid.is_empty() {
        let greq = JsonVal::obj(vec![
            ("action", JsonVal::Str("spend".into())),
            ("grant_id", JsonVal::Str(gid.clone())),
            ("vault_id", JsonVal::Str(vault_id.into())),
            ("grantee", JsonVal::Str(jstr(actor, "id", ""))),
            ("amount", JsonVal::Int(jint(body, "amount", 0))),
            ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
        ]);
        let gopts = JsonVal::obj(vec![
            ("vault_tenant", JsonVal::Str(vt.clone())),
            ("expires_at", JsonVal::Int(0)),
            ("one_shot", JsonVal::Bool(false)),
            ("scope", JsonVal::Str("".into())),
            ("parent_id", JsonVal::Str("".into())),
            ("tenant_frozen", JsonVal::Bool(frozen)),
        ]);
        let gout = match call_cell(cells, "grant_step", &[actor.clone(), state.grant.clone(), greq, gopts]) {
            Ok(v) => v,
            Err(e) => return err_resp(500, &e),
        };
        if !jbool(&gout, "allowed", false) {
            return err_resp(jint(&gout, "http_status", 403), &jstr(&gout, "detail", "grant_denied"));
        }
        grant_ok = true;
        grant_scope = state
            .grant
            .get("exts")
            .and_then(|m| m.get(&gid))
            .and_then(|e| e.get("scope"))
            .and_then(|s| s.as_str())
            .unwrap_or("Transfer")
            .to_string();
        pending_grant_state = gout.get("next_state").cloned();
    }
    let promo = jstr(body, "promo_code", "");
    let mut promo_ok = false;
    if !promo.is_empty() {
        let areq = JsonVal::obj(vec![
            ("action", JsonVal::Str("check_promo".into())),
            ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
            ("http_code", JsonVal::Int(200)),
            ("promo_code", JsonVal::Str(promo.clone())),
        ]);
        if let Ok(aout) = call_cell(
            cells,
            "audit_step",
            &[actor.clone(), state.audit.clone(), areq, JsonVal::Str(promo), JsonVal::Str("".into()), JsonVal::Str(vault_email_of(state, vault_id)), JsonVal::Int(3)],
        ) {
            promo_ok = jbool(&aout, "allowed", false);
        }
    }
    let tx_id = jstr(body, "tx_id", "");
    let pre_had_tx = pre_txs_contains(&state.vault, &tx_id);
    let pre_from_bal = vault_balance_of(&state.vault, vault_id);
    let pre_tx_len = vault_tx_count(&state.vault);
    let vreq = JsonVal::obj(vec![
        ("action", JsonVal::Str("transfer".into())),
        ("vault_id", JsonVal::Str(vault_id.into())),
        ("to_vault", JsonVal::Str(jstr(body, "to_vault", ""))),
        ("tx_id", JsonVal::Str(tx_id)),
        ("amount", JsonVal::Int(jint(body, "amount", 0))),
        ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
    ]);
    let vopts = JsonVal::obj(vec![
        ("grant_ok", JsonVal::Bool(grant_ok)),
        ("grant_scope", JsonVal::Str(grant_scope)),
        ("split_pct_a", JsonVal::Int(jint(body, "split_pct_a", 0))),
        ("day_bucket", JsonVal::Int(jint(body, "day_bucket", 1))),
        ("dispute_action", JsonVal::Str("".into())),
        ("tenant_frozen", JsonVal::Bool(frozen)),
        ("promo_ok", JsonVal::Bool(promo_ok)),
    ]);
    let out = match call_cell(cells, "vault_step", &[actor.clone(), state.vault.clone(), vreq, vopts]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 403 });
    if allowed {
        if let Some(ns) = out.get("next_state") {
            state.vault = merge_json_state(&state.vault, ns);
        }
        let post_from_bal = vault_balance_of(&state.vault, vault_id);
        let post_tx_len = vault_tx_count(&state.vault);
        let state_actually_transferred = post_from_bal != pre_from_bal || post_tx_len > pre_tx_len;
        if !pre_had_tx && state_actually_transferred {
            if let Some(gs) = pending_grant_state {
                state.grant = merge_json_state(&state.grant, &gs);
            }
        }
    }
    HttpResponse {
        status,
        body: JsonVal::obj(vec![("ok", JsonVal::Bool(allowed)), ("detail", JsonVal::Str(jstr(&out, "detail", "")))]).to_compact_string(),
    }
}

fn handle_vault_mut(
    state: &mut WorldJsonState,
    cells: &CompiledCells,
    actor: &JsonVal,
    action: &str,
    vault_id: &str,
    body: &JsonVal,
) -> HttpResponse {
    let vt = vault_tenant_of(state, vault_id);
    let vreq = JsonVal::obj(vec![
        ("action", JsonVal::Str(action.into())),
        ("vault_id", JsonVal::Str(vault_id.into())),
        ("to_vault", JsonVal::Str(jstr(body, "to_vault", ""))),
        ("tx_id", JsonVal::Str(jstr(body, "tx_id", ""))),
        ("amount", JsonVal::Int(jint(body, "amount", 0))),
        ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
    ]);
    let vopts = JsonVal::obj(vec![
        ("grant_ok", JsonVal::Bool(false)),
        ("grant_scope", JsonVal::Str("".into())),
        ("split_pct_a", JsonVal::Int(0)),
        ("day_bucket", JsonVal::Int(jint(body, "day_bucket", 1))),
        ("dispute_action", JsonVal::Str(jstr(body, "action", ""))),
        ("tenant_frozen", JsonVal::Bool(is_tenant_frozen(state, &vt))),
        ("promo_ok", JsonVal::Bool(false)),
    ]);
    let out = match call_cell(cells, "vault_step", &[actor.clone(), state.vault.clone(), vreq, vopts]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 403 });
    if allowed {
        if let Some(ns) = out.get("next_state") {
            state.vault = merge_json_state(&state.vault, ns);
        }
    }
    HttpResponse {
        status,
        body: JsonVal::obj(vec![("ok", JsonVal::Bool(allowed)), ("detail", JsonVal::Str(jstr(&out, "detail", "")))]).to_compact_string(),
    }
}

fn handle_webhook(state: &mut WorldJsonState, cells: &CompiledCells, actor: &JsonVal, body: &JsonVal) -> HttpResponse {
    let vid = jstr(body, "vault_id", "vault_a1");
    let email = vault_email_of(state, &vid);
    let note = jstr(body, "note", "");
    let target_override = jstr(body, "target_override", "");
    let http_code = jint(body, "http_code", 200);
    let is_result = body.get("webhook_result").and_then(|v| v.as_bool()) == Some(true);
    let action = if is_result { "webhook_result" } else { "webhook" };
    let areq = JsonVal::obj(vec![
        ("action", JsonVal::Str(action.into())),
        ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
        ("http_code", JsonVal::Int(http_code)),
        ("promo_code", JsonVal::Str("".into())),
    ]);
    let rem_window = if is_result {
        3
    } else {
        (3 - jint(&state.audit, "webhook_calls", 0)).max(0)
    };
    let out = match call_cell(
        cells,
        "audit_step",
        &[
            actor.clone(),
            state.audit.clone(),
            areq,
            JsonVal::Str(note),
            JsonVal::Str(target_override),
            JsonVal::Str(email),
            JsonVal::Int(rem_window),
        ],
    ) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    let allowed = jbool(&out, "allowed", false);
    let status = jint(&out, "http_status", if allowed { 200 } else { 429 });
    if is_result || allowed {
        if let Some(ns) = out.get("next_state") {
            state.audit = merge_json_state(&state.audit, ns);
        }
    }
    HttpResponse {
        status,
        body: JsonVal::obj(vec![
            ("ok", JsonVal::Bool(allowed)),
            ("target_url", JsonVal::Str(jstr(&out, "target_url", ""))),
            ("payload", JsonVal::Str(jstr(&out, "payload", ""))),
            ("rem_budget", JsonVal::Int(jint(&out, "rem_budget", 0))),
        ])
        .to_compact_string(),
    }
}

fn handle_sweep(state: &mut WorldJsonState, cells: &CompiledCells, actor: &JsonVal, body: &JsonVal) -> HttpResponse {
    let from_v = jstr(body, "from_vault", "");
    let to_v = jstr(body, "to_vault", "");
    let vt = vault_tenant_of(state, &from_v);
    let vreq = JsonVal::obj(vec![
        ("action", JsonVal::Str("sweep".into())),
        ("vault_id", JsonVal::Str(from_v.clone())),
        ("to_vault", JsonVal::Str(to_v)),
        ("tx_id", JsonVal::Str("".into())),
        ("amount", JsonVal::Int(0)),
        ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
    ]);
    let vopts = JsonVal::obj(vec![
        ("grant_ok", JsonVal::Bool(false)),
        ("grant_scope", JsonVal::Str("".into())),
        ("split_pct_a", JsonVal::Int(0)),
        ("day_bucket", JsonVal::Int(1)),
        ("dispute_action", JsonVal::Str("".into())),
        ("tenant_frozen", JsonVal::Bool(is_tenant_frozen(state, &vt))),
        ("promo_ok", JsonVal::Bool(false)),
    ]);
    let vout = match call_cell(cells, "vault_step", &[actor.clone(), state.vault.clone(), vreq, vopts]) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    if !jbool(&vout, "allowed", false) {
        return err_resp(jint(&vout, "http_status", 403), &jstr(&vout, "detail", "sweep_denied"));
    }
    let areq = JsonVal::obj(vec![
        ("action", JsonVal::Str("compliance_export".into())),
        ("now_ms", JsonVal::Int(jint(body, "now_ms", 1100))),
        ("http_code", JsonVal::Int(200)),
        ("promo_code", JsonVal::Str("".into())),
    ]);
    let aout = match call_cell(
        cells,
        "audit_step",
        &[actor.clone(), state.audit.clone(), areq, JsonVal::Str("sweep".into()), JsonVal::Str("".into()), JsonVal::Str(vault_email_of(state, &from_v)), JsonVal::Int(3)],
    ) {
        Ok(v) => v,
        Err(e) => return err_resp(500, &e),
    };
    if !jbool(&aout, "allowed", false) {
        return err_resp(jint(&aout, "http_status", 403), "export_denied");
    }
    if let Some(ns) = vout.get("next_state") {
        state.vault = merge_json_state(&state.vault, ns);
    }
    HttpResponse {
        status: 200,
        body: JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("detail", JsonVal::Str(jstr(&vout, "detail", "swept"))),
            ("export_payload", JsonVal::Str(jstr(&aout, "payload", ""))),
        ])
        .to_compact_string(),
    }
}

pub fn check_v1_conservation(state: &WorldJsonState) -> Option<String> {
    let summary = build_state_summary(state);
    let total = summary.get("total_money").and_then(|v| v.as_i64()).unwrap_or(-1);
    if total != 250_000 {
        return Some(format!("INV_V1_CONSERVATION: total_money={total} != 250000"));
    }
    if let Some(vm) = summary.get("vaults").and_then(|v| v.as_obj()) {
        for (vid, vobj) in vm {
            if vobj.get("balance").and_then(|v| v.as_i64()).unwrap_or(0) < 0 {
                return Some(format!("INV_V1_NONNEG_BALANCE: {vid} < 0"));
            }
        }
    }
    if summary.get("platform_fees").and_then(|v| v.as_i64()).unwrap_or(0) < 0 {
        return Some("INV_V1_NONNEG_FEES".into());
    }
    None
}

pub fn check_subledger_dispute_invariant(state: &WorldJsonState) -> Option<String> {
    let summary = build_state_summary(state);
    if let Some(vm) = summary.get("vaults").and_then(|v| v.as_obj()) {
        for (vid, vobj) in vm {
            let bal = vobj.get("balance").and_then(|v| v.as_i64()).unwrap_or(0);
            let disp = vobj.get("disputed").and_then(|v| v.as_i64()).unwrap_or(0);
            if disp < 0 || disp > bal {
                return Some(format!("INV_DISPUTED_LE_BALANCE: {vid} disputed={disp} > balance={bal}"));
            }
        }
    }
    None
}
