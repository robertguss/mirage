use mirage_core::json::{JsonVal, parse_json};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone)]
pub struct DiffFinding {
    pub path: String,
    pub kind: &'static str,
    pub baseline: JsonVal,
    pub candidate: JsonVal,
}

#[derive(Debug, Clone)]
pub struct CaseMismatch {
    pub case_id: String,
    pub endpoint: String,
    pub request_preview: String,
    pub finding: DiffFinding,
}

#[derive(Debug, Clone)]
pub struct DiffBucket {
    pub key: String,
    pub endpoint: String,
    pub path: String,
    pub kind: String,
    pub count: usize,
    pub case_ids: Vec<String>,
    pub example_request: String,
    pub baseline_value: JsonVal,
    pub candidate_value: JsonVal,
}

impl DiffBucket {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("key", JsonVal::Str(self.key.clone())),
            ("endpoint", JsonVal::Str(self.endpoint.clone())),
            ("path", JsonVal::Str(self.path.clone())),
            ("kind", JsonVal::Str(self.kind.clone())),
            ("count", JsonVal::Int(self.count as i64)),
            (
                "case_ids",
                JsonVal::Arr(self.case_ids.iter().cloned().map(JsonVal::Str).collect()),
            ),
            (
                "example_request",
                JsonVal::Str(self.example_request.clone()),
            ),
            ("baseline_value", self.baseline_value.clone()),
            ("candidate_value", self.candidate_value.clone()),
        ])
    }
}

fn shape_tag(val: &JsonVal) -> &'static str {
    match val {
        JsonVal::Null => "<masked:null>",
        JsonVal::Bool(_) => "<masked:bool>",
        JsonVal::Int(_) => "<masked:int>",
        JsonVal::Str(_) => "<masked:string>",
        JsonVal::Arr(_) => "<masked:array>",
        JsonVal::Obj(_) => "<masked:object>",
    }
}

fn normalize_ignore_key(raw: &str) -> String {
    raw.trim()
        .trim_start_matches("$.")
        .trim_start_matches('$')
        .replace(".[]", "[]")
}

pub fn build_ignore_set(paths: &[String]) -> BTreeSet<String> {
    paths
        .iter()
        .map(|p| normalize_ignore_key(p))
        .filter(|p| !p.is_empty())
        .collect()
}

fn is_ignored(concrete: &str, wildcard: &str, ignores: &BTreeSet<String>) -> bool {
    ignores.contains(concrete) || ignores.contains(wildcard)
}

fn join_key(parent: &str, key: &str) -> String {
    if parent.is_empty() {
        key.to_string()
    } else {
        format!("{parent}.{key}")
    }
}

fn display_path(path: &str) -> String {
    if path.is_empty() {
        "$".to_string()
    } else {
        path.to_string()
    }
}

fn diff_objects(
    bm: &BTreeMap<String, JsonVal>,
    cm: &BTreeMap<String, JsonVal>,
    concrete: &str,
    wildcard: &str,
    ignores: &BTreeSet<String>,
    out: &mut Vec<DiffFinding>,
) {
    let mut keys: BTreeSet<&str> = bm.keys().map(String::as_str).collect();
    keys.extend(cm.keys().map(String::as_str));
    for key in keys {
        let c_path = join_key(concrete, key);
        let w_path = join_key(wildcard, key);
        match (bm.get(key), cm.get(key)) {
            (Some(bv), Some(cv)) => diff_json(bv, cv, &c_path, &w_path, ignores, out),
            (Some(bv), None) => out.push(DiffFinding {
                path: display_path(&w_path),
                kind: "missing",
                baseline: bv.clone(),
                candidate: JsonVal::Null,
            }),
            (None, Some(cv)) => out.push(DiffFinding {
                path: display_path(&w_path),
                kind: "added",
                baseline: JsonVal::Null,
                candidate: cv.clone(),
            }),
            (None, None) => {}
        }
    }
}

fn diff_arrays(
    ba: &[JsonVal],
    ca: &[JsonVal],
    concrete: &str,
    wildcard: &str,
    ignores: &BTreeSet<String>,
    out: &mut Vec<DiffFinding>,
) {
    let shared = ba.len().min(ca.len());
    for i in 0..shared {
        let c_path = format!("{concrete}[{i}]");
        let w_path = format!("{wildcard}[]");
        diff_json(&ba[i], &ca[i], &c_path, &w_path, ignores, out);
    }
    if ba.len() != ca.len() {
        let w_path = format!("{wildcard}.length");
        out.push(DiffFinding {
            path: display_path(w_path.trim_start_matches('.')),
            kind: if ca.len() < ba.len() {
                "missing"
            } else {
                "added"
            },
            baseline: JsonVal::Int(ba.len() as i64),
            candidate: JsonVal::Int(ca.len() as i64),
        });
    }
}

fn diff_json(
    base: &JsonVal,
    cand: &JsonVal,
    concrete: &str,
    wildcard: &str,
    ignores: &BTreeSet<String>,
    out: &mut Vec<DiffFinding>,
) {
    if is_ignored(concrete, wildcard, ignores) {
        let b_shape = shape_tag(base);
        let c_shape = shape_tag(cand);
        if b_shape != c_shape {
            out.push(DiffFinding {
                path: display_path(wildcard),
                kind: "type_changed",
                baseline: JsonVal::Str(b_shape.to_string()),
                candidate: JsonVal::Str(c_shape.to_string()),
            });
        }
        return;
    }
    match (base, cand) {
        (JsonVal::Obj(bm), JsonVal::Obj(cm)) => {
            diff_objects(bm, cm, concrete, wildcard, ignores, out)
        }
        (JsonVal::Arr(ba), JsonVal::Arr(ca)) => {
            diff_arrays(ba, ca, concrete, wildcard, ignores, out)
        }
        (JsonVal::Null, JsonVal::Null) => {}
        (JsonVal::Bool(a), JsonVal::Bool(b)) if a == b => {}
        (JsonVal::Int(a), JsonVal::Int(b)) if a == b => {}
        (JsonVal::Str(a), JsonVal::Str(b)) if a == b => {}
        (JsonVal::Bool(_), JsonVal::Bool(_))
        | (JsonVal::Int(_), JsonVal::Int(_))
        | (JsonVal::Str(_), JsonVal::Str(_)) => out.push(DiffFinding {
            path: display_path(wildcard),
            kind: "value_changed",
            baseline: base.clone(),
            candidate: cand.clone(),
        }),
        _ => out.push(DiffFinding {
            path: display_path(wildcard),
            kind: "type_changed",
            baseline: base.clone(),
            candidate: cand.clone(),
        }),
    }
}

fn clip_preview(raw: &str, max_chars: usize) -> String {
    let trimmed = raw.trim();
    if trimmed.chars().count() <= max_chars {
        trimmed.to_string()
    } else {
        let head: String = trimmed.chars().take(max_chars).collect();
        format!("{head}...")
    }
}

pub fn diff_response(
    base_status: i64,
    cand_status: i64,
    base_body: &str,
    cand_body: &str,
    ignores: &BTreeSet<String>,
) -> Vec<DiffFinding> {
    let mut out = Vec::new();
    if base_status != cand_status {
        out.push(DiffFinding {
            path: "$status".to_string(),
            kind: "status_changed",
            baseline: JsonVal::Int(base_status),
            candidate: JsonVal::Int(cand_status),
        });
    }
    match (parse_json(base_body), parse_json(cand_body)) {
        (Ok(bv), Ok(cv)) => diff_json(&bv, &cv, "", "", ignores, &mut out),
        _ => {
            if base_body.trim() != cand_body.trim() {
                out.push(DiffFinding {
                    path: "$body".to_string(),
                    kind: "text_changed",
                    baseline: JsonVal::Str(clip_preview(base_body, 320)),
                    candidate: JsonVal::Str(clip_preview(cand_body, 320)),
                });
            }
        }
    }
    out
}

pub fn group_mismatches(mismatches: &[CaseMismatch]) -> Vec<DiffBucket> {
    let mut grouped: BTreeMap<(String, String, String), DiffBucket> = BTreeMap::new();
    for m in mismatches {
        let key_tuple = (
            m.endpoint.clone(),
            m.finding.path.clone(),
            m.finding.kind.to_string(),
        );
        let entry = grouped.entry(key_tuple).or_insert_with(|| DiffBucket {
            key: format!("{}::{}::{}", m.endpoint, m.finding.path, m.finding.kind),
            endpoint: m.endpoint.clone(),
            path: m.finding.path.clone(),
            kind: m.finding.kind.to_string(),
            count: 0,
            case_ids: Vec::new(),
            example_request: m.request_preview.clone(),
            baseline_value: m.finding.baseline.clone(),
            candidate_value: m.finding.candidate.clone(),
        });
        entry.count += 1;
        if entry.case_ids.len() < 10 && !entry.case_ids.contains(&m.case_id) {
            entry.case_ids.push(m.case_id.clone());
        }
    }
    let mut list: Vec<DiffBucket> = grouped.into_values().collect();
    list.sort_by(|a, b| b.count.cmp(&a.count).then_with(|| a.key.cmp(&b.key)));
    list
}
