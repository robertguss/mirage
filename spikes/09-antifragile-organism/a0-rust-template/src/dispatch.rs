use crate::audit::audit_step;
use crate::auth::auth_step;
use crate::grant::grant_step;
use crate::http::{HttpRequest, HttpResponse};
use crate::state::{WorldState, genesis_state, token_to_principal_id};
use crate::types::{AuditReq, AuthReq, GrantOpts, GrantReq, PrincipalCtx, VaultOpts, VaultReq};
use crate::vault::vault_step;
use serde_json::{Value, json};
use std::collections::BTreeMap;

fn build_actor(state: &WorldState, token: &str) -> Option<PrincipalCtx> {
    let (pid, tenant) = token_to_principal_id(token)?;
    let role = state.auth.roles.get(pid).cloned().unwrap_or_else(|| "Member".into());
    let label = state.auth.labels.get(pid).cloned().unwrap_or_default();
    Some(PrincipalCtx { id: pid.into(), tenant: tenant.into(), role, label })
}

fn sfield(v: &Value, k: &str, d: &str) -> String {
    v.get(k).and_then(|x| x.as_str()).unwrap_or(d).to_string()
}

fn ifield(v: &Value, k: &str, d: i64) -> i64 {
    v.get(k).and_then(|x| x.as_i64()).unwrap_or(d)
}

fn bfield(v: &Value, k: &str, d: bool) -> bool {
    v.get(k).and_then(|x| x.as_bool()).unwrap_or(d)
}

fn is_tenant_frozen(state: &WorldState, tenant: &str) -> bool {
    let v = serde_json::to_value(&state.auth).unwrap_or(Value::Null);
    v.get("frozen").and_then(|m| m.get(tenant)).and_then(|b| b.as_bool()).unwrap_or(false)
}

fn err_resp(status: i64, detail: &str) -> HttpResponse {
    HttpResponse { status, body: json!({"ok": false, "detail": detail}).to_string() }
}

pub fn build_state_summary(state: &WorldState) -> Value {
    let vs = serde_json::to_value(&state.vault).unwrap_or(Value::Null);
    let au = serde_json::to_value(&state.auth).unwrap_or(Value::Null);
    let mut total_vault_balances: i64 = 0;
    let mut vaults_out = BTreeMap::new();
    if let Some(vm) = vs.get("vaults").and_then(|x| x.as_object()) {
        for (vid, vobj) in vm {
            let bal = ifield(vobj, "balance", 0);
            let disp = ifield(vobj, "disputed", 0);
            total_vault_balances += bal;
            vaults_out.insert(vid.clone(), json!({"balance": bal, "disputed": disp}));
        }
    }
    let fees = state.vault.fees;
    let mut grants_out = BTreeMap::new();
    for (gid, g) in &state.grant.cores {
        grants_out.insert(gid.clone(), json!({"active": g.active, "cap": g.cap, "spent": g.spent}));
    }
    json!({
        "total_vault_balances": total_vault_balances,
        "platform_fees": fees,
        "total_money": total_vault_balances + fees,
        "vaults": vaults_out,
        "grants": grants_out,
        "roles": state.auth.roles,
        "frozen": au.get("frozen").cloned().unwrap_or_else(|| json!({})),
        "webhook_calls": state.audit.webhook_calls,
        "day_vol": vs.get("day_vol").cloned().unwrap_or_else(|| json!({}))
    })
}

const ACTIVE_VER: i64 = 15;

pub fn dispatch_api(state: &mut WorldState, req: &HttpRequest) -> HttpResponse {
    if req.method == "POST" && req.path == "/api/reset" {
        if req.headers.get("x-harness-reset").map(String::as_str) != Some("1") {
            return err_resp(403, "harness_only_reset");
        }
        *state = genesis_state();
        return HttpResponse { status: 200, body: json!({"ok": true, "reset": true}).to_string() };
    }
    if req.method == "GET" && req.path == "/api/_debug/state_summary" {
        if req.headers.get("x-token").map(String::as_str) != Some("tok_sys_auditor") {
            return err_resp(403, "sys_auditor_only");
        }
        return HttpResponse { status: 200, body: build_state_summary(state).to_string() };
    }
    let token = req.headers.get("x-token").map(String::as_str).unwrap_or("");
    let Some(actor) = build_actor(state, token) else {
        return err_resp(401, "missing_or_invalid_token");
    };
    let body: Value = if req.body.trim().is_empty() {
        json!({})
    } else {
        serde_json::from_str(&req.body).unwrap_or_else(|_| json!({}))
    };
    match (req.method.as_str(), req.path.as_str()) {
        ("POST", "/api/profile") => handle_auth(state, &actor, "profile", "", &body),
        ("POST", "/api/admin/freeze") if ACTIVE_VER >= 13 => handle_auth(state, &actor, "freeze", &sfield(&body, "tenant", ""), &body),
        ("GET", "/api/admin/audit") => handle_admin_audit(state, &actor),
        ("POST", "/api/grants") if ACTIVE_VER >= 3 => handle_grant_create(state, &actor, &body),
        ("POST", "/api/webhooks/preview") if ACTIVE_VER >= 4 => handle_webhook(state, &actor, &body),
        ("POST", "/api/vaults/sweep") if ACTIVE_VER >= 15 => handle_sweep(state, &actor, &body),
        _ => route_dynamic(state, req, &actor, &body),
    }
}

fn route_dynamic(state: &mut WorldState, req: &HttpRequest, actor: &PrincipalCtx, body: &Value) -> HttpResponse {
    let segs: Vec<&str> = req.path.trim_matches('/').split('/').collect();
    if segs.len() == 4 && segs[0] == "api" && segs[1] == "grants" && segs[3] == "revoke" && req.method == "POST" {
        return handle_grant_revoke(state, actor, segs[2], body);
    }
    if segs.len() == 3 && segs[0] == "api" && segs[1] == "vaults" && req.method == "GET" {
        return handle_vault_read(state, req, actor, segs[2]);
    }
    if segs.len() == 4 && segs[0] == "api" && segs[1] == "vaults" && req.method == "POST" {
        return match segs[3] {
            "deposit" => handle_vault_mut(state, actor, "deposit", segs[2], body),
            "transfer" => handle_vault_transfer(state, actor, segs[2], body),
            "refund" if ACTIVE_VER >= 5 => handle_vault_mut(state, actor, "refund", segs[2], body),
            "dispute" if ACTIVE_VER >= 12 => handle_vault_mut(state, actor, "dispute", segs[2], body),
            _ => err_resp(404, "not_found"),
        };
    }
    err_resp(404, "not_found")
}

fn handle_auth(state: &mut WorldState, actor: &PrincipalCtx, action: &str, target_tenant: &str, body: &Value) -> HttpResponse {
    let areq: AuthReq = serde_json::from_value(json!({
        "action": action,
        "target_tenant": target_tenant,
        "req_role": sfield(body, "role", ""),
        "new_label": sfield(body, "label", ""),
        "freeze_flag": bfield(body, "frozen", false)
    }))
    .unwrap();
    let out = auth_step(actor, &state.auth, &areq);
    if out.allowed {
        state.auth = out.next_state;
    }
    HttpResponse { status: out.http_status, body: json!({"ok": out.allowed, "detail": out.detail}).to_string() }
}

fn handle_admin_audit(state: &mut WorldState, actor: &PrincipalCtx) -> HttpResponse {
    let areq: AuthReq = serde_json::from_value(json!({
        "action": "admin_audit", "target_tenant": "", "req_role": "", "new_label": "", "freeze_flag": false
    }))
    .unwrap();
    let aout = auth_step(actor, &state.auth, &areq);
    if !aout.allowed {
        return err_resp(aout.http_status, &aout.detail);
    }
    let aud_req: AuditReq = serde_json::from_value(json!({
        "action": "admin_audit", "now_ms": 1100, "http_code": 200, "promo_code": ""
    }))
    .unwrap();
    let out = audit_step(actor, &state.audit, &aud_req, "", "", "sys@escrow.test", 3);
    HttpResponse {
        status: out.http_status,
        body: json!({"ok": out.allowed, "audit_secret": out.payload, "detail": "ok"}).to_string(),
    }
}

fn handle_grant_create(state: &mut WorldState, actor: &PrincipalCtx, body: &Value) -> HttpResponse {
    let vid = sfield(body, "vault_id", "");
    let vt = state.vault.vaults.get(&vid).map(|v| v.tenant.clone()).unwrap_or_default();
    let greq = GrantReq {
        action: "create".into(),
        grant_id: sfield(body, "grant_id", ""),
        vault_id: vid,
        grantee: sfield(body, "grantee", ""),
        amount: ifield(body, "cap", 0),
        now_ms: ifield(body, "now_ms", 1100),
    };
    let gopts: GrantOpts = serde_json::from_value(json!({
        "vault_tenant": vt,
        "expires_at": ifield(body, "expires_at", 0),
        "one_shot": bfield(body, "one_shot", false),
        "scope": sfield(body, "scope", "Transfer"),
        "parent_id": sfield(body, "parent_id", ""),
        "tenant_frozen": is_tenant_frozen(state, &vt)
    }))
    .unwrap();
    let out = grant_step(actor, &state.grant, &greq, &gopts);
    if out.allowed {
        state.grant = out.next_state;
    }
    HttpResponse { status: out.http_status, body: json!({"ok": out.allowed, "detail": out.detail}).to_string() }
}

fn handle_grant_revoke(state: &mut WorldState, actor: &PrincipalCtx, gid: &str, body: &Value) -> HttpResponse {
    let greq = GrantReq {
        action: "revoke".into(),
        grant_id: gid.into(),
        vault_id: "".into(),
        grantee: "".into(),
        amount: 0,
        now_ms: ifield(body, "now_ms", 1100),
    };
    let gopts: GrantOpts = serde_json::from_value(json!({
        "vault_tenant": "", "expires_at": 0, "one_shot": false, "scope": "", "parent_id": "", "tenant_frozen": false
    }))
    .unwrap();
    let out = grant_step(actor, &state.grant, &greq, &gopts);
    if out.allowed {
        state.grant = out.next_state;
    }
    HttpResponse { status: out.http_status, body: json!({"ok": out.allowed, "detail": out.detail}).to_string() }
}

fn grant_scope_of(state: &WorldState, gid: &str) -> String {
    let v = serde_json::to_value(&state.grant).unwrap_or(Value::Null);
    v.get("exts").and_then(|m| m.get(gid)).and_then(|e| e.get("scope")).and_then(|s| s.as_str()).unwrap_or("Transfer").to_string()
}

fn handle_vault_read(state: &mut WorldState, req: &HttpRequest, actor: &PrincipalCtx, vid: &str) -> HttpResponse {
    let gid = req.query.get("grant_id").or_else(|| req.headers.get("x-grant-id")).cloned().unwrap_or_default();
    let vt = state.vault.vaults.get(vid).map(|v| v.tenant.clone()).unwrap_or_default();
    let vs_json = serde_json::to_value(&state.vault).unwrap_or(Value::Null);
    let logical_ts = ifield(&vs_json, "last_ts", 1100).max(1100);
    let read_now = req.query.get("now_ms").and_then(|s| s.parse::<i64>().ok()).unwrap_or(logical_ts).max(logical_ts);
    let mut grant_ok = false;
    let mut grant_scope = String::new();
    if !gid.is_empty() {
        let greq = GrantReq { action: "check_read".into(), grant_id: gid.clone(), vault_id: vid.into(), grantee: actor.id.clone(), amount: 0, now_ms: read_now };
        let gopts: GrantOpts = serde_json::from_value(json!({
            "vault_tenant": vt, "expires_at": 0, "one_shot": false, "scope": "", "parent_id": "", "tenant_frozen": is_tenant_frozen(state, &vt)
        })).unwrap();
        let gout = grant_step(actor, &state.grant, &greq, &gopts);
        grant_ok = gout.allowed;
        grant_scope = grant_scope_of(state, &gid);
    }
    let action = if req.query.get("preview").map(String::as_str) == Some("1") { "read_preview" } else { "read" };
    let vreq = VaultReq { action: action.into(), vault_id: vid.into(), to_vault: "".into(), tx_id: "".into(), amount: 0, now_ms: read_now };
    let vopts: VaultOpts = serde_json::from_value(json!({
        "grant_ok": grant_ok, "grant_scope": grant_scope, "split_pct_a": 0, "day_bucket": 1, "dispute_action": "", "tenant_frozen": is_tenant_frozen(state, &vt), "promo_ok": false
    })).unwrap();
    let out = vault_step(actor, &state.vault, &vreq, &vopts);
    if !out.allowed {
        return err_resp(out.http_status, &out.detail);
    }
    let bal = state.vault.vaults.get(vid).map(|v| v.balance).unwrap_or(0);
    HttpResponse {
        status: out.http_status,
        body: json!({"ok": true, "vault_id": vid, "balance": bal, "note": out.body_note, "detail": out.detail}).to_string(),
    }
}

fn handle_vault_transfer(state: &mut WorldState, actor: &PrincipalCtx, vid: &str, body: &Value) -> HttpResponse {
    let vt = state.vault.vaults.get(vid).map(|v| v.tenant.clone()).unwrap_or_default();
    let frozen = is_tenant_frozen(state, &vt);
    let gid = sfield(body, "grant_id", "");
    let mut grant_ok = false;
    let mut grant_scope = String::new();
    let mut pending_grant = None;
    if !gid.is_empty() {
        let greq = GrantReq {
            action: "spend".into(),
            grant_id: gid.clone(),
            vault_id: vid.into(),
            grantee: actor.id.clone(),
            amount: ifield(body, "amount", 0),
            now_ms: ifield(body, "now_ms", 1100),
        };
        let gopts: GrantOpts = serde_json::from_value(json!({
            "vault_tenant": vt, "expires_at": 0, "one_shot": false, "scope": "", "parent_id": "", "tenant_frozen": frozen
        })).unwrap();
        let gout = grant_step(actor, &state.grant, &greq, &gopts);
        if !gout.allowed {
            return err_resp(gout.http_status, &gout.detail);
        }
        grant_ok = true;
        grant_scope = grant_scope_of(state, &gid);
        pending_grant = Some(gout.next_state);
    }
    let promo = sfield(body, "promo_code", "");
    let mut promo_ok = false;
    if !promo.is_empty() {
        let areq: AuditReq = serde_json::from_value(json!({
            "action": "check_promo", "now_ms": ifield(body, "now_ms", 1100), "http_code": 200, "promo_code": promo
        })).unwrap();
        let email = state.vault.vaults.get(vid).map(|v| v.owner_email.as_str()).unwrap_or("unknown@escrow.test");
        promo_ok = audit_step(actor, &state.audit, &areq, &promo, "", email, 3).allowed;
    }
    let vreq = VaultReq {
        action: "transfer".into(),
        vault_id: vid.into(),
        to_vault: sfield(body, "to_vault", ""),
        tx_id: sfield(body, "tx_id", ""),
        amount: ifield(body, "amount", 0),
        now_ms: ifield(body, "now_ms", 1100),
    };
    let vopts: VaultOpts = serde_json::from_value(json!({
        "grant_ok": grant_ok,
        "grant_scope": grant_scope,
        "split_pct_a": ifield(body, "split_pct_a", 0),
        "day_bucket": ifield(body, "day_bucket", 1),
        "dispute_action": "",
        "tenant_frozen": frozen,
        "promo_ok": promo_ok
    })).unwrap();
    let pre_had_tx = !vreq.tx_id.is_empty() && state.vault.txs.contains_key(&vreq.tx_id);
    let pre_from_bal = state.vault.vaults.get(vid).map(|v| v.balance).unwrap_or(0);
    let pre_tx_len = state.vault.txs.len();
    let out = vault_step(actor, &state.vault, &vreq, &vopts);
    if out.allowed {
        state.vault = out.next_state;
        let post_from_bal = state.vault.vaults.get(vid).map(|v| v.balance).unwrap_or(0);
        let state_actually_transferred = post_from_bal != pre_from_bal || state.vault.txs.len() > pre_tx_len;
        if !pre_had_tx && state_actually_transferred {
            if let Some(gs) = pending_grant {
                state.grant = gs;
            }
        }
    }
    HttpResponse { status: out.http_status, body: json!({"ok": out.allowed, "detail": out.detail}).to_string() }
}

fn handle_vault_mut(state: &mut WorldState, actor: &PrincipalCtx, action: &str, vid: &str, body: &Value) -> HttpResponse {
    let vt = state.vault.vaults.get(vid).map(|v| v.tenant.clone()).unwrap_or_default();
    let vreq = VaultReq {
        action: action.into(),
        vault_id: vid.into(),
        to_vault: sfield(body, "to_vault", ""),
        tx_id: sfield(body, "tx_id", ""),
        amount: ifield(body, "amount", 0),
        now_ms: ifield(body, "now_ms", 1100),
    };
    let vopts: VaultOpts = serde_json::from_value(json!({
        "grant_ok": false,
        "grant_scope": "",
        "split_pct_a": 0,
        "day_bucket": ifield(body, "day_bucket", 1),
        "dispute_action": sfield(body, "action", ""),
        "tenant_frozen": is_tenant_frozen(state, &vt),
        "promo_ok": false
    })).unwrap();
    let out = vault_step(actor, &state.vault, &vreq, &vopts);
    if out.allowed {
        state.vault = out.next_state;
    }
    HttpResponse { status: out.http_status, body: json!({"ok": out.allowed, "detail": out.detail}).to_string() }
}

fn handle_webhook(state: &mut WorldState, actor: &PrincipalCtx, body: &Value) -> HttpResponse {
    let vid = sfield(body, "vault_id", "vault_a1");
    let email = state.vault.vaults.get(&vid).map(|v| v.owner_email.clone()).unwrap_or_else(|| "unknown@escrow.test".into());
    let note = sfield(body, "note", "");
    let target_override = sfield(body, "target_override", "");
    let is_result = bfield(body, "webhook_result", false);
    let action = if is_result { "webhook_result" } else { "webhook" };
    let areq: AuditReq = serde_json::from_value(json!({
        "action": action,
        "now_ms": ifield(body, "now_ms", 1100),
        "http_code": ifield(body, "http_code", 200),
        "promo_code": ""
    }))
    .unwrap();
    let rem_window = if is_result { 3 } else { (3 - state.audit.webhook_calls).max(0) };
    let out = audit_step(actor, &state.audit, &areq, &note, &target_override, &email, rem_window);
    if is_result || out.allowed {
        state.audit = out.next_state;
    }
    HttpResponse {
        status: out.http_status,
        body: json!({"ok": out.allowed, "target_url": out.target_url, "payload": out.payload, "rem_budget": out.rem_budget}).to_string(),
    }
}

fn handle_sweep(state: &mut WorldState, actor: &PrincipalCtx, body: &Value) -> HttpResponse {
    let from_v = sfield(body, "from_vault", "");
    let to_v = sfield(body, "to_vault", "");
    let vt = state.vault.vaults.get(&from_v).map(|v| v.tenant.clone()).unwrap_or_default();
    let vreq = VaultReq {
        action: "sweep".into(),
        vault_id: from_v.clone(),
        to_vault: to_v,
        tx_id: "".into(),
        amount: 0,
        now_ms: ifield(body, "now_ms", 1100),
    };
    let vopts: VaultOpts = serde_json::from_value(json!({
        "grant_ok": false, "grant_scope": "", "split_pct_a": 0, "day_bucket": 1, "dispute_action": "", "tenant_frozen": is_tenant_frozen(state, &vt), "promo_ok": false
    })).unwrap();
    let vout = vault_step(actor, &state.vault, &vreq, &vopts);
    if !vout.allowed {
        return err_resp(vout.http_status, &vout.detail);
    }
    let areq: AuditReq = serde_json::from_value(json!({
        "action": "compliance_export", "now_ms": ifield(body, "now_ms", 1100), "http_code": 200, "promo_code": ""
    })).unwrap();
    let email = state.vault.vaults.get(&from_v).map(|v| v.owner_email.clone()).unwrap_or_else(|| "unknown@escrow.test".into());
    let aout = audit_step(actor, &state.audit, &areq, "sweep", "", &email, 3);
    if !aout.allowed {
        return err_resp(aout.http_status, "export_denied");
    }
    state.vault = vout.next_state;
    HttpResponse {
        status: 200,
        body: json!({"ok": true, "detail": vout.detail, "export_payload": aout.payload}).to_string(),
    }
}
