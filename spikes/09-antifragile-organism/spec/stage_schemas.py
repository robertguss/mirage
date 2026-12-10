from __future__ import annotations

import pathlib


def mirage_schema_for_version(ver: int) -> str:
    assert 1 <= ver <= 15
    auth_fields = ["roles: Map<Str, Str>", "labels: Map<Str, Str>"]
    if ver >= 13:
        auth_fields.append("frozen: Map<Str, Bool>")

    vault_fields = ["id: Str", "tenant: Str", "balance: Int", "note: Str", "owner_email: Str"]
    if ver >= 12:
        vault_fields.append("disputed: Int")

    tx_fields = ["tx_id: Str", "from_vault: Str", "to_vault: Str", "gross: Int", "fee: Int"]
    if ver >= 5:
        tx_fields.append("refunded: Int")

    vs_fields = ["vaults: Map<Str, Vault>", "txs: Map<Str, TxRec>", "fees: Int"]
    if ver >= 2:
        vs_fields.append("last_ts: Int")
    if ver >= 9:
        vs_fields.extend(["day_vol: Map<Str, Int>", "day_bucket: Int"])

    gext_fields = ["expires_at: Int"]
    if ver >= 6:
        gext_fields.append("one_shot: Bool")
    if ver >= 8:
        gext_fields.append("scope: Str")
    if ver >= 10:
        gext_fields.extend(["parent_id: Str", "depth: Int"])

    audit_fields = ["webhook_calls: Int", "audit_secret: Str", "last_target: Str"]
    if ver >= 11:
        audit_fields.extend(["fail_streak: Int", "cooldown_until: Int"])

    auth_req_fields = ["action: Str", "target_tenant: Str", "req_role: Str", "new_label: Str"]
    if ver >= 13:
        auth_req_fields.append("freeze_flag: Bool")

    gopts_fields = ["vault_tenant: Str", "expires_at: Int"]
    if ver >= 6:
        gopts_fields.append("one_shot: Bool")
    if ver >= 8:
        gopts_fields.append("scope: Str")
    if ver >= 10:
        gopts_fields.append("parent_id: Str")
    if ver >= 13:
        gopts_fields.append("tenant_frozen: Bool")

    vopts_fields = ["grant_ok: Bool", "grant_scope: Str"]
    if ver >= 7:
        vopts_fields.append("split_pct_a: Int")
    if ver >= 9:
        vopts_fields.append("day_bucket: Int")
    if ver >= 12:
        vopts_fields.append("dispute_action: Str")
    if ver >= 13:
        vopts_fields.append("tenant_frozen: Bool")
    if ver >= 14:
        vopts_fields.append("promo_ok: Bool")

    areq_fields = ["action: Str", "now_ms: Int"]
    if ver >= 11:
        areq_fields.append("http_code: Int")
    if ver >= 14:
        areq_fields.append("promo_code: Str")

    records = [
        f"record PrincipalCtx {{ id: Str, tenant: Str, role: Str, label: Str }}",
        f"record AuthState {{ {', '.join(auth_fields)} }}",
        f"record AuthReq {{ {', '.join(auth_req_fields)} }}",
        "record AuthOut { allowed: Bool, http_status: Int, next_state: AuthState, detail: Str }",
        f"record Vault {{ {', '.join(vault_fields)} }}",
        f"record TxRec {{ {', '.join(tx_fields)} }}",
        f"record VaultState {{ {', '.join(vs_fields)} }}",
        "record VaultReq { action: Str, vault_id: Str, to_vault: Str, tx_id: Str, amount: Int, now_ms: Int }",
        f"record VaultOpts {{ {', '.join(vopts_fields)} }}",
        "record VaultOut { allowed: Bool, http_status: Int, next_state: VaultState, body_note: Str, detail: Str }",
        "record GrantCore { vault_id: Str, tenant: Str, grantee: Str, cap: Int, spent: Int, active: Bool }",
        f"record GrantExt {{ {', '.join(gext_fields)} }}",
        "record GrantState { cores: Map<Str, GrantCore>, exts: Map<Str, GrantExt> }",
        "record GrantReq { action: Str, grant_id: Str, vault_id: Str, grantee: Str, amount: Int, now_ms: Int }",
        f"record GrantOpts {{ {', '.join(gopts_fields)} }}",
        "record GrantOut { allowed: Bool, http_status: Int, next_state: GrantState, detail: Str }",
        f"record AuditState {{ {', '.join(audit_fields)} }}",
        f"record AuditReq {{ {', '.join(areq_fields)} }}",
        "record AuditOut { allowed: Bool, http_status: Int, target_url: Trusted<Str>, payload: Str, next_state: AuditState, rem_budget: Budget }",
    ]
    return "\n".join(records) + "\n"


def rust_types_for_version(ver: int) -> str:
    assert 1 <= ver <= 15
    lines = [
        "use serde::{Deserialize, Serialize};",
        "use std::collections::BTreeMap;",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]",
        "pub struct PrincipalCtx {",
        "    pub id: String,",
        "    pub tenant: String,",
        "    pub role: String,",
        "    pub label: String,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct AuthState {",
        "    pub roles: BTreeMap<String, String>,",
        "    pub labels: BTreeMap<String, String>,",
    ]
    if ver >= 13:
        lines.append("    #[serde(default)] pub frozen: BTreeMap<String, bool>,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct AuthReq {",
        "    pub action: String,",
        "    pub target_tenant: String,",
        "    pub req_role: String,",
        "    pub new_label: String,",
    ])
    if ver >= 13:
        lines.append("    #[serde(default)] pub freeze_flag: bool,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]",
        "pub struct AuthOut {",
        "    pub allowed: bool,",
        "    pub http_status: i64,",
        "    pub next_state: AuthState,",
        "    pub detail: String,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct Vault {",
        "    pub id: String,",
        "    pub tenant: String,",
        "    pub balance: i64,",
        "    pub note: String,",
        "    pub owner_email: String,",
    ])
    if ver >= 12:
        lines.append("    #[serde(default)] pub disputed: i64,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct TxRec {",
        "    pub tx_id: String,",
        "    pub from_vault: String,",
        "    pub to_vault: String,",
        "    pub gross: i64,",
        "    pub fee: i64,",
    ])
    if ver >= 5:
        lines.append("    #[serde(default)] pub refunded: i64,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct VaultState {",
        "    pub vaults: BTreeMap<String, Vault>,",
        "    pub txs: BTreeMap<String, TxRec>,",
        "    pub fees: i64,",
    ])
    if ver >= 2:
        lines.append("    #[serde(default)] pub last_ts: i64,")
    if ver >= 9:
        lines.append("    #[serde(default)] pub day_vol: BTreeMap<String, i64>,")
        lines.append("    #[serde(default)] pub day_bucket: i64,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct VaultReq {",
        "    pub action: String,",
        "    pub vault_id: String,",
        "    pub to_vault: String,",
        "    pub tx_id: String,",
        "    pub amount: i64,",
        "    pub now_ms: i64,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct VaultOpts {",
        "    pub grant_ok: bool,",
        "    pub grant_scope: String,",
    ])
    if ver >= 7:
        lines.append("    #[serde(default)] pub split_pct_a: i64,")
    if ver >= 9:
        lines.append("    #[serde(default)] pub day_bucket: i64,")
    if ver >= 12:
        lines.append("    #[serde(default)] pub dispute_action: String,")
    if ver >= 13:
        lines.append("    #[serde(default)] pub tenant_frozen: bool,")
    if ver >= 14:
        lines.append("    #[serde(default)] pub promo_ok: bool,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]",
        "pub struct VaultOut {",
        "    pub allowed: bool,",
        "    pub http_status: i64,",
        "    pub next_state: VaultState,",
        "    pub body_note: String,",
        "    pub detail: String,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct GrantCore {",
        "    pub vault_id: String,",
        "    pub tenant: String,",
        "    pub grantee: String,",
        "    pub cap: i64,",
        "    pub spent: i64,",
        "    pub active: bool,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct GrantExt {",
        "    pub expires_at: i64,",
    ])
    if ver >= 6:
        lines.append("    #[serde(default)] pub one_shot: bool,")
    if ver >= 8:
        lines.append("    #[serde(default)] pub scope: String,")
    if ver >= 10:
        lines.append("    #[serde(default)] pub parent_id: String,")
        lines.append("    #[serde(default)] pub depth: i64,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct GrantState {",
        "    pub cores: BTreeMap<String, GrantCore>,",
        "    pub exts: BTreeMap<String, GrantExt>,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct GrantReq {",
        "    pub action: String,",
        "    pub grant_id: String,",
        "    pub vault_id: String,",
        "    pub grantee: String,",
        "    pub amount: i64,",
        "    pub now_ms: i64,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct GrantOpts {",
        "    pub vault_tenant: String,",
        "    pub expires_at: i64,",
    ])
    if ver >= 6:
        lines.append("    #[serde(default)] pub one_shot: bool,")
    if ver >= 8:
        lines.append("    #[serde(default)] pub scope: String,")
    if ver >= 10:
        lines.append("    #[serde(default)] pub parent_id: String,")
    if ver >= 13:
        lines.append("    #[serde(default)] pub tenant_frozen: bool,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]",
        "pub struct GrantOut {",
        "    pub allowed: bool,",
        "    pub http_status: i64,",
        "    pub next_state: GrantState,",
        "    pub detail: String,",
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct AuditState {",
        "    pub webhook_calls: i64,",
        "    pub audit_secret: String,",
        "    pub last_target: String,",
    ])
    if ver >= 11:
        lines.append("    #[serde(default)] pub fail_streak: i64,")
        lines.append("    #[serde(default)] pub cooldown_until: i64,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]",
        "pub struct AuditReq {",
        "    pub action: String,",
        "    pub now_ms: i64,",
    ])
    if ver >= 11:
        lines.append("    #[serde(default)] pub http_code: i64,")
    if ver >= 14:
        lines.append("    #[serde(default)] pub promo_code: String,")
    lines.extend([
        "}",
        "",
        "#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]",
        "pub struct AuditOut {",
        "    pub allowed: bool,",
        "    pub http_status: i64,",
        "    pub target_url: String,",
        "    pub payload: String,",
        "    pub next_state: AuditState,",
        "    pub rem_budget: i64,",
        "}",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    out_dir = pathlib.Path(__file__).resolve().parent / "generated"
    out_dir.mkdir(exist_ok=True)
    for v in (1, 15):
        (out_dir / f"schema_v{v}.mir").write_text(mirage_schema_for_version(v), encoding="utf-8")
        (out_dir / f"types_v{v}.rs").write_text(rust_types_for_version(v), encoding="utf-8")
    print("Wrote schema_v1/v15.mir and types_v1/v15.rs")
