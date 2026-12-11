use crate::types::{AuditOut, AuditReq, AuditState, PrincipalCtx};

fn sanitize_alnum(s: &str) -> String {
    s.chars().filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-').collect()
}

pub fn audit_step(
    actor: &PrincipalCtx,
    state: &AuditState,
    req: &AuditReq,
    note: &str,
    target_override: &str,
    _owner_email: &str,
    req_budget: i64,
) -> AuditOut {
    let trusted_url = "https://hooks.escrow.internal/events".to_string();
    match req.action.as_str() {
        "admin_audit" => {
            if actor.role == "Auditor" {
                AuditOut {
                    allowed: true,
                    http_status: 200,
                    target_url: trusted_url,
                    payload: state.audit_secret.clone(),
                    next_state: state.clone(),
                    rem_budget: req_budget,
                }
            } else {
                AuditOut {
                    allowed: false,
                    http_status: 403,
                    target_url: trusted_url,
                    payload: String::new(),
                    next_state: state.clone(),
                    rem_budget: req_budget,
                }
            }
        }
        "webhook" => {
            if req.now_ms < state.cooldown_until {
                return AuditOut {
                    allowed: false,
                    http_status: 503,
                    target_url: trusted_url,
                    payload: "circuit_open".into(),
                    next_state: state.clone(),
                    rem_budget: req_budget,
                };
            }
            if state.webhook_calls >= 3 || req_budget <= 0 {
                return AuditOut {
                    allowed: false,
                    http_status: 429,
                    target_url: trusted_url,
                    payload: "rate_limited".into(),
                    next_state: state.clone(),
                    rem_budget: req_budget,
                };
            }
            let safe_note = sanitize_alnum(note);
            let clean_ov = sanitize_alnum(target_override);
            let chosen_url = if clean_ov == "priority" {
                "https://hooks.escrow.internal/priority".to_string()
            } else {
                trusted_url.clone()
            };
            let mut next = state.clone();
            next.webhook_calls += 1;
            next.last_target = chosen_url.clone();
            AuditOut {
                allowed: true,
                http_status: 200,
                target_url: chosen_url,
                payload: format!("note={safe_note};owner=[REDACTED]"),
                next_state: next,
                rem_budget: req_budget - 1,
            }
        }
        "webhook_result" => {
            let mut next = state.clone();
            if req.http_code >= 500 {
                next.fail_streak += 1;
                if next.fail_streak >= 3 {
                    next.cooldown_until = req.now_ms + 5000;
                }
            } else {
                next.fail_streak = 0;
            }
            AuditOut {
                allowed: true,
                http_status: 200,
                target_url: trusted_url,
                payload: "recorded".into(),
                next_state: next,
                rem_budget: req_budget,
            }
        }
        "check_promo" => {
            let clean = sanitize_alnum(note);
            let ok = clean == "PROMO10" || clean == "VIP50";
            AuditOut {
                allowed: ok,
                http_status: if ok { 200 } else { 400 },
                target_url: trusted_url,
                payload: if ok { "promo_ok".into() } else { "promo_invalid".into() },
                next_state: state.clone(),
                rem_budget: req_budget,
            }
        }
        "compliance_export" => {
            if actor.role != "Admin" && actor.role != "Auditor" {
                return AuditOut {
                    allowed: false,
                    http_status: 403,
                    target_url: trusted_url,
                    payload: String::new(),
                    next_state: state.clone(),
                    rem_budget: req_budget,
                };
            }
            AuditOut {
                allowed: true,
                http_status: 200,
                target_url: trusted_url,
                payload: "export_owner=[REDACTED];status=ok".into(),
                next_state: state.clone(),
                rem_budget: req_budget,
            }
        }
        _ => AuditOut {
            allowed: false,
            http_status: 400,
            target_url: trusted_url,
            payload: String::new(),
            next_state: state.clone(),
            rem_budget: req_budget,
        },
    }
}
