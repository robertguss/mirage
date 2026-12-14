use crate::solver::{Z3Status, run_z3_smt2};
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use std::collections::{BTreeMap, BTreeSet};
use std::time::Instant;

#[derive(Debug, Clone)]
pub struct AmbiguityQuestion {
    pub inputs: BTreeMap<String, JsonVal>,
    pub output_a: i64,
    pub output_b: i64,
}

#[derive(Debug, Clone)]
pub struct LooseSpecProbeReport {
    pub realizable: bool,
    pub unambiguous: bool,
    pub conflicting_input: Option<BTreeMap<String, JsonVal>>,
    pub questions: Vec<AmbiguityQuestion>,
    pub elapsed_ms: i64,
}

impl LooseSpecProbeReport {
    pub fn to_json(&self) -> JsonVal {
        let qs: Vec<JsonVal> = self
            .questions
            .iter()
            .map(|q| {
                JsonVal::obj(vec![
                    ("inputs", JsonVal::Obj(q.inputs.clone())),
                    ("output_a", JsonVal::Int(q.output_a)),
                    ("output_b", JsonVal::Int(q.output_b)),
                ])
            })
            .collect();
        JsonVal::obj(vec![
            ("ok", JsonVal::Bool(self.realizable)),
            ("realizable", JsonVal::Bool(self.realizable)),
            ("unambiguous", JsonVal::Bool(self.unambiguous)),
            (
                "conflicting_input",
                self.conflicting_input
                    .clone()
                    .map(JsonVal::Obj)
                    .unwrap_or(JsonVal::Null),
            ),
            ("ambiguity_count", JsonVal::Int(qs.len() as i64)),
            ("questions", JsonVal::Arr(qs)),
            ("elapsed_ms", JsonVal::Int(self.elapsed_ms)),
        ])
    }
}

fn compile_expr_to_smt(
    node: &JsonVal,
    allowed_vars: &BTreeSet<String>,
) -> Result<String, MirageError> {
    if let Some(n) = node.as_i64() {
        return Ok(if n < 0 {
            format!("(- {})", -(n as i128))
        } else {
            n.to_string()
        });
    }
    if let Some(b) = node.as_bool() {
        return Ok(if b { "true" } else { "false" }.to_string());
    }
    if let Some(s) = node.as_str() {
        if !allowed_vars.contains(s) {
            return Err(MirageError::new(
                "LS004_UNKNOWN_VAR",
                format!("Undeclared identifier '{s}' in Loose-Spec expression"),
            ));
        }
        return Ok(format!("ls_{s}"));
    }
    let Some(obj) = node.as_obj() else {
        return Err(MirageError::new(
            "LS001_EXPR",
            "Unsupported Loose-Spec expression node",
        ));
    };
    let op = obj
        .get("op")
        .and_then(|v| v.as_str())
        .ok_or_else(|| MirageError::new("LS001_EXPR", "Expression object missing 'op'"))?;
    let args = obj
        .get("args")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| MirageError::new("LS001_EXPR", "Expression object missing 'args'"))?;
    let mut compiled = Vec::with_capacity(args.len());
    for a in args {
        compiled.push(compile_expr_to_smt(a, allowed_vars)?);
    }
    let smt_op = match op {
        "+" | "-" | "*" | "=" | "<" | "<=" | ">" | ">=" | "and" | "or" | "not" | "ite" => op,
        "/" => "div",
        "%" => "mod",
        "!=" => {
            if compiled.len() != 2 {
                return Err(MirageError::new("LS001_EXPR", "'!=' expects 2 args"));
            }
            return Ok(format!("(not (= {} {}))", compiled[0], compiled[1]));
        }
        _ => {
            return Err(MirageError::new(
                "LS001_EXPR",
                format!("Unknown Loose-Spec op '{op}'"),
            ));
        }
    };
    Ok(format!("({smt_op} {})", compiled.join(" ")))
}

fn build_spec_pred(
    spec: &JsonVal,
    out_sym: &str,
    allowed_vars: &BTreeSet<String>,
) -> Result<String, MirageError> {
    let rules = spec
        .get("rules")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| MirageError::new("LS002_RULES", "Loose-Spec JSON requires 'rules' array"))?;
    if rules.is_empty() {
        return Err(MirageError::new(
            "LS002_RULES",
            "Loose-Spec 'rules' cannot be empty",
        ));
    }
    let mut clauses = Vec::with_capacity(rules.len());
    for rule in rules {
        let cond = match rule.get("when") {
            Some(w) => compile_expr_to_smt(w, allowed_vars)?,
            None => "true".to_string(),
        };
        let outs = rule
            .get("allowed_outputs")
            .and_then(|v| v.as_arr())
            .ok_or_else(|| MirageError::new("LS002_RULES", "Rule missing 'allowed_outputs'"))?;
        if outs.is_empty() {
            return Err(MirageError::new(
                "LS002_RULES",
                "Rule 'allowed_outputs' cannot be empty",
            ));
        }
        let mut eqs = Vec::with_capacity(outs.len());
        for o in outs {
            let expr = compile_expr_to_smt(o, allowed_vars)?;
            eqs.push(format!("(= {out_sym} {expr})"));
        }
        let disj = if eqs.len() == 1 {
            eqs[0].clone()
        } else {
            format!("(or {})", eqs.join(" "))
        };
        clauses.push(format!("(=> {cond} {disj})"));
    }
    Ok(if clauses.len() == 1 {
        clauses[0].clone()
    } else {
        format!("(and {})", clauses.join(" "))
    })
}

fn is_valid_ident(name: &str) -> bool {
    !name.is_empty()
        && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
        && !name.as_bytes()[0].is_ascii_digit()
}

fn build_header(spec: &JsonVal) -> Result<(String, BTreeSet<String>), MirageError> {
    let inputs = spec.get("inputs").and_then(|v| v.as_arr()).ok_or_else(|| {
        MirageError::new("LS003_INPUTS", "Loose-Spec JSON requires 'inputs' array")
    })?;
    let mut script = String::new();
    let mut allowed = BTreeSet::new();
    for inp in inputs {
        let name = inp
            .get("name")
            .and_then(|v| v.as_str())
            .ok_or_else(|| MirageError::new("LS003_INPUTS", "Input missing 'name'"))?;
        if !is_valid_ident(name) {
            return Err(MirageError::new(
                "LS003_INPUTS",
                format!("Invalid input identifier '{name}'"),
            ));
        }
        let ty = inp
            .get("ty")
            .and_then(|v| v.as_str())
            .ok_or_else(|| MirageError::new("LS003_INPUTS", "Input missing 'ty'"))?;
        let smt_ty = match ty {
            "Int" => "Int",
            "Bool" => "Bool",
            _ => {
                return Err(MirageError::new(
                    "LS003_INPUTS",
                    format!("Unsupported input ty '{ty}'"),
                ));
            }
        };
        allowed.insert(name.to_string());
        script.push_str(&format!("(declare-const ls_{name} {smt_ty})\n"));
    }
    if let Some(pres) = spec.get("preconditions").and_then(|v| v.as_arr()) {
        for p in pres {
            let expr = compile_expr_to_smt(p, &allowed)?;
            script.push_str(&format!("(assert {expr})\n"));
        }
    }
    Ok((script, allowed))
}

fn collect_input_map(
    spec: &JsonVal,
    label: &str,
) -> Result<(Vec<JsonVal>, BTreeMap<String, String>), MirageError> {
    let arr = spec
        .get("inputs")
        .and_then(JsonVal::as_arr)
        .ok_or_else(|| MirageError::new("LS003_INPUTS", format!("{label} missing 'inputs'")))?;
    let mut items = Vec::with_capacity(arr.len());
    let mut map = BTreeMap::new();
    for item in arr {
        let name = item
            .get("name")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| MirageError::new("LS003_INPUTS", "Input missing 'name'"))?;
        let ty = item
            .get("ty")
            .and_then(JsonVal::as_str)
            .ok_or_else(|| MirageError::new("LS003_INPUTS", "Input missing 'ty'"))?;
        if let Some(prev) = map.get(name) {
            if prev != ty {
                return Err(MirageError::new(
                    "LS003_INPUTS",
                    format!("Conflicting types for input '{name}': '{prev}' vs '{ty}'"),
                ));
            }
            continue;
        }
        map.insert(name.to_string(), ty.to_string());
        items.push(item.clone());
    }
    Ok((items, map))
}

fn merge_input_decls(spec_a: &JsonVal, spec_b: &JsonVal) -> Result<Vec<JsonVal>, MirageError> {
    let (items_a, map_a) = collect_input_map(spec_a, "spec_a")?;
    let (items_b, map_b) = collect_input_map(spec_b, "spec_b")?;
    for (name, ty_b) in &map_b {
        if let Some(ty_a) = map_a.get(name)
            && ty_a != ty_b
        {
            return Err(MirageError::new(
                "LS003_INPUTS",
                format!("Conflicting types for input '{name}': '{ty_a}' vs '{ty_b}'"),
            ));
        }
    }
    let only_a: Vec<String> = map_a
        .keys()
        .filter(|k| !map_b.contains_key(*k))
        .cloned()
        .collect();
    let only_b: Vec<String> = map_b
        .keys()
        .filter(|k| !map_a.contains_key(*k))
        .cloned()
        .collect();
    if !only_a.is_empty() && !only_b.is_empty() {
        return Err(MirageError::new(
            "LS005_VOCAB_MISMATCH",
            format!(
                "Divergent Loose-Spec input vocabularies cannot be unioned (only_in_a: [{}], only_in_b: [{}]); align both specs to a shared --signature",
                only_a.join(", "),
                only_b.join(", ")
            ),
        ));
    }
    let mut merged = items_a;
    for item in items_b {
        if let Some(name) = item.get("name").and_then(JsonVal::as_str)
            && !map_a.contains_key(name)
        {
            merged.push(item);
        }
    }
    Ok(merged)
}

fn merge_preconditions(spec_a: &JsonVal, spec_b: &JsonVal) -> Vec<JsonVal> {
    let mut out = Vec::new();
    for spec in [spec_a, spec_b] {
        if let Some(arr) = spec.get("preconditions").and_then(JsonVal::as_arr) {
            for p in arr {
                if !out.contains(p) {
                    out.push(p.clone());
                }
            }
        }
    }
    out
}

pub fn apply_signature(spec: &JsonVal, signature: &JsonVal) -> Result<JsonVal, MirageError> {
    let (mut merged_inputs, sig_map) = collect_input_map(signature, "signature")?;
    let (spec_items, spec_map) = collect_input_map(spec, "spec")?;
    let mut shared = 0usize;
    for (name, ty_spec) in &spec_map {
        if let Some(ty_sig) = sig_map.get(name) {
            if ty_sig != ty_spec {
                return Err(MirageError::new(
                    "LS005_VOCAB_MISMATCH",
                    format!(
                        "Input '{name}' conflicts with signature type '{ty_sig}' (got '{ty_spec}')"
                    ),
                ));
            }
            shared += 1;
        }
    }
    if !sig_map.is_empty() && !spec_map.is_empty() && shared == 0 {
        return Err(MirageError::new(
            "LS005_VOCAB_MISMATCH",
            "Loose-Spec shares zero declared inputs with the provided --signature",
        ));
    }
    for item in spec_items {
        if let Some(name) = item.get("name").and_then(JsonVal::as_str)
            && !sig_map.contains_key(name)
        {
            merged_inputs.push(item);
        }
    }
    let rules = spec
        .get("rules")
        .cloned()
        .ok_or_else(|| MirageError::new("LS002_RULES", "Loose-Spec JSON requires 'rules' array"))?;
    Ok(JsonVal::obj(vec![
        ("inputs", JsonVal::Arr(merged_inputs)),
        (
            "preconditions",
            JsonVal::Arr(merge_preconditions(signature, spec)),
        ),
        ("rules", rules),
    ]))
}

pub fn merge_loose_specs(spec_a: &JsonVal, spec_b: &JsonVal) -> Result<JsonVal, MirageError> {
    let inputs = JsonVal::Arr(merge_input_decls(spec_a, spec_b)?);
    let preconditions = JsonVal::Arr(merge_preconditions(spec_a, spec_b));
    let mut rules = Vec::new();
    let ra = spec_a
        .get("rules")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| MirageError::new("LS002_RULES", "spec_a missing 'rules'"))?;
    let rb = spec_b
        .get("rules")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| MirageError::new("LS002_RULES", "spec_b missing 'rules'"))?;
    for a in ra {
        for b in rb {
            let wa = a.get("when").cloned().unwrap_or(JsonVal::Bool(true));
            let wb = b.get("when").cloned().unwrap_or(JsonVal::Bool(true));
            let combined_when = JsonVal::obj(vec![
                ("op", JsonVal::Str("and".to_string())),
                ("args", JsonVal::Arr(vec![wa, wb])),
            ]);
            let mut merged_outs = Vec::new();
            for src in [a, b] {
                if let Some(arr) = src.get("allowed_outputs").and_then(|v| v.as_arr()) {
                    for o in arr {
                        if !merged_outs.contains(o) {
                            merged_outs.push(o.clone());
                        }
                    }
                }
            }
            rules.push(JsonVal::obj(vec![
                ("when", combined_when),
                ("allowed_outputs", JsonVal::Arr(merged_outs)),
            ]));
        }
    }
    Ok(JsonVal::obj(vec![
        ("inputs", inputs),
        ("preconditions", preconditions),
        ("rules", JsonVal::Arr(rules)),
    ]))
}

fn probe_model(query: &str) -> Result<Option<BTreeMap<String, JsonVal>>, MirageError> {
    let response = run_z3_smt2(&format!("{query}(check-sat)\n(get-model)\n"), None)?;
    match response.status {
        Z3Status::Sat => Ok(Some(response.model)),
        Z3Status::Unsat => Ok(None),
        Z3Status::Unknown => Err(MirageError::new(
            "Z009_SOLVER_TIMEOUT",
            "Z3 could not decide the Loose-Spec query",
        )),
    }
}

fn model_inputs(
    names: &BTreeSet<String>,
    model: &BTreeMap<String, JsonVal>,
) -> Result<BTreeMap<String, JsonVal>, MirageError> {
    let mut inputs = BTreeMap::new();
    for name in names {
        let value = model.get(&format!("ls_{name}")).ok_or_else(|| {
            MirageError::new(
                "Z000_Z3_MODEL",
                format!("Missing or unrepresentable input '{name}'"),
            )
        })?;
        inputs.insert(name.clone(), value.clone());
    }
    Ok(inputs)
}

fn input_exclusion(inputs: &BTreeMap<String, JsonVal>) -> String {
    assert!(!inputs.is_empty());
    let terms: Vec<_> = inputs
        .iter()
        .map(|(name, value)| {
            let literal = match value {
                JsonVal::Int(n) if *n < 0 => format!("(- {})", -(*n as i128)),
                JsonVal::Int(_) | JsonVal::Bool(_) => value.to_compact_string(),
                _ => unreachable!(),
            };
            format!("(not (= ls_{name} {literal}))")
        })
        .collect();
    format!("(assert (or {}))\n", terms.join(" "))
}

pub fn probe_loose_spec(
    spec: &JsonVal,
    max_questions: usize,
) -> Result<LooseSpecProbeReport, MirageError> {
    if !(1..=16).contains(&max_questions) {
        return Err(MirageError::new(
            "LS003_INPUTS",
            "Expected 1 to 16 questions",
        ));
    }
    let t0 = Instant::now();
    let (header, names) = build_header(spec)?;
    let pred_o1 = build_spec_pred(spec, "mirage_o1", &names)?;
    let no_output = format!("{header}(assert (not (exists ((mirage_o1 Int)) {pred_o1})))\n");
    let empty = probe_model(&header)?.is_none();
    let conflicting_input = if empty {
        None
    } else {
        probe_model(&no_output)?
            .map(|model| model_inputs(&names, &model))
            .transpose()?
    };
    if empty || conflicting_input.is_some() {
        return Ok(LooseSpecProbeReport {
            realizable: false,
            unambiguous: false,
            conflicting_input,
            questions: Vec::new(),
            elapsed_ms: t0.elapsed().as_millis() as i64,
        });
    }
    let pred_o2 = build_spec_pred(spec, "mirage_o2", &names)?;
    let mut script = format!(
        "{header}(declare-const mirage_o1 Int)\n(declare-const mirage_o2 Int)\n(assert {pred_o1})\n(assert {pred_o2})\n(assert (not (= mirage_o1 mirage_o2)))\n"
    );
    let mut questions = Vec::new();
    for _ in 0..max_questions {
        let Some(model) = probe_model(&script)? else {
            break;
        };
        let inputs = model_inputs(&names, &model)?;
        let output = |name: &str| {
            model.get(name).and_then(JsonVal::as_i64).ok_or_else(|| {
                MirageError::new(
                    "Z000_Z3_MODEL",
                    format!("Missing or unrepresentable output '{name}'"),
                )
            })
        };
        if !inputs.is_empty() {
            script.push_str(&input_exclusion(&inputs));
        }
        questions.push(AmbiguityQuestion {
            inputs,
            output_a: output("mirage_o1")?,
            output_b: output("mirage_o2")?,
        });
        if names.is_empty() {
            break;
        }
    }
    Ok(LooseSpecProbeReport {
        realizable: true,
        unambiguous: questions.is_empty(),
        conflicting_input: None,
        questions,
        elapsed_ms: t0.elapsed().as_millis() as i64,
    })
}
