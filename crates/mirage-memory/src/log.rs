use crate::index::sync_index;
use crate::model::{Authority, EdgeOrigin, EdgeRel, FactEvent, FactOp, NodeKind, mem_err};
use mirage_core::error::MirageError;
use mirage_core::fs_lock::FileLock;
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::{domain_hash_hex, sha256_hex};
use std::collections::BTreeMap;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

pub struct MemoryStore {
    root: PathBuf,
}

pub fn now_unix_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0)
}

pub fn hash_owner_token(token: &str) -> String {
    domain_hash_hex("mirage.owner.v1", token.as_bytes())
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

fn check_owner_auth(expected: Option<&str>, supplied: Option<&str>) -> Result<(), MirageError> {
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
        "Owner token required to authorize, supersede, or retract authorized memory records",
    ))
}

fn ensure_gitignore(mirage_dir: &Path) -> Result<(), MirageError> {
    let path = mirage_dir.join(".gitignore");
    let existing = fs::read_to_string(&path).unwrap_or_default();
    let mut out = existing.clone();
    for entry in ["index.sqlite*", "memory.lock"] {
        if !existing.lines().any(|l| l.trim() == entry) {
            if !out.is_empty() && !out.ends_with('\n') {
                out.push('\n');
            }
            out.push_str(entry);
            out.push('\n');
        }
    }
    if out != existing {
        fs::write(&path, out).map_err(|e| {
            MirageError::new("IO010_WRITE", format!("Write .gitignore failed: {e}"))
        })?;
    }
    Ok(())
}

fn latest_authorities(events: &[FactEvent]) -> BTreeMap<String, Authority> {
    let mut out = BTreeMap::new();
    for ev in events {
        match &ev.op {
            FactOp::AssertNode { id, authority, .. } => {
                out.insert(id.clone(), *authority);
            }
            FactOp::Supersede {
                old_id,
                new_id,
                authority,
                ..
            } => {
                out.insert(old_id.clone(), Authority::Superseded);
                out.insert(new_id.clone(), *authority);
            }
            FactOp::Retract {
                target_kind,
                target_id,
                ..
            } if target_kind == "node" => {
                out.remove(target_id);
            }
            _ => {}
        }
    }
    out
}

fn event_needs_owner(ev: &FactEvent, existing: &BTreeMap<String, Authority>) -> bool {
    match &ev.op {
        FactOp::AssertNode { id, authority, .. } => {
            authority.requires_owner() || existing.get(id).is_some_and(|prev| prev.requires_owner())
        }
        FactOp::Supersede {
            old_id, authority, ..
        } => {
            authority.requires_owner()
                || existing
                    .get(old_id)
                    .is_some_and(|prev| prev.requires_owner())
        }
        FactOp::Retract {
            target_kind,
            target_id,
            ..
        } if target_kind == "node" => existing
            .get(target_id)
            .is_some_and(|prev| prev.requires_owner()),
        _ => false,
    }
}

fn enrich_impl_hash(root: &Path, op: &mut FactOp) -> Result<(), MirageError> {
    let payload = match op {
        FactOp::AssertNode {
            kind: NodeKind::ImplLink,
            payload,
            ..
        }
        | FactOp::Supersede {
            kind: NodeKind::ImplLink,
            payload,
            ..
        } => payload,
        _ => return Ok(()),
    };
    let has_hash = payload
        .get("sha256")
        .and_then(JsonVal::as_str)
        .is_some_and(|s| !s.trim().is_empty());
    if has_hash {
        return Ok(());
    }
    let Some(rel_path) = payload.get("path").and_then(JsonVal::as_str) else {
        return Ok(());
    };
    let full = root.join(rel_path);
    if let Ok(bytes) = fs::read(&full)
        && let JsonVal::Obj(map) = payload
    {
        map.insert("sha256".to_string(), JsonVal::Str(sha256_hex(&bytes)));
    }
    Ok(())
}

impl MemoryStore {
    pub fn open(root: &Path) -> Self {
        Self {
            root: root.to_path_buf(),
        }
    }

    pub fn root(&self) -> &Path {
        &self.root
    }

    pub fn mirage_dir(&self) -> PathBuf {
        self.root.join(".mirage")
    }

    pub fn facts_path(&self) -> PathBuf {
        self.mirage_dir().join("facts.jsonl")
    }

    pub fn index_path(&self) -> PathBuf {
        self.mirage_dir().join("index.sqlite")
    }

    pub fn lock(&self) -> Result<FileLock, MirageError> {
        fs::create_dir_all(self.mirage_dir())
            .map_err(|e| MirageError::new("IO010_WRITE", format!("mkdir .mirage failed: {e}")))?;
        FileLock::acquire(&self.mirage_dir().join("memory.lock"))
    }

    pub fn init(&self) -> Result<JsonVal, MirageError> {
        let _guard = self.lock()?;
        let mdir = self.mirage_dir();
        let fpath = self.facts_path();
        if !fpath.exists() {
            fs::write(&fpath, "").map_err(|e| {
                MirageError::new("IO010_WRITE", format!("Create facts.jsonl failed: {e}"))
            })?;
        }
        ensure_gitignore(&mdir)?;
        let (facts, sha, _) = self.read_facts()?;
        sync_index(self)?;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("world_dir", JsonVal::Str(self.root.display().to_string())),
            ("facts_path", JsonVal::Str(fpath.display().to_string())),
            (
                "index_path",
                JsonVal::Str(self.index_path().display().to_string()),
            ),
            ("facts_count", JsonVal::Int(facts.len() as i64)),
            ("facts_sha256", JsonVal::Str(sha)),
        ]))
    }

    pub fn read_owner_hash(&self) -> Result<Option<String>, MirageError> {
        for fname in ["world.json", "memory_owner.json"] {
            let p = self.mirage_dir().join(fname);
            if p.exists() {
                let raw = fs::read_to_string(&p).map_err(|e| {
                    MirageError::new("IO009_READ", format!("Read {fname} failed: {e}"))
                })?;
                let jv = parse_json(&raw)?;
                if let Some(h) = jv.get("owner_token_hash").and_then(JsonVal::as_str)
                    && !h.is_empty()
                {
                    return Ok(Some(h.to_string()));
                }
            }
        }
        Ok(None)
    }

    pub fn lock_owner(
        &self,
        new_token: &str,
        current_token: Option<&str>,
    ) -> Result<JsonVal, MirageError> {
        if new_token.trim().is_empty() {
            return Err(mem_err("Owner token must be non-empty"));
        }
        let _guard = self.lock()?;
        let existing = self.read_owner_hash()?;
        check_owner_auth(existing.as_deref(), current_token)?;
        let hashed = hash_owner_token(new_token);
        let p = self.mirage_dir().join("memory_owner.json");
        let body = JsonVal::obj(vec![("owner_token_hash", JsonVal::Str(hashed.clone()))]);
        fs::write(&p, body.to_pretty_string()).map_err(|e| {
            MirageError::new(
                "IO010_WRITE",
                format!("Write memory_owner.json failed: {e}"),
            )
        })?;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("owner_locked", JsonVal::Bool(true)),
            (
                "owner_token_hash_prefix",
                JsonVal::Str(hashed[..16].to_string()),
            ),
        ]))
    }

    pub fn read_facts(&self) -> Result<(Vec<FactEvent>, String, usize), MirageError> {
        let fpath = self.facts_path();
        if !fpath.exists() {
            return Ok((Vec::new(), sha256_hex(b""), 0));
        }
        let bytes = fs::read(&fpath)
            .map_err(|e| MirageError::new("IO009_READ", format!("Read facts.jsonl failed: {e}")))?;
        let text = String::from_utf8(bytes.clone())
            .map_err(|e| mem_err(format!("Invalid UTF-8 in facts.jsonl: {e}")))?;
        let mut events = Vec::new();
        for (i, line) in text.lines().enumerate() {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let jv = parse_json(trimmed).map_err(|e| {
                mem_err(format!("Corrupt facts.jsonl line {}: {}", i + 1, e.message))
            })?;
            events.push(FactEvent::from_json(&jv)?);
        }
        Ok((events, sha256_hex(&bytes), bytes.len()))
    }

    pub fn append_events(
        &self,
        mut pending: Vec<FactEvent>,
        owner_token: Option<&str>,
    ) -> Result<Vec<FactEvent>, MirageError> {
        if pending.is_empty() {
            return Err(mem_err("No memory events supplied"));
        }
        let _guard = self.lock()?;
        ensure_gitignore(&self.mirage_dir())?;
        let (existing_events, _, _) = self.read_facts()?;
        let mut auths = latest_authorities(&existing_events);
        let owner_hash = self.read_owner_hash()?;
        let mut next_tx = existing_events.last().map(|e| e.tx).unwrap_or(0);
        let now = now_unix_ms();
        for ev in &mut pending {
            if event_needs_owner(ev, &auths) {
                check_owner_auth(owner_hash.as_deref(), owner_token)?;
            }
            enrich_impl_hash(&self.root, &mut ev.op)?;
            next_tx += 1;
            ev.tx = next_tx;
            if ev.recorded_at_ms <= 0 {
                ev.recorded_at_ms = now;
            }
            if ev.valid_from_ms <= 0 {
                ev.valid_from_ms = ev.recorded_at_ms;
            }
            update_auth_map(&mut auths, ev);
        }
        let mut file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(self.facts_path())
            .map_err(|e| {
                MirageError::new("IO010_WRITE", format!("Open facts.jsonl failed: {e}"))
            })?;
        for ev in &pending {
            writeln!(file, "{}", ev.to_json().to_compact_string()).map_err(|e| {
                MirageError::new("IO010_WRITE", format!("Append facts.jsonl failed: {e}"))
            })?;
        }
        file.sync_all().map_err(|e| {
            MirageError::new("IO010_WRITE", format!("Sync facts.jsonl failed: {e}"))
        })?;
        sync_index(self)?;
        Ok(pending)
    }

    pub fn resolve_question(
        &self,
        question_id: &str,
        decision_id: &str,
        choice: &str,
        rationale: &str,
        owner_token: Option<&str>,
    ) -> Result<Vec<FactEvent>, MirageError> {
        let (events, _, _) = self.read_facts()?;
        let q_payload = find_active_question(&events, question_id)?;
        let mut updated_q = q_payload.clone();
        if let JsonVal::Obj(map) = &mut updated_q {
            map.insert("status".to_string(), JsonVal::Str("resolved".to_string()));
            map.insert(
                "resolved_by".to_string(),
                JsonVal::Str(decision_id.to_string()),
            );
        }
        let title = q_payload
            .get("prompt")
            .and_then(JsonVal::as_str)
            .unwrap_or(question_id)
            .to_string();
        let dec_payload = JsonVal::obj(vec![
            ("title", JsonVal::Str(title)),
            ("choice", JsonVal::Str(choice.to_string())),
            ("rationale", JsonVal::Str(rationale.to_string())),
            ("resolved_question", JsonVal::Str(question_id.to_string())),
        ]);
        let evs = vec![
            owner_event(FactOp::AssertNode {
                id: decision_id.to_string(),
                kind: NodeKind::Decision,
                authority: Authority::Authorized,
                payload: dec_payload,
            }),
            owner_event(FactOp::AssertNode {
                id: question_id.to_string(),
                kind: NodeKind::Question,
                authority: Authority::Authorized,
                payload: updated_q,
            }),
            owner_event(FactOp::AssertEdge {
                edge_id: crate::model::default_edge_id(
                    question_id,
                    EdgeRel::JustifiedBy,
                    decision_id,
                    "resolved_by",
                ),
                from_id: question_id.to_string(),
                rel: EdgeRel::JustifiedBy,
                to_id: decision_id.to_string(),
                label: "resolved_by".to_string(),
                origin: EdgeOrigin::Explicit,
            }),
        ];
        self.append_events(evs, owner_token)
    }

    pub fn reopen_question(
        &self,
        question_id: &str,
        decision_id: Option<&str>,
        rationale: &str,
        owner_token: Option<&str>,
    ) -> Result<(String, Vec<FactEvent>), MirageError> {
        let (events, _, _) = self.read_facts()?;
        let q_payload = find_active_question(&events, question_id)?;
        if q_payload.get("status").and_then(JsonVal::as_str) != Some("resolved") {
            return Err(mem_err(format!("Question '{question_id}' is not resolved")));
        }
        let dec_id = match decision_id.map(str::trim).filter(|s| !s.is_empty()) {
            Some(id) => id.to_string(),
            None => q_payload
                .get("resolved_by")
                .and_then(JsonVal::as_str)
                .map(String::from)
                .ok_or_else(|| {
                    mem_err(format!("Question '{question_id}' has no resolved_by id"))
                })?,
        };
        let mut reopened_q = q_payload.clone();
        if let JsonVal::Obj(map) = &mut reopened_q {
            map.insert("status".to_string(), JsonVal::Str("open".to_string()));
            map.remove("resolved_by");
        }
        let reason = if rationale.trim().is_empty() {
            "Reopened by owner".to_string()
        } else {
            rationale.trim().to_string()
        };
        let edge_id = crate::model::default_edge_id(
            question_id,
            EdgeRel::JustifiedBy,
            &dec_id,
            "resolved_by",
        );
        let evs = vec![
            owner_event(FactOp::Retract {
                target_kind: "node".to_string(),
                target_id: dec_id.clone(),
                reason: reason.clone(),
            }),
            owner_event(FactOp::Retract {
                target_kind: "edge".to_string(),
                target_id: edge_id,
                reason,
            }),
            owner_event(FactOp::AssertNode {
                id: question_id.to_string(),
                kind: NodeKind::Question,
                authority: Authority::Provisional,
                payload: reopened_q,
            }),
        ];
        let committed = self.append_events(evs, owner_token)?;
        Ok((dec_id, committed))
    }
}

fn owner_event(op: FactOp) -> FactEvent {
    FactEvent {
        tx: 0,
        recorded_at_ms: 0,
        valid_from_ms: 0,
        valid_to_ms: None,
        actor: "owner".to_string(),
        op,
    }
}

fn update_auth_map(auths: &mut BTreeMap<String, Authority>, ev: &FactEvent) {
    match &ev.op {
        FactOp::AssertNode { id, authority, .. } => {
            auths.insert(id.clone(), *authority);
        }
        FactOp::Supersede {
            old_id,
            new_id,
            authority,
            ..
        } => {
            auths.insert(old_id.clone(), Authority::Superseded);
            auths.insert(new_id.clone(), *authority);
        }
        FactOp::Retract {
            target_kind,
            target_id,
            ..
        } if target_kind == "node" => {
            auths.remove(target_id);
        }
        _ => {}
    }
}

fn find_active_question(events: &[FactEvent], qid: &str) -> Result<JsonVal, MirageError> {
    let mut found: Option<JsonVal> = None;
    for ev in events {
        match &ev.op {
            FactOp::AssertNode {
                id,
                kind: NodeKind::Question,
                payload,
                ..
            } if id == qid => found = Some(payload.clone()),
            FactOp::Retract {
                target_kind,
                target_id,
                ..
            } if target_kind == "node" && target_id == qid => found = None,
            _ => {}
        }
    }
    found.ok_or_else(|| mem_err(format!("Question '{qid}' not found")))
}
