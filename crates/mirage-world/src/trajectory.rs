use crate::eval::{Value, eval_brick_ensures, eval_brick_requires, eval_brick_with_checked_calls};
use crate::fuzz::{TraceRunOutcome, TraceStep, resolve_json_path};
use crate::organism::extract_state_update;
use mirage_core::bounds::{PARAMS_MAX, TRAJECTORY_STEPS_MAX};
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_ir::ir::CanonicalBrick;
use mirage_ir::types::Schema;
use std::collections::BTreeMap;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StateBinding {
    pub index: usize,
    pub key: String,
}

impl StateBinding {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("index", JsonVal::Int(self.index as i64)),
            ("key", JsonVal::Str(self.key.clone())),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W015_TRAJECTORY", msg);
        let index = jv
            .get("index")
            .and_then(JsonVal::as_i64)
            .and_then(|n| usize::try_from(n).ok())
            .ok_or_else(|| err("State binding requires non-negative integer 'index'"))?;
        let key = jv
            .get("key")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("State binding requires non-empty string 'key'"))?
            .to_string();
        Ok(Self { index, key })
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TrajectoryStep {
    pub box_id: String,
    pub args: Vec<JsonVal>,
    pub state_key: Option<String>,
    pub state_arg_index: Option<usize>,
    pub state_inputs: Vec<StateBinding>,
}

impl TrajectoryStep {
    pub fn has_state_binding(&self) -> bool {
        self.state_key.is_some() || self.state_arg_index.is_some() || !self.state_inputs.is_empty()
    }

    pub fn to_json(&self) -> JsonVal {
        let mut fields = vec![
            ("box", JsonVal::Str(self.box_id.clone())),
            ("args", JsonVal::Arr(self.args.clone())),
        ];
        if let Some(key) = &self.state_key {
            fields.push(("state_key", JsonVal::Str(key.clone())));
        }
        if let Some(idx) = self.state_arg_index {
            fields.push(("state_arg_index", JsonVal::Int(idx as i64)));
        }
        if !self.state_inputs.is_empty() {
            fields.push((
                "state_inputs",
                JsonVal::Arr(
                    self.state_inputs
                        .iter()
                        .map(StateBinding::to_json)
                        .collect(),
                ),
            ));
        }
        JsonVal::obj(fields)
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let err = |msg| MirageError::new("W015_TRAJECTORY", msg);
        let box_id = jv
            .get("box")
            .and_then(JsonVal::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("Trajectory step requires non-empty 'box'"))?
            .to_string();
        let args = match jv.get("args") {
            Some(v) => v
                .as_arr()
                .ok_or_else(|| err("Trajectory step 'args' must be an array"))?
                .to_vec(),
            None => Vec::new(),
        };
        let state_key = parse_opt_str(jv, "state_key")?;
        let state_arg_index = parse_opt_usize(jv, "state_arg_index")?;
        let state_inputs = parse_bindings(jv)?;
        Ok(Self {
            box_id,
            args,
            state_key,
            state_arg_index,
            state_inputs,
        })
    }
}

fn parse_opt_str(jv: &JsonVal, key: &str) -> Result<Option<String>, MirageError> {
    match jv.get(key) {
        None | Some(JsonVal::Null) => Ok(None),
        Some(v) => v
            .as_str()
            .filter(|s| !s.is_empty())
            .map(|s| Some(s.to_string()))
            .ok_or_else(|| MirageError::new("W015_TRAJECTORY", format!("Invalid '{key}'"))),
    }
}

fn parse_opt_usize(jv: &JsonVal, key: &str) -> Result<Option<usize>, MirageError> {
    match jv.get(key) {
        None | Some(JsonVal::Null) => Ok(None),
        Some(v) => v
            .as_i64()
            .and_then(|n| usize::try_from(n).ok())
            .map(Some)
            .ok_or_else(|| MirageError::new("W015_TRAJECTORY", format!("Invalid '{key}'"))),
    }
}

fn parse_bindings(jv: &JsonVal) -> Result<Vec<StateBinding>, MirageError> {
    let Some(raw) = jv.get("state_inputs") else {
        return Ok(Vec::new());
    };
    let arr = raw
        .as_arr()
        .ok_or_else(|| MirageError::new("W015_TRAJECTORY", "Invalid 'state_inputs' array"))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        out.push(StateBinding::from_json(item)?);
    }
    Ok(out)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Trajectory {
    pub initial_state: BTreeMap<String, JsonVal>,
    pub steps: Vec<TrajectoryStep>,
}

impl Trajectory {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("initial_state", JsonVal::Obj(self.initial_state.clone())),
            (
                "steps",
                JsonVal::Arr(self.steps.iter().map(TrajectoryStep::to_json).collect()),
            ),
        ])
    }

    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let initial_state = parse_state_map(jv.get("initial_state"))?;
        let raw_steps = jv
            .get("steps")
            .or_else(|| jv.get("events"))
            .and_then(JsonVal::as_arr)
            .ok_or_else(|| {
                MirageError::new("W015_TRAJECTORY", "Trajectory requires 'steps' array")
            })?;
        Self::from_parts(initial_state, raw_steps)
    }

    pub fn from_scar_parts(
        initial_state: Option<&JsonVal>,
        events: &[JsonVal],
    ) -> Result<Self, MirageError> {
        let state = parse_state_map(initial_state)?;
        Self::from_parts(state, events)
    }

    fn from_parts(
        initial_state: BTreeMap<String, JsonVal>,
        raw_steps: &[JsonVal],
    ) -> Result<Self, MirageError> {
        if raw_steps.len() > TRAJECTORY_STEPS_MAX {
            return Err(MirageError::new(
                "W015_TRAJECTORY",
                format!("Trajectory exceeds TRAJECTORY_STEPS_MAX ({TRAJECTORY_STEPS_MAX})"),
            ));
        }
        let mut steps = Vec::with_capacity(raw_steps.len());
        for ev in raw_steps {
            steps.push(TrajectoryStep::from_json(ev)?);
        }
        Ok(Self {
            initial_state,
            steps,
        })
    }
}

pub fn parse_state_map(jv: Option<&JsonVal>) -> Result<BTreeMap<String, JsonVal>, MirageError> {
    match jv {
        None | Some(JsonVal::Null) => Ok(BTreeMap::new()),
        Some(v) => v
            .as_obj()
            .cloned()
            .ok_or_else(|| MirageError::new("W015_TRAJECTORY", "initial_state must be an object")),
    }
}

pub fn scar_needs_stateful_replay(initial_state: Option<&JsonVal>, events: &[JsonVal]) -> bool {
    if matches!(initial_state, Some(v) if *v != JsonVal::Null) {
        return true;
    }
    events.iter().any(|ev| {
        ev.get("state_key").is_some()
            || ev.get("state_arg_index").is_some()
            || ev.get("state_inputs").is_some()
    })
}

#[derive(Debug, Clone)]
pub struct TrajectoryOutcome {
    pub ok: bool,
    pub invariant: Option<String>,
    pub trace: Vec<TraceStep>,
    pub final_state: BTreeMap<String, JsonVal>,
}

impl TrajectoryOutcome {
    pub fn into_trace_run(self) -> TraceRunOutcome {
        TraceRunOutcome {
            ok: self.ok,
            invariant: self.invariant,
            causal_trace: self.trace,
        }
    }
}

pub fn resolve_step_args(
    state: &BTreeMap<String, JsonVal>,
    step: &TrajectoryStep,
    expected_params: usize,
) -> Result<Vec<JsonVal>, String> {
    let mut bindings = step.state_inputs.clone();
    if let Some(index) = step.state_arg_index {
        let key = step
            .state_key
            .clone()
            .ok_or_else(|| "W014_DEPENDENCY".to_string())?;
        bindings.push(StateBinding { index, key });
    }
    if bindings.len() > PARAMS_MAX {
        return Err("W014_DEPENDENCY".to_string());
    }
    if bindings.is_empty() {
        return Ok(step.args.clone());
    }
    bindings.sort_by_key(|b| b.index);
    let mut args = step.args.clone();
    let insert_mode = if args.len() + bindings.len() == expected_params {
        true
    } else if args.len() == expected_params {
        false
    } else {
        return Err("T011_ARITY".to_string());
    };
    let mut prior = None;
    for binding in &bindings {
        if prior == Some(binding.index) || binding.key.is_empty() {
            return Err("W014_DEPENDENCY".to_string());
        }
        let val = state
            .get(&binding.key)
            .ok_or_else(|| "W014_DEPENDENCY".to_string())?;
        if insert_mode {
            if binding.index > args.len() {
                return Err("W014_DEPENDENCY".to_string());
            }
            args.insert(binding.index, val.clone());
        } else {
            let slot = args
                .get_mut(binding.index)
                .ok_or_else(|| "W014_DEPENDENCY".to_string())?;
            *slot = val.clone();
        }
        prior = Some(binding.index);
    }
    Ok(args)
}

fn decode_args(
    raw_args: &[JsonVal],
    brick: &CanonicalBrick,
    schema: &Schema,
) -> Result<Vec<Value>, String> {
    if raw_args.len() != brick.param_types.len() {
        return Err("T011_ARITY".to_string());
    }
    let mut vals = Vec::with_capacity(brick.param_types.len());
    for (jv, ty) in raw_args.iter().zip(brick.param_types.iter()) {
        vals.push(Value::from_json(jv, ty, schema).map_err(|e| e.code)?);
    }
    Ok(vals)
}

pub fn eval_stateful_step(
    state: &mut BTreeMap<String, JsonVal>,
    step_idx: usize,
    step: &TrajectoryStep,
    check_inv: bool,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> Result<TraceStep, (String, Option<TraceStep>)> {
    let Some(brick) = slot_bricks.get(&step.box_id) else {
        return Err((format!("INV_UNKNOWN_BOX_{}", step.box_id), None));
    };
    let raw_args =
        resolve_step_args(state, step, brick.param_types.len()).map_err(|c| (c, None))?;
    let vals = decode_args(&raw_args, brick, schema).map_err(|c| (c, None))?;
    let req_ok = eval_brick_requires(brick, &vals, all_bricks).map_err(|e| (e.code, None))?;
    if !req_ok {
        let err = MirageError::new("E010_REQUIRES_FAILED", "Precondition failed");
        let ts = TraceStep {
            step: step_idx,
            box_id: step.box_id.clone(),
            input: JsonVal::Arr(raw_args),
            output: err.to_json(),
        };
        return Err((err.code, Some(ts)));
    }
    let out_val = match eval_brick_with_checked_calls(brick, vals.clone(), all_bricks) {
        Ok((val, _)) => val,
        Err(e) => {
            let ts = TraceStep {
                step: step_idx,
                box_id: step.box_id.clone(),
                input: JsonVal::Arr(raw_args),
                output: e.to_json(),
            };
            return Err((e.code, Some(ts)));
        }
    };
    let out_json = out_val.to_json();
    let ts = TraceStep {
        step: step_idx,
        box_id: step.box_id.clone(),
        input: JsonVal::Arr(raw_args),
        output: out_json.clone(),
    };
    if check_inv {
        match eval_brick_ensures(brick, &vals, &out_val, all_bricks) {
            Ok(true) => {}
            Ok(false) => return Err((format!("INV_ENSURES_{}", step.box_id), Some(ts))),
            Err(e) => return Err((e.code, Some(ts))),
        }
    }
    if let Some(key) = &step.state_key
        && let Some(next_state) = extract_state_update(&out_json)
    {
        state.insert(key.clone(), next_state.clone());
    }
    Ok(ts)
}

pub fn replay_trajectory(
    trajectory: &Trajectory,
    check_inv: bool,
    slot_bricks: &BTreeMap<String, CanonicalBrick>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    schema: &Schema,
) -> TrajectoryOutcome {
    let mut state = trajectory.initial_state.clone();
    let mut trace = Vec::with_capacity(trajectory.steps.len());
    for (idx, step) in trajectory.steps.iter().enumerate() {
        match eval_stateful_step(
            &mut state,
            idx,
            step,
            check_inv,
            slot_bricks,
            all_bricks,
            schema,
        ) {
            Ok(ts) => trace.push(ts),
            Err((code, maybe_ts)) => {
                if let Some(ts) = maybe_ts {
                    trace.push(ts);
                }
                return TrajectoryOutcome {
                    ok: false,
                    invariant: Some(code),
                    trace,
                    final_state: state,
                };
            }
        }
    }
    TrajectoryOutcome {
        ok: true,
        invariant: None,
        trace,
        final_state: state,
    }
}

pub fn project_visible(output: &JsonVal, paths: &[String]) -> JsonVal {
    if paths.is_empty() {
        return output.clone();
    }
    let mut obj = BTreeMap::new();
    for path in paths {
        let val = resolve_json_path(output, path).unwrap_or(JsonVal::Null);
        obj.insert(path.clone(), val);
    }
    JsonVal::Obj(obj)
}
