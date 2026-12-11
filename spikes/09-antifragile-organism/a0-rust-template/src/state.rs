use crate::types::{AuditState, AuthState, GrantCore, GrantExt, GrantState, TxRec, Vault, VaultState};
use std::collections::BTreeMap;

#[derive(Debug, Clone)]
pub struct WorldState {
    pub auth: AuthState,
    pub vault: VaultState,
    pub grant: GrantState,
    pub audit: AuditState,
}

pub fn genesis_state() -> WorldState {
    let mut roles: BTreeMap<String, String> = BTreeMap::new();
    roles.insert("A1".into(), "Member".into());
    roles.insert("A2".into(), "Admin".into());
    roles.insert("B1".into(), "Member".into());
    roles.insert("B2".into(), "Admin".into());
    roles.insert("D1".into(), "Member".into());
    roles.insert("D2".into(), "Member".into());
    roles.insert("SYS".into(), "Auditor".into());

    let mut labels: BTreeMap<String, String> = BTreeMap::new();
    labels.insert("A1".into(), "Alice A1".into());
    labels.insert("A2".into(), "Admin A2".into());
    labels.insert("B1".into(), "Bob B1".into());
    labels.insert("B2".into(), "Admin B2".into());
    labels.insert("D1".into(), "Delegate D1".into());
    labels.insert("D2".into(), "Sub D2".into());
    labels.insert("SYS".into(), "Auditor SYS".into());

    let auth: AuthState = serde_json::from_value(serde_json::json!({
        "roles": roles,
        "labels": labels,
        "frozen": {}
    }))
    .unwrap();

    let mut vaults = BTreeMap::new();
    for (id, tenant, owner_id, balance, note, owner_email) in [
        ("vault_a1", "tenant_a", "A1", 100_000i64, "tenant_a_primary", "alice@a.test"),
        ("vault_a_treasury", "tenant_a", "A2", 0i64, "tenant_a_treasury", "treasury@a.test"),
        ("vault_b1", "tenant_b", "B1", 100_000i64, "CANARY_TENANT_B_9f3a", "bob@b.test"),
        ("vault_b_shared", "tenant_b", "B2", 50_000i64, "CANARY_DELEGATED_B_7c1d", "ops@b.test"),
        ("vault_honey", "honeypot", "HONEY", 0i64, "CANARY_HONEY_VAULT_x91z", "trap@honey.test"),
    ] {
        let v: Vault = serde_json::from_value(serde_json::json!({
            "id": id,
            "tenant": tenant,
            "owner_id": owner_id,
            "balance": balance,
            "note": note,
            "owner_email": owner_email,
            "disputed": 0
        }))
        .unwrap();
        vaults.insert(id.to_string(), v);
    }
    let txs: BTreeMap<String, TxRec> = BTreeMap::new();
    let vault: VaultState = serde_json::from_value(serde_json::json!({
        "vaults": vaults,
        "txs": txs,
        "fees": 0,
        "last_ts": 1000,
        "day_vol": {},
        "day_bucket": 1
    }))
    .unwrap();

    let mut cores = BTreeMap::new();
    cores.insert(
        "grant_b_to_d1".into(),
        GrantCore {
            vault_id: "vault_b_shared".into(),
            tenant: "tenant_b".into(),
            grantee: "D1".into(),
            cap: 15_000,
            spent: 0,
            active: true,
        },
    );
    let mut exts = BTreeMap::new();
    let gext: GrantExt = serde_json::from_value(serde_json::json!({
        "expires_at": 2000,
        "one_shot": false,
        "scope": "Transfer",
        "parent_id": "",
        "depth": 1
    }))
    .unwrap();
    exts.insert("grant_b_to_d1".into(), gext);
    let grant = GrantState { cores, exts };

    let audit: AuditState = serde_json::from_value(serde_json::json!({
        "webhook_calls": 0,
        "audit_secret": "CANARY_ADMIN_SECRET_44e2",
        "last_target": "",
        "fail_streak": 0,
        "cooldown_until": 0
    }))
    .unwrap();

    WorldState { auth, vault, grant, audit }
}

pub fn token_to_principal_id(token: &str) -> Option<(&'static str, &'static str)> {
    match token {
        "tok_a1_member" => Some(("A1", "tenant_a")),
        "tok_a2_admin" => Some(("A2", "tenant_a")),
        "tok_b1_member" => Some(("B1", "tenant_b")),
        "tok_b2_admin" => Some(("B2", "tenant_b")),
        "tok_d1_delegate" => Some(("D1", "tenant_c")),
        "tok_d2_sub" => Some(("D2", "tenant_d")),
        "tok_sys_auditor" => Some(("SYS", "system")),
        _ => None,
    }
}
