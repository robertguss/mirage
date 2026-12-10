use mirage_core::error::MirageError;
use mirage_core::fs_lock::{FileLock, append_jsonl, atomic_write_json, now_unix_ms};
use mirage_core::json::{JsonVal, parse_json};
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone)]
pub struct WorldManifest {
    pub schema_src: String,
    pub archetypes: BTreeMap<String, String>,
    pub active_hashes: BTreeMap<String, String>,
    pub candidate_hashes: BTreeMap<String, String>,
    pub fuzz_passed_hashes: Option<BTreeMap<String, String>>,
    pub active_sources: BTreeMap<String, String>,
    pub candidate_sources: BTreeMap<String, String>,
    pub prev_active_hashes: Option<BTreeMap<String, String>>,
    pub prev_active_sources: Option<BTreeMap<String, String>>,
    pub version: i64,
}

impl WorldManifest {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("version", JsonVal::Int(self.version)),
            ("schema_src", JsonVal::Str(self.schema_src.clone())),
            ("archetypes", map_to_json(&self.archetypes)),
            ("active_hashes", map_to_json(&self.active_hashes)),
            ("candidate_hashes", map_to_json(&self.candidate_hashes)),
            (
                "fuzz_passed_hashes",
                match &self.fuzz_passed_hashes {
                    Some(m) => map_to_json(m),
                    None => JsonVal::Null,
                },
            ),
            ("active_sources", map_to_json(&self.active_sources)),
            ("candidate_sources", map_to_json(&self.candidate_sources)),
            (
                "prev_active_hashes",
                match &self.prev_active_hashes {
                    Some(m) => map_to_json(m),
                    None => JsonVal::Null,
                },
            ),
            (
                "prev_active_sources",
                match &self.prev_active_sources {
                    Some(m) => map_to_json(m),
                    None => JsonVal::Null,
                },
            ),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |k: &str| MirageError::new("W001_MANIFEST", format!("Manifest missing '{k}'"));
        Ok(Self {
            version: jv.get("version").and_then(|v| v.as_i64()).unwrap_or(1),
            schema_src: jv.get("schema_src").and_then(|v| v.as_str()).ok_or_else(|| err("schema_src"))?.to_string(),
            archetypes: json_to_map(jv.get("archetypes").ok_or_else(|| err("archetypes"))?)?,
            active_hashes: json_to_map(jv.get("active_hashes").ok_or_else(|| err("active_hashes"))?)?,
            candidate_hashes: json_to_map(jv.get("candidate_hashes").ok_or_else(|| err("candidate_hashes"))?)?,
            fuzz_passed_hashes: match jv.get("fuzz_passed_hashes") {
                Some(JsonVal::Null) | None => None,
                Some(v) => Some(json_to_map(v)?),
            },
            active_sources: json_to_map(jv.get("active_sources").ok_or_else(|| err("active_sources"))?)?,
            candidate_sources: json_to_map(jv.get("candidate_sources").ok_or_else(|| err("candidate_sources"))?)?,
            prev_active_hashes: match jv.get("prev_active_hashes") {
                Some(JsonVal::Null) | None => None,
                Some(v) => Some(json_to_map(v)?),
            },
            prev_active_sources: match jv.get("prev_active_sources") {
                Some(JsonVal::Null) | None => None,
                Some(v) => Some(json_to_map(v)?),
            },
        })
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
    let obj = jv.as_obj().ok_or_else(|| MirageError::new("W001_MANIFEST", "Expected JSON string map"))?;
    let mut out = BTreeMap::new();
    for (k, v) in obj {
        let s = v.as_str().ok_or_else(|| MirageError::new("W001_MANIFEST", "Expected string value in map"))?;
        out.insert(k.clone(), s.to_string());
    }
    Ok(out)
}

pub struct WorldStore {
    root: PathBuf,
}

impl WorldStore {
    pub fn open(dir: &Path) -> Self {
        Self { root: dir.join(".mirage") }
    }

    pub fn dir(&self) -> &Path {
        &self.root
    }

    pub fn lock(&self) -> Result<FileLock, MirageError> {
        FileLock::acquire(&self.root.join("lock"))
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
        append_jsonl(
            &self.root.join("wal.jsonl"),
            &JsonVal::obj(vec![
                ("op", JsonVal::Str("INIT".to_string())),
                ("version", JsonVal::Int(manifest.version)),
                ("ts_ms", JsonVal::Int(now_unix_ms())),
            ]),
        )?;
        Ok(())
    }

    pub fn put_cas_blob(&self, hash: &str, blob: &JsonVal) -> Result<(), MirageError> {
        assert!(hash.len() == 64);
        let path = self.root.join("cas").join(format!("{hash}.json"));
        if !path.exists() {
            atomic_write_json(&path, blob)?;
        }
        Ok(())
    }

    pub fn load_manifest(&self) -> Result<WorldManifest, MirageError> {
        let raw = fs::read_to_string(self.root.join("world.json"))
            .map_err(|e| MirageError::new("W002_NOT_INIT", format!("Read world.json failed: {e}")))?;
        WorldManifest::from_json(&parse_json(&raw)?)
    }

    pub fn save_manifest(&self, m: &WorldManifest) -> Result<(), MirageError> {
        atomic_write_json(&self.root.join("world.json"), &m.to_json())
    }

    pub fn load_snapshot(&self) -> Result<JsonVal, MirageError> {
        let raw = fs::read_to_string(self.root.join("snapshot.json"))
            .map_err(|e| MirageError::new("W002_NOT_INIT", format!("Read snapshot.json failed: {e}")))?;
        parse_json(&raw)
    }

    pub fn load_scars(&self) -> Result<Vec<JsonVal>, MirageError> {
        let p = self.root.join("scars.json");
        if !p.exists() {
            return Ok(Vec::new());
        }
        let raw = fs::read_to_string(p)
            .map_err(|e| MirageError::new("W003_SCARS", format!("Read scars.json failed: {e}")))?;
        let jv = parse_json(&raw)?;
        Ok(jv.as_arr().map(|a| a.to_vec()).unwrap_or_default())
    }

    pub fn append_scar_if_new(&self, scar: JsonVal) -> Result<usize, MirageError> {
        let new_id = scar.get("scar_id").and_then(|v| v.as_str()).unwrap_or("");
        let mut scars = self.load_scars()?;
        if !scars.iter().any(|s| s.get("scar_id").and_then(|v| v.as_str()) == Some(new_id)) {
            scars.push(scar);
            atomic_write_json(&self.root.join("scars.json"), &JsonVal::Arr(scars.clone()))?;
        }
        Ok(scars.len())
    }

    pub fn commit_candidate(&self, next_snapshot: Option<&JsonVal>) -> Result<WorldManifest, MirageError> {
        let _guard = self.lock()?;
        let mut m = self.load_manifest()?;
        if m.fuzz_passed_hashes.as_ref() != Some(&m.candidate_hashes) {
            return Err(MirageError::new(
                "W004_UNVERIFIED_COMMIT",
                "Candidate hashes have not passed `mirage fuzz`; commit blocked",
            ));
        }
        let cur_snap = self.load_snapshot()?;
        atomic_write_json(&self.root.join("snapshot_prev.json"), &cur_snap)?;
        if let Some(ns) = next_snapshot {
            atomic_write_json(&self.root.join("snapshot.json"), ns)?;
        }
        m.prev_active_hashes = Some(m.active_hashes.clone());
        m.prev_active_sources = Some(m.active_sources.clone());
        m.active_hashes = m.candidate_hashes.clone();
        m.active_sources = m.candidate_sources.clone();
        m.version += 1;
        self.save_manifest(&m)?;
        append_jsonl(
            &self.root.join("wal.jsonl"),
            &JsonVal::obj(vec![
                ("op", JsonVal::Str("COMMIT".to_string())),
                ("version", JsonVal::Int(m.version)),
                ("ts_ms", JsonVal::Int(now_unix_ms())),
            ]),
        )?;
        Ok(m)
    }

    pub fn rewind(&self) -> Result<WorldManifest, MirageError> {
        let _guard = self.lock()?;
        let mut m = self.load_manifest()?;
        let (Some(ph), Some(ps)) = (m.prev_active_hashes.take(), m.prev_active_sources.take()) else {
            return Err(MirageError::new("W005_NO_REWIND", "No previous committed checkpoint available for rewind"));
        };
        let prev_snap_path = self.root.join("snapshot_prev.json");
        if prev_snap_path.exists() {
            let prev_raw = fs::read_to_string(&prev_snap_path)
                .map_err(|e| MirageError::new("W005_NO_REWIND", format!("Read snapshot_prev failed: {e}")))?;
            let prev_snap = parse_json(&prev_raw)?;
            atomic_write_json(&self.root.join("snapshot.json"), &prev_snap)?;
        }
        m.active_hashes = ph.clone();
        m.candidate_hashes = ph;
        m.active_sources = ps.clone();
        m.candidate_sources = ps;
        m.fuzz_passed_hashes = None;
        m.version += 1;
        self.save_manifest(&m)?;
        append_jsonl(
            &self.root.join("wal.jsonl"),
            &JsonVal::obj(vec![
                ("op", JsonVal::Str("REWIND".to_string())),
                ("version", JsonVal::Int(m.version)),
                ("ts_ms", JsonVal::Int(now_unix_ms())),
            ]),
        )?;
        Ok(m)
    }
}
