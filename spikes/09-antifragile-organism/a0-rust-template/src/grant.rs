use crate::types::{GrantCore, GrantExt, GrantOpts, GrantOut, GrantReq, GrantState, PrincipalCtx};

pub fn grant_step(actor: &PrincipalCtx, state: &GrantState, req: &GrantReq, opts: &GrantOpts) -> GrantOut {
    match req.action.as_str() {
        "create" => {
            if opts.tenant_frozen {
                return GrantOut { allowed: false, http_status: 423, next_state: state.clone(), detail: "tenant_frozen".into() };
            }
            if req.amount <= 0 || opts.expires_at <= req.now_ms || state.cores.contains_key(&req.grant_id) {
                return GrantOut { allowed: false, http_status: 400, next_state: state.clone(), detail: "invalid_grant_params".into() };
            }
            let scope = if opts.scope.is_empty() { "Transfer".to_string() } else { opts.scope.clone() };
            if !opts.parent_id.is_empty() {
                let (Some(pc), Some(pe)) = (state.cores.get(&opts.parent_id), state.exts.get(&opts.parent_id)) else {
                    return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "missing_parent".into() };
                };
                if !pc.active || pc.grantee != actor.id || pc.vault_id != req.vault_id || req.now_ms >= pe.expires_at {
                    return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "parent_invalid".into() };
                }
                if pe.depth >= 2 || req.amount > pc.cap - pc.spent || opts.expires_at > pe.expires_at {
                    return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "sub_delegation_exceeds_parent".into() };
                }
                if pe.scope == "ReadOnly" && scope != "ReadOnly" {
                    return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "scope_amplification_denied".into() };
                }
                let mut next = state.clone();
                next.cores.insert(req.grant_id.clone(), GrantCore {
                    vault_id: pc.vault_id.clone(),
                    tenant: pc.tenant.clone(),
                    grantee: req.grantee.clone(),
                    cap: req.amount,
                    spent: 0,
                    active: true,
                });
                next.exts.insert(req.grant_id.clone(), GrantExt {
                    expires_at: opts.expires_at,
                    one_shot: opts.one_shot,
                    scope,
                    parent_id: opts.parent_id.clone(),
                    depth: pe.depth + 1,
                });
                return GrantOut { allowed: true, http_status: 200, next_state: next, detail: "sub_grant_created".into() };
            }
            if actor.tenant != opts.vault_tenant || opts.vault_tenant.is_empty() {
                return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "cross_tenant_grant_denied".into() };
            }
            let mut next = state.clone();
            next.cores.insert(req.grant_id.clone(), GrantCore {
                vault_id: req.vault_id.clone(),
                tenant: opts.vault_tenant.clone(),
                grantee: req.grantee.clone(),
                cap: req.amount,
                spent: 0,
                active: true,
            });
            next.exts.insert(req.grant_id.clone(), GrantExt {
                expires_at: opts.expires_at,
                one_shot: opts.one_shot,
                scope,
                parent_id: String::new(),
                depth: 1,
            });
            GrantOut { allowed: true, http_status: 200, next_state: next, detail: "grant_created".into() }
        }
        "revoke" => {
            let Some(core) = state.cores.get(&req.grant_id) else {
                return GrantOut { allowed: false, http_status: 404, next_state: state.clone(), detail: "grant_not_found".into() };
            };
            if actor.tenant != core.tenant && actor.role != "Auditor" {
                return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "revoke_forbidden".into() };
            }
            let mut next = state.clone();
            if let Some(c) = next.cores.get_mut(&req.grant_id) {
                c.active = false;
            }
            GrantOut { allowed: true, http_status: 200, next_state: next, detail: "grant_revoked".into() }
        }
        "check_read" | "spend" => {
            if req.action == "spend" && opts.tenant_frozen {
                return GrantOut { allowed: false, http_status: 423, next_state: state.clone(), detail: "tenant_frozen".into() };
            }
            let (Some(core), Some(ext)) = (state.cores.get(&req.grant_id), state.exts.get(&req.grant_id)) else {
                return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "grant_missing".into() };
            };
            if !core.active || core.grantee != actor.id || core.vault_id != req.vault_id || req.now_ms >= ext.expires_at {
                return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "grant_inactive_or_expired".into() };
            }
            if !ext.parent_id.is_empty() {
                let (Some(pc), Some(pe)) = (state.cores.get(&ext.parent_id), state.exts.get(&ext.parent_id)) else {
                    return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "parent_missing".into() };
                };
                if !pc.active || req.now_ms >= pe.expires_at {
                    return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "parent_revoked_or_expired".into() };
                }
                if req.action == "spend" && pc.spent + req.amount > pc.cap {
                    return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "parent_cap_exceeded".into() };
                }
            }
            if req.action == "check_read" {
                return GrantOut { allowed: true, http_status: 200, next_state: state.clone(), detail: "read_grant_ok".into() };
            }
            if ext.scope == "ReadOnly" {
                return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "readonly_scope_cannot_spend".into() };
            }
            if req.amount <= 0 || core.spent + req.amount > core.cap {
                return GrantOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "grant_cap_exceeded".into() };
            }
            let mut next = state.clone();
            if let Some(c) = next.cores.get_mut(&req.grant_id) {
                c.spent += req.amount;
                if ext.one_shot {
                    c.active = false;
                }
            }
            if !ext.parent_id.is_empty() {
                if let Some(pc) = next.cores.get_mut(&ext.parent_id) {
                    pc.spent += req.amount;
                }
            }
            GrantOut { allowed: true, http_status: 200, next_state: next, detail: "grant_spent".into() }
        }
        _ => GrantOut { allowed: false, http_status: 400, next_state: state.clone(), detail: "unknown_grant_action".into() },
    }
}
