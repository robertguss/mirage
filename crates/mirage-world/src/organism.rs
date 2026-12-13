mod dependencies;
pub use dependencies::{StateInput, compute_causal_cone};

use crate::cas::{WorldStore, sorted_scar_ids};
use crate::eval::{Value, eval_slot_metered};
use crate::fuzz::{TraceStep, find_violated_step};
use mirage_core::error::MirageError;
use mirage_core::fs_lock::{append_jsonl, atomic_write_bytes, atomic_write_json, now_unix_ms};
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::domain_hash_hex;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::Schema;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::Instant;

#[derive(Debug, Clone)]
pub struct Sector2Ledger {
    pub revoked_creds: BTreeSet<String>,
    pub spent_budget: i64,
    pub max_budget: i64,
}

fn checked_charge(spent: i64, cost: i64, limit: i64) -> Option<i64> {
    spent
        .checked_add(cost)
        .filter(|&next| cost >= 0 && next <= limit)
}

impl Sector2Ledger {
    pub fn new(max_budget: i64) -> Self {
        Self {
            revoked_creds: BTreeSet::new(),
            spent_budget: 0,
            max_budget: max_budget.max(1),
        }
    }

    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            (
                "revoked_creds",
                JsonVal::Arr(
                    self.revoked_creds
                        .iter()
                        .cloned()
                        .map(JsonVal::Str)
                        .collect(),
                ),
            ),
            ("spent_budget", JsonVal::Int(self.spent_budget)),
            ("max_budget", JsonVal::Int(self.max_budget)),
        ])
    }

    pub fn from_json(jv: &JsonVal, fallback_max: i64) -> Self {
        let mut revoked_creds = BTreeSet::new();
        if let Some(arr) = jv.get("revoked_creds").and_then(|v| v.as_arr()) {
            for item in arr {
                if let Some(s) = item.as_str() {
                    revoked_creds.insert(s.to_string());
                }
            }
        }
        let spent_budget = jv
            .get("spent_budget")
            .and_then(|v| v.as_i64())
            .unwrap_or(0)
            .max(0);
        let max_budget = jv
            .get("max_budget")
            .and_then(|v| v.as_i64())
            .unwrap_or(fallback_max)
            .max(1);
        Self {
            revoked_creds,
            spent_budget,
            max_budget,
        }
    }
}

#[derive(Debug, Clone)]
pub struct OrgWalEntry {
    pub seq: u64,
    pub action: String,
    pub cred_id: Option<String>,
    pub args: Vec<JsonVal>,
    pub state_inputs: Vec<StateInput>,
    pub read_keys: Vec<String>,
    pub write_keys: Vec<String>,
    pub state_key: Option<String>,
    pub budget_cost: i64,
    pub ok: bool,
    pub output: JsonVal,
    pub ts_ms: i64,
}

impl OrgWalEntry {
    fn replay_case(&self) -> (String, JsonVal) {
        let event = JsonVal::obj(vec![
            ("box", JsonVal::Str(self.action.clone())),
            ("args", JsonVal::Arr(self.args.clone())),
        ]);
        let hash = domain_hash_hex(
            "mirage.excise.case.v1",
            event.to_compact_string().as_bytes(),
        );
        (format!("scar_excise_{hash}"), event)
    }

    fn scar(&self, forbidden: Option<&JsonVal>) -> Result<(String, JsonVal), MirageError> {
        let (mut id, event) = self.replay_case();
        let mut fields = vec![("events", JsonVal::Arr(vec![event]))];
        if let Some(assertion) = forbidden {
            let step = TraceStep {
                step: 0,
                box_id: self.action.clone(),
                input: JsonVal::Arr(self.args.clone()),
                output: self.output.clone(),
            };
            let empty_match =
                assertion.get("output_contains").and_then(JsonVal::as_str) == Some("");
            if empty_match || find_violated_step(&[step], assertion).is_none() {
                return Err(MirageError::new(
                    "W003_SCARS",
                    "Forbidden assertion must match the target output",
                ));
            }
            let digest = domain_hash_hex(
                "mirage.excise.rule.v1",
                assertion.to_compact_string().as_bytes(),
            );
            id.push_str(&format!("_{digest}"));
            fields.push(("forbidden_assertion", assertion.clone()));
            fields.push(("attack_class", JsonVal::Str("EXCISED_OUTPUT".into())));
        }
        fields.push(("scar_id", JsonVal::Str(id.clone())));
        Ok((id, JsonVal::obj(fields)))
    }

    pub fn to_json(&self) -> JsonVal {
        self.log_record(&self.dependencies())
    }

    fn log_record(&self, dependencies: &JsonVal) -> JsonVal {
        JsonVal::obj(vec![
            ("seq", JsonVal::Int(self.seq as i64)),
            ("action", JsonVal::Str(self.action.clone())),
            (
                "cred_id",
                self.cred_id
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            ("args", JsonVal::Arr(self.args.clone())),
            (
                "read_keys",
                JsonVal::Arr(self.read_keys.iter().cloned().map(JsonVal::Str).collect()),
            ),
            (
                "write_keys",
                JsonVal::Arr(self.write_keys.iter().cloned().map(JsonVal::Str).collect()),
            ),
            ("dependencies", dependencies.clone()),
            (
                "state_key",
                self.state_key
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            ("budget_cost", JsonVal::Int(self.budget_cost)),
            ("ok", JsonVal::Bool(self.ok)),
            ("output", self.output.clone()),
            ("ts_ms", JsonVal::Int(self.ts_ms)),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W009_WAL", msg);
        let seq = jv
            .get("seq")
            .and_then(JsonVal::as_i64)
            .and_then(|n| u64::try_from(n).ok())
            .ok_or_else(|| err("Invalid WAL entry seq"))?;
        let action = jv
            .get("action")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| err("Invalid WAL entry action"))?
            .to_string();
        let args = jv
            .get("args")
            .and_then(JsonVal::as_arr)
            .map(<[JsonVal]>::to_vec)
            .unwrap_or_default();
        let str_vec = |k| -> Vec<String> {
            jv.get(k)
                .and_then(JsonVal::as_arr)
                .map(|a| {
                    a.iter()
                        .filter_map(|x| x.as_str().map(String::from))
                        .collect()
                })
                .unwrap_or_default()
        };
        let state_inputs = parse_state_inputs(jv.get("dependencies"))?;
        Ok(Self {
            seq,
            action,
            cred_id: jv
                .get("cred_id")
                .and_then(JsonVal::as_str)
                .map(String::from),
            args,
            state_inputs,
            read_keys: str_vec("read_keys"),
            write_keys: str_vec("write_keys"),
            state_key: jv
                .get("state_key")
                .and_then(JsonVal::as_str)
                .map(String::from),
            budget_cost: jv.get("budget_cost").and_then(JsonVal::as_i64).unwrap_or(0),
            ok: jv.get("ok").and_then(JsonVal::as_bool).unwrap_or(false),
            output: jv.get("output").cloned().unwrap_or(JsonVal::Null),
            ts_ms: jv.get("ts_ms").and_then(JsonVal::as_i64).unwrap_or(0),
        })
    }
}

fn parse_state_inputs(deps: Option<&JsonVal>) -> Result<Vec<StateInput>, MirageError> {
    let Some(arr) = deps
        .and_then(|d| d.get("state_inputs"))
        .and_then(JsonVal::as_arr)
    else {
        return Ok(Vec::new());
    };
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let key = item
            .get("key")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| MirageError::new("W009_WAL", "Invalid WAL state_input key"))?
            .to_string();
        let index = item
            .get("index")
            .and_then(JsonVal::as_i64)
            .and_then(|n| usize::try_from(n).ok())
            .ok_or_else(|| MirageError::new("W009_WAL", "Invalid WAL state_input index"))?;
        out.push(StateInput { index, key });
    }
    Ok(out)
}

#[derive(Debug, Clone)]
pub struct CallRequest {
    pub slot_id: String,
    pub args: Vec<JsonVal>,
    pub cred_id: Option<String>,
    pub budget_cost: i64,
    pub state_key: Option<String>,
    pub read_keys: Vec<String>,
    pub write_keys: Vec<String>,
    pub state_arg_index: Option<usize>,
    pub record_wal: bool,
}

#[derive(Debug, Clone)]
pub struct CallOutcome {
    pub seq: Option<u64>,
    pub output: JsonVal,
    pub fuel_used: u64,
    pub elapsed_us: u128,
    pub dependencies: JsonVal,
}

fn digest(v: &JsonVal) -> JsonVal {
    JsonVal::Str(domain_hash_hex(
        "mirage.trace.state.v1",
        v.to_compact_string().as_bytes(),
    ))
}

fn business_snapshot(jv: &JsonVal) -> Result<BTreeMap<String, JsonVal>, MirageError> {
    jv.as_obj()
        .cloned()
        .ok_or_else(|| MirageError::new("W002_NOT_INIT", "Expected a business state object"))
}

fn map_to_json_obj(m: &BTreeMap<String, JsonVal>) -> JsonVal {
    JsonVal::Obj(m.clone())
}

pub(crate) fn extract_state_update(out: &JsonVal) -> Option<&JsonVal> {
    if out.get("err").is_some() {
        return None;
    }
    match out.get("ok") {
        Some(ok) => Some(ok.get("state").unwrap_or(ok)),
        None => Some(out.get("state").unwrap_or(out)),
    }
}

pub struct OrganismRuntime {
    pub store: WorldStore,
    pub schema: Schema,
    pub active_bricks: BTreeMap<String, CanonicalBrick>,
    pub all_active_bricks: BTreeMap<String, CanonicalBrick>,
    pub base_biz_state: BTreeMap<String, JsonVal>,
    pub biz_state: BTreeMap<String, JsonVal>,
    pub wal: Vec<OrgWalEntry>,
    pub next_seq: u64,
    pub sector2: Sector2Ledger,
    pub rewind_count: u64,
    pub last_rewind_us: u128,
    pub excise_count: u64,
    pub trace_path: PathBuf,
    history_complete: bool,
    trace_seq: std::cell::Cell<i64>,
}

fn replay_entries(
    base: &BTreeMap<String, JsonVal>,
    entries: &[OrgWalEntry],
) -> Result<BTreeMap<String, JsonVal>, MirageError> {
    let mut state = base.clone();
    for entry in entries {
        for input in &entry.state_inputs {
            let Some(value) = state.get(&input.key) else {
                return Err(MirageError::new(
                    "W013_EXCISE_STATE",
                    "Missing replay input",
                ));
            };
            if entry.args.get(input.index) != Some(value) {
                return Err(MirageError::new(
                    "W013_EXCISE_STATE",
                    "Replay input differs from recorded call",
                ));
            }
        }
        if let Some((key, value)) = entry.effect() {
            state.insert(key.clone(), value.clone());
        }
    }
    Ok(state)
}

type LoadedHistory = (Vec<OrgWalEntry>, u64, BTreeMap<String, JsonVal>, bool);

fn load_runtime_history(
    store: &WorldStore,
    biz: &BTreeMap<String, JsonVal>,
) -> Result<LoadedHistory, MirageError> {
    let wal_path = store.dir().join("runtime_wal.jsonl");
    let mut wal = Vec::new();
    if wal_path.exists() {
        let raw = fs::read_to_string(&wal_path)
            .map_err(|e| MirageError::new("W009_WAL", format!("Read runtime_wal failed: {e}")))?;
        for line in raw.lines() {
            let t = line.trim();
            if !t.is_empty() {
                wal.push(OrgWalEntry::from_json(&parse_json(t)?)?);
            }
        }
    }
    let next_seq = wal.iter().map(|e| e.seq).max().unwrap_or(0) + 1;
    if wal.is_empty() {
        return Ok((wal, next_seq, biz.clone(), true));
    }
    let base_path = store.dir().join("runtime_base_snapshot.json");
    if !base_path.exists() {
        return Ok((wal, next_seq, biz.clone(), false));
    }
    let base_raw = fs::read_to_string(&base_path).map_err(|e| {
        MirageError::new(
            "W009_WAL",
            format!("Read runtime_base_snapshot failed: {e}"),
        )
    })?;
    let base = business_snapshot(&parse_json(&base_raw)?)?;
    let complete = replay_entries(&base, &wal).ok().as_ref() == Some(biz);
    Ok((wal, next_seq, base, complete))
}

impl OrganismRuntime {
    pub fn open(
        dir: &Path,
        max_budget: i64,
        trace_path: Option<PathBuf>,
    ) -> Result<Self, MirageError> {
        let store = WorldStore::open(dir);
        let _guard = store.lock()?;
        let m = store.load_manifest()?;
        let schema = store.load_schema(&m.schema_hash)?;
        let (active_bricks, all_active_bricks) = load_active_slot_bricks(&store, &m.active_hashes)?;
        let biz = business_snapshot(&store.load_snapshot()?)?;
        let (wal, next_seq, base_biz_state, history_complete) = load_runtime_history(&store, &biz)?;
        let s2_path = store.dir().join("sector2.json");
        let sector2 = if s2_path.exists() {
            let raw = fs::read_to_string(&s2_path).map_err(|e| {
                MirageError::new("W010_SECTOR2", format!("Read sector2 failed: {e}"))
            })?;
            Sector2Ledger::from_json(&parse_json(&raw)?, max_budget)
        } else {
            let s2 = Sector2Ledger::new(max_budget);
            atomic_write_json(&s2_path, &s2.to_json())?;
            s2
        };
        let tp = trace_path.unwrap_or_else(|| store.dir().join("lifecycle_trace.jsonl"));
        let rt = Self {
            store,
            schema,
            active_bricks,
            all_active_bricks,
            base_biz_state,
            biz_state: biz,
            wal,
            next_seq,
            sector2,
            rewind_count: 0,
            last_rewind_us: 0,
            excise_count: 0,
            trace_path: tp,
            history_complete,
            trace_seq: std::cell::Cell::new(0),
        };
        let action = if rt.trace_path.metadata().is_ok_and(|m| m.len() > 0) {
            "RESTART"
        } else {
            "INIT"
        };
        rt.emit_trace(
            action,
            JsonVal::obj(vec![("max_budget", JsonVal::Int(rt.sector2.max_budget))]),
        )?;
        Ok(rt)
    }

    pub fn reload_active(&mut self) -> Result<(), MirageError> {
        let m = self.store.load_manifest()?;
        let schema = self.store.load_schema(&m.schema_hash)?;
        let (slots, all) = load_active_slot_bricks(&self.store, &m.active_hashes)?;
        self.schema = schema;
        self.active_bricks = slots;
        self.all_active_bricks = all;
        Ok(())
    }

    pub fn save_sector2(&self) -> Result<(), MirageError> {
        atomic_write_json(
            &self.store.dir().join("sector2.json"),
            &self.sector2.to_json(),
        )
    }

    pub fn save_snapshot(&self) -> Result<(), MirageError> {
        atomic_write_json(
            &self.store.dir().join("snapshot.json"),
            &map_to_json_obj(&self.biz_state),
        )
    }

    fn persist_base_snapshot(&self) -> Result<(), MirageError> {
        atomic_write_json(
            &self.store.dir().join("runtime_base_snapshot.json"),
            &map_to_json_obj(&self.base_biz_state),
        )
    }

    fn persist_runtime_wal(&self) -> Result<(), MirageError> {
        let mut buf = String::new();
        for entry in &self.wal {
            buf.push_str(&entry.to_json().to_compact_string());
            buf.push('\n');
        }
        atomic_write_bytes(&self.store.dir().join("runtime_wal.jsonl"), buf.as_bytes())
    }

    pub fn set_state_key(&mut self, key: String, val: JsonVal) -> Result<(), MirageError> {
        self.biz_state.insert(key.clone(), val.clone());
        if self.wal.is_empty() {
            self.base_biz_state.insert(key, val);
            self.persist_base_snapshot()?;
        } else {
            self.history_complete = false;
        }
        self.save_snapshot()?;
        self.emit_trace("SET_STATE", JsonVal::obj(vec![]))
    }

    pub fn reset_biz_state(&mut self, next: BTreeMap<String, JsonVal>) -> Result<(), MirageError> {
        self.base_biz_state = next.clone();
        self.biz_state = next;
        self.wal.clear();
        self.history_complete = true;
        self.persist_base_snapshot()?;
        self.persist_runtime_wal()?;
        self.save_snapshot()?;
        self.emit_trace("RESET_STATE", JsonVal::obj(vec![]))
    }

    pub fn call_slot(&mut self, req: &CallRequest) -> Result<CallOutcome, MirageError> {
        self.call_slot_with_inputs(req, &[])
    }

    fn check_sector2_gate(&self, req: &CallRequest) -> Result<i64, MirageError> {
        if let Some(cid) = &req.cred_id
            && self.sector2.revoked_creds.contains(cid)
        {
            return Err(MirageError::new(
                "E020_REVOKED_CREDENTIAL",
                format!("Credential '{cid}' is permanently revoked in Sector 2"),
            ));
        }
        checked_charge(
            self.sector2.spent_budget,
            req.budget_cost,
            self.sector2.max_budget,
        )
        .ok_or_else(|| {
            MirageError::new(
                "E021_BUDGET_QUOTA",
                format!(
                    "Sector 2 budget quota exceeded ({} + {} > {})",
                    self.sector2.spent_budget, req.budget_cost, self.sector2.max_budget
                ),
            )
        })
    }

    pub fn call_slot_with_inputs(
        &mut self,
        req: &CallRequest,
        inputs: &[StateInput],
    ) -> Result<CallOutcome, MirageError> {
        let t0 = Instant::now();
        let next_spent = self.check_sector2_gate(req)?;
        let brick = self
            .active_bricks
            .get(&req.slot_id)
            .ok_or_else(|| {
                MirageError::new(
                    "W007_UNKNOWN_BOX",
                    format!("Unknown active slot '{}'", req.slot_id),
                )
            })?
            .clone();
        let (resolved_args, bindings) = dependencies::resolve_inputs(&self.biz_state, req, inputs)?;
        let (out_val, fuel_used) = eval_slot_args(
            &brick,
            &resolved_args,
            &self.schema,
            &self.all_active_bricks,
        )?;
        let out_json = out_val.to_json();
        if req.budget_cost > 0 {
            self.sector2.spent_budget = next_spent;
            self.save_sector2()?;
        }
        let entry = OrgWalEntry {
            seq: self.next_seq,
            action: req.slot_id.clone(),
            cred_id: req.cred_id.clone(),
            args: resolved_args,
            state_inputs: bindings,
            read_keys: req.read_keys.clone(),
            write_keys: req.write_keys.clone(),
            state_key: req.state_key.clone(),
            budget_cost: req.budget_cost,
            ok: out_json.get("err").is_none(),
            output: out_json.clone(),
            ts_ms: now_unix_ms(),
        };
        let mut dependencies = entry.dependencies();
        let seq = self.record_call_outcome(entry, req.record_wal, &dependencies)?;
        if let JsonVal::Obj(fields) = &mut dependencies {
            fields.remove("state_inputs");
            fields.remove("effect_hash");
        }
        Ok(CallOutcome {
            seq,
            output: out_json,
            fuel_used,
            elapsed_us: t0.elapsed().as_micros(),
            dependencies,
        })
    }

    fn record_call_outcome(
        &mut self,
        entry: OrgWalEntry,
        record: bool,
        dependencies: &JsonVal,
    ) -> Result<Option<u64>, MirageError> {
        if !record
            && !self.wal.is_empty()
            && (entry.effect().is_some() || !entry.write_keys.is_empty())
        {
            self.history_complete = false;
        }
        if let Some((key, value)) = entry.effect() {
            if !record && self.wal.is_empty() {
                self.base_biz_state.insert(key.clone(), value.clone());
            }
            self.biz_state.insert(key.clone(), value.clone());
            if let Err(e) = self.save_snapshot() {
                self.history_complete = false;
                return Err(e);
            }
        }
        let mut details = vec![
            ("slot", JsonVal::Str(entry.action.clone())),
            (
                "cred_id",
                entry
                    .cred_id
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            ("budget_cost", JsonVal::Int(entry.budget_cost)),
            (
                "state_key",
                entry
                    .state_key
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            ("ok", JsonVal::Bool(entry.ok)),
            ("arg_count", JsonVal::Int(entry.args.len() as i64)),
            ("dependencies", dependencies.clone()),
        ];
        let seq = entry.seq;
        if record {
            if self.wal.is_empty() {
                self.persist_base_snapshot()?;
            }
            self.next_seq += 1;
            let path = self.store.dir().join("runtime_wal.jsonl");
            if let Err(e) = append_jsonl(&path, &entry.log_record(dependencies)) {
                self.history_complete = false;
                return Err(e);
            }
            details.push(("seq", JsonVal::Int(seq as i64)));
            details.push(("case_id", JsonVal::Str(entry.replay_case().0)));
            self.wal.push(entry);
        } else if entry.budget_cost == 0
            && entry.state_key.is_none()
            && entry.state_inputs.is_empty()
            && entry.read_keys.is_empty()
            && entry.write_keys.is_empty()
        {
            return Ok(None);
        }
        self.emit_trace("TX", JsonVal::obj(details))?;
        Ok(record.then_some(seq))
    }

    pub fn revoke_cred(&mut self, cred_id: &str) -> Result<JsonVal, MirageError> {
        if cred_id.is_empty() {
            return Err(MirageError::new(
                "E020_REVOKED_CREDENTIAL",
                "cred_id cannot be empty",
            ));
        }
        let inserted = self.sector2.revoked_creds.insert(cred_id.to_string());
        self.save_sector2()?;
        self.emit_trace(
            "REVOKE",
            JsonVal::obj(vec![("cred_id", JsonVal::Str(cred_id.to_string()))]),
        )?;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("cred_id", JsonVal::Str(cred_id.to_string())),
            ("newly_revoked", JsonVal::Bool(inserted)),
            (
                "revoked_count",
                JsonVal::Int(self.sector2.revoked_creds.len() as i64),
            ),
        ]))
    }

    pub fn commit_live(&mut self) -> Result<JsonVal, MirageError> {
        let snap_jv = map_to_json_obj(&self.biz_state);
        let (m, (schema, slots, all)) = self.store.commit_with(Some(&snap_jv), |m| {
            let schema = self.store.load_schema(&m.schema_hash)?;
            let (slots, all) = load_active_slot_bricks(&self.store, &m.active_hashes)?;
            Ok((schema, slots, all))
        })?;
        self.schema = schema;
        self.active_bricks = slots;
        self.all_active_bricks = all;
        self.base_biz_state = self.biz_state.clone();
        self.wal.clear();
        self.history_complete = true;
        self.persist_base_snapshot()?;
        self.persist_runtime_wal()?;
        self.emit_trace(
            "COMMIT",
            JsonVal::obj(vec![("version", JsonVal::Int(m.version))]),
        )?;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("status", JsonVal::Str("COMMITTED".to_string())),
            ("version", JsonVal::Int(m.version)),
        ]))
    }

    pub fn rewind_live(&mut self) -> Result<JsonVal, MirageError> {
        let t_total = Instant::now();
        let (m, (schema, slots, all, biz)) = self.store.rewind_with(|m, snapshot| {
            let biz = business_snapshot(snapshot)?;
            let schema = self.store.load_schema(&m.schema_hash)?;
            let (slots, all) = load_active_slot_bricks(&self.store, &m.active_hashes)?;
            Ok((schema, slots, all, biz))
        })?;
        let t_mem = Instant::now();
        self.schema = schema;
        self.active_bricks = slots;
        self.all_active_bricks = all;
        self.base_biz_state = biz.clone();
        self.biz_state = biz;
        self.wal.clear();
        self.history_complete = true;
        self.persist_base_snapshot()?;
        self.persist_runtime_wal()?;
        let mem_us = t_mem.elapsed().as_micros();
        let durable_us = t_total.elapsed().as_micros();
        self.rewind_count += 1;
        self.last_rewind_us = mem_us;
        self.emit_trace(
            "REWIND",
            JsonVal::obj(vec![
                ("version", JsonVal::Int(m.version)),
                ("mem_rewind_us", JsonVal::Int(mem_us as i64)),
                ("durable_rewind_us", JsonVal::Int(durable_us as i64)),
            ]),
        )?;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("status", JsonVal::Str("REWOUND".to_string())),
            ("version", JsonVal::Int(m.version)),
            ("rewind_us", JsonVal::Int(mem_us as i64)),
            ("durable_rewind_us", JsonVal::Int(durable_us as i64)),
            ("rewind_count", JsonVal::Int(self.rewind_count as i64)),
            ("sector2_preserved", JsonVal::Bool(true)),
        ]))
    }

    fn replay_effects(
        &self,
        entries: &[OrgWalEntry],
    ) -> Result<BTreeMap<String, JsonVal>, MirageError> {
        replay_entries(&self.base_biz_state, entries)
    }

    pub fn excise_event(&mut self, target_seq: u64) -> Result<JsonVal, MirageError> {
        self.excise_with_assertion(target_seq, None)
    }

    pub fn excise_with_assertion(
        &mut self,
        target_seq: u64,
        forbidden: Option<&JsonVal>,
    ) -> Result<JsonVal, MirageError> {
        let t0 = Instant::now();
        let Some(target_idx) = self.wal.iter().position(|e| e.seq == target_seq) else {
            return Err(MirageError::new(
                "W011_EXCISE_SEQ",
                format!("WAL seq {target_seq} not found"),
            ));
        };
        let (id, scar) = self.wal[target_idx].scar(forbidden)?;
        let cone = compute_causal_cone(&self.wal, target_idx);
        let dropped = JsonVal::Arr(
            cone.iter()
                .map(|&i| JsonVal::Int(self.wal[i].seq as i64))
                .collect(),
        );
        let kept: Vec<_> = self
            .wal
            .iter()
            .enumerate()
            .filter(|(i, _)| !cone.contains(i))
            .map(|(_, e)| e.clone())
            .collect();
        let replayed = self.replay_effects(&kept)?;
        let details = JsonVal::obj(vec![
            ("target_seq", JsonVal::Int(target_seq as i64)),
            ("scar_id", JsonVal::Str(id.clone())),
            ("dropped_seqs", dropped.clone()),
            ("kept_count", JsonVal::Int(kept.len() as i64)),
        ]);
        let _guard = self.store.lock()?;
        if !self.history_complete
            || self.replay_effects(&self.wal)? != self.biz_state
            || self.store.load_snapshot()? != map_to_json_obj(&self.biz_state)
        {
            return Err(MirageError::new(
                "W013_EXCISE_STATE",
                "Unrecorded changes prevent excision",
            ));
        }
        let snapshot = map_to_json_obj(&replayed);
        let (count, added) = self.store.admit_locked(scar, Some((&snapshot, &details)))?;
        self.wal = kept;
        self.biz_state = replayed;
        self.excise_count += 1;
        self.persist_runtime_wal()?;
        let us = t0.elapsed().as_micros();
        self.emit_trace("EXCISE", details)?;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("target_seq", JsonVal::Int(target_seq as i64)),
            ("scar_id", JsonVal::Str(id)),
            ("scar_added", JsonVal::Bool(added)),
            ("scars_count", JsonVal::Int(count as i64)),
            ("dropped_seqs", dropped),
            ("kept_count", JsonVal::Int(self.wal.len() as i64)),
            ("excise_us", JsonVal::Int(us as i64)),
            ("sector2_preserved", JsonVal::Bool(true)),
        ]))
    }

    pub fn check_noninterference(
        &self,
        slot_id: &str,
        args_real: &[JsonVal],
        args_scrubbed: &[JsonVal],
    ) -> Result<JsonVal, MirageError> {
        let t0 = Instant::now();
        let brick = self.active_bricks.get(slot_id).ok_or_else(|| {
            MirageError::new(
                "W007_UNKNOWN_BOX",
                format!("Unknown active slot '{slot_id}'"),
            )
        })?;
        let (out1, f1) = eval_slot_args(brick, args_real, &self.schema, &self.all_active_bricks)?;
        let (out2, f2) =
            eval_slot_args(brick, args_scrubbed, &self.schema, &self.all_active_bricks)?;
        let j1 = out1.to_json();
        let j2 = out2.to_json();
        let identical = j1 == j2;
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(identical)),
            ("non_interference_holds", JsonVal::Bool(identical)),
            ("slot", JsonVal::Str(slot_id.to_string())),
            ("out_real", j1),
            ("out_scrubbed", j2),
            ("fuel_real", JsonVal::Int(f1 as i64)),
            ("fuel_scrubbed", JsonVal::Int(f2 as i64)),
            ("elapsed_us", JsonVal::Int(t0.elapsed().as_micros() as i64)),
        ]))
    }

    pub fn status_json(&self) -> Result<JsonVal, MirageError> {
        let m = self.store.load_manifest()?;
        let scars = self.store.load_scars()?;
        let mut slots = Vec::new();
        for (sid, brick) in &self.active_bricks {
            let params: Vec<JsonVal> = brick
                .param_names
                .iter()
                .zip(brick.param_types.iter())
                .map(|(n, t)| {
                    JsonVal::obj(vec![
                        ("name", JsonVal::Str(n.clone())),
                        ("ty", JsonVal::Str(t.canonical_str())),
                    ])
                })
                .collect();
            slots.push(JsonVal::obj(vec![
                ("slot", JsonVal::Str(sid.clone())),
                ("hash", JsonVal::Str(brick.merkle_hash.clone())),
                ("params", JsonVal::Arr(params)),
                ("return_ty", JsonVal::Str(brick.return_ty.canonical_str())),
            ]));
        }
        Ok(JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("version", JsonVal::Int(m.version)),
            ("has_prev", JsonVal::Bool(m.prev_active_hashes.is_some())),
            ("wal_len", JsonVal::Int(self.wal.len() as i64)),
            ("scars_count", JsonVal::Int(scars.len() as i64)),
            ("sector2", self.sector2.to_json()),
            ("biz_state", map_to_json_obj(&self.biz_state)),
            ("rewind_count", JsonVal::Int(self.rewind_count as i64)),
            ("last_rewind_us", JsonVal::Int(self.last_rewind_us as i64)),
            ("excise_count", JsonVal::Int(self.excise_count as i64)),
            ("history_complete", JsonVal::Bool(self.history_complete)),
            ("slots", JsonVal::Arr(slots)),
        ]))
    }

    fn checkpoint_digest(&self, saved: Option<&BTreeMap<String, String>>) -> JsonVal {
        if saved.is_none() {
            return JsonVal::Null;
        }
        fs::read_to_string(self.store.dir().join("snapshot_prev.json"))
            .ok()
            .and_then(|raw| parse_json(&raw).ok())
            .map(|v| digest(&v))
            .unwrap_or(JsonVal::Null)
    }

    pub fn emit_trace(&self, action: &str, details: JsonVal) -> Result<(), MirageError> {
        let m = self.store.load_manifest()?;
        let scar_ids = sorted_scar_ids(&self.store.load_scars()?);
        let ob_digest = self.store.current_obligations_digest()?;
        let fuzz_ok = m.fuzz_passed_hashes.as_ref() == Some(&m.candidate_hashes)
            && m.fuzz_passed_scars.as_ref() == Some(&scar_ids)
            && m.fuzz_passed_obligations == ob_digest;
        let wal_seqs = self
            .wal
            .iter()
            .map(|e| JsonVal::Int(e.seq as i64))
            .collect();
        let live = self
            .active_bricks
            .iter()
            .map(|(k, b)| (k.clone(), b.merkle_hash.clone()))
            .collect();
        let disk = self.store.load_snapshot()?;
        let saved = m.prev_active_hashes.as_ref();
        let seq = self.trace_seq.get() + 1;
        self.trace_seq.set(seq);
        let state_fields = business_snapshot(&disk)?
            .iter()
            .map(|(k, v)| (k.clone(), digest(v)))
            .collect();
        let revoked = self
            .sector2
            .revoked_creds
            .iter()
            .cloned()
            .map(JsonVal::Str)
            .collect();
        let entry = JsonVal::obj(vec![
            ("action", JsonVal::Str(action.to_string())),
            ("trace_seq", JsonVal::Int(seq)),
            ("live_hashes", str_map_json(&live)),
            ("live_state_hash", digest(&map_to_json_obj(&self.biz_state))),
            ("state_fields", JsonVal::Obj(state_fields)),
            ("disk_state_hash", digest(&disk)),
            (
                "checkpoint_hashes",
                saved.map(str_map_json).unwrap_or(JsonVal::Null),
            ),
            ("checkpoint_state_hash", self.checkpoint_digest(saved)),
            ("version", JsonVal::Int(m.version)),
            ("active_hashes", str_map_json(&m.active_hashes)),
            ("candidate_hashes", str_map_json(&m.candidate_hashes)),
            ("has_prev", JsonVal::Bool(saved.is_some())),
            ("fuzz_passed", JsonVal::Bool(fuzz_ok)),
            (
                "committed_scars",
                JsonVal::Arr(scar_ids.into_iter().map(JsonVal::Str).collect()),
            ),
            ("revoked_creds", JsonVal::Arr(revoked)),
            ("spent_budget", JsonVal::Int(self.sector2.spent_budget)),
            ("max_budget", JsonVal::Int(self.sector2.max_budget)),
            ("wal_seqs", JsonVal::Arr(wal_seqs)),
            ("details", details),
            ("ts_ms", JsonVal::Int(now_unix_ms())),
        ]);
        append_jsonl(&self.trace_path, &entry)
    }
}

fn str_map_json(m: &BTreeMap<String, String>) -> JsonVal {
    let mut out = BTreeMap::new();
    for (k, v) in m {
        out.insert(k.clone(), JsonVal::Str(v.clone()));
    }
    JsonVal::Obj(out)
}

type BrickMaps = (
    BTreeMap<String, CanonicalBrick>,
    BTreeMap<String, CanonicalBrick>,
);

fn load_active_slot_bricks(
    store: &WorldStore,
    hashes: &BTreeMap<String, String>,
) -> Result<BrickMaps, MirageError> {
    let all = store.load_bricks_map(hashes)?;
    let mut slots = BTreeMap::new();
    for (sid, h) in hashes {
        slots.insert(sid.clone(), store.load_brick(h)?);
    }
    Ok((slots, all))
}

pub fn eval_slot_args(
    brick: &CanonicalBrick,
    raw_args: &[JsonVal],
    schema: &Schema,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<(Value, u64), MirageError> {
    if raw_args.len() != brick.param_types.len() {
        return Err(MirageError::new(
            "T011_ARITY",
            format!(
                "Slot '{}' expects {} args, got {}",
                brick.name,
                brick.param_types.len(),
                raw_args.len()
            ),
        ));
    }
    let mut vals = Vec::with_capacity(raw_args.len());
    for (jv, ty) in raw_args.iter().zip(brick.param_types.iter()) {
        vals.push(Value::from_json(jv, ty, schema)?);
    }
    eval_slot_metered(brick, vals, all_bricks)
}

#[cfg(kani)]
#[kani::proof]
fn charge_never_wraps_or_refunds() {
    let (spent, cost, limit) = (kani::any(), kani::any(), kani::any());
    let next = checked_charge(spent, cost, limit);
    let sum = i128::from(spent) + i128::from(cost);
    assert_eq!(next.is_some(), cost >= 0 && sum <= i128::from(limit));
    if let Some(n) = next {
        assert!(n >= spent && n <= limit);
        assert_eq!(i128::from(n), sum);
    }
}
