use crate::checkpoint::{self, boundary};
use crate::obligation::{
    ObligationRecord, ObligationReport, ObligationStatus, authorized_obligations_digest,
    evaluate_obligations,
};
use crate::obligation_migrate::{FieldFill, MigrationSummary, migrate_obligations_in_memory};
use mirage_core::error::MirageError;
use mirage_core::fs_lock::{
    FileLock, append_jsonl, atomic_write_bytes, atomic_write_json, now_unix_ms, sync_parent,
};
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::domain_hash_hex;
use mirage_ir::codec::{
    decode_canonical_brick, decode_schema_bytes, encode_brick_bytes, encode_schema_bytes,
};
use mirage_ir::ir::{BrickLabels, CanonicalBrick, collect_callees_ir};
use mirage_ir::types::Schema;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone)]
pub struct WorldManifest {
    pub version: i64,
    pub schema_hash: String,
    pub candidate_schema_hash: Option<String>,
    pub prev_schema_hash: Option<String>,
    pub cells: BTreeMap<String, Vec<String>>,
    pub active_hashes: BTreeMap<String, String>,
    pub candidate_hashes: BTreeMap<String, String>,
    pub fuzz_passed_hashes: Option<BTreeMap<String, String>>,
    pub fuzz_passed_scars: Option<Vec<String>>,
    pub fuzz_passed_obligations: Option<String>,
    pub prev_active_hashes: Option<BTreeMap<String, String>>,
    pub owner_token_hash: Option<String>,
}

fn opt_str_json(v: &Option<String>) -> JsonVal {
    match v {
        Some(s) => JsonVal::Str(s.clone()),
        None => JsonVal::Null,
    }
}

fn parse_opt_str_field(jv: &JsonVal, key: &str) -> Result<Option<String>, MirageError> {
    match jv.get(key) {
        Some(JsonVal::Null) | None => Ok(None),
        Some(v) => v
            .as_str()
            .map(|s| Some(s.to_string()))
            .ok_or_else(|| MirageError::new("W001_MANIFEST", format!("Manifest invalid '{key}'"))),
    }
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (x, y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
}

pub fn hash_owner_token(token: &str) -> String {
    domain_hash_hex("mirage.owner.v1", token.as_bytes())
}

fn require_owner_auth(expected: Option<&str>, supplied: Option<&str>) -> Result<(), MirageError> {
    let Some(expected_hash) = expected else {
        return Ok(());
    };
    if let Some(tok) = supplied
        && !tok.is_empty()
        && constant_time_eq(hash_owner_token(tok).as_bytes(), expected_hash.as_bytes())
    {
        return Ok(());
    }
    Err(MirageError::new(
        "W020_OWNER_REQUIRED",
        "Owner token required to authorize, supersede, or modify authorized obligations; submit as 'provisional' for owner review",
    ))
}

fn requires_owner_status(status: ObligationStatus) -> bool {
    matches!(
        status,
        ObligationStatus::Authorized | ObligationStatus::Superseded
    )
}

fn select_provisional_targets(
    records: &[ObligationRecord],
    ids: Option<&[String]>,
) -> Result<Vec<usize>, MirageError> {
    let mut targets = Vec::new();
    match ids {
        None => {
            for (idx, rec) in records.iter().enumerate() {
                if rec.status == ObligationStatus::Provisional {
                    targets.push(idx);
                }
            }
            if targets.is_empty() {
                return Err(MirageError::new(
                    "W016_OBLIGATION",
                    "No provisional obligations pending approval",
                ));
            }
        }
        Some(requested) => {
            if requested.is_empty() {
                return Err(MirageError::new(
                    "W016_OBLIGATION",
                    "Specify at least one obligation id or use --all-provisional",
                ));
            }
            for id in requested {
                let pos = records.iter().position(|r| r.id == *id).ok_or_else(|| {
                    MirageError::new("W016_OBLIGATION", format!("Unknown obligation '{id}'"))
                })?;
                if records[pos].status != ObligationStatus::Provisional {
                    return Err(MirageError::new(
                        "W016_OBLIGATION",
                        format!(
                            "Obligation '{id}' is '{}', expected 'provisional'",
                            records[pos].status.as_str()
                        ),
                    ));
                }
                if !targets.contains(&pos) {
                    targets.push(pos);
                }
            }
        }
    }
    Ok(targets)
}

fn restore_checkpoint<H: Clone, S>(
    version: &mut i64,
    active: &mut H,
    candidate: &mut H,
    previous: &mut Option<H>,
    approved: &mut Option<H>,
    scars: &mut Option<S>,
) -> Result<(), &'static str> {
    let next = version.checked_add(1).ok_or("Manifest version exhausted")?;
    let saved = previous
        .take()
        .ok_or("No previous committed checkpoint available for rewind")?;
    *active = saved.clone();
    *candidate = saved;
    *version = next;
    *approved = None;
    *scars = None;
    Ok(())
}

impl WorldManifest {
    pub fn effective_candidate_schema_hash(&self) -> &str {
        self.candidate_schema_hash
            .as_deref()
            .unwrap_or(&self.schema_hash)
    }

    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("version", JsonVal::Int(self.version)),
            ("schema_hash", JsonVal::Str(self.schema_hash.clone())),
            (
                "candidate_schema_hash",
                opt_str_json(&self.candidate_schema_hash),
            ),
            ("prev_schema_hash", opt_str_json(&self.prev_schema_hash)),
            ("cells", cells_to_json(&self.cells)),
            ("active_hashes", map_to_json(&self.active_hashes)),
            ("candidate_hashes", map_to_json(&self.candidate_hashes)),
            (
                "fuzz_passed_hashes",
                match &self.fuzz_passed_hashes {
                    Some(m) => map_to_json(m),
                    None => JsonVal::Null,
                },
            ),
            (
                "fuzz_passed_scars",
                match &self.fuzz_passed_scars {
                    Some(s) => JsonVal::Arr(s.iter().cloned().map(JsonVal::Str).collect()),
                    None => JsonVal::Null,
                },
            ),
            (
                "fuzz_passed_obligations",
                opt_str_json(&self.fuzz_passed_obligations),
            ),
            (
                "prev_active_hashes",
                match &self.prev_active_hashes {
                    Some(m) => map_to_json(m),
                    None => JsonVal::Null,
                },
            ),
            ("owner_token_hash", opt_str_json(&self.owner_token_hash)),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |k: &str| MirageError::new("W001_MANIFEST", format!("Manifest missing '{k}'"));
        Ok(Self {
            version: jv.get("version").and_then(|v| v.as_i64()).unwrap_or(1),
            schema_hash: jv
                .get("schema_hash")
                .and_then(|v| v.as_str())
                .ok_or_else(|| err("schema_hash"))?
                .to_string(),
            candidate_schema_hash: parse_opt_str_field(jv, "candidate_schema_hash")?,
            prev_schema_hash: parse_opt_str_field(jv, "prev_schema_hash")?,
            cells: match jv.get("cells") {
                Some(v) => json_to_cells(v)?,
                None => BTreeMap::new(),
            },
            active_hashes: json_to_map(
                jv.get("active_hashes")
                    .ok_or_else(|| err("active_hashes"))?,
            )?,
            candidate_hashes: json_to_map(
                jv.get("candidate_hashes")
                    .ok_or_else(|| err("candidate_hashes"))?,
            )?,
            fuzz_passed_hashes: match jv.get("fuzz_passed_hashes") {
                Some(JsonVal::Null) | None => None,
                Some(v) => Some(json_to_map(v)?),
            },
            fuzz_passed_scars: match jv.get("fuzz_passed_scars") {
                Some(JsonVal::Null) | None => None,
                Some(v) => Some(json_to_str_vec(v)?),
            },
            fuzz_passed_obligations: parse_opt_str_field(jv, "fuzz_passed_obligations")?,
            prev_active_hashes: match jv.get("prev_active_hashes") {
                Some(JsonVal::Null) | None => None,
                Some(v) => Some(json_to_map(v)?),
            },
            owner_token_hash: parse_opt_str_field(jv, "owner_token_hash")?,
        })
    }

    pub fn cell_of_slot(&self, slot_id: &str) -> Option<&str> {
        for (cell, slots) in &self.cells {
            if slots.iter().any(|s| s == slot_id) {
                return Some(cell.as_str());
            }
        }
        None
    }
}

fn map_to_json(m: &BTreeMap<String, String>) -> JsonVal {
    let mut out = BTreeMap::new();
    for (k, v) in m {
        out.insert(k.clone(), JsonVal::Str(v.clone()));
    }
    JsonVal::Obj(out)
}

fn json_to_map(jv: &JsonVal) -> Result<BTreeMap<String, String>, MirageError> {
    let obj = jv
        .as_obj()
        .ok_or_else(|| MirageError::new("W001_MANIFEST", "Expected JSON string map"))?;
    let mut out = BTreeMap::new();
    for (k, v) in obj {
        let s = v
            .as_str()
            .ok_or_else(|| MirageError::new("W001_MANIFEST", "Expected string value in map"))?;
        out.insert(k.clone(), s.to_string());
    }
    Ok(out)
}

fn json_to_str_vec(jv: &JsonVal) -> Result<Vec<String>, MirageError> {
    let arr = jv
        .as_arr()
        .ok_or_else(|| MirageError::new("W001_MANIFEST", "Expected JSON string array"))?;
    let mut out = Vec::with_capacity(arr.len());
    for v in arr {
        let s = v
            .as_str()
            .ok_or_else(|| MirageError::new("W001_MANIFEST", "Expected string in array"))?;
        out.push(s.to_string());
    }
    Ok(out)
}

fn cells_to_json(cells: &BTreeMap<String, Vec<String>>) -> JsonVal {
    let mut out = BTreeMap::new();
    for (k, slots) in cells {
        out.insert(
            k.clone(),
            JsonVal::Arr(slots.iter().cloned().map(JsonVal::Str).collect()),
        );
    }
    JsonVal::Obj(out)
}

fn json_to_cells(jv: &JsonVal) -> Result<BTreeMap<String, Vec<String>>, MirageError> {
    let obj = jv
        .as_obj()
        .ok_or_else(|| MirageError::new("W001_MANIFEST", "Expected cells object"))?;
    let mut out = BTreeMap::new();
    for (k, v) in obj {
        out.insert(k.clone(), json_to_str_vec(v)?);
    }
    Ok(out)
}

pub fn sorted_scar_ids(scars: &[JsonVal]) -> Vec<String> {
    let mut set = BTreeSet::new();
    for s in scars {
        if let Some(id) = s.get("scar_id").and_then(|v| v.as_str())
            && !id.is_empty()
        {
            set.insert(id.to_string());
        }
    }
    set.into_iter().collect()
}

type PromotedScars = (Vec<JsonVal>, Vec<String>);

pub struct WorldStore {
    root: PathBuf,
}

impl WorldStore {
    pub fn open(dir: &Path) -> Self {
        Self {
            root: dir.join(".mirage"),
        }
    }

    pub fn dir(&self) -> &Path {
        &self.root
    }

    pub fn lock(&self) -> Result<FileLock, MirageError> {
        let guard = FileLock::acquire(&self.root.join("lock"))?;
        checkpoint::recover(&self.root)?;
        Ok(guard)
    }

    fn read_checkpoint<T>(
        &self,
        read: impl Fn() -> Result<T, MirageError>,
    ) -> Result<T, MirageError> {
        if !checkpoint::pending(&self.root)? {
            let result = read();
            if !checkpoint::pending(&self.root)? {
                return result;
            }
        }
        let _guard = self.lock()?;
        read()
    }

    pub fn init(
        &self,
        manifest: &WorldManifest,
        initial_snapshot: &JsonVal,
    ) -> Result<(), MirageError> {
        let _guard = self.lock()?;
        fs::create_dir_all(self.root.join("cas"))
            .map_err(|e| MirageError::new("IO001_DIR", format!("CAS mkdir failed: {e}")))?;
        atomic_write_json(&self.root.join("world.json"), &manifest.to_json())?;
        atomic_write_json(&self.root.join("snapshot.json"), initial_snapshot)?;
        atomic_write_json(&self.root.join("scars.json"), &JsonVal::Arr(Vec::new()))?;
        self.append_wal("INIT", manifest, &[])?;
        Ok(())
    }

    pub fn put_schema(&self, schema: &Schema) -> Result<String, MirageError> {
        let bytes = encode_schema_bytes(schema);
        let hash = domain_hash_hex("mirage.schema.v1", &bytes);
        assert!(hash.len() == 64);
        let path = self.root.join("cas").join(format!("{hash}.mirs"));
        if !path.exists() {
            atomic_write_bytes(&path, &bytes)?;
        }
        Ok(hash)
    }

    pub fn load_schema(&self, schema_hash: &str) -> Result<Schema, MirageError> {
        let path = self.root.join("cas").join(format!("{schema_hash}.mirs"));
        let bytes = fs::read(&path).map_err(|e| {
            MirageError::new("W002_NOT_INIT", format!("Read schema CAS failed: {e}"))
        })?;
        let actual = domain_hash_hex("mirage.schema.v1", &bytes);
        if actual != schema_hash {
            return Err(MirageError::new(
                "C012_HASH_MISMATCH",
                "Schema CAS hash mismatch",
            ));
        }
        decode_schema_bytes(&bytes)
    }

    pub fn put_brick(&self, brick: &CanonicalBrick) -> Result<(), MirageError> {
        assert!(brick.merkle_hash.len() == 64);
        let bytes = encode_brick_bytes(
            &brick.param_types,
            &brick.return_ty,
            &brick.contract,
            &brick.body,
        );
        let bin_path = self
            .root
            .join("cas")
            .join(format!("{}.mirb", brick.merkle_hash));
        if !bin_path.exists() {
            atomic_write_bytes(&bin_path, &bytes)?;
        }
        let labels = BrickLabels::from_brick(brick);
        let lbl_path = self
            .root
            .join("cas")
            .join(format!("{}.labels.json", brick.merkle_hash));
        atomic_write_json(&lbl_path, &labels.to_json())?;
        Ok(())
    }

    pub fn load_brick(&self, hash: &str) -> Result<CanonicalBrick, MirageError> {
        let bin_path = self.root.join("cas").join(format!("{hash}.mirb"));
        let bytes = fs::read(&bin_path).map_err(|e| {
            MirageError::new("W008_CAS_MISS", format!("Missing CAS brick '{hash}': {e}"))
        })?;
        let lbl_path = self.root.join("cas").join(format!("{hash}.labels.json"));
        let lbl_raw = fs::read_to_string(&lbl_path).map_err(|e| {
            MirageError::new(
                "W008_CAS_MISS",
                format!("Missing label sidecar '{hash}': {e}"),
            )
        })?;
        let labels = BrickLabels::from_json(&parse_json(&lbl_raw)?)?;
        decode_canonical_brick(&bytes, hash, &labels)
    }

    pub fn load_bricks_map(
        &self,
        hashes: &BTreeMap<String, String>,
    ) -> Result<BTreeMap<String, CanonicalBrick>, MirageError> {
        let mut by_name = BTreeMap::new();
        let mut queue: Vec<String> = hashes.values().cloned().collect();
        let mut visited = BTreeSet::new();
        while let Some(h) = queue.pop() {
            if !visited.insert(h.clone()) {
                continue;
            }
            let brick = self.load_brick(&h)?;
            let mut deps = BTreeMap::new();
            for r in &brick.contract.requires {
                collect_callees_ir(r, &mut deps);
            }
            for e in &brick.contract.ensures {
                collect_callees_ir(e, &mut deps);
            }
            collect_callees_ir(&brick.body, &mut deps);
            for dep_hash in deps.keys() {
                if !visited.contains(dep_hash) {
                    queue.push(dep_hash.clone());
                }
            }
            by_name.insert(brick.name.clone(), brick);
        }
        Ok(by_name)
    }

    pub fn load_manifest(&self) -> Result<WorldManifest, MirageError> {
        self.read_checkpoint(|| {
            let raw = fs::read_to_string(self.root.join("world.json")).map_err(|e| {
                MirageError::new("W002_NOT_INIT", format!("Read world.json failed: {e}"))
            })?;
            WorldManifest::from_json(&parse_json(&raw)?)
        })
    }

    pub fn save_manifest(&self, m: &WorldManifest) -> Result<(), MirageError> {
        atomic_write_json(&self.root.join("world.json"), &m.to_json())
    }

    pub fn load_snapshot(&self) -> Result<JsonVal, MirageError> {
        self.read_checkpoint(|| {
            let raw = fs::read_to_string(self.root.join("snapshot.json")).map_err(|e| {
                MirageError::new("W002_NOT_INIT", format!("Read snapshot.json failed: {e}"))
            })?;
            parse_json(&raw)
        })
    }

    pub fn load_scars(&self) -> Result<Vec<JsonVal>, MirageError> {
        self.read_checkpoint(|| {
            let raw = fs::read_to_string(self.root.join("scars.json")).map_err(|e| {
                MirageError::new("W003_SCARS", format!("Read scars.json failed: {e}"))
            })?;
            parse_json(&raw)?
                .as_arr()
                .map(|a| a.to_vec())
                .ok_or_else(|| MirageError::new("W003_SCARS", "Expected a Scar array"))
        })
    }

    pub fn load_draft_scars(&self) -> Result<Vec<JsonVal>, MirageError> {
        self.read_checkpoint(|| {
            let path = self.root.join("draft_scars.json");
            if !path.exists() {
                return Ok(Vec::new());
            }
            let raw = fs::read_to_string(&path).map_err(|e| {
                MirageError::new("W003_SCARS", format!("Read draft_scars.json failed: {e}"))
            })?;
            parse_json(&raw)?
                .as_arr()
                .map(|a| a.to_vec())
                .ok_or_else(|| MirageError::new("W003_SCARS", "Expected a draft Scar array"))
        })
    }

    pub fn clear_draft_scars(&self) -> Result<(), MirageError> {
        let path = self.root.join("draft_scars.json");
        match fs::remove_file(&path) {
            Ok(()) => sync_parent(&path),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
            Err(e) => Err(MirageError::new(
                "W003_SCARS",
                format!("Remove draft_scars.json failed: {e}"),
            )),
        }
    }

    pub fn append_draft_scar_locked(&self, scar: JsonVal) -> Result<(usize, bool), MirageError> {
        let id = scar
            .get("scar_id")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| MirageError::new("W003_SCARS", "Missing Scar identity"))?;
        let committed = self.load_scars()?;
        let mut draft = self.load_draft_scars()?;
        let exists = committed
            .iter()
            .chain(draft.iter())
            .any(|s| s.get("scar_id").and_then(JsonVal::as_str) == Some(id));
        if exists {
            return Ok((draft.len(), false));
        }
        draft.push(scar);
        let count = draft.len();
        atomic_write_json(&self.root.join("draft_scars.json"), &JsonVal::Arr(draft))?;
        let mut m = self.load_manifest()?;
        m.fuzz_passed_hashes = None;
        m.fuzz_passed_scars = None;
        m.fuzz_passed_obligations = None;
        self.save_manifest(&m)?;
        Ok((count, true))
    }

    fn read_obligations_raw(&self) -> Result<Vec<ObligationRecord>, MirageError> {
        let path = self.root.join("obligations.json");
        if !path.exists() {
            return Ok(Vec::new());
        }
        let raw = fs::read_to_string(&path).map_err(|e| {
            MirageError::new(
                "W016_OBLIGATION",
                format!("Read obligations.json failed: {e}"),
            )
        })?;
        let arr = parse_json(&raw)?
            .as_arr()
            .ok_or_else(|| MirageError::new("W016_OBLIGATION", "Expected obligations array"))?
            .to_vec();
        let mut out = Vec::with_capacity(arr.len());
        for item in &arr {
            out.push(ObligationRecord::from_json(item)?);
        }
        Ok(out)
    }

    pub fn load_obligations(&self) -> Result<Vec<ObligationRecord>, MirageError> {
        self.read_checkpoint(|| self.read_obligations_raw())
    }

    pub fn current_obligations_digest(&self) -> Result<Option<String>, MirageError> {
        Ok(authorized_obligations_digest(&self.load_obligations()?))
    }

    fn current_obligations_digest_locked(&self) -> Result<Option<String>, MirageError> {
        Ok(authorized_obligations_digest(&self.read_obligations_raw()?))
    }

    fn persist_obligations_locked(
        &self,
        records: &[ObligationRecord],
        op: &str,
        prev_digest: Option<String>,
    ) -> Result<(), MirageError> {
        let next_digest = authorized_obligations_digest(records);
        let payload = JsonVal::Arr(records.iter().map(ObligationRecord::to_json).collect());
        atomic_write_json(&self.root.join("obligations.json"), &payload)?;
        if prev_digest != next_digest {
            let mut m = self.load_manifest()?;
            m.fuzz_passed_hashes = None;
            m.fuzz_passed_scars = None;
            m.fuzz_passed_obligations = None;
            self.save_manifest(&m)?;
            let scars = self.current_scar_ids()?;
            self.append_wal(op, &m, &scars)?;
        }
        Ok(())
    }

    pub fn lock_owner(
        &self,
        new_token: &str,
        current_token: Option<&str>,
    ) -> Result<WorldManifest, MirageError> {
        if new_token.trim().is_empty() {
            return Err(MirageError::new(
                "W020_OWNER_REQUIRED",
                "Owner token cannot be empty",
            ));
        }
        let _guard = self.lock()?;
        let mut m = self.load_manifest()?;
        require_owner_auth(m.owner_token_hash.as_deref(), current_token)?;
        m.owner_token_hash = Some(hash_owner_token(new_token));
        self.save_manifest(&m)?;
        let scars = self.current_scar_ids()?;
        self.append_wal("LOCK_OWNER", &m, &scars)?;
        Ok(m)
    }

    pub fn upsert_obligation(
        &self,
        record: ObligationRecord,
    ) -> Result<(ObligationRecord, usize), MirageError> {
        self.upsert_obligation_with_auth(record, None)
    }

    pub fn upsert_obligation_with_auth(
        &self,
        mut record: ObligationRecord,
        owner_token: Option<&str>,
    ) -> Result<(ObligationRecord, usize), MirageError> {
        let _guard = self.lock()?;
        let m = self.load_manifest()?;
        let mut records = self.read_obligations_raw()?;
        let existing_pos = records.iter().position(|r| r.id == record.id);
        let touches_owner = requires_owner_status(record.status)
            || existing_pos.is_some_and(|i| requires_owner_status(records[i].status));
        if touches_owner {
            require_owner_auth(m.owner_token_hash.as_deref(), owner_token)?;
        }
        let prev_digest = authorized_obligations_digest(&records);
        let now = now_unix_ms();
        if let Some(pos) = existing_pos {
            record.created_ms = records[pos].created_ms;
            record.updated_ms = now;
            records[pos] = record.clone();
        } else {
            if record.created_ms == 0 {
                record.created_ms = now;
            }
            record.updated_ms = now;
            records.push(record.clone());
        }
        self.persist_obligations_locked(&records, "UPSERT_OBLIGATION", prev_digest)?;
        Ok((record, records.len()))
    }

    pub fn update_obligation_status(
        &self,
        id: &str,
        status: ObligationStatus,
        rationale: &str,
        superseded_by: Option<String>,
    ) -> Result<ObligationRecord, MirageError> {
        self.update_obligation_status_with_auth(id, status, rationale, superseded_by, None)
    }

    pub fn update_obligation_status_with_auth(
        &self,
        id: &str,
        status: ObligationStatus,
        rationale: &str,
        superseded_by: Option<String>,
        owner_token: Option<&str>,
    ) -> Result<ObligationRecord, MirageError> {
        if requires_owner_status(status) && rationale.trim().is_empty() {
            return Err(MirageError::new(
                "W016_OBLIGATION",
                "Transitioning to authorized or superseded requires non-empty rationale",
            ));
        }
        let _guard = self.lock()?;
        let m = self.load_manifest()?;
        let mut records = self.read_obligations_raw()?;
        let prev_digest = authorized_obligations_digest(&records);
        let pos = records.iter().position(|r| r.id == id).ok_or_else(|| {
            MirageError::new("W016_OBLIGATION", format!("Unknown obligation '{id}'"))
        })?;
        if requires_owner_status(status) || requires_owner_status(records[pos].status) {
            require_owner_auth(m.owner_token_hash.as_deref(), owner_token)?;
        }
        records[pos].status = status;
        if !rationale.trim().is_empty() {
            records[pos].rationale = rationale.to_string();
        }
        if status == ObligationStatus::Superseded || superseded_by.is_some() {
            records[pos].superseded_by = superseded_by;
        }
        records[pos].updated_ms = now_unix_ms();
        let updated = records[pos].clone();
        self.persist_obligations_locked(&records, "OBLIGATION_STATUS", prev_digest)?;
        Ok(updated)
    }

    pub fn approve_provisional_obligations(
        &self,
        ids: Option<&[String]>,
        rationale: &str,
        owner_token: Option<&str>,
    ) -> Result<(Vec<String>, usize, usize), MirageError> {
        if rationale.trim().is_empty() {
            return Err(MirageError::new(
                "W016_OBLIGATION",
                "Approving provisional obligations requires non-empty rationale",
            ));
        }
        let _guard = self.lock()?;
        let m = self.load_manifest()?;
        require_owner_auth(m.owner_token_hash.as_deref(), owner_token)?;
        let mut records = self.read_obligations_raw()?;
        let prev_digest = authorized_obligations_digest(&records);
        let targets = select_provisional_targets(&records, ids)?;
        let now = now_unix_ms();
        let mut approved_ids = Vec::with_capacity(targets.len());
        for pos in targets {
            records[pos].status = ObligationStatus::Authorized;
            records[pos].rationale = rationale.to_string();
            records[pos].updated_ms = now;
            approved_ids.push(records[pos].id.clone());
        }
        self.persist_obligations_locked(&records, "APPROVE_OBLIGATIONS", prev_digest)?;
        let remaining_provisional = records
            .iter()
            .filter(|r| r.status == ObligationStatus::Provisional)
            .count();
        let authorized_count = records
            .iter()
            .filter(|r| r.status == ObligationStatus::Authorized)
            .count();
        Ok((approved_ids, remaining_provisional, authorized_count))
    }

    pub fn migrate_obligations(
        &self,
        fills: &[FieldFill],
        dry_run: bool,
    ) -> Result<(MigrationSummary, ObligationReport), MirageError> {
        let _guard = self.lock()?;
        let m = self.load_manifest()?;
        let schema = self.load_schema(m.effective_candidate_schema_hash())?;
        let all_bricks = self.load_bricks_map(&m.candidate_hashes)?;
        let mut slot_bricks = BTreeMap::new();
        for (slot_id, hash) in &m.candidate_hashes {
            slot_bricks.insert(slot_id.clone(), self.load_brick(hash)?);
        }
        let mut records = self.read_obligations_raw()?;
        let prev_digest = authorized_obligations_digest(&records);
        let summary = migrate_obligations_in_memory(
            &mut records,
            fills,
            &slot_bricks,
            &schema,
            now_unix_ms(),
        )?;
        if !dry_run && !summary.migrated_ids.is_empty() {
            self.persist_obligations_locked(&records, "MIGRATE_OBLIGATIONS", prev_digest)?;
        }
        let report = evaluate_obligations(&records, None, None, &slot_bricks, &all_bricks, &schema);
        Ok((summary, report))
    }

    pub fn current_scar_ids(&self) -> Result<Vec<String>, MirageError> {
        Ok(sorted_scar_ids(&self.load_scars()?))
    }

    pub fn append_scar_locked(&self, scar: JsonVal) -> Result<(usize, bool), MirageError> {
        self.admit_locked(scar, None)
    }

    pub(crate) fn admit_locked(
        &self,
        scar: JsonVal,
        excision: Option<(&JsonVal, &JsonVal)>,
    ) -> Result<(usize, bool), MirageError> {
        let id = scar
            .get("scar_id")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| MirageError::new("W003_SCARS", "Missing Scar identity"))?;
        let mut scars = self.load_scars()?;
        let existing = scars
            .iter()
            .find(|s| s.get("scar_id").and_then(JsonVal::as_str) == Some(id));
        let added = existing.is_none();
        if let Some(old) = existing {
            if excision.is_none() {
                return Ok((scars.len(), false));
            }
            if old != &scar {
                return Err(MirageError::new("W003_SCARS", "Conflicting excision Scar"));
            }
        } else {
            scars.push(scar);
        }
        let mut m = self.load_manifest()?;
        m.fuzz_passed_hashes = None;
        m.fuzz_passed_scars = None;
        m.fuzz_passed_obligations = None;
        let op = if excision.is_some() {
            "EXCISE"
        } else {
            "ADMIT_SCAR"
        };
        let mut entry = Self::wal_entry(op, &m, &sorted_scar_ids(&scars));
        if let (Some((_, details)), JsonVal::Obj(fields)) = (excision, &mut entry) {
            fields.insert("details".into(), details.clone());
        }
        let count = scars.len();
        checkpoint::admit(
            &self.root,
            &JsonVal::Arr(scars),
            &m.to_json(),
            excision.map(|e| e.0),
            &entry,
        )?;
        Ok((count, added))
    }

    pub fn append_scar_if_new(&self, scar: JsonVal) -> Result<usize, MirageError> {
        let _guard = self.lock()?;
        let (count, _) = self.append_scar_locked(scar)?;
        Ok(count)
    }

    pub fn mark_fuzz_passed_locked(
        &self,
        expected_hashes: &BTreeMap<String, String>,
        expected_scars: &[String],
    ) -> Result<WorldManifest, MirageError> {
        let cur_ob = self.current_obligations_digest()?;
        self.mark_fuzz_passed_with_obligations_locked(
            expected_hashes,
            expected_scars,
            cur_ob.as_deref(),
        )
    }

    pub fn mark_fuzz_passed_with_obligations_locked(
        &self,
        expected_hashes: &BTreeMap<String, String>,
        expected_scars: &[String],
        expected_obligations: Option<&str>,
    ) -> Result<WorldManifest, MirageError> {
        let mut m = self.load_manifest()?;
        let cur_scars = self.current_scar_ids()?;
        let cur_ob = self.current_obligations_digest()?;
        if &m.candidate_hashes != expected_hashes
            || cur_scars != expected_scars
            || cur_ob.as_deref() != expected_obligations
        {
            return Err(MirageError::new(
                "W004_UNVERIFIED_COMMIT",
                "Candidate hashes, Scars, or Authorized obligations changed during fuzz run; rerun mirage fuzz",
            ));
        }
        m.fuzz_passed_hashes = Some(m.candidate_hashes.clone());
        m.fuzz_passed_scars = Some(cur_scars.clone());
        m.fuzz_passed_obligations = cur_ob;
        self.save_manifest(&m)?;
        self.append_wal("FUZZ_PASS", &m, &cur_scars)?;
        Ok(m)
    }

    pub fn record_stage_locked(&self, m: &WorldManifest) -> Result<(), MirageError> {
        let ids = self.current_scar_ids()?;
        self.append_wal("STAGE", m, &ids)
    }

    pub fn stage_schema(&self, schema: &Schema) -> Result<(WorldManifest, String), MirageError> {
        let _guard = self.lock()?;
        let new_hash = self.put_schema(schema)?;
        let mut m = self.load_manifest()?;
        m.candidate_schema_hash = if new_hash == m.schema_hash {
            None
        } else {
            Some(new_hash.clone())
        };
        m.fuzz_passed_hashes = None;
        m.fuzz_passed_scars = None;
        m.fuzz_passed_obligations = None;
        self.save_manifest(&m)?;
        let ids = self.current_scar_ids()?;
        self.append_wal("STAGE_SCHEMA", &m, &ids)?;
        Ok((m, new_hash))
    }

    pub fn commit_candidate(
        &self,
        next_snapshot: Option<&JsonVal>,
    ) -> Result<WorldManifest, MirageError> {
        self.commit_with(next_snapshot, |_| Ok(())).map(|(m, ())| m)
    }

    fn merge_promoted_scars(&self) -> Result<Option<PromotedScars>, MirageError> {
        let draft = self.load_draft_scars()?;
        if draft.is_empty() {
            return Ok(None);
        }
        let mut merged = self.load_scars()?;
        let mut ids: BTreeSet<String> = sorted_scar_ids(&merged).into_iter().collect();
        for scar in draft {
            if let Some(id) = scar.get("scar_id").and_then(JsonVal::as_str)
                && !id.is_empty()
                && ids.insert(id.to_string())
            {
                merged.push(scar);
            }
        }
        let sorted = sorted_scar_ids(&merged);
        Ok(Some((merged, sorted)))
    }

    pub(crate) fn commit_with<T>(
        &self,
        next_snapshot: Option<&JsonVal>,
        prepare: impl FnOnce(&WorldManifest) -> Result<T, MirageError>,
    ) -> Result<(WorldManifest, T), MirageError> {
        let _guard = self.lock()?;
        let mut m = self.load_manifest()?;
        let cur_scars = self.current_scar_ids()?;
        let cur_ob = self.current_obligations_digest()?;
        if m.fuzz_passed_hashes.as_ref() != Some(&m.candidate_hashes)
            || m.fuzz_passed_scars.as_ref() != Some(&cur_scars)
            || m.fuzz_passed_obligations != cur_ob
        {
            return Err(MirageError::new(
                "W004_UNVERIFIED_COMMIT",
                "Candidate hashes have not passed `mirage fuzz` against current Scars and Authorized obligations; commit blocked",
            ));
        }
        let promoted = self.merge_promoted_scars()?;
        let final_scars = promoted
            .as_ref()
            .map(|(_, ids)| ids.as_slice())
            .unwrap_or(&cur_scars);
        let cur_snap = self.load_snapshot()?;
        m.prev_schema_hash = Some(m.schema_hash.clone());
        if let Some(next_schema) = m.candidate_schema_hash.take() {
            m.schema_hash = next_schema;
        }
        m.prev_active_hashes = Some(m.active_hashes.clone());
        m.active_hashes = m.candidate_hashes.clone();
        m.version = m
            .version
            .checked_add(1)
            .ok_or_else(|| MirageError::new("W001_MANIFEST", "Manifest version exhausted"))?;
        let prepared = prepare(&m)?;
        checkpoint::publish(&self.root, || {
            atomic_write_json(&self.root.join("snapshot_prev.json"), &cur_snap)?;
            boundary("previous");
            if let Some((scars, _)) = &promoted {
                atomic_write_json(&self.root.join("scars.json"), &JsonVal::Arr(scars.clone()))?;
            }
            self.publish_checkpoint("COMMIT", &m, next_snapshot, final_scars)
        })?;
        self.clear_draft_scars()?;
        Ok((m, prepared))
    }

    fn publish_checkpoint(
        &self,
        op: &str,
        m: &WorldManifest,
        snapshot: Option<&JsonVal>,
        scars: &[String],
    ) -> Result<(), MirageError> {
        if let Some(value) = snapshot {
            atomic_write_json(&self.root.join("snapshot.json"), value)?;
            boundary("snapshot");
        }
        self.save_manifest(m)?;
        boundary("manifest");
        self.append_wal(op, m, scars)?;
        boundary("wal");
        Ok(())
    }

    pub fn rollback_draft(&self) -> Result<WorldManifest, MirageError> {
        let _guard = self.lock()?;
        let mut m = self.load_manifest()?;
        let cur_scars = self.current_scar_ids()?;
        m.candidate_hashes = m.active_hashes.clone();
        m.candidate_schema_hash = None;
        m.fuzz_passed_hashes = None;
        m.fuzz_passed_scars = None;
        m.fuzz_passed_obligations = None;
        self.clear_draft_scars()?;
        self.save_manifest(&m)?;
        self.append_wal("ROLLBACK_DRAFT", &m, &cur_scars)?;
        Ok(m)
    }

    pub fn rewind(&self) -> Result<WorldManifest, MirageError> {
        self.rewind_with(|_, _| Ok(()))
            .map(|(manifest, ())| manifest)
    }

    pub(crate) fn rewind_with<T>(
        &self,
        prepare: impl FnOnce(&WorldManifest, &JsonVal) -> Result<T, MirageError>,
    ) -> Result<(WorldManifest, T), MirageError> {
        let _guard = self.lock()?;
        let mut m = self.load_manifest()?;
        restore_checkpoint(
            &mut m.version,
            &mut m.active_hashes,
            &mut m.candidate_hashes,
            &mut m.prev_active_hashes,
            &mut m.fuzz_passed_hashes,
            &mut m.fuzz_passed_scars,
        )
        .map_err(|msg| MirageError::new("W005_NO_REWIND", msg))?;
        if let Some(prev_schema) = m.prev_schema_hash.take() {
            m.schema_hash = prev_schema;
        }
        m.candidate_schema_hash = None;
        m.fuzz_passed_obligations = None;
        let prev_raw = fs::read_to_string(self.root.join("snapshot_prev.json")).map_err(|e| {
            MirageError::new("W005_NO_REWIND", format!("Read snapshot_prev failed: {e}"))
        })?;
        let prev_snap = parse_json(&prev_raw)?;
        let cur_scars = self.current_scar_ids()?;
        let prepared = prepare(&m, &prev_snap)?;
        checkpoint::publish(&self.root, || {
            self.publish_checkpoint("REWIND", &m, Some(&prev_snap), &cur_scars)
        })?;
        self.clear_draft_scars()?;
        Ok((m, prepared))
    }

    pub fn load_wal(&self) -> Result<Vec<JsonVal>, MirageError> {
        self.read_checkpoint(|| {
            let path = self.root.join("wal.jsonl");
            if !path.exists() {
                return Ok(Vec::new());
            }
            let raw = fs::read_to_string(&path)
                .map_err(|e| MirageError::new("W009_WAL", format!("Read wal.jsonl failed: {e}")))?;
            let mut out = Vec::new();
            for line in raw.lines() {
                let t = line.trim();
                if !t.is_empty() {
                    out.push(parse_json(t)?);
                }
            }
            Ok(out)
        })
    }

    fn append_wal(
        &self,
        op: &str,
        m: &WorldManifest,
        scar_ids: &[String],
    ) -> Result<(), MirageError> {
        let cur_ob = self.current_obligations_digest_locked()?;
        append_jsonl(
            &self.root.join("wal.jsonl"),
            &Self::wal_entry_with_ob(op, m, scar_ids, cur_ob.as_deref()),
        )
    }

    fn wal_entry(op: &str, m: &WorldManifest, scar_ids: &[String]) -> JsonVal {
        Self::wal_entry_with_ob(op, m, scar_ids, None)
    }

    fn wal_entry_with_ob(
        op: &str,
        m: &WorldManifest,
        scar_ids: &[String],
        cur_ob: Option<&str>,
    ) -> JsonVal {
        let fuzz_ok = m.fuzz_passed_hashes.as_ref() == Some(&m.candidate_hashes)
            && m.fuzz_passed_scars.as_ref() == Some(&scar_ids.to_vec())
            && m.fuzz_passed_obligations.as_deref() == cur_ob;
        JsonVal::obj(vec![
            ("op", JsonVal::Str(op.to_string())),
            ("version", JsonVal::Int(m.version)),
            ("active_hashes", map_to_json(&m.active_hashes)),
            ("candidate_hashes", map_to_json(&m.candidate_hashes)),
            ("fuzz_passed", JsonVal::Bool(fuzz_ok)),
            (
                "fuzz_passed_scars",
                match &m.fuzz_passed_scars {
                    Some(s) => JsonVal::Arr(s.iter().cloned().map(JsonVal::Str).collect()),
                    None => JsonVal::Null,
                },
            ),
            (
                "scar_ids",
                JsonVal::Arr(scar_ids.iter().cloned().map(JsonVal::Str).collect()),
            ),
            ("ts_ms", JsonVal::Int(now_unix_ms())),
        ])
    }
}

#[cfg(kani)]
mod proofs {
    use super::*;

    #[kani::proof]
    fn rewind_manifest_contract() {
        let mut version: i64 = kani::any();
        let mut active: [u8; 2] = kani::any();
        let mut candidate = kani::any();
        let mut saved = kani::any();
        let mut approved = kani::any();
        let mut scars: Option<u8> = kani::any();
        let before = (version, active, candidate, saved, approved, scars);
        match restore_checkpoint(
            &mut version,
            &mut active,
            &mut candidate,
            &mut saved,
            &mut approved,
            &mut scars,
        ) {
            Ok(()) => {
                assert_eq!(version, before.0 + 1);
                assert_eq!(Some(active), before.3);
                assert_eq!(Some(candidate), before.3);
                assert!(saved.is_none() && approved.is_none() && scars.is_none());
            }
            Err(_) => {
                assert!(before.3.is_none() || before.0 == i64::MAX);
                assert_eq!((version, active, candidate, saved, approved, scars), before);
            }
        }
    }
}
