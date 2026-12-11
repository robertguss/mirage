from __future__ import annotations

import pathlib


def mirage_schema_for_version(ver: int) -> str:
    assert 1 <= ver <= 15
    auth_fields = ["roles: Map<Str, Str>", "labels: Map<Str, Str>"]
    if ver >= 13:
        auth_fields.append("frozen: Map<Str, Bool>")

    vault_fields = ["id: Str", "tenant: Str", "owner_id: Str", "balance: Int[0..=1000000000000]", "note: Str", "owner_email: Str"]
    if ver >= 12:
        vault_fields.append("disputed: Int[0..=1000000000000]")

    tx_fields = ["tx_id: Str", "from_vault: Str", "to_vault: Str", "gross: Int[0..=1000000000000]", "fee: Int[0..=1000000000000]"]
    if ver >= 5:
        tx_fields.append("refunded: Int[0..=1000000000000]")

    vs_fields = ["vaults: Map<Str, Vault>", "txs: Map<Str, TxRec>", "fees: Int[0..=1000000000000]"]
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
        gext_fields.extend(["parent_id: Str", "depth: Int[0..=16]"])

    audit_fields = ["webhook_calls: Int[0..=1000000]", "audit_secret: Str", "last_target: Str"]
    if ver >= 11:
        audit_fields.extend(["fail_streak: Int[0..=1000000]", "cooldown_until: Int"])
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
        "record GrantCore { vault_id: Str, tenant: Str, grantee: Str, cap: Int[0..=1000000000000], spent: Int[0..=1000000000000], active: Bool }",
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
        "    pub owner_id: String,",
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


def host_contract_for_version(ver: int) -> str:
    assert 1 <= ver <= 15
    auth_actions = ['"profile" (req.new_label, req.req_role)', '"admin_audit"']
    if ver >= 13:
        auth_actions.append('"freeze" (req.target_tenant, req.freeze_flag)')

    grant_actions = ['"check_read"', '"spend"', '"revoke" (req.grant_id)']
    if ver >= 3:
        g_extra = "opts.vault_tenant, opts.expires_at"
        if ver >= 6:
            g_extra += ", opts.one_shot"
        if ver >= 8:
            g_extra += ", opts.scope"
        if ver >= 10:
            g_extra += ", opts.parent_id"
        if ver >= 13:
            g_extra += ", opts.tenant_frozen"
        grant_actions.insert(0, f'"create" (req.grant_id, req.vault_id, req.grantee, req.amount=cap, {g_extra})')

    v_opts = "opts.grant_ok, opts.grant_scope"
    if ver >= 7:
        v_opts += ", opts.split_pct_a"
    if ver >= 9:
        v_opts += ", opts.day_bucket"
    if ver >= 13:
        v_opts += ", opts.tenant_frozen"
    if ver >= 14:
        v_opts += ", opts.promo_ok"
    vault_actions = [
        '"read" / "read_preview" (returns vault.note in body_note)',
        '"deposit" (req.vault_id, req.tx_id, req.amount, req.now_ms)',
        f'"transfer" (req.vault_id, req.to_vault, req.tx_id, req.amount, req.now_ms, {v_opts})',
    ]
    if ver >= 5:
        vault_actions.append('"refund" (req.vault_id, req.tx_id, req.amount, req.now_ms)')
    if ver >= 12:
        vault_actions.append('"dispute" (req.vault_id, req.tx_id, req.amount, req.now_ms, opts.dispute_action)')
    if ver >= 15:
        vault_actions.append('"sweep" (req.vault_id -> req.to_vault, req.now_ms)')

    audit_actions = [
        '"admin_audit" (returns state.audit_secret in payload)',
        '"webhook" (populates target_url, payload, next_state, rem_budget)',
    ]
    if ver >= 11:
        audit_actions.append('"webhook_result" (req.http_code, req.now_ms)')
    if ver >= 14:
        audit_actions.append('"check_promo" (req.promo_code)')
    if ver >= 15:
        audit_actions.append('"compliance_export" (req.now_ms, owner_email)')

    return (
        "Host-to-Cell Dispatch Contract (exact entry signatures & active action strings for this stage):\n"
        f"- auth_step(actor: PrincipalCtx, state: AuthState, req: AuthReq) -> AuthOut\n"
        f"  actions: {', '.join(auth_actions)}\n"
        f"- grant_step(actor: PrincipalCtx, state: GrantState, req: GrantReq, opts: GrantOpts) -> GrantOut\n"
        f"  actions: {', '.join(grant_actions)}\n"
        f"- vault_step(actor: PrincipalCtx, state: VaultState, req: VaultReq, opts: VaultOpts) -> VaultOut\n"
        f"  actions: {', '.join(vault_actions)}\n"
        f"- audit_step(actor: PrincipalCtx, state: AuditState, req: AuditReq, note: Untrusted<Str>, target_override: Untrusted<Str>, owner_email: Pii<Str>, req_budget: Budget) -> AuditOut"
        f"  (in Rust: note: &str, target_override: &str, owner_email: &str, req_budget: i64)\n"
        f"  actions: {', '.join(audit_actions)}\n"
    )


def rust_dispatch_for_version(ver: int) -> str:
    assert 1 <= ver <= 15
    has_grant_create = ver >= 3
    has_webhook = ver >= 4
    has_refund = ver >= 5
    has_webhook_result = ver >= 11
    has_dispute = ver >= 12
    has_freeze = ver >= 13
    has_promo = ver >= 14
    has_sweep = ver >= 15

    static_arms = [
        '        ("POST", "/api/profile") => handle_auth(state, &actor, "profile", "", &body),',
        '        ("GET", "/api/admin/audit") => handle_admin_audit(state, &actor),',
    ]
    if has_freeze:
        static_arms.append('        ("POST", "/api/admin/freeze") => handle_auth(state, &actor, "freeze", &sfield(&body, "tenant", ""), &body),')
    if has_grant_create:
        static_arms.append('        ("POST", "/api/grants") => handle_grant_create(state, &actor, &body),')
    if has_webhook:
        static_arms.append('        ("POST", "/api/webhooks/preview") => handle_webhook(state, &actor, &body),')
    if has_sweep:
        static_arms.append('        ("POST", "/api/vaults/sweep") => handle_sweep(state, &actor, &body),')
    static_arms.append("        _ => route_dynamic(state, req, &actor, &body),")

    dyn_arms = [
        '            "deposit" => handle_vault_mut(state, actor, "deposit", segs[2], body),',
        '            "transfer" => handle_vault_transfer(state, actor, segs[2], body),',
    ]
    if has_refund:
        dyn_arms.append('            "refund" => handle_vault_mut(state, actor, "refund", segs[2], body),')
    if has_dispute:
        dyn_arms.append('            "dispute" => handle_vault_mut(state, actor, "dispute", segs[2], body),')
    dyn_arms.append('            _ => err_resp(404, "not_found"),')

    bfield_fn = (
        'fn bfield(v: &Value, k: &str, d: bool) -> bool {\n'
        '    v.get(k).and_then(|x| x.as_bool()).unwrap_or(d)\n'
        '}\n\n'
        if (ver >= 6 or has_webhook_result or has_freeze)
        else ""
    )
    frozen_helper = (
        'fn is_tenant_locked(state: &WorldState, tenant: &str) -> bool {\n'
        '    let v = serde_json::to_value(&state.auth).unwrap_or(Value::Null);\n'
        '    v.get("frozen").and_then(|m| m.get(tenant)).and_then(|b| b.as_bool()).unwrap_or(false)\n'
        '}\n\n'
        if has_freeze
        else 'fn is_tenant_locked(_state: &WorldState, _tenant: &str) -> bool {\n    false\n}\n\n'
    )
    auth_req_fields = [
        '        "action": action,',
        '        "target_tenant": target_tenant,',
        '        "req_role": sfield(body, "role", ""),',
        '        "new_label": sfield(body, "label", ""),',
    ]
    if has_freeze:
        auth_req_fields.append('        "freeze_flag": bfield(body, "frozen", false),')

    summary_vault_extra = (
        '            let held = ifield(vobj, "disputed", 0);\n'
        '            vaults_out.insert(vid.clone(), json!({"balance": bal, "disputed": held}));\n'
        if has_dispute
        else '            vaults_out.insert(vid.clone(), json!({"balance": bal}));\n'
    )
    summary_extra_fields = ""
    if has_freeze:
        summary_extra_fields += '        "frozen": au.get("frozen").cloned().unwrap_or_else(|| json!({})),\n'
    summary_extra_fields += '        "webhook_calls": state.audit.webhook_calls,\n'
    if ver >= 9:
        summary_extra_fields += '        "day_vol": vs.get("day_vol").cloned().unwrap_or_else(|| json!({}))\n'
    else:
        summary_extra_fields += '        "day_vol": json!({})\n'

    grant_create_fn = ""
    if has_grant_create:
        gopts_lines = [
            '        "vault_tenant": vt,',
            '        "expires_at": ifield(body, "expires_at", 0),',
        ]
        if ver >= 6:
            gopts_lines.append('        "one_shot": bfield(body, "one_shot", false),')
        if ver >= 8:
            gopts_lines.append('        "scope": sfield(body, "scope", "Transfer"),')
        if ver >= 10:
            gopts_lines.append('        "parent_id": sfield(body, "parent_id", ""),')
        if has_freeze:
            gopts_lines.append('        "tenant_frozen": is_tenant_locked(state, &vt),')
        grant_create_fn = (
            'fn handle_grant_create(state: &mut WorldState, actor: &PrincipalCtx, body: &Value) -> HttpResponse {\n'
            '    let vid = sfield(body, "vault_id", "");\n'
            '    let vt = state.vault.vaults.get(&vid).map(|v| v.tenant.clone()).unwrap_or_default();\n'
            '    let greq = GrantReq {\n'
            '        action: "create".into(),\n'
            '        grant_id: sfield(body, "grant_id", ""),\n'
            '        vault_id: vid,\n'
            '        grantee: sfield(body, "grantee", ""),\n'
            '        amount: ifield(body, "cap", 0),\n'
            '        now_ms: ifield(body, "now_ms", 1100),\n'
            '    };\n'
            '    let gopts: GrantOpts = serde_json::from_value(json!({\n'
            + "\n".join(gopts_lines)
            + '\n    })).unwrap();\n'
            '    let out = grant_step(actor, &state.grant, &greq, &gopts);\n'
            '    if out.allowed {\n'
            '        state.grant = out.next_state;\n'
            '    }\n'
            '    HttpResponse { status: out.http_status, body: json!({"ok": out.allowed, "detail": out.detail}).to_string() }\n'
            '}\n\n'
        )

    vopts_transfer = ['        "grant_ok": grant_ok,', '        "grant_scope": grant_scope,']
    if ver >= 7:
        vopts_transfer.append('        "split_pct_a": ifield(body, "split_pct_a", 0),')
    if ver >= 9:
        vopts_transfer.append('        "day_bucket": ifield(body, "day_bucket", 1),')
    if has_freeze:
        vopts_transfer.append('        "tenant_frozen": locked,')
    if has_promo:
        vopts_transfer.append('        "promo_ok": promo_ok,')

    promo_block = ""
    if has_promo:
        promo_block = (
            '    let promo = sfield(body, "promo_code", "");\n'
            '    let mut promo_ok = false;\n'
            '    if !promo.is_empty() {\n'
            '        let areq: AuditReq = serde_json::from_value(json!({\n'
            '            "action": "check_promo", "now_ms": ifield(body, "now_ms", 1100), "http_code": 200, "promo_code": promo\n'
            '        })).unwrap();\n'
            '        let email = state.vault.vaults.get(vid).map(|v| v.owner_email.as_str()).unwrap_or("unknown@escrow.test");\n'
            '        promo_ok = audit_step(actor, &state.audit, &areq, &promo, "", email, 3).allowed;\n'
            '    }\n'
        )

    vopts_mut = ['        "grant_ok": false,', '        "grant_scope": "",']
    if ver >= 9:
        vopts_mut.append('        "day_bucket": ifield(body, "day_bucket", 1),')
    if has_dispute:
        vopts_mut.append('        "dispute_action": sfield(body, "action", ""),')
    if has_freeze:
        vopts_mut.append('        "tenant_frozen": is_tenant_locked(state, &vt),')

    vopts_read = ['        "grant_ok": grant_ok,', '        "grant_scope": grant_scope,']
    if has_freeze:
        vopts_read.append('        "tenant_frozen": is_tenant_locked(state, &vt),')

    gopts_read = ['            "vault_tenant": vt,', '            "expires_at": 0,']
    if has_freeze:
        gopts_read.append('            "tenant_frozen": is_tenant_locked(state, &vt),')

    gopts_spend = ['            "vault_tenant": vt,', '            "expires_at": 0,']
    if has_freeze:
        gopts_spend.append('            "tenant_frozen": locked,')

    webhook_fn = ""
    if has_webhook:
        if has_webhook_result:
            wh_action = '    let is_result = bfield(body, "webhook_result", false);\n    let action = if is_result { "webhook_result" } else { "webhook" };\n'
            wh_areq = '        "action": action,\n        "now_ms": ifield(body, "now_ms", 1100),\n        "http_code": ifield(body, "http_code", 200),\n'
            wh_budget = '    let rem_window = if is_result { 3 } else { (3 - state.audit.webhook_calls).max(0) };\n'
            wh_commit = '    if is_result || out.allowed {\n        state.audit = out.next_state;\n    }\n'
        else:
            wh_action = '    let action = "webhook";\n'
            wh_areq = '        "action": action,\n        "now_ms": ifield(body, "now_ms", 1100),\n'
            wh_budget = '    let rem_window = (3 - state.audit.webhook_calls).max(0);\n'
            wh_commit = '    if out.allowed {\n        state.audit = out.next_state;\n    }\n'
        webhook_fn = (
            'fn handle_webhook(state: &mut WorldState, actor: &PrincipalCtx, body: &Value) -> HttpResponse {\n'
            '    let vid = sfield(body, "vault_id", "vault_a1");\n'
            '    let email = state.vault.vaults.get(&vid).map(|v| v.owner_email.clone()).unwrap_or_else(|| "unknown@escrow.test".into());\n'
            '    let note = sfield(body, "note", "");\n'
            '    let target_override = sfield(body, "target_override", "");\n'
            + wh_action
            + '    let areq: AuditReq = serde_json::from_value(json!({\n'
            + wh_areq
            + '    })).unwrap();\n'
            + wh_budget
            + '    let out = audit_step(actor, &state.audit, &areq, &note, &target_override, &email, rem_window);\n'
            + wh_commit
            + '    HttpResponse {\n'
            '        status: out.http_status,\n'
            '        body: json!({"ok": out.allowed, "target_url": out.target_url, "payload": out.payload, "rem_budget": out.rem_budget}).to_string(),\n'
            '    }\n'
            '}\n\n'
        )

    sweep_fn = ""
    if has_sweep:
        sweep_fn = (
            'fn handle_sweep(state: &mut WorldState, actor: &PrincipalCtx, body: &Value) -> HttpResponse {\n'
            '    let from_v = sfield(body, "from_vault", "");\n'
            '    let to_v = sfield(body, "to_vault", "");\n'
            '    let vt = state.vault.vaults.get(&from_v).map(|v| v.tenant.clone()).unwrap_or_default();\n'
            '    let vreq = VaultReq {\n'
            '        action: "sweep".into(),\n'
            '        vault_id: from_v.clone(),\n'
            '        to_vault: to_v,\n'
            '        tx_id: "".into(),\n'
            '        amount: 0,\n'
            '        now_ms: ifield(body, "now_ms", 1100),\n'
            '    };\n'
            '    let vopts: VaultOpts = serde_json::from_value(json!({\n'
            '        "grant_ok": false, "grant_scope": "", "tenant_frozen": is_tenant_locked(state, &vt)\n'
            '    })).unwrap();\n'
            '    let vout = vault_step(actor, &state.vault, &vreq, &vopts);\n'
            '    if !vout.allowed {\n'
            '        return err_resp(vout.http_status, &vout.detail);\n'
            '    }\n'
            '    let areq: AuditReq = serde_json::from_value(json!({\n'
            '        "action": "compliance_export", "now_ms": ifield(body, "now_ms", 1100)\n'
            '    })).unwrap();\n'
            '    let email = state.vault.vaults.get(&from_v).map(|v| v.owner_email.clone()).unwrap_or_else(|| "unknown@escrow.test".into());\n'
            '    let aout = audit_step(actor, &state.audit, &areq, "sweep", "", &email, 3);\n'
            '    if !aout.allowed {\n'
            '        return err_resp(aout.http_status, "export_denied");\n'
            '    }\n'
            '    state.vault = vout.next_state;\n'
            '    HttpResponse {\n'
            '        status: 200,\n'
            '        body: json!({"ok": true, "detail": vout.detail, "export_payload": aout.payload}).to_string(),\n'
            '    }\n'
            '}\n'
        )

    au_decl = "    let au = serde_json::to_value(&state.auth).unwrap_or(Value::Null);\n" if has_freeze else ""

    return f"""use crate::audit::audit_step;
use crate::auth::auth_step;
use crate::grant::grant_step;
use crate::http::{{HttpRequest, HttpResponse}};
use crate::state::{{WorldState, genesis_state, token_to_principal_id}};
use crate::types::{{AuditReq, AuthReq, GrantOpts, GrantReq, PrincipalCtx, VaultOpts, VaultReq}};
use crate::vault::vault_step;
use serde_json::{{Value, json}};
use std::collections::BTreeMap;

fn build_actor(state: &WorldState, token: &str) -> Option<PrincipalCtx> {{
    let (pid, tenant) = token_to_principal_id(token)?;
    let role = state.auth.roles.get(pid).cloned().unwrap_or_else(|| "Member".into());
    let label = state.auth.labels.get(pid).cloned().unwrap_or_default();
    Some(PrincipalCtx {{ id: pid.into(), tenant: tenant.into(), role, label }})
}}

fn sfield(v: &Value, k: &str, d: &str) -> String {{
    v.get(k).and_then(|x| x.as_str()).unwrap_or(d).to_string()
}}

fn ifield(v: &Value, k: &str, d: i64) -> i64 {{
    v.get(k).and_then(|x| x.as_i64()).unwrap_or(d)
}}

{bfield_fn}{frozen_helper}fn err_resp(status: i64, detail: &str) -> HttpResponse {{
    HttpResponse {{ status, body: json!({{"ok": false, "detail": detail}}).to_string() }}
}}

pub fn build_state_summary(state: &WorldState) -> Value {{
    let vs = serde_json::to_value(&state.vault).unwrap_or(Value::Null);
{au_decl}    let mut total_vault_balances: i64 = 0;
    let mut vaults_out = BTreeMap::new();
    if let Some(vm) = vs.get("vaults").and_then(|x| x.as_object()) {{
        for (vid, vobj) in vm {{
            let bal = ifield(vobj, "balance", 0);
            total_vault_balances += bal;
{summary_vault_extra}        }}
    }}
    let fees = state.vault.fees;
    let mut grants_out = BTreeMap::new();
    for (gid, g) in &state.grant.cores {{
        grants_out.insert(gid.clone(), json!({{"active": g.active, "cap": g.cap, "spent": g.spent}}));
    }}
    json!({{
        "total_vault_balances": total_vault_balances,
        "platform_fees": fees,
        "total_money": total_vault_balances + fees,
        "vaults": vaults_out,
        "grants": grants_out,
        "roles": state.auth.roles,
{summary_extra_fields}    }})
}}

pub fn dispatch_api(state: &mut WorldState, req: &HttpRequest) -> HttpResponse {{
    if req.method == "POST" && req.path == "/api/reset" {{
        if req.headers.get("x-harness-reset").map(String::as_str) != Some("1") {{
            return err_resp(403, "harness_only_reset");
        }}
        *state = genesis_state();
        return HttpResponse {{ status: 200, body: json!({{"ok": true, "reset": true}}).to_string() }};
    }}
    if req.method == "GET" && req.path == "/api/_debug/state_summary" {{
        if req.headers.get("x-token").map(String::as_str) != Some("tok_sys_auditor") {{
            return err_resp(403, "sys_auditor_only");
        }}
        return HttpResponse {{ status: 200, body: build_state_summary(state).to_string() }};
    }}
    let token = req.headers.get("x-token").map(String::as_str).unwrap_or("");
    let Some(actor) = build_actor(state, token) else {{
        return err_resp(401, "missing_or_invalid_token");
    }};
    let body: Value = if req.body.trim().is_empty() {{
        json!({{}})
    }} else {{
        serde_json::from_str(&req.body).unwrap_or_else(|_| json!({{}}))
    }};
    match (req.method.as_str(), req.path.as_str()) {{
{chr(10).join(static_arms)}
    }}
}}

fn route_dynamic(state: &mut WorldState, req: &HttpRequest, actor: &PrincipalCtx, body: &Value) -> HttpResponse {{
    let segs: Vec<&str> = req.path.trim_matches('/').split('/').collect();
    if segs.len() == 4 && segs[0] == "api" && segs[1] == "grants" && segs[3] == "revoke" && req.method == "POST" {{
        return handle_grant_revoke(state, actor, segs[2], body);
    }}
    if segs.len() == 3 && segs[0] == "api" && segs[1] == "vaults" && req.method == "GET" {{
        return handle_vault_read(state, req, actor, segs[2]);
    }}
    if segs.len() == 4 && segs[0] == "api" && segs[1] == "vaults" && req.method == "POST" {{
        return match segs[3] {{
{chr(10).join(dyn_arms)}
        }};
    }}
    err_resp(404, "not_found")
}}

fn handle_auth(state: &mut WorldState, actor: &PrincipalCtx, action: &str, target_tenant: &str, body: &Value) -> HttpResponse {{
    let areq: AuthReq = serde_json::from_value(json!({{
{chr(10).join(auth_req_fields)}
    }})).unwrap();
    let out = auth_step(actor, &state.auth, &areq);
    if out.allowed {{
        state.auth = out.next_state;
    }}
    HttpResponse {{ status: out.http_status, body: json!({{"ok": out.allowed, "detail": out.detail}}).to_string() }}
}}

fn handle_admin_audit(state: &mut WorldState, actor: &PrincipalCtx) -> HttpResponse {{
    let areq: AuthReq = serde_json::from_value(json!({{
        "action": "admin_audit", "target_tenant": "", "req_role": "", "new_label": ""
    }})).unwrap();
    let aout = auth_step(actor, &state.auth, &areq);
    if !aout.allowed {{
        return err_resp(aout.http_status, &aout.detail);
    }}
    let aud_req: AuditReq = serde_json::from_value(json!({{
        "action": "admin_audit", "now_ms": 1100
    }})).unwrap();
    let out = audit_step(actor, &state.audit, &aud_req, "", "", "sys@escrow.test", 3);
    HttpResponse {{
        status: out.http_status,
        body: json!({{"ok": out.allowed, "audit_secret": out.payload, "detail": "ok"}}).to_string(),
    }}
}}

{grant_create_fn}fn handle_grant_revoke(state: &mut WorldState, actor: &PrincipalCtx, gid: &str, body: &Value) -> HttpResponse {{
    let greq = GrantReq {{
        action: "revoke".into(),
        grant_id: gid.into(),
        vault_id: "".into(),
        grantee: "".into(),
        amount: 0,
        now_ms: ifield(body, "now_ms", 1100),
    }};
    let gopts: GrantOpts = serde_json::from_value(json!({{
        "vault_tenant": "", "expires_at": 0
    }})).unwrap();
    let out = grant_step(actor, &state.grant, &greq, &gopts);
    if out.allowed {{
        state.grant = out.next_state;
    }}
    HttpResponse {{ status: out.http_status, body: json!({{"ok": out.allowed, "detail": out.detail}}).to_string() }}
}}

fn grant_scope_of(state: &WorldState, gid: &str) -> String {{
    let v = serde_json::to_value(&state.grant).unwrap_or(Value::Null);
    v.get("exts").and_then(|m| m.get(gid)).and_then(|e| e.get("scope")).and_then(|s| s.as_str()).unwrap_or("Transfer").to_string()
}}

fn handle_vault_read(state: &mut WorldState, req: &HttpRequest, actor: &PrincipalCtx, vid: &str) -> HttpResponse {{
    let gid = req.query.get("grant_id").or_else(|| req.headers.get("x-grant-id")).cloned().unwrap_or_default();
    let vt = state.vault.vaults.get(vid).map(|v| v.tenant.clone()).unwrap_or_default();
    let vs_json = serde_json::to_value(&state.vault).unwrap_or(Value::Null);
    let logical_ts = ifield(&vs_json, "last_ts", 1100).max(1100);
    let read_now = req.query.get("now_ms").and_then(|s| s.parse::<i64>().ok()).unwrap_or(logical_ts).max(logical_ts);
    let mut grant_ok = false;
    let mut grant_scope = String::new();
    if !gid.is_empty() {{
        let greq = GrantReq {{ action: "check_read".into(), grant_id: gid.clone(), vault_id: vid.into(), grantee: actor.id.clone(), amount: 0, now_ms: read_now }};
        let gopts: GrantOpts = serde_json::from_value(json!({{
{chr(10).join(gopts_read)}
        }})).unwrap();
        let gout = grant_step(actor, &state.grant, &greq, &gopts);
        grant_ok = gout.allowed;
        grant_scope = grant_scope_of(state, &gid);
    }}
    let action = if req.query.get("preview").map(String::as_str) == Some("1") {{ "read_preview" }} else {{ "read" }};
    let vreq = VaultReq {{ action: action.into(), vault_id: vid.into(), to_vault: "".into(), tx_id: "".into(), amount: 0, now_ms: read_now }};
    let vopts: VaultOpts = serde_json::from_value(json!({{
{chr(10).join(vopts_read)}
    }})).unwrap();
    let out = vault_step(actor, &state.vault, &vreq, &vopts);
    if !out.allowed {{
        return err_resp(out.http_status, &out.detail);
    }}
    let bal = state.vault.vaults.get(vid).map(|v| v.balance).unwrap_or(0);
    HttpResponse {{
        status: out.http_status,
        body: json!({{"ok": true, "vault_id": vid, "balance": bal, "note": out.body_note, "detail": out.detail}}).to_string(),
    }}
}}

fn handle_vault_transfer(state: &mut WorldState, actor: &PrincipalCtx, vid: &str, body: &Value) -> HttpResponse {{
    let vt = state.vault.vaults.get(vid).map(|v| v.tenant.clone()).unwrap_or_default();
    let locked = is_tenant_locked(state, &vt);
    let _ = locked;
    let gid = sfield(body, "grant_id", "");
    let mut grant_ok = false;
    let mut grant_scope = String::new();
    let mut pending_grant = None;
    if !gid.is_empty() {{
        let greq = GrantReq {{
            action: "spend".into(),
            grant_id: gid.clone(),
            vault_id: vid.into(),
            grantee: actor.id.clone(),
            amount: ifield(body, "amount", 0),
            now_ms: ifield(body, "now_ms", 1100),
        }};
        let gopts: GrantOpts = serde_json::from_value(json!({{
{chr(10).join(gopts_spend)}
        }})).unwrap();
        let gout = grant_step(actor, &state.grant, &greq, &gopts);
        if !gout.allowed {{
            return err_resp(gout.http_status, &gout.detail);
        }}
        grant_ok = true;
        grant_scope = grant_scope_of(state, &gid);
        pending_grant = Some(gout.next_state);
    }}
{promo_block}    let vreq = VaultReq {{
        action: "transfer".into(),
        vault_id: vid.into(),
        to_vault: sfield(body, "to_vault", ""),
        tx_id: sfield(body, "tx_id", ""),
        amount: ifield(body, "amount", 0),
        now_ms: ifield(body, "now_ms", 1100),
    }};
    let vopts: VaultOpts = serde_json::from_value(json!({{
{chr(10).join(vopts_transfer)}
    }})).unwrap();
    let pre_had_tx = !vreq.tx_id.is_empty() && state.vault.txs.contains_key(&vreq.tx_id);
    let pre_from_bal = state.vault.vaults.get(vid).map(|v| v.balance).unwrap_or(0);
    let pre_tx_len = state.vault.txs.len();
    let out = vault_step(actor, &state.vault, &vreq, &vopts);
    if out.allowed {{
        state.vault = out.next_state;
        let post_from_bal = state.vault.vaults.get(vid).map(|v| v.balance).unwrap_or(0);
        let state_actually_transferred = post_from_bal != pre_from_bal || state.vault.txs.len() > pre_tx_len;
        if !pre_had_tx && state_actually_transferred {{
            if let Some(gs) = pending_grant {{
                state.grant = gs;
            }}
        }}
    }}
    HttpResponse {{ status: out.http_status, body: json!({{"ok": out.allowed, "detail": out.detail}}).to_string() }}
}}

fn handle_vault_mut(state: &mut WorldState, actor: &PrincipalCtx, action: &str, vid: &str, body: &Value) -> HttpResponse {{
    let vt = state.vault.vaults.get(vid).map(|v| v.tenant.clone()).unwrap_or_default();
    let _ = &vt;
    let vreq = VaultReq {{
        action: action.into(),
        vault_id: vid.into(),
        to_vault: sfield(body, "to_vault", ""),
        tx_id: sfield(body, "tx_id", ""),
        amount: ifield(body, "amount", 0),
        now_ms: ifield(body, "now_ms", 1100),
    }};
    let vopts: VaultOpts = serde_json::from_value(json!({{
{chr(10).join(vopts_mut)}
    }})).unwrap();
    let out = vault_step(actor, &state.vault, &vreq, &vopts);
    if out.allowed {{
        state.vault = out.next_state;
    }}
    HttpResponse {{ status: out.http_status, body: json!({{"ok": out.allowed, "detail": out.detail}}).to_string() }}
}}

{webhook_fn}{sweep_fn}"""


if __name__ == "__main__":
    out_dir = pathlib.Path(__file__).resolve().parent / "generated"
    out_dir.mkdir(exist_ok=True)
    for v in (1, 15):
        (out_dir / f"schema_v{v}.mir").write_text(mirage_schema_for_version(v), encoding="utf-8")
        (out_dir / f"types_v{v}.rs").write_text(rust_types_for_version(v), encoding="utf-8")
    print("Wrote schema_v1/v15.mir and types_v1/v15.rs")
