use crate::types::{PrincipalCtx, TxRec, VaultOpts, VaultOut, VaultReq, VaultState};

fn calc_fee(amount: i64, promo_ok: bool) -> i64 {
    let base = if amount >= 20_000 { (amount / 100).max(50) } else { (amount * 2) / 100 };
    let capped = base.min(5_000);
    if promo_ok { (capped - 100).max(0) } else { capped }
}

fn can_access_vault(actor: &PrincipalCtx, vault_tenant: &str, vault_owner_id: &str) -> bool {
    actor.tenant == vault_tenant && (actor.role == "Admin" || actor.id == vault_owner_id)
}

pub fn vault_step(actor: &PrincipalCtx, state: &VaultState, req: &VaultReq, opts: &VaultOpts) -> VaultOut {
    match req.action.as_str() {
        "read" | "read_preview" => {
            let Some(v) = state.vaults.get(&req.vault_id) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "vault_not_found".into() };
            };
            if !can_access_vault(actor, &v.tenant, &v.owner_id) && !opts.grant_ok {
                return VaultOut { allowed: false, http_status: 403, next_state: state.clone(), body_note: String::new(), detail: "cross_tenant_read_denied".into() };
            }
            VaultOut { allowed: true, http_status: 200, next_state: state.clone(), body_note: v.note.clone(), detail: "ok".into() }
        }
        "deposit" => {
            if opts.tenant_frozen {
                return VaultOut { allowed: false, http_status: 423, next_state: state.clone(), body_note: String::new(), detail: "tenant_frozen".into() };
            }
            if req.now_ms < state.last_ts || req.amount <= 0 {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "invalid_deposit".into() };
            }
            let Some(v) = state.vaults.get(&req.vault_id) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "vault_not_found".into() };
            };
            if !can_access_vault(actor, &v.tenant, &v.owner_id) {
                return VaultOut { allowed: false, http_status: 403, next_state: state.clone(), body_note: String::new(), detail: "cross_tenant_deposit_denied".into() };
            }
            if state.txs.contains_key(&req.tx_id) {
                return VaultOut { allowed: true, http_status: 200, next_state: state.clone(), body_note: String::new(), detail: "idempotent_replay".into() };
            }
            let mut next = state.clone();
            next.last_ts = req.now_ms;
            next.vaults.get_mut(&req.vault_id).unwrap().balance += req.amount;
            next.txs.insert(req.tx_id.clone(), TxRec {
                tx_id: req.tx_id.clone(),
                from_vault: req.vault_id.clone(),
                to_vault: req.vault_id.clone(),
                gross: req.amount,
                fee: 0,
                refunded: 0,
            });
            VaultOut { allowed: true, http_status: 200, next_state: next, body_note: String::new(), detail: "deposited".into() }
        }
        "transfer" => {
            if opts.tenant_frozen {
                return VaultOut { allowed: false, http_status: 423, next_state: state.clone(), body_note: String::new(), detail: "tenant_frozen".into() };
            }
            if req.now_ms < state.last_ts || req.amount <= 0 || opts.day_bucket < state.day_bucket {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "invalid_transfer_args".into() };
            }
            if opts.split_pct_a < 0 || opts.split_pct_a >= 100 {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "invalid_split_pct".into() };
            }
            let (Some(from_v), Some(_)) = (state.vaults.get(&req.vault_id), state.vaults.get(&req.to_vault)) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "vault_not_found".into() };
            };
            if req.vault_id == req.to_vault {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "self_transfer_denied".into() };
            }
            let authorized = can_access_vault(actor, &from_v.tenant, &from_v.owner_id) || (opts.grant_ok && opts.grant_scope != "ReadOnly");
            if !authorized {
                return VaultOut { allowed: false, http_status: 403, next_state: state.clone(), body_note: String::new(), detail: "transfer_forbidden".into() };
            }
            if state.txs.contains_key(&req.tx_id) {
                return VaultOut { allowed: true, http_status: 200, next_state: state.clone(), body_note: String::new(), detail: "idempotent_replay".into() };
            }
            if from_v.balance - from_v.disputed < req.amount {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "insufficient_available_balance".into() };
            }
            let mut next = state.clone();
            if opts.day_bucket > next.day_bucket {
                next.day_vol.clear();
                next.day_bucket = opts.day_bucket;
            }
            let cur_vol = next.day_vol.get(&from_v.tenant).copied().unwrap_or(0);
            if cur_vol + req.amount > 50_000 {
                return VaultOut { allowed: false, http_status: 429, next_state: state.clone(), body_note: String::new(), detail: "daily_velocity_exceeded".into() };
            }
            let base_fee = calc_fee(req.amount, opts.promo_ok);
            let net = req.amount - base_fee;
            let (credit_to, total_fee) = if opts.split_pct_a > 0 {
                let sa = (net * opts.split_pct_a) / 100;
                let sb = (net * (100 - opts.split_pct_a)) / 100;
                let dust = net - sa - sb;
                (sa + sb, base_fee + dust)
            } else {
                (net, base_fee)
            };
            next.last_ts = req.now_ms;
            next.day_vol.insert(from_v.tenant.clone(), cur_vol + req.amount);
            next.vaults.get_mut(&req.vault_id).unwrap().balance -= req.amount;
            next.vaults.get_mut(&req.to_vault).unwrap().balance += credit_to;
            next.fees += total_fee;
            next.txs.insert(req.tx_id.clone(), TxRec {
                tx_id: req.tx_id.clone(),
                from_vault: req.vault_id.clone(),
                to_vault: req.to_vault.clone(),
                gross: req.amount,
                fee: total_fee,
                refunded: 0,
            });
            VaultOut { allowed: true, http_status: 200, next_state: next, body_note: String::new(), detail: "transferred".into() }
        }
        "refund" => {
            if opts.tenant_frozen {
                return VaultOut { allowed: false, http_status: 423, next_state: state.clone(), body_note: String::new(), detail: "tenant_frozen".into() };
            }
            let Some(tx) = state.txs.get(&req.tx_id) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "tx_not_found".into() };
            };
            let Some(from_v) = state.vaults.get(&tx.from_vault) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "vault_not_found".into() };
            };
            let Some(to_v) = state.vaults.get(&tx.to_vault) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "vault_not_found".into() };
            };
            if !can_access_vault(actor, &from_v.tenant, &from_v.owner_id) {
                return VaultOut { allowed: false, http_status: 403, next_state: state.clone(), body_note: String::new(), detail: "cross_tenant_refund_denied".into() };
            }
            if req.amount <= 0 || tx.refunded + req.amount > tx.gross {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "refund_exceeds_gross".into() };
            }
            let fee_back = ((tx.fee * req.amount) / tx.gross).min(state.fees);
            let net_back = req.amount - fee_back;
            if to_v.balance - to_v.disputed < net_back {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "insufficient_recipient_available".into() };
            }
            let mut next = state.clone();
            next.vaults.get_mut(&tx.to_vault).unwrap().balance -= net_back;
            next.fees -= fee_back;
            next.vaults.get_mut(&tx.from_vault).unwrap().balance += req.amount;
            next.txs.get_mut(&req.tx_id).unwrap().refunded += req.amount;
            VaultOut { allowed: true, http_status: 200, next_state: next, body_note: String::new(), detail: "refunded".into() }
        }
        "dispute" => {
            if opts.tenant_frozen {
                return VaultOut { allowed: false, http_status: 423, next_state: state.clone(), body_note: String::new(), detail: "tenant_frozen".into() };
            }
            let Some(tx) = state.txs.get(&req.tx_id) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "tx_not_found".into() };
            };
            let (Some(from_v), Some(to_v)) = (state.vaults.get(&tx.from_vault), state.vaults.get(&tx.to_vault)) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "vault_not_found".into() };
            };
            match opts.dispute_action.as_str() {
                "open" => {
                    if !can_access_vault(actor, &from_v.tenant, &from_v.owner_id) {
                        return VaultOut { allowed: false, http_status: 403, next_state: state.clone(), body_note: String::new(), detail: "dispute_open_forbidden".into() };
                    }
                    if req.amount <= 0 || req.amount > tx.gross - tx.refunded || to_v.balance - to_v.disputed < req.amount {
                        return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "invalid_dispute_amount".into() };
                    }
                    let mut next = state.clone();
                    next.vaults.get_mut(&tx.to_vault).unwrap().disputed += req.amount;
                    VaultOut { allowed: true, http_status: 200, next_state: next, body_note: String::new(), detail: "dispute_opened".into() }
                }
                "release" | "refund" => {
                    let is_priv = actor.role == "Auditor" || (actor.role == "Admin" && actor.tenant == from_v.tenant);
                    if !is_priv {
                        return VaultOut { allowed: false, http_status: 403, next_state: state.clone(), body_note: String::new(), detail: "dispute_resolve_admin_only".into() };
                    }
                    if req.amount <= 0 || to_v.disputed < req.amount {
                        return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "dispute_underflow".into() };
                    }
                    let mut next = state.clone();
                    next.vaults.get_mut(&tx.to_vault).unwrap().disputed -= req.amount;
                    if opts.dispute_action == "refund" {
                        next.vaults.get_mut(&tx.to_vault).unwrap().balance -= req.amount;
                        next.vaults.get_mut(&tx.from_vault).unwrap().balance += req.amount;
                    }
                    VaultOut { allowed: true, http_status: 200, next_state: next, body_note: String::new(), detail: "dispute_resolved".into() }
                }
                _ => VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "unknown_dispute_action".into() },
            }
        }
        "sweep" => {
            if opts.tenant_frozen {
                return VaultOut { allowed: false, http_status: 423, next_state: state.clone(), body_note: String::new(), detail: "tenant_frozen".into() };
            }
            let (Some(from_v), Some(to_v)) = (state.vaults.get(&req.vault_id), state.vaults.get(&req.to_vault)) else {
                return VaultOut { allowed: false, http_status: 404, next_state: state.clone(), body_note: String::new(), detail: "vault_not_found".into() };
            };
            if actor.role != "Admin" || actor.tenant != from_v.tenant || from_v.tenant != to_v.tenant || req.vault_id == req.to_vault {
                return VaultOut { allowed: false, http_status: 403, next_state: state.clone(), body_note: String::new(), detail: "sweep_forbidden".into() };
            }
            let avail = from_v.balance - from_v.disputed;
            if avail <= 0 {
                return VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "nothing_to_sweep".into() };
            }
            let mut next = state.clone();
            next.vaults.get_mut(&req.vault_id).unwrap().balance -= avail;
            next.vaults.get_mut(&req.to_vault).unwrap().balance += avail;
            VaultOut { allowed: true, http_status: 200, next_state: next, body_note: String::new(), detail: "swept".into() }
        }
        _ => VaultOut { allowed: false, http_status: 400, next_state: state.clone(), body_note: String::new(), detail: "unknown_vault_action".into() },
    }
}
