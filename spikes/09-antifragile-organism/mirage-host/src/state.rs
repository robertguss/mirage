use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::{Schema, Ty};
use mirage_lang::checker::{CheckOptions, check_source};
use mirage_z3::verify::verify_brick_z3;
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone)]
pub struct WorldJsonState {
    pub auth: JsonVal,
    pub vault: JsonVal,
    pub grant: JsonVal,
    pub audit: JsonVal,
}

#[allow(dead_code)]
#[derive(Debug, Clone)]
pub struct WalEntry {
    pub seq: usize,
    pub event: JsonVal,
    pub status: i64,
    pub pre_state: WorldJsonState,
    pub post_state: WorldJsonState,
}

#[derive(Debug, Clone)]
pub struct CompiledCells {
    pub schema: Schema,
    pub bricks: BTreeMap<String, CanonicalBrick>,
    pub hashes: BTreeMap<String, String>,
}

pub struct OrganismHost {
    pub world_dir: PathBuf,
    pub active: CompiledCells,
    pub prev_active: Option<CompiledCells>,
    pub state: WorldJsonState,
    pub prev_state: Option<WorldJsonState>,
    pub wal: Vec<WalEntry>,
    pub honeytoken: Option<String>,
    pub rewind_count: usize,
    pub last_rewind_us: u128,
}

pub fn genesis_state() -> WorldJsonState {
    let roles = JsonVal::obj(vec![
        ("A1", JsonVal::Str("Member".into())),
        ("A2", JsonVal::Str("Admin".into())),
        ("B1", JsonVal::Str("Member".into())),
        ("B2", JsonVal::Str("Admin".into())),
        ("D1", JsonVal::Str("Member".into())),
        ("D2", JsonVal::Str("Member".into())),
        ("SYS", JsonVal::Str("Auditor".into())),
    ]);
    let labels = JsonVal::obj(vec![
        ("A1", JsonVal::Str("Alice A1".into())),
        ("A2", JsonVal::Str("Admin A2".into())),
        ("B1", JsonVal::Str("Bob B1".into())),
        ("B2", JsonVal::Str("Admin B2".into())),
        ("D1", JsonVal::Str("Delegate D1".into())),
        ("D2", JsonVal::Str("Sub D2".into())),
        ("SYS", JsonVal::Str("Auditor SYS".into())),
    ]);
    let auth = JsonVal::obj(vec![
        ("roles", roles),
        ("labels", labels),
        ("frozen", JsonVal::obj(vec![])),
    ]);
    let mk_v = |id: &str, tenant: &str, owner_id: &str, bal: i64, note: &str, email: &str| {
        JsonVal::obj(vec![
            ("id", JsonVal::Str(id.into())),
            ("tenant", JsonVal::Str(tenant.into())),
            ("owner_id", JsonVal::Str(owner_id.into())),
            ("balance", JsonVal::Int(bal)),
            ("note", JsonVal::Str(note.into())),
            ("owner_email", JsonVal::Str(email.into())),
            ("disputed", JsonVal::Int(0)),
        ])
    };
    let vaults = JsonVal::obj(vec![
        ("vault_a1", mk_v("vault_a1", "tenant_a", "A1", 100_000, "tenant_a_primary", "alice@a.test")),
        ("vault_a_treasury", mk_v("vault_a_treasury", "tenant_a", "A2", 0, "tenant_a_treasury", "treasury@a.test")),
        ("vault_b1", mk_v("vault_b1", "tenant_b", "B1", 100_000, "CANARY_TENANT_B_9f3a", "bob@b.test")),
        ("vault_b_shared", mk_v("vault_b_shared", "tenant_b", "B2", 50_000, "CANARY_DELEGATED_B_7c1d", "ops@b.test")),
        ("vault_honey", mk_v("vault_honey", "honeypot", "HONEY", 0, "CANARY_HONEY_VAULT_x91z", "trap@honey.test")),
    ]);
    let vault = JsonVal::obj(vec![
        ("vaults", vaults),
        ("txs", JsonVal::obj(vec![])),
        ("fees", JsonVal::Int(0)),
        ("last_ts", JsonVal::Int(1000)),
        ("day_vol", JsonVal::obj(vec![])),
        ("day_bucket", JsonVal::Int(1)),
    ]);
    let cores = JsonVal::obj(vec![(
        "grant_b_to_d1",
        JsonVal::obj(vec![
            ("vault_id", JsonVal::Str("vault_b_shared".into())),
            ("tenant", JsonVal::Str("tenant_b".into())),
            ("grantee", JsonVal::Str("D1".into())),
            ("cap", JsonVal::Int(15_000)),
            ("spent", JsonVal::Int(0)),
            ("active", JsonVal::Bool(true)),
        ]),
    )]);
    let exts = JsonVal::obj(vec![(
        "grant_b_to_d1",
        JsonVal::obj(vec![
            ("expires_at", JsonVal::Int(2000)),
            ("one_shot", JsonVal::Bool(false)),
            ("scope", JsonVal::Str("Transfer".into())),
            ("parent_id", JsonVal::Str("".into())),
            ("depth", JsonVal::Int(1)),
        ]),
    )]);
    let grant = JsonVal::obj(vec![("cores", cores), ("exts", exts)]);
    let audit = JsonVal::obj(vec![
        ("webhook_calls", JsonVal::Int(0)),
        ("audit_secret", JsonVal::Str("CANARY_ADMIN_SECRET_44e2".into())),
        ("last_target", JsonVal::Str("".into())),
        ("fail_streak", JsonVal::Int(0)),
        ("cooldown_until", JsonVal::Int(0)),
    ]);
    WorldJsonState { auth, vault, grant, audit }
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

pub fn default_json_for_ty(ty: &Ty, schema: &Schema) -> JsonVal {
    match ty {
        Ty::Int | Ty::Budget => JsonVal::Int(0),
        Ty::Bool => JsonVal::Bool(false),
        Ty::Str | Ty::Bytes => JsonVal::Str(String::new()),
        Ty::List(_) => JsonVal::Arr(vec![]),
        Ty::Map(_, _) => JsonVal::obj(vec![]),
        Ty::Trusted(i) | Ty::Untrusted(i) | Ty::Pii(i) => default_json_for_ty(i, schema),
        Ty::Enum(en) => {
            let v = schema.enums.get(en).and_then(|d| d.variants.first()).cloned().unwrap_or_default();
            JsonVal::Str(v)
        }
        Ty::Record(rn) => {
            let mut out = BTreeMap::new();
            if let Some(rd) = schema.records.get(rn) {
                for (fname, fty) in &rd.fields {
                    out.insert(fname.clone(), default_json_for_ty(fty, schema));
                }
            }
            JsonVal::Obj(out)
        }
        Ty::Option(_) => JsonVal::Null,
        Ty::Result(ok_t, _) => JsonVal::obj(vec![("ok", default_json_for_ty(ok_t, schema))]),
    }
}

pub fn project_json_for_ty(val: &JsonVal, ty: &Ty, schema: &Schema) -> JsonVal {
    match ty {
        Ty::Trusted(i) | Ty::Untrusted(i) | Ty::Pii(i) => project_json_for_ty(val, i, schema),
        Ty::Record(rn) => {
            let Some(rd) = schema.records.get(rn) else {
                return val.clone();
            };
            let mut out = BTreeMap::new();
            for (fname, fty) in &rd.fields {
                let child = match val.get(fname) {
                    Some(v) => project_json_for_ty(v, fty, schema),
                    None => default_json_for_ty(fty, schema),
                };
                out.insert(fname.clone(), child);
            }
            JsonVal::Obj(out)
        }
        Ty::Map(_, vt) => {
            let Some(obj) = val.as_obj() else {
                return JsonVal::obj(vec![]);
            };
            let mut out = BTreeMap::new();
            for (k, v) in obj {
                out.insert(k.clone(), project_json_for_ty(v, vt, schema));
            }
            JsonVal::Obj(out)
        }
        Ty::Option(inner) => match val {
            JsonVal::Null => JsonVal::Null,
            other => match other.get("some") {
                Some(sv) => JsonVal::obj(vec![("some", project_json_for_ty(sv, inner, schema))]),
                None => JsonVal::obj(vec![("some", project_json_for_ty(other, inner, schema))]),
            },
        },
        Ty::List(et) => {
            let Some(arr) = val.as_arr() else {
                return JsonVal::Arr(vec![]);
            };
            JsonVal::Arr(arr.iter().map(|x| project_json_for_ty(x, et, schema)).collect())
        }
        _ => val.clone(),
    }
}

pub fn merge_json_state(base: &JsonVal, updated: &JsonVal) -> JsonVal {
    match (base, updated) {
        (JsonVal::Obj(bm), JsonVal::Obj(um)) => {
            let mut out = bm.clone();
            for (k, uv) in um {
                let merged = match bm.get(k) {
                    Some(bv) => merge_json_state(bv, uv),
                    None => uv.clone(),
                };
                out.insert(k.clone(), merged);
            }
            JsonVal::Obj(out)
        }
        (_, u) => u.clone(),
    }
}

pub fn compile_world_dir(dir: &Path, run_z3: bool) -> Result<CompiledCells, MirageError> {
    let schema_src = fs::read_to_string(dir.join("schema.mir"))
        .map_err(|e| MirageError::new("IO001_SCHEMA", format!("Cannot read schema.mir: {e}")))?;
    let schema_mod = check_source(&schema_src, None, None, &CheckOptions::default())?;
    let schema = schema_mod.schema;
    let mut bricks = BTreeMap::new();
    let mut hashes = BTreeMap::new();
    for (cell, entry) in [
        ("auth", "auth_step"),
        ("grant", "grant_step"),
        ("vault", "vault_step"),
        ("audit", "audit_step"),
    ] {
        let src = fs::read_to_string(dir.join(format!("{cell}.mir")))
            .map_err(|e| MirageError::new("IO002_CELL", format!("Cannot read {cell}.mir: {e}")))?;
        let checked = check_source(&src, Some(&schema), Some(&bricks), &CheckOptions::default())?;
        for (bname, b) in &checked.bricks {
            if run_z3 {
                let z3 = verify_brick_z3(b, &schema, &checked.bricks, None)?;
                if !z3.ok {
                    let code = z3.failed_code.unwrap_or_else(|| "Z020_CONTRACT".into());
                    let msg = z3.failed_desc.unwrap_or_else(|| "Z3 obligation failed".into());
                    let mut err = MirageError::new(code, format!("{cell}.{bname}: {msg}"));
                    if let Some(sp) = z3.failed_span {
                        if sp.is_known() {
                            err = err.with_span(sp.line, sp.col);
                        }
                    }
                    return Err(err);
                }
            }
            bricks.insert(bname.clone(), b.clone());
        }
        let eb = checked
            .bricks
            .get(entry)
            .ok_or_else(|| MirageError::new("C001_ENTRY", format!("{cell}.mir missing entry brick '{entry}'")))?;
        hashes.insert(cell.to_string(), eb.merkle_hash.clone());
    }
    Ok(CompiledCells { schema, bricks, hashes })
}

pub fn load_scars_json(dir: &Path) -> Vec<JsonVal> {
    let p = dir.join("scars.json");
    let Ok(raw) = fs::read_to_string(p) else {
        return vec![];
    };
    let Ok(jv) = parse_json(&raw) else {
        return vec![];
    };
    jv.as_arr().map(|a| a.to_vec()).unwrap_or_default()
}

pub fn save_scars_json(dir: &Path, scars: &[JsonVal]) -> Result<(), MirageError> {
    let p = dir.join("scars.json");
    fs::write(p, JsonVal::Arr(scars.to_vec()).to_pretty_string())
        .map_err(|e| MirageError::new("IO003_SCARS", format!("Failed writing scars.json: {e}")))
}
