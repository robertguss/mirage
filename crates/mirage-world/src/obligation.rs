use crate::fuzz::{TraceStep, find_violated_step};
use crate::trajectory::{Trajectory, project_visible, replay_trajectory};
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_core::sha256::domain_hash_hex;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::Schema;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ObligationStatus {
    Observed,
    Provisional,
    Authorized,
    Superseded,
}

impl ObligationStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Observed => "observed",
            Self::Provisional => "provisional",
            Self::Authorized => "authorized",
            Self::Superseded => "superseded",
        }
    }

    pub fn parse(raw: &str) -> Result<Self, MirageError> {
        match raw.to_ascii_lowercase().as_str() {
            "observed" => Ok(Self::Observed),
            "provisional" => Ok(Self::Provisional),
            "authorized" => Ok(Self::Authorized),
            "superseded" => Ok(Self::Superseded),
            _ => Err(MirageError::new(
                "W016_OBLIGATION",
                format!("Invalid obligation status '{raw}'"),
            )),
        }
    }

    pub fn blocks_commit(self) -> bool {
        matches!(self, Self::Authorized)
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ObligationScope {
    pub slots: Vec<String>,
    pub tags: Vec<String>,
    pub note: String,
}

impl ObligationScope {
    pub fn matches_filter(&self, slot: Option<&str>, tag: Option<&str>) -> bool {
        if let Some(s) = slot
            && !self.slots.is_empty()
            && !self.slots.iter().any(|x| x == s)
        {
            return false;
        }
        if let Some(t) = tag
            && !self.tags.is_empty()
            && !self.tags.iter().any(|x| x == t)
        {
            return false;
        }
        true
    }

    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            (
                "slots",
                JsonVal::Arr(self.slots.iter().cloned().map(JsonVal::Str).collect()),
            ),
            (
                "tags",
                JsonVal::Arr(self.tags.iter().cloned().map(JsonVal::Str).collect()),
            ),
            ("note", JsonVal::Str(self.note.clone())),
        ])
    }

    pub fn from_json(jv: Option<&JsonVal>) -> Result<Self, MirageError> {
        let Some(obj) = jv else {
            return Ok(Self::default());
        };
        if *obj == JsonVal::Null {
            return Ok(Self::default());
        }
        let slots = parse_str_list(obj.get("slots"), "scope.slots")?;
        let tags = parse_str_list(obj.get("tags"), "scope.tags")?;
        let note = obj
            .get("note")
            .and_then(JsonVal::as_str)
            .unwrap_or("")
            .to_string();
        Ok(Self { slots, tags, note })
    }
}

fn parse_str_list(jv: Option<&JsonVal>, label: &str) -> Result<Vec<String>, MirageError> {
    let Some(raw) = jv else {
        return Ok(Vec::new());
    };
    let arr = raw.as_arr().ok_or_else(|| {
        MirageError::new("W016_OBLIGATION", format!("'{label}' must be an array"))
    })?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str().ok_or_else(|| {
            MirageError::new(
                "W016_OBLIGATION",
                format!("'{label}' elements must be strings"),
            )
        })?;
        out.push(s.to_string());
    }
    Ok(out)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ObligationKind {
    Forbidden {
        trajectory: Trajectory,
        forbidden_assertion: JsonVal,
    },
    Capability {
        trajectory: Trajectory,
        expected_assertion: JsonVal,
    },
    PairedEquivalence {
        primary: Trajectory,
        control: Trajectory,
        visible_paths: Vec<String>,
        primary_skip_prefix: usize,
    },
}

impl ObligationKind {
    pub fn kind_str(&self) -> &'static str {
        match self {
            Self::Forbidden { .. } => "forbidden",
            Self::Capability { .. } => "capability",
            Self::PairedEquivalence { .. } => "paired_equivalence",
        }
    }

    fn write_fields(&self, fields: &mut Vec<(&'static str, JsonVal)>) {
        fields.push(("kind", JsonVal::Str(self.kind_str().to_string())));
        match self {
            Self::Forbidden {
                trajectory,
                forbidden_assertion,
            } => {
                fields.push(("trajectory", trajectory.to_json()));
                fields.push(("forbidden_assertion", forbidden_assertion.clone()));
            }
            Self::Capability {
                trajectory,
                expected_assertion,
            } => {
                fields.push(("trajectory", trajectory.to_json()));
                fields.push(("expected_assertion", expected_assertion.clone()));
            }
            Self::PairedEquivalence {
                primary,
                control,
                visible_paths,
                primary_skip_prefix,
            } => {
                fields.push(("primary", primary.to_json()));
                fields.push(("control", control.to_json()));
                fields.push((
                    "visible_paths",
                    JsonVal::Arr(visible_paths.iter().cloned().map(JsonVal::Str).collect()),
                ));
                fields.push((
                    "primary_skip_prefix",
                    JsonVal::Int(*primary_skip_prefix as i64),
                ));
            }
        }
    }

    fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W016_OBLIGATION", msg);
        let kind = jv
            .get("kind")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| err("Obligation missing 'kind'"))?;
        match kind {
            "forbidden" => {
                let traj = Trajectory::from_json(
                    jv.get("trajectory")
                        .ok_or_else(|| err("Forbidden obligation missing 'trajectory'"))?,
                )?;
                let assertion = jv
                    .get("forbidden_assertion")
                    .cloned()
                    .ok_or_else(|| err("Forbidden obligation missing 'forbidden_assertion'"))?;
                Ok(Self::Forbidden {
                    trajectory: traj,
                    forbidden_assertion: assertion,
                })
            }
            "capability" => {
                let traj = Trajectory::from_json(
                    jv.get("trajectory")
                        .ok_or_else(|| err("Capability obligation missing 'trajectory'"))?,
                )?;
                let assertion = jv
                    .get("expected_assertion")
                    .cloned()
                    .ok_or_else(|| err("Capability obligation missing 'expected_assertion'"))?;
                Ok(Self::Capability {
                    trajectory: traj,
                    expected_assertion: assertion,
                })
            }
            "paired_equivalence" => {
                let primary = Trajectory::from_json(
                    jv.get("primary")
                        .ok_or_else(|| err("PairedEquivalence missing 'primary'"))?,
                )?;
                let control = Trajectory::from_json(
                    jv.get("control")
                        .ok_or_else(|| err("PairedEquivalence missing 'control'"))?,
                )?;
                let visible_paths = parse_str_list(jv.get("visible_paths"), "visible_paths")?;
                let skip = jv
                    .get("primary_skip_prefix")
                    .and_then(JsonVal::as_i64)
                    .and_then(|n| usize::try_from(n).ok())
                    .unwrap_or(0);
                Ok(Self::PairedEquivalence {
                    primary,
                    control,
                    visible_paths,
                    primary_skip_prefix: skip,
                })
            }
            _ => Err(MirageError::new(
                "W016_OBLIGATION",
                format!("Unknown obligation kind '{kind}'"),
            )),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObligationRecord {
    pub id: String,
    pub title: String,
    pub status: ObligationStatus,
    pub rationale: String,
    pub scope: ObligationScope,
    pub superseded_by: Option<String>,
    pub supersedes: Vec<String>,
    pub kind: ObligationKind,
    pub created_ms: i64,
    pub updated_ms: i64,
}

impl ObligationRecord {
    pub fn canonical_body_json(&self) -> JsonVal {
        let mut fields = vec![
            ("id", JsonVal::Str(self.id.clone())),
            ("title", JsonVal::Str(self.title.clone())),
            ("status", JsonVal::Str(self.status.as_str().to_string())),
            ("rationale", JsonVal::Str(self.rationale.clone())),
            ("scope", self.scope.to_json()),
            (
                "superseded_by",
                self.superseded_by
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            (
                "supersedes",
                JsonVal::Arr(self.supersedes.iter().cloned().map(JsonVal::Str).collect()),
            ),
        ];
        self.kind.write_fields(&mut fields);
        JsonVal::obj(fields)
    }

    pub fn to_json(&self) -> JsonVal {
        let mut map = match self.canonical_body_json() {
            JsonVal::Obj(m) => m,
            _ => BTreeMap::new(),
        };
        map.insert("created_ms".to_string(), JsonVal::Int(self.created_ms));
        map.insert("updated_ms".to_string(), JsonVal::Int(self.updated_ms));
        JsonVal::Obj(map)
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W016_OBLIGATION", msg);
        let id = jv
            .get("id")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("Obligation requires non-empty 'id'"))?
            .to_string();
        let title = jv
            .get("title")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .unwrap_or(&id)
            .to_string();
        let status = match jv.get("status").and_then(JsonVal::as_str) {
            Some(s) => ObligationStatus::parse(s)?,
            None => ObligationStatus::Provisional,
        };
        let rationale = jv
            .get("rationale")
            .and_then(JsonVal::as_str)
            .unwrap_or("")
            .to_string();
        if status == ObligationStatus::Superseded && rationale.trim().is_empty() {
            return Err(err("Superseded obligation requires non-empty 'rationale'"));
        }
        let scope = ObligationScope::from_json(jv.get("scope"))?;
        let superseded_by = match jv.get("superseded_by") {
            None | Some(JsonVal::Null) => None,
            Some(v) => Some(
                v.as_str()
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| err("Invalid 'superseded_by'"))?
                    .to_string(),
            ),
        };
        let supersedes = parse_str_list(jv.get("supersedes"), "supersedes")?;
        let kind = ObligationKind::from_json(jv)?;
        let created_ms = jv.get("created_ms").and_then(JsonVal::as_i64).unwrap_or(0);
        let updated_ms = jv.get("updated_ms").and_then(JsonVal::as_i64).unwrap_or(0);
        Ok(Self {
            id,
            title,
            status,
            rationale,
            scope,
            superseded_by,
            supersedes,
            kind,
            created_ms,
            updated_ms,
        })
    }
}

pub fn authorized_obligations_digest(records: &[ObligationRecord]) -> Option<String> {
    let mut auth: Vec<&ObligationRecord> = records
        .iter()
        .filter(|r| r.status == ObligationStatus::Authorized)
        .collect();
    if auth.is_empty() {
        return None;
    }
    auth.sort_by(|a, b| a.id.cmp(&b.id));
    let arr = JsonVal::Arr(auth.iter().map(|r| r.canonical_body_json()).collect());
    Some(domain_hash_hex(
        "mirage.obligations.v1",
        arr.to_compact_string().as_bytes(),
    ))
}

#[derive(Debug, Clone)]
pub struct ObligationCheckResult {
    pub id: String,
    pub title: String,
    pub kind: String,
    pub status: ObligationStatus,
    pub passed: bool,
    pub reason: Option<String>,
    pub detail: JsonVal,
}

impl ObligationCheckResult {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("id", JsonVal::Str(self.id.clone())),
            ("title", JsonVal::Str(self.title.clone())),
            ("kind", JsonVal::Str(self.kind.clone())),
            ("status", JsonVal::Str(self.status.as_str().to_string())),
            ("passed", JsonVal::Bool(self.passed)),
            (
                "reason",
                self.reason
                    .clone()
                    .map(JsonVal::Str)
                    .unwrap_or(JsonVal::Null),
            ),
            ("detail", self.detail.clone()),
        ])
    }
}

#[derive(Debug, Clone)]
pub struct ObligationReport {
    pub ok: bool,
    pub checked: usize,
    pub authorized_checked: usize,
    pub authorized_failed: usize,
    pub advisory_failed: usize,
    pub provisional_count: usize,
    pub provisional_ids: Vec<String>,
    pub superseded_skipped: usize,
    pub blocking_failures: Vec<ObligationCheckResult>,
    pub advisory_failures: Vec<ObligationCheckResult>,
    pub results: Vec<ObligationCheckResult>,
}

impl ObligationReport {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(self.ok)),
            ("checked", JsonVal::Int(self.checked as i64)),
            (
                "authorized_checked",
                JsonVal::Int(self.authorized_checked as i64),
            ),
            (
                "authorized_failed",
                JsonVal::Int(self.authorized_failed as i64),
            ),
            ("advisory_failed", JsonVal::Int(self.advisory_failed as i64)),
            (
                "provisional_count",
                JsonVal::Int(self.provisional_count as i64),
            ),
            (
                "provisional_ids",
                JsonVal::Arr(
                    self.provisional_ids
                        .iter()
                        .cloned()
                        .map(JsonVal::Str)
                        .collect(),
                ),
            ),
            (
                "superseded_skipped",
                JsonVal::Int(self.superseded_skipped as i64),
            ),
            (
                "blocking_failures",
                JsonVal::Arr(
                    self.blocking_failures
                        .iter()
                        .map(ObligationCheckResult::to_json)
                        .collect(),
                ),
            ),
            (
                "advisory_failures",
                JsonVal::Arr(
                    self.advisory_failures
                        .iter()
                        .map(ObligationCheckResult::to_json)
                        .collect(),
                ),
            ),
            (
                "results",
                JsonVal::Arr(
                    self.results
                        .iter()
                        .map(ObligationCheckResult::to_json)
                        .collect(),
                ),
            ),
        ])
    }
}

fn is_structural_error(code: Option<&str>) -> bool {
    matches!(code, Some(c) if c.starts_with("INV_UNKNOWN_BOX_")
        || c == "T011_ARITY"
        || c == "W014_DEPENDENCY"
        || c == "E002_JSON_DECODE")
}

fn eval_forbidden(
    traj: &Trajectory,
    assertion: &JsonVal,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> (bool, Option<String>, JsonVal) {
    let out = replay_trajectory(traj, false, slot_bricks, all_bricks, schema);
    let trace_json = JsonVal::Arr(out.trace.iter().map(TraceStep::to_json).collect());
    if let Some(hit) = find_violated_step(&out.trace, assertion) {
        let detail = JsonVal::obj(vec![
            (
                "matched_step_index",
                JsonVal::Int(hit.matched_step_index as i64),
            ),
            ("actual_body_preview", JsonVal::Str(hit.actual_body_preview)),
            ("violated_predicate", hit.violated_predicate),
            ("causal_trace", trace_json),
        ]);
        return (
            false,
            Some("FORBIDDEN_ASSERTION_TRIGGERED".to_string()),
            detail,
        );
    }
    if !out.ok && is_structural_error(out.invariant.as_deref()) {
        return (
            false,
            out.invariant,
            JsonVal::obj(vec![("causal_trace", trace_json)]),
        );
    }
    (true, None, JsonVal::obj(vec![("causal_trace", trace_json)]))
}

fn eval_capability(
    traj: &Trajectory,
    assertion: &JsonVal,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> (bool, Option<String>, JsonVal) {
    let out = replay_trajectory(traj, false, slot_bricks, all_bricks, schema);
    let trace_json = JsonVal::Arr(out.trace.iter().map(TraceStep::to_json).collect());
    if !out.ok {
        return (
            false,
            out.invariant
                .or_else(|| Some("CAPABILITY_EXEC_FAILED".to_string())),
            JsonVal::obj(vec![("causal_trace", trace_json)]),
        );
    }
    if find_violated_step(&out.trace, assertion).is_some() {
        return (true, None, JsonVal::obj(vec![("causal_trace", trace_json)]));
    }
    (
        false,
        Some("CAPABILITY_WITNESS_FAILED".to_string()),
        JsonVal::obj(vec![
            ("expected_assertion", assertion.clone()),
            ("causal_trace", trace_json),
        ]),
    )
}

fn eval_paired(
    primary: &Trajectory,
    control: &Trajectory,
    visible_paths: &[String],
    skip_prefix: usize,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> (bool, Option<String>, JsonVal) {
    let p_out = replay_trajectory(primary, false, slot_bricks, all_bricks, schema);
    let c_out = replay_trajectory(control, false, slot_bricks, all_bricks, schema);
    if !p_out.ok || !c_out.ok {
        let code = p_out
            .invariant
            .or(c_out.invariant)
            .unwrap_or_else(|| "PAIRED_EXEC_FAILED".to_string());
        return (
            false,
            Some(code),
            JsonVal::obj(vec![
                (
                    "primary_trace",
                    JsonVal::Arr(p_out.trace.iter().map(TraceStep::to_json).collect()),
                ),
                (
                    "control_trace",
                    JsonVal::Arr(c_out.trace.iter().map(TraceStep::to_json).collect()),
                ),
            ]),
        );
    }
    if skip_prefix > p_out.trace.len() {
        return (
            false,
            Some("W016_INVALID_SKIP_PREFIX".to_string()),
            JsonVal::obj(vec![]),
        );
    }
    let p_vis: Vec<JsonVal> = p_out.trace[skip_prefix..]
        .iter()
        .map(|s| project_visible(&s.output, visible_paths))
        .collect();
    let c_vis: Vec<JsonVal> = c_out
        .trace
        .iter()
        .map(|s| project_visible(&s.output, visible_paths))
        .collect();
    let passed = p_vis == c_vis;
    let first_diff = p_vis
        .iter()
        .zip(c_vis.iter())
        .position(|(a, b)| a != b)
        .or_else(|| (p_vis.len() != c_vis.len()).then_some(p_vis.len().min(c_vis.len())));
    let detail = JsonVal::obj(vec![
        ("primary_visible", JsonVal::Arr(p_vis)),
        ("control_visible", JsonVal::Arr(c_vis)),
        (
            "first_diff_index",
            first_diff
                .map(|i| JsonVal::Int(i as i64))
                .unwrap_or(JsonVal::Null),
        ),
    ]);
    let reason = (!passed).then_some("PAIRED_EQUIVALENCE_MISMATCH".to_string());
    (passed, reason, detail)
}

pub fn evaluate_one_obligation(
    record: &ObligationRecord,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> ObligationCheckResult {
    let (passed, reason, detail) = match &record.kind {
        ObligationKind::Forbidden {
            trajectory,
            forbidden_assertion,
        } => eval_forbidden(
            trajectory,
            forbidden_assertion,
            slot_bricks,
            all_bricks,
            schema,
        ),
        ObligationKind::Capability {
            trajectory,
            expected_assertion,
        } => eval_capability(
            trajectory,
            expected_assertion,
            slot_bricks,
            all_bricks,
            schema,
        ),
        ObligationKind::PairedEquivalence {
            primary,
            control,
            visible_paths,
            primary_skip_prefix,
        } => eval_paired(
            primary,
            control,
            visible_paths,
            *primary_skip_prefix,
            slot_bricks,
            all_bricks,
            schema,
        ),
    };
    ObligationCheckResult {
        id: record.id.clone(),
        title: record.title.clone(),
        kind: record.kind.kind_str().to_string(),
        status: record.status,
        passed,
        reason,
        detail,
    }
}

pub fn evaluate_obligations(
    records: &[ObligationRecord],
    slot_filter: Option<&str>,
    tag_filter: Option<&str>,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> ObligationReport {
    let mut checked = 0usize;
    let mut authorized_checked = 0usize;
    let mut superseded_skipped = 0usize;
    let mut provisional_ids = Vec::new();
    let mut blocking_failures = Vec::new();
    let mut advisory_failures = Vec::new();
    let mut results = Vec::new();
    for rec in records {
        if !rec.scope.matches_filter(slot_filter, tag_filter) {
            continue;
        }
        if rec.status == ObligationStatus::Superseded {
            superseded_skipped += 1;
            continue;
        }
        checked += 1;
        if rec.status.blocks_commit() {
            authorized_checked += 1;
        }
        if rec.status == ObligationStatus::Provisional {
            provisional_ids.push(rec.id.clone());
        }
        let res = evaluate_one_obligation(rec, slot_bricks, all_bricks, schema);
        if !res.passed {
            if res.status.blocks_commit() {
                blocking_failures.push(res.clone());
            } else {
                advisory_failures.push(res.clone());
            }
        }
        results.push(res);
    }
    ObligationReport {
        ok: blocking_failures.is_empty(),
        checked,
        authorized_checked,
        authorized_failed: blocking_failures.len(),
        advisory_failed: advisory_failures.len(),
        provisional_count: provisional_ids.len(),
        provisional_ids,
        superseded_skipped,
        blocking_failures,
        advisory_failures,
        results,
    }
}

pub fn review_provisional_obligations(
    records: &[ObligationRecord],
    slot_filter: Option<&str>,
    owner_locked: bool,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> JsonVal {
    let mut pending_ids = Vec::new();
    let mut items = Vec::new();
    for rec in records {
        if rec.status != ObligationStatus::Provisional {
            continue;
        }
        if !rec.scope.matches_filter(slot_filter, None) {
            continue;
        }
        let check = evaluate_one_obligation(rec, slot_bricks, all_bricks, schema);
        pending_ids.push(rec.id.clone());
        items.push(JsonVal::obj(vec![
            ("id", JsonVal::Str(rec.id.clone())),
            ("title", JsonVal::Str(rec.title.clone())),
            ("kind", JsonVal::Str(rec.kind.kind_str().to_string())),
            ("rationale", JsonVal::Str(rec.rationale.clone())),
            ("scope", rec.scope.to_json()),
            ("candidate_passed", JsonVal::Bool(check.passed)),
            (
                "reason",
                check.reason.map(JsonVal::Str).unwrap_or(JsonVal::Null),
            ),
            ("detail", check.detail),
        ]));
    }
    JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("owner_locked", JsonVal::Bool(owner_locked)),
        ("pending_count", JsonVal::Int(pending_ids.len() as i64)),
        (
            "pending_ids",
            JsonVal::Arr(pending_ids.into_iter().map(JsonVal::Str).collect()),
        ),
        ("items", JsonVal::Arr(items)),
    ])
}
