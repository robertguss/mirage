use crate::cas::WorldStore;
use crate::fuzz::resolve_json_path;
use crate::obligation::{ObligationKind, ObligationRecord, ObligationScope, ObligationStatus};
use crate::organism::OrgWalEntry;
use crate::trajectory::{
    StateBinding, Trajectory, TrajectoryStep, eval_stateful_step, parse_state_map, project_visible,
};
use mirage_core::bounds::{
    HISTORY_DIFF_DEPTH_MAX, HISTORY_DIFF_STATES_MAX, HISTORY_DIFF_WITNESSES_MAX,
};
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::domain_hash_hex;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::Schema;
use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::fs;
use std::path::Path;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DivergenceClass {
    LostCapability,
    GainedCapability,
    OutputChanged,
}

impl DivergenceClass {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::LostCapability => "lost_capability",
            Self::GainedCapability => "gained_capability",
            Self::OutputChanged => "output_changed",
        }
    }
}

#[derive(Debug, Clone)]
pub struct ExploreSpec {
    pub roots: Vec<BTreeMap<String, JsonVal>>,
    pub actions: Vec<TrajectoryStep>,
    pub visible_paths: Vec<String>,
    pub max_depth: usize,
    pub max_states: usize,
    pub max_witnesses: usize,
}

impl ExploreSpec {
    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W017_HISTORY_DIFF", msg);
        let roots = parse_roots(jv)?;
        let raw_actions = jv
            .get("actions")
            .and_then(JsonVal::as_arr)
            .filter(|a| !a.is_empty())
            .ok_or_else(|| err("Explore spec requires non-empty 'actions' array"))?;
        let mut actions = Vec::with_capacity(raw_actions.len());
        for act in raw_actions {
            actions.push(TrajectoryStep::from_json(act)?);
        }
        let visible_paths = match jv.get("visible_paths") {
            None | Some(JsonVal::Null) => Vec::new(),
            Some(v) => v
                .as_arr()
                .ok_or_else(|| err("'visible_paths' must be a string array"))?
                .iter()
                .map(|x| {
                    x.as_str()
                        .map(String::from)
                        .ok_or_else(|| err("'visible_paths' entries must be strings"))
                })
                .collect::<Result<Vec<_>, _>>()?,
        };
        let max_depth = clamp_opt_usize(jv, "max_depth", 4, HISTORY_DIFF_DEPTH_MAX);
        let max_states = clamp_opt_usize(jv, "max_states", 1_024, HISTORY_DIFF_STATES_MAX);
        let max_witnesses = clamp_opt_usize(jv, "max_witnesses", 5, HISTORY_DIFF_WITNESSES_MAX);
        Ok(Self {
            roots,
            actions,
            visible_paths,
            max_depth,
            max_states,
            max_witnesses,
        })
    }
}

fn clamp_opt_usize(jv: &JsonVal, key: &str, default: usize, hard_max: usize) -> usize {
    jv.get(key)
        .and_then(JsonVal::as_i64)
        .and_then(|n| usize::try_from(n).ok())
        .unwrap_or(default)
        .clamp(1, hard_max)
}

fn parse_roots(jv: &JsonVal) -> Result<Vec<BTreeMap<String, JsonVal>>, MirageError> {
    if let Some(arr) = jv.get("roots").and_then(JsonVal::as_arr) {
        if arr.is_empty() {
            return Err(MirageError::new(
                "W017_HISTORY_DIFF",
                "'roots' must be non-empty",
            ));
        }
        let mut out = Vec::with_capacity(arr.len());
        for item in arr {
            out.push(parse_state_map(Some(item))?);
        }
        return Ok(out);
    }
    if let Some(init) = jv.get("initial_state") {
        return Ok(vec![parse_state_map(Some(init))?]);
    }
    Ok(vec![BTreeMap::new()])
}

#[derive(Debug, Clone)]
pub struct HistoryWitness {
    pub root_state: BTreeMap<String, JsonVal>,
    pub steps: Vec<TrajectoryStep>,
    pub active_visible: JsonVal,
    pub candidate_visible: JsonVal,
    pub classification: DivergenceClass,
    pub suggested_obligation: ObligationRecord,
}

impl HistoryWitness {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("root_state", JsonVal::Obj(self.root_state.clone())),
            (
                "steps",
                JsonVal::Arr(self.steps.iter().map(TrajectoryStep::to_json).collect()),
            ),
            ("active_visible", self.active_visible.clone()),
            ("candidate_visible", self.candidate_visible.clone()),
            (
                "classification",
                JsonVal::Str(self.classification.as_str().to_string()),
            ),
            ("suggested_obligation", self.suggested_obligation.to_json()),
        ])
    }
}

#[derive(Debug, Clone)]
pub struct HistoryDiffReport {
    pub mode: String,
    pub equivalent: bool,
    pub states_explored: usize,
    pub transitions_checked: usize,
    pub max_depth_reached: usize,
    pub truncated: bool,
    pub witnesses: Vec<HistoryWitness>,
}

impl HistoryDiffReport {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("mode", JsonVal::Str(self.mode.clone())),
            ("equivalent", JsonVal::Bool(self.equivalent)),
            ("states_explored", JsonVal::Int(self.states_explored as i64)),
            (
                "transitions_checked",
                JsonVal::Int(self.transitions_checked as i64),
            ),
            (
                "max_depth_reached",
                JsonVal::Int(self.max_depth_reached as i64),
            ),
            ("truncated", JsonVal::Bool(self.truncated)),
            (
                "witnesses",
                JsonVal::Arr(self.witnesses.iter().map(HistoryWitness::to_json).collect()),
            ),
        ])
    }
}

#[derive(Debug, Clone)]
pub struct SlotOverride {
    pub slot_id: String,
    pub entry: CanonicalBrick,
    pub helpers: BTreeMap<String, CanonicalBrick>,
}

struct WorldEvalPair {
    active_schema: Schema,
    cand_schema: Schema,
    active_slots: BTreeMap<String, CanonicalBrick>,
    active_all: BTreeMap<String, CanonicalBrick>,
    cand_slots: BTreeMap<String, CanonicalBrick>,
    cand_all: BTreeMap<String, CanonicalBrick>,
}

fn apply_override(
    schema: &mut Schema,
    cand_schema: &Schema,
    slots: &mut BTreeMap<String, CanonicalBrick>,
    all: &mut BTreeMap<String, CanonicalBrick>,
    ov: SlotOverride,
) {
    *schema = cand_schema.clone();
    for (name, brick) in ov.helpers {
        all.insert(name, brick);
    }
    all.insert(ov.entry.name.clone(), ov.entry.clone());
    slots.insert(ov.slot_id, ov.entry);
}

fn load_eval_pair(store: &WorldStore) -> Result<WorldEvalPair, MirageError> {
    let m = store.load_manifest()?;
    let active_schema = store.load_schema(&m.schema_hash)?;
    let cand_schema = store.load_schema(m.effective_candidate_schema_hash())?;
    let active_all = store.load_bricks_map(&m.active_hashes)?;
    let cand_all = store.load_bricks_map(&m.candidate_hashes)?;
    let mut active_slots = BTreeMap::new();
    for (sid, h) in &m.active_hashes {
        active_slots.insert(sid.clone(), store.load_brick(h)?);
    }
    let mut cand_slots = BTreeMap::new();
    for (sid, h) in &m.candidate_hashes {
        cand_slots.insert(sid.clone(), store.load_brick(h)?);
    }
    Ok(WorldEvalPair {
        active_schema,
        cand_schema,
        active_slots,
        active_all,
        cand_slots,
        cand_all,
    })
}

fn is_accepted(out: &JsonVal) -> Option<bool> {
    if let Some(ok) = out.get("ok") {
        if let Some(acc) = ok.get("accepted").and_then(JsonVal::as_bool) {
            return Some(acc);
        }
        return Some(true);
    }
    if out.get("err").is_some() || out.get("code").is_some() {
        return Some(false);
    }
    if let Some(acc) = out.get("accepted").and_then(JsonVal::as_bool) {
        return Some(acc);
    }
    out.as_bool()
}

fn classify_divergence(active_out: &JsonVal, cand_out: &JsonVal) -> DivergenceClass {
    match (is_accepted(active_out), is_accepted(cand_out)) {
        (Some(true), Some(false)) => DivergenceClass::LostCapability,
        (Some(false), Some(true)) => DivergenceClass::GainedCapability,
        _ => DivergenceClass::OutputChanged,
    }
}

fn first_differing_path(
    active_out: &JsonVal,
    cand_out: &JsonVal,
    visible_paths: &[String],
) -> Option<(String, JsonVal, JsonVal)> {
    for path in visible_paths {
        let a = resolve_json_path(active_out, path).unwrap_or(JsonVal::Null);
        let c = resolve_json_path(cand_out, path).unwrap_or(JsonVal::Null);
        if a != c {
            return Some((path.clone(), a, c));
        }
    }
    for candidate in ["ok.accepted", "accepted", "ok"] {
        let a = resolve_json_path(active_out, candidate);
        let c = resolve_json_path(cand_out, candidate);
        if a != c {
            return Some((
                candidate.to_string(),
                a.unwrap_or(JsonVal::Null),
                c.unwrap_or(JsonVal::Null),
            ));
        }
    }
    None
}

fn build_step_assertion(path: Option<(String, JsonVal)>, fallback_out: &JsonVal) -> JsonVal {
    match path {
        Some((p, val)) => JsonVal::obj(vec![
            ("step", JsonVal::Int(-1)),
            (
                "json_path_eq",
                JsonVal::obj(vec![("path", JsonVal::Str(p)), ("value", val)]),
            ),
        ]),
        None => JsonVal::obj(vec![
            ("step", JsonVal::Int(-1)),
            (
                "output_contains",
                JsonVal::Str(fallback_out.to_compact_string()),
            ),
        ]),
    }
}

fn build_suggested_obligation(
    root_state: &BTreeMap<String, JsonVal>,
    steps: &[TrajectoryStep],
    active_out: &JsonVal,
    cand_out: &JsonVal,
    visible_paths: &[String],
    class: DivergenceClass,
) -> ObligationRecord {
    let trajectory = Trajectory {
        initial_state: root_state.clone(),
        steps: steps.to_vec(),
    };
    let diff = first_differing_path(active_out, cand_out, visible_paths);
    let kind = match class {
        DivergenceClass::GainedCapability => ObligationKind::Forbidden {
            trajectory,
            forbidden_assertion: build_step_assertion(diff.map(|(p, _, c)| (p, c)), cand_out),
        },
        DivergenceClass::LostCapability | DivergenceClass::OutputChanged => {
            ObligationKind::Capability {
                trajectory,
                expected_assertion: build_step_assertion(diff.map(|(p, a, _)| (p, a)), active_out),
            }
        }
    };
    let mut slots = BTreeSet::new();
    for s in steps {
        slots.insert(s.box_id.clone());
    }
    let payload = JsonVal::obj(vec![
        ("root", JsonVal::Obj(root_state.clone())),
        (
            "steps",
            JsonVal::Arr(steps.iter().map(TrajectoryStep::to_json).collect()),
        ),
        ("class", JsonVal::Str(class.as_str().to_string())),
    ]);
    let digest = domain_hash_hex(
        "mirage.history_diff.v1",
        payload.to_compact_string().as_bytes(),
    );
    ObligationRecord {
        id: format!("ob_diff_{}", &digest[..12]),
        title: format!(
            "Distinguishing history ({}, {} steps)",
            class.as_str(),
            steps.len()
        ),
        status: ObligationStatus::Provisional,
        rationale:
            "Escalated from active-vs-candidate distinguishing history; awaiting owner review"
                .to_string(),
        scope: ObligationScope {
            slots: slots.into_iter().collect(),
            tags: Vec::new(),
            note: "Auto-generated distinguishing witness".to_string(),
        },
        superseded_by: None,
        supersedes: Vec::new(),
        kind,
        created_ms: 0,
        updated_ms: 0,
    }
}

fn run_one_side(
    state: &mut BTreeMap<String, JsonVal>,
    step_idx: usize,
    step: &TrajectoryStep,
    slots: &BTreeMap<String, CanonicalBrick>,
    all: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> JsonVal {
    match eval_stateful_step(state, step_idx, step, false, slots, all, schema) {
        Ok(ts) => ts.output,
        Err((code, maybe_ts)) => maybe_ts
            .map(|ts| ts.output)
            .unwrap_or_else(|| MirageError::new(code, "Step execution failed").to_json()),
    }
}

struct SearchNode {
    root_idx: usize,
    active_state: BTreeMap<String, JsonVal>,
    cand_state: BTreeMap<String, JsonVal>,
    steps: Vec<TrajectoryStep>,
}

fn pair_key(a: &BTreeMap<String, JsonVal>, c: &BTreeMap<String, JsonVal>) -> String {
    format!(
        "{}|{}",
        JsonVal::Obj(a.clone()).to_compact_string(),
        JsonVal::Obj(c.clone()).to_compact_string()
    )
}

struct BfsState {
    queue: VecDeque<SearchNode>,
    seen: BTreeSet<String>,
    states_explored: usize,
    transitions_checked: usize,
    max_depth_reached: usize,
    truncated: bool,
    witnesses: Vec<HistoryWitness>,
}

fn expand_bfs_action(
    pair: &WorldEvalPair,
    spec: &ExploreSpec,
    node: &SearchNode,
    action: &TrajectoryStep,
    bfs: &mut BfsState,
) {
    let next_depth = node.steps.len() + 1;
    bfs.transitions_checked += 1;
    bfs.max_depth_reached = bfs.max_depth_reached.max(next_depth);
    let mut next_a = node.active_state.clone();
    let mut next_c = node.cand_state.clone();
    let out_a = run_one_side(
        &mut next_a,
        node.steps.len(),
        action,
        &pair.active_slots,
        &pair.active_all,
        &pair.active_schema,
    );
    let out_c = run_one_side(
        &mut next_c,
        node.steps.len(),
        action,
        &pair.cand_slots,
        &pair.cand_all,
        &pair.cand_schema,
    );
    let vis_a = project_visible(&out_a, &spec.visible_paths);
    let vis_c = project_visible(&out_c, &spec.visible_paths);
    let mut path = node.steps.clone();
    path.push(action.clone());
    if vis_a != vis_c {
        let class = classify_divergence(&out_a, &out_c);
        let ob = build_suggested_obligation(
            &spec.roots[node.root_idx],
            &path,
            &out_a,
            &out_c,
            &spec.visible_paths,
            class,
        );
        bfs.witnesses.push(HistoryWitness {
            root_state: spec.roots[node.root_idx].clone(),
            steps: path,
            active_visible: vis_a,
            candidate_visible: vis_c,
            classification: class,
            suggested_obligation: ob,
        });
        return;
    }
    let key = pair_key(&next_a, &next_c);
    if !bfs.seen.contains(&key) {
        if next_depth < spec.max_depth {
            bfs.seen.insert(key);
            bfs.queue.push_back(SearchNode {
                root_idx: node.root_idx,
                active_state: next_a,
                cand_state: next_c,
                steps: path,
            });
        } else {
            bfs.truncated = true;
        }
    }
}

pub fn diff_histories_explore(
    dir: &Path,
    spec: &ExploreSpec,
    slot_filter: Option<&str>,
) -> Result<HistoryDiffReport, MirageError> {
    diff_histories_explore_with_overrides(dir, spec, slot_filter, None, None)
}

pub fn diff_histories_explore_with_overrides(
    dir: &Path,
    spec: &ExploreSpec,
    slot_filter: Option<&str>,
    alt_a: Option<SlotOverride>,
    alt_b: Option<SlotOverride>,
) -> Result<HistoryDiffReport, MirageError> {
    let store = WorldStore::open(dir);
    let mut pair = load_eval_pair(&store)?;
    let has_override = alt_a.is_some() || alt_b.is_some();
    let cand_schema_copy = pair.cand_schema.clone();
    if let Some(ov_a) = alt_a {
        apply_override(
            &mut pair.active_schema,
            &cand_schema_copy,
            &mut pair.active_slots,
            &mut pair.active_all,
            ov_a,
        );
    }
    if let Some(ov_b) = alt_b {
        apply_override(
            &mut pair.cand_schema,
            &cand_schema_copy,
            &mut pair.cand_slots,
            &mut pair.cand_all,
            ov_b,
        );
    }
    run_explore_bfs(&pair, spec, slot_filter, has_override)
}

fn run_explore_bfs(
    pair: &WorldEvalPair,
    spec: &ExploreSpec,
    slot_filter: Option<&str>,
    has_override: bool,
) -> Result<HistoryDiffReport, MirageError> {
    let mut bfs = BfsState {
        queue: VecDeque::new(),
        seen: BTreeSet::new(),
        states_explored: 0,
        transitions_checked: 0,
        max_depth_reached: 0,
        truncated: false,
        witnesses: Vec::new(),
    };
    for (idx, root) in spec.roots.iter().enumerate() {
        if bfs.seen.insert(pair_key(root, root)) {
            bfs.queue.push_back(SearchNode {
                root_idx: idx,
                active_state: root.clone(),
                cand_state: root.clone(),
                steps: Vec::new(),
            });
        }
    }
    while let Some(node) = bfs.queue.pop_front() {
        if bfs.states_explored >= spec.max_states || bfs.witnesses.len() >= spec.max_witnesses {
            bfs.truncated = true;
            break;
        }
        bfs.states_explored += 1;
        for action in &spec.actions {
            if let Some(sf) = slot_filter
                && action.box_id != sf
            {
                continue;
            }
            expand_bfs_action(pair, spec, &node, action, &mut bfs);
            if bfs.witnesses.len() >= spec.max_witnesses {
                if !bfs.queue.is_empty() {
                    bfs.truncated = true;
                }
                break;
            }
        }
    }
    let mode = if has_override {
        "compare_candidates_bfs"
    } else {
        "explore_bfs"
    };
    Ok(HistoryDiffReport {
        mode: mode.to_string(),
        equivalent: bfs.witnesses.is_empty() && !bfs.truncated,
        states_explored: bfs.states_explored,
        transitions_checked: bfs.transitions_checked,
        max_depth_reached: bfs.max_depth_reached,
        truncated: bfs.truncated,
        witnesses: bfs.witnesses,
    })
}

fn load_wal_base_and_entries(
    store: &WorldStore,
) -> Result<(BTreeMap<String, JsonVal>, Vec<OrgWalEntry>), MirageError> {
    let base_path = store.dir().join("runtime_base_snapshot.json");
    let base = if base_path.exists() {
        let raw = fs::read_to_string(&base_path).map_err(|e| {
            MirageError::new(
                "W009_WAL",
                format!("Read runtime_base_snapshot failed: {e}"),
            )
        })?;
        parse_state_map(Some(&parse_json(&raw)?))?
    } else {
        BTreeMap::new()
    };
    let wal_path = store.dir().join("runtime_wal.jsonl");
    if !wal_path.exists() {
        return Ok((base, Vec::new()));
    }
    let raw = fs::read_to_string(&wal_path)
        .map_err(|e| MirageError::new("W009_WAL", format!("Read runtime_wal failed: {e}")))?;
    let mut entries = Vec::new();
    for line in raw.lines() {
        let t = line.trim();
        if !t.is_empty() {
            entries.push(OrgWalEntry::from_json(&parse_json(t)?)?);
        }
    }
    Ok((base, entries))
}

fn wal_entry_to_step(entry: &OrgWalEntry) -> TrajectoryStep {
    TrajectoryStep {
        box_id: entry.action.clone(),
        args: entry.args.clone(),
        state_key: entry.state_key.clone(),
        state_arg_index: None,
        state_inputs: entry
            .state_inputs
            .iter()
            .map(|si| StateBinding {
                index: si.index,
                key: si.key.clone(),
            })
            .collect(),
    }
}

pub fn diff_histories_wal(
    dir: &Path,
    slot_filter: Option<&str>,
    visible_paths: &[String],
) -> Result<HistoryDiffReport, MirageError> {
    let store = WorldStore::open(dir);
    let pair = load_eval_pair(&store)?;
    let (base, entries) = load_wal_base_and_entries(&store)?;
    let mut active_state = base.clone();
    let mut cand_state = base.clone();
    let mut steps = Vec::new();
    let mut witnesses = Vec::new();
    let mut transitions = 0usize;
    for entry in &entries {
        let step = wal_entry_to_step(entry);
        let out_a = run_one_side(
            &mut active_state,
            steps.len(),
            &step,
            &pair.active_slots,
            &pair.active_all,
            &pair.active_schema,
        );
        let out_c = run_one_side(
            &mut cand_state,
            steps.len(),
            &step,
            &pair.cand_slots,
            &pair.cand_all,
            &pair.cand_schema,
        );
        steps.push(step);
        transitions += 1;
        if let Some(sf) = slot_filter
            && entry.action != sf
        {
            continue;
        }
        let vis_a = project_visible(&out_a, visible_paths);
        let vis_c = project_visible(&out_c, visible_paths);
        if vis_a != vis_c && witnesses.len() < HISTORY_DIFF_WITNESSES_MAX {
            let class = classify_divergence(&out_a, &out_c);
            let ob =
                build_suggested_obligation(&base, &steps, &out_a, &out_c, visible_paths, class);
            witnesses.push(HistoryWitness {
                root_state: base.clone(),
                steps: steps.clone(),
                active_visible: vis_a,
                candidate_visible: vis_c,
                classification: class,
                suggested_obligation: ob,
            });
        }
    }
    Ok(HistoryDiffReport {
        mode: "stateful_wal".to_string(),
        equivalent: witnesses.is_empty(),
        states_explored: transitions.saturating_add(1),
        transitions_checked: transitions,
        max_depth_reached: steps.len(),
        truncated: false,
        witnesses,
    })
}
