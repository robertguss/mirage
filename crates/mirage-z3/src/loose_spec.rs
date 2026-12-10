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
            ("ambiguity_count", JsonVal::Int(qs.len() as i64)),
            ("questions", JsonVal::Arr(qs)),
            ("elapsed_ms", JsonVal::Int(self.elapsed_ms)),
        ])
    }
}

fn compile_expr_to_smt(node: &JsonVal, allowed_vars: &BTreeSet<String>) -> Result<String, MirageError> {
    if let Some(n) = node.as_i64() {
        return Ok(if n < 0 { format!("(- {})", -(n as i128)) } else { n.to_string() });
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
        return Err(MirageError::new("LS001_EXPR", "Unsupported Loose-Spec expression node"));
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
        _ => return Err(MirageError::new("LS001_EXPR", format!("Unknown Loose-Spec op '{op}'"))),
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
        return Err(MirageError::new("LS002_RULES", "Loose-Spec 'rules' cannot be empty"));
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
            return Err(MirageError::new("LS002_RULES", "Rule 'allowed_outputs' cannot be empty"));
        }
        let mut eqs = Vec::with_capacity(outs.len());
        for o in outs {
            let expr = compile_expr_to_smt(o, allowed_vars)?;
            eqs.push(format!("(= {out_sym} {expr})"));
        }
        let disj = if eqs.len() == 1 { eqs[0].clone() } else { format!("(or {})", eqs.join(" ")) };
        clauses.push(format!("(=> {cond} {disj})"));
    }
    Ok(if clauses.len() == 1 { clauses[0].clone() } else { format!("(and {})", clauses.join(" ")) })
}

fn is_valid_ident(name: &str) -> bool {
    !name.is_empty()
        && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
        && !name.as_bytes()[0].is_ascii_digit()
}

fn build_header(spec: &JsonVal) -> Result<(String, Vec<(String, String)>, BTreeSet<String>), MirageError> {
    let inputs = spec
        .get("inputs")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| MirageError::new("LS003_INPUTS", "Loose-Spec JSON requires 'inputs' array"))?;
    let mut script = String::new();
    let mut vars = Vec::new();
    let mut allowed = BTreeSet::new();
    for inp in inputs {
        let name = inp
            .get("name")
            .and_then(|v| v.as_str())
            .ok_or_else(|| MirageError::new("LS003_INPUTS", "Input missing 'name'"))?;
        if !is_valid_ident(name) {
            return Err(MirageError::new("LS003_INPUTS", format!("Invalid input identifier '{name}'")));
        }
        let ty = inp
            .get("ty")
            .and_then(|v| v.as_str())
            .ok_or_else(|| MirageError::new("LS003_INPUTS", "Input missing 'ty'"))?;
        let smt_ty = match ty {
            "Int" => "Int",
            "Bool" => "Bool",
            _ => return Err(MirageError::new("LS003_INPUTS", format!("Unsupported input ty '{ty}'"))),
        };
        allowed.insert(name.to_string());
        script.push_str(&format!("(declare-const ls_{name} {smt_ty})\n"));
        vars.push((name.to_string(), smt_ty.to_string()));
    }
    if let Some(pres) = spec.get("preconditions").and_then(|v| v.as_arr()) {
        for p in pres {
            let expr = compile_expr_to_smt(p, &allowed)?;
            script.push_str(&format!("(assert {expr})\n"));
        }
    }
    Ok((script, vars, allowed))
}

pub fn merge_loose_specs(spec_a: &JsonVal, spec_b: &JsonVal) -> Result<JsonVal, MirageError> {
    let inputs = spec_a
        .get("inputs")
        .ok_or_else(|| MirageError::new("LS003_INPUTS", "spec_a missing 'inputs'"))?
        .clone();
    let preconditions = spec_a.get("preconditions").cloned().unwrap_or(JsonVal::Arr(Vec::new()));
    let mut rules = Vec::new();
    let ra = spec_a.get("rules").and_then(|v| v.as_arr()).ok_or_else(|| MirageError::new("LS002_RULES", "spec_a missing 'rules'"))?;
    let rb = spec_b.get("rules").and_then(|v| v.as_arr()).ok_or_else(|| MirageError::new("LS002_RULES", "spec_b missing 'rules'"))?;
    for a in ra {
        for b in rb {
            let wa = a.get("when").cloned().unwrap_or(JsonVal::Bool(true));
            let wb = b.get("when").cloned().unwrap_or(JsonVal::Bool(true));
            let combined_when = JsonVal::obj(vec![("op", JsonVal::Str("and".to_string())), ("args", JsonVal::Arr(vec![wa, wb]))]);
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
            rules.push(JsonVal::obj(vec![("when", combined_when), ("allowed_outputs", JsonVal::Arr(merged_outs))]));
        }
    }
    Ok(JsonVal::obj(vec![
        ("inputs", inputs),
        ("preconditions", preconditions),
        ("rules", JsonVal::Arr(rules)),
    ]))
}

pub fn probe_loose_spec(spec: &JsonVal, max_questions: usize) -> Result<LooseSpecProbeReport, MirageError> {
    assert!(max_questions >= 1 && max_questions <= 16);
    let t0 = Instant::now();
    let (header, vars, allowed) = build_header(spec)?;
    let pred_o1 = build_spec_pred(spec, "mirage_o1", &allowed)?;
    let pred_o2 = build_spec_pred(spec, "mirage_o2", &allowed)?;
    let real_script = format!("{header}(declare-const mirage_o1 Int)\n(assert {pred_o1})\n(check-sat)\n");
    let real_resp = run_z3_smt2(&real_script, None)?;
    if real_resp.status != Z3Status::Sat {
        return Ok(LooseSpecProbeReport {
            realizable: false,
            unambiguous: false,
            questions: Vec::new(),
            elapsed_ms: t0.elapsed().as_millis() as i64,
        });
    }
    let mut questions = Vec::new();
    let mut blocks = Vec::new();
    for _ in 0..max_questions {
        let mut script = format!(
            "{header}(declare-const mirage_o1 Int)\n(declare-const mirage_o2 Int)\n(assert {pred_o1})\n(assert {pred_o2})\n(assert (not (= mirage_o1 mirage_o2)))\n"
        );
        for blk in &blocks {
            script.push_str(&format!("(assert {blk})\n"));
        }
        script.push_str("(check-sat)\n(get-model)\n");
        let resp = run_z3_smt2(&script, None)?;
        if resp.status != Z3Status::Sat {
            break;
        }
        let o1 = resp.model.get("mirage_o1").and_then(|v| v.as_i64()).unwrap_or(0);
        let o2 = resp.model.get("mirage_o2").and_then(|v| v.as_i64()).unwrap_or(0);
        let mut inp_map = BTreeMap::new();
        let mut neq_terms = Vec::new();
        for (vname, vty) in &vars {
            let smt_name = format!("ls_{vname}");
            let val = resp.model.get(&smt_name).cloned().unwrap_or_else(|| {
                if vty == "Bool" { JsonVal::Bool(false) } else { JsonVal::Int(0) }
            });
            let smt_v = match &val {
                JsonVal::Bool(b) => if *b { "true" } else { "false" }.to_string(),
                JsonVal::Int(n) => if *n < 0 { format!("(- {})", -(*n as i128)) } else { n.to_string() },
                _ => "0".to_string(),
            };
            neq_terms.push(format!("(not (= {smt_name} {smt_v}))"));
            inp_map.insert(vname.clone(), val);
        }
        if !neq_terms.is_empty() {
            blocks.push(format!("(or {})", neq_terms.join(" ")));
        }
        questions.push(AmbiguityQuestion { inputs: inp_map, output_a: o1, output_b: o2 });
    }
    let unambiguous = questions.is_empty();
    Ok(LooseSpecProbeReport {
        realizable: true,
        unambiguous,
        questions,
        elapsed_ms: t0.elapsed().as_millis() as i64,
    })
}
