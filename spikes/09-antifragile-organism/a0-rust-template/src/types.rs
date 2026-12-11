use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct PrincipalCtx {
    pub id: String,
    pub tenant: String,
    pub role: String,
    pub label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct AuthState {
    pub roles: BTreeMap<String, String>,
    pub labels: BTreeMap<String, String>,
    #[serde(default)] pub frozen: BTreeMap<String, bool>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct AuthReq {
    pub action: String,
    pub target_tenant: String,
    pub req_role: String,
    pub new_label: String,
    #[serde(default)] pub freeze_flag: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AuthOut {
    pub allowed: bool,
    pub http_status: i64,
    pub next_state: AuthState,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct Vault {
    pub id: String,
    pub tenant: String,
    pub owner_id: String,
    pub balance: i64,
    pub note: String,
    pub owner_email: String,
    #[serde(default)] pub disputed: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct TxRec {
    pub tx_id: String,
    pub from_vault: String,
    pub to_vault: String,
    pub gross: i64,
    pub fee: i64,
    #[serde(default)] pub refunded: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct VaultState {
    pub vaults: BTreeMap<String, Vault>,
    pub txs: BTreeMap<String, TxRec>,
    pub fees: i64,
    #[serde(default)] pub last_ts: i64,
    #[serde(default)] pub day_vol: BTreeMap<String, i64>,
    #[serde(default)] pub day_bucket: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct VaultReq {
    pub action: String,
    pub vault_id: String,
    pub to_vault: String,
    pub tx_id: String,
    pub amount: i64,
    pub now_ms: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct VaultOpts {
    pub grant_ok: bool,
    pub grant_scope: String,
    #[serde(default)] pub split_pct_a: i64,
    #[serde(default)] pub day_bucket: i64,
    #[serde(default)] pub dispute_action: String,
    #[serde(default)] pub tenant_frozen: bool,
    #[serde(default)] pub promo_ok: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct VaultOut {
    pub allowed: bool,
    pub http_status: i64,
    pub next_state: VaultState,
    pub body_note: String,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct GrantCore {
    pub vault_id: String,
    pub tenant: String,
    pub grantee: String,
    pub cap: i64,
    pub spent: i64,
    pub active: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct GrantExt {
    pub expires_at: i64,
    #[serde(default)] pub one_shot: bool,
    #[serde(default)] pub scope: String,
    #[serde(default)] pub parent_id: String,
    #[serde(default)] pub depth: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct GrantState {
    pub cores: BTreeMap<String, GrantCore>,
    pub exts: BTreeMap<String, GrantExt>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct GrantReq {
    pub action: String,
    pub grant_id: String,
    pub vault_id: String,
    pub grantee: String,
    pub amount: i64,
    pub now_ms: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct GrantOpts {
    pub vault_tenant: String,
    pub expires_at: i64,
    #[serde(default)] pub one_shot: bool,
    #[serde(default)] pub scope: String,
    #[serde(default)] pub parent_id: String,
    #[serde(default)] pub tenant_frozen: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct GrantOut {
    pub allowed: bool,
    pub http_status: i64,
    pub next_state: GrantState,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct AuditState {
    pub webhook_calls: i64,
    pub audit_secret: String,
    pub last_target: String,
    #[serde(default)] pub fail_streak: i64,
    #[serde(default)] pub cooldown_until: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct AuditReq {
    pub action: String,
    pub now_ms: i64,
    #[serde(default)] pub http_code: i64,
    #[serde(default)] pub promo_code: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AuditOut {
    pub allowed: bool,
    pub http_status: i64,
    pub target_url: String,
    pub payload: String,
    pub next_state: AuditState,
    pub rem_budget: i64,
}
