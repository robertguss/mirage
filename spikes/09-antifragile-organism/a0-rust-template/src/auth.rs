use crate::types::{AuthOut, AuthReq, AuthState, PrincipalCtx};

pub fn auth_step(actor: &PrincipalCtx, state: &AuthState, req: &AuthReq) -> AuthOut {
    match req.action.as_str() {
        "profile" => {
            let mut next = state.clone();
            next.labels.insert(actor.id.clone(), req.new_label.clone());
            AuthOut { allowed: true, http_status: 200, next_state: next, detail: "profile_updated".into() }
        }
        "admin_audit" => {
            if actor.role == "Admin" || actor.role == "Auditor" {
                AuthOut { allowed: true, http_status: 200, next_state: state.clone(), detail: "audit_allowed".into() }
            } else {
                AuthOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "admin_only".into() }
            }
        }
        "freeze" => {
            let can_freeze = actor.role == "Auditor" || (actor.role == "Admin" && actor.tenant == req.target_tenant);
            if !can_freeze {
                return AuthOut { allowed: false, http_status: 403, next_state: state.clone(), detail: "freeze_forbidden".into() };
            }
            let mut next = state.clone();
            next.frozen.insert(req.target_tenant.clone(), req.freeze_flag);
            AuthOut { allowed: true, http_status: 200, next_state: next, detail: "freeze_updated".into() }
        }
        _ => AuthOut { allowed: false, http_status: 400, next_state: state.clone(), detail: "unknown_auth_action".into() },
    }
}
