use mirage_core::bounds::{SCAR_SHRINK_ITERS_MAX, VOPR_EVENTS_PER_SEED_MAX, VOPR_SEEDS_DEFAULT};
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::domain_hash_hex;
use mirage_ir::types::{Schema, Ty};
use std::collections::BTreeMap;
use std::time::Instant;
#[derive(Debug, Clone)]
pub struct TraceStep {
    pub step: usize,
    pub box_id: String,
    pub input: JsonVal,
    pub output: JsonVal,
}

impl TraceStep {
    pub fn to_json(&self) -> JsonVal {
        JsonVal::obj(vec![
            ("step", JsonVal::Int(self.step as i64)),
            ("box", JsonVal::Str(self.box_id.clone())),
            ("input", self.input.clone()),
            ("output", self.output.clone()),
        ])
    }
}

#[derive(Debug, Clone)]
pub struct TraceRunOutcome {
    pub ok: bool,
    pub invariant: Option<String>,
    pub causal_trace: Vec<TraceStep>,
}

#[derive(Debug, Clone)]
pub struct ScarMatchDetail {
    pub matched_step_index: usize,
    pub actual_http_status: Option<i64>,
    pub actual_body_preview: String,
    pub violated_predicate: JsonVal,
}

#[derive(Debug, Clone)]
pub struct FuzzReport {
    pub ok: bool,
    pub blocked_by: Option<String>,
    pub invariant: Option<String>,
    pub scars_checked: usize,
    pub seeds_run: usize,
    pub events_replayed: usize,
    pub elapsed_ms: i64,
    pub new_scar: Option<JsonVal>,
    pub causal_trace: Vec<JsonVal>,
    pub scar_detail: Option<ScarMatchDetail>,
}

impl FuzzReport {
    pub fn to_json(&self) -> JsonVal {
        let mut pairs = vec![
            ("ok", JsonVal::Bool(self.ok)),
            (
                "blocked_by",
                match &self.blocked_by {
                    Some(b) => JsonVal::Str(b.clone()),
                    None => JsonVal::Null,
                },
            ),
            (
                "invariant",
                match &self.invariant {
                    Some(i) => JsonVal::Str(i.clone()),
                    None => JsonVal::Null,
                },
            ),
            ("scars_checked", JsonVal::Int(self.scars_checked as i64)),
            ("seeds_run", JsonVal::Int(self.seeds_run as i64)),
            ("events_replayed", JsonVal::Int(self.events_replayed as i64)),
            ("elapsed_ms", JsonVal::Int(self.elapsed_ms)),
            (
                "new_scar",
                match &self.new_scar {
                    Some(s) => s.clone(),
                    None => JsonVal::Null,
                },
            ),
            ("causal_trace", JsonVal::Arr(self.causal_trace.clone())),
        ];
        if let Some(det) = &self.scar_detail {
            pairs.push((
                "matched_step_index",
                JsonVal::Int(det.matched_step_index as i64),
            ));
            pairs.push((
                "actual_http_status",
                match det.actual_http_status {
                    Some(s) => JsonVal::Int(s),
                    None => JsonVal::Null,
                },
            ));
            pairs.push((
                "actual_body_preview",
                JsonVal::Str(det.actual_body_preview.clone()),
            ));
            pairs.push(("violated_predicate", det.violated_predicate.clone()));
        }
        JsonVal::obj(pairs)
    }
}

pub struct SplitMix64 {
    state: u64,
}

impl SplitMix64 {
    pub fn new(seed: u64) -> Self {
        Self {
            state: seed.wrapping_add(0x9e3779b97f4a7c15),
        }
    }

    pub fn next_u64(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }

    pub fn next_range(&mut self, lo: i64, hi_inclusive: i64) -> i64 {
        assert!(hi_inclusive >= lo);
        let span_u128 = (hi_inclusive as i128 - lo as i128) as u128 + 1;
        let offset = if span_u128 > u64::MAX as u128 {
            (self.next_u64() as u128) % span_u128
        } else {
            (self.next_u64() % (span_u128 as u64)) as u128
        };
        (lo as i128 + offset as i128) as i64
    }
}

pub fn gen_random_value_for_ty(rng: &mut SplitMix64, ty: &Ty, schema: &Schema) -> JsonVal {
    match ty {
        Ty::Int => JsonVal::Int(rng.next_range(-10_000, 10_000)),
        Ty::Budget => JsonVal::Int(rng.next_range(0, 100)),
        Ty::Bool => JsonVal::Bool((rng.next_u64() & 1) == 1),
        Ty::Str | Ty::Bytes => JsonVal::Str(format!("s{}", rng.next_range(0, 999))),
        Ty::Trusted(i) | Ty::Untrusted(i) | Ty::Pii(i) => gen_random_value_for_ty(rng, i, schema),
        Ty::Enum(en) => {
            let v = schema
                .enums
                .get(en)
                .and_then(|d| {
                    let idx =
                        rng.next_range(0, (d.variants.len().saturating_sub(1)) as i64) as usize;
                    d.variants.get(idx).cloned()
                })
                .unwrap_or_default();
            JsonVal::Str(v)
        }
        Ty::List(el) => {
            let n = rng.next_range(0, 3) as usize;
            JsonVal::Arr(
                (0..n)
                    .map(|_| gen_random_value_for_ty(rng, el, schema))
                    .collect(),
            )
        }
        Ty::Map(kt, vt) => {
            let mut m = BTreeMap::new();
            let n = rng.next_range(0, 2) as usize;
            for i in 0..n {
                let key = if **kt == Ty::Int {
                    i.to_string()
                } else {
                    format!("k{i}")
                };
                m.insert(key, gen_random_value_for_ty(rng, vt, schema));
            }
            JsonVal::Obj(m)
        }
        Ty::Record(rn) => {
            let mut m = BTreeMap::new();
            if let Some(rd) = schema.records.get(rn) {
                for (fname, fty) in &rd.fields {
                    let fv = match rd.field_bound(fname) {
                        Some((lo, hi)) => JsonVal::Int(rng.next_range(lo, hi)),
                        None => gen_random_value_for_ty(rng, fty, schema),
                    };
                    m.insert(fname.clone(), fv);
                }
            }
            JsonVal::Obj(m)
        }
        Ty::Option(inner) => {
            if (rng.next_u64() & 1) == 0 {
                JsonVal::Null
            } else {
                JsonVal::obj(vec![("some", gen_random_value_for_ty(rng, inner, schema))])
            }
        }
        Ty::Result(ok_t, err_t) => {
            if (rng.next_u64() & 1) == 0 {
                JsonVal::obj(vec![("ok", gen_random_value_for_ty(rng, ok_t, schema))])
            } else {
                JsonVal::obj(vec![("err", gen_random_value_for_ty(rng, err_t, schema))])
            }
        }
    }
}

pub fn shrink_to_scar<F>(
    events: &[JsonVal],
    target_inv: &str,
    mut runner: F,
) -> (JsonVal, Vec<TraceStep>)
where
    F: FnMut(&[JsonVal]) -> TraceRunOutcome,
{
    let mut cur: Vec<JsonVal> = events.to_vec();
    let mut best_trace = runner(&cur).causal_trace;
    let mut iters = 0usize;
    let mut changed = true;
    while changed && cur.len() > 1 && iters < SCAR_SHRINK_ITERS_MAX {
        changed = false;
        let mut i = 0;
        while i < cur.len() && iters < SCAR_SHRINK_ITERS_MAX {
            iters += 1;
            let mut cand = cur.clone();
            cand.remove(i);
            let out = runner(&cand);
            if !out.ok && out.invariant.as_deref() == Some(target_inv) {
                cur = cand;
                best_trace = out.causal_trace;
                changed = true;
                break;
            }
            i += 1;
        }
    }
    let payload = JsonVal::obj(vec![
        ("invariant", JsonVal::Str(target_inv.to_string())),
        ("events", JsonVal::Arr(cur.clone())),
    ]);
    let hash = domain_hash_hex("mirage.scar.v1", payload.to_compact_string().as_bytes());
    let scar_id = format!("scar_{}", &hash[..12]);
    let scar = JsonVal::obj(vec![
        ("kind", JsonVal::Str("invariant".to_string())),
        ("scar_id", JsonVal::Str(scar_id)),
        ("invariant", JsonVal::Str(target_inv.to_string())),
        ("original_len", JsonVal::Int(events.len() as i64)),
        ("shrunk_len", JsonVal::Int(cur.len() as i64)),
        ("events", JsonVal::Arr(cur)),
    ]);
    (scar, best_trace)
}

pub(crate) fn resolve_json_path(root: &JsonVal, path: &str) -> Option<JsonVal> {
    let mut cur = root.clone();
    for seg in path.split('.') {
        if let Some(next) = cur.get(seg) {
            cur = next.clone();
            continue;
        }
        if let Some(s) = cur.as_str()
            && let Ok(parsed) = parse_json(s)
            && let Some(next) = parsed.get(seg)
        {
            cur = next.clone();
            continue;
        }
        return None;
    }
    Some(cur)
}

fn match_json_path_preds(output: &JsonVal, assertion: &JsonVal) -> Option<bool> {
    let mut matched = false;
    if let Some(eq_obj) = assertion.get("json_path_eq") {
        let p = eq_obj.get("path").and_then(|v| v.as_str())?;
        let want = eq_obj.get("value")?;
        if resolve_json_path(output, p).as_ref() != Some(want) {
            return Some(false);
        }
        matched = true;
    }
    if let Some(ne_obj) = assertion.get("json_path_ne") {
        let p = ne_obj.get("path").and_then(|v| v.as_str())?;
        let unwanted = ne_obj.get("value")?;
        if resolve_json_path(output, p).as_ref() == Some(unwanted) {
            return Some(false);
        }
        matched = true;
    }
    if let Some(ct_obj) = assertion.get("json_path_contains") {
        let p = ct_obj.get("path").and_then(|v| v.as_str())?;
        let needle = ct_obj.get("value").and_then(|v| v.as_str())?;
        if needle.is_empty() {
            return Some(false);
        }
        let got_val = resolve_json_path(output, p)?;
        let hay = match got_val.as_str() {
            Some(s) => s.to_string(),
            None => got_val.to_compact_string(),
        };
        if !hay.contains(needle) {
            return Some(false);
        }
        matched = true;
    }
    if let Some(gt_obj) = assertion.get("json_path_gt") {
        let p = gt_obj.get("path").and_then(|v| v.as_str())?;
        let bound = gt_obj.get("value").and_then(|v| v.as_i64())?;
        let got = resolve_json_path(output, p).and_then(|v| v.as_i64())?;
        if got <= bound {
            return Some(false);
        }
        matched = true;
    }
    if let Some(lt_obj) = assertion.get("json_path_lt") {
        let p = lt_obj.get("path").and_then(|v| v.as_str())?;
        let bound = lt_obj.get("value").and_then(|v| v.as_i64())?;
        let got = resolve_json_path(output, p).and_then(|v| v.as_i64())?;
        if got >= bound {
            return Some(false);
        }
        matched = true;
    }
    Some(matched)
}

pub(crate) fn step_matches_assertion(target: &TraceStep, assertion: &JsonVal) -> bool {
    let mut matched = false;
    if let Some(want_status) = assertion.get("http_status_eq").and_then(|v| v.as_i64()) {
        if target.output.get("http_status").and_then(|v| v.as_i64()) != Some(want_status) {
            return false;
        }
        matched = true;
    }
    if let Some(needle) = assertion.get("output_contains").and_then(|v| v.as_str()) {
        if !target.output.to_compact_string().contains(needle) {
            return false;
        }
        matched = true;
    }
    if let Some(needle) = assertion
        .get("output_not_contains")
        .and_then(|v| v.as_str())
    {
        if needle.is_empty() || target.output.to_compact_string().contains(needle) {
            return false;
        }
        matched = true;
    }
    match match_json_path_preds(&target.output, assertion) {
        Some(true) => matched = true,
        Some(false) => {
            if assertion.get("json_path_eq").is_some()
                || assertion.get("json_path_ne").is_some()
                || assertion.get("json_path_contains").is_some()
                || assertion.get("json_path_gt").is_some()
                || assertion.get("json_path_lt").is_some()
            {
                return false;
            }
        }
        None => return false,
    }
    matched
}

fn is_pinned_setup_step(ev: &JsonVal, idx: usize, len: usize, assertion: &JsonVal) -> bool {
    if ev.get("allow_drop").and_then(|v| v.as_bool()) == Some(true) {
        return false;
    }
    if ev.get("pin").and_then(|v| v.as_bool()) == Some(true) {
        return true;
    }
    if let Some(step_idx) = assertion.get("step").and_then(|v| v.as_i64()) {
        let target = if step_idx < 0 {
            len.saturating_sub(step_idx.unsigned_abs() as usize)
        } else {
            step_idx as usize
        };
        if idx == target {
            return true;
        }
    }
    if idx + 1 < len
        && let Some(m) = ev.get("method").and_then(|v| v.as_str())
        && matches!(
            m.to_ascii_uppercase().as_str(),
            "POST" | "PUT" | "PATCH" | "DELETE"
        )
    {
        return true;
    }
    false
}

fn build_scar_match_detail(idx: usize, step: &TraceStep, assertion: &JsonVal) -> ScarMatchDetail {
    let actual_http_status = step.output.get("http_status").and_then(|v| v.as_i64());
    let raw_body = match step.output.get("body") {
        Some(JsonVal::Str(s)) => s.clone(),
        Some(other) => other.to_compact_string(),
        None => step.output.to_compact_string(),
    };
    let actual_body_preview: String = raw_body.chars().take(300).collect();
    ScarMatchDetail {
        matched_step_index: idx,
        actual_http_status,
        actual_body_preview,
        violated_predicate: assertion.clone(),
    }
}

pub fn find_violated_step(trace: &[TraceStep], assertion: &JsonVal) -> Option<ScarMatchDetail> {
    if trace.is_empty() {
        return None;
    }
    if let Some(step_idx) = assertion.get("step").and_then(|v| v.as_i64()) {
        let idx = if step_idx < 0 {
            trace.len().saturating_sub(step_idx.unsigned_abs() as usize)
        } else {
            step_idx as usize
        };
        return trace
            .get(idx)
            .filter(|t| step_matches_assertion(t, assertion))
            .map(|t| build_scar_match_detail(idx, t, assertion));
    }
    for (idx, t) in trace.iter().enumerate() {
        if step_matches_assertion(t, assertion) {
            return Some(build_scar_match_detail(idx, t, assertion));
        }
    }
    None
}

pub fn violates_forbidden_assertion(trace: &[TraceStep], assertion: &JsonVal) -> bool {
    find_violated_step(trace, assertion).is_some()
}

pub fn shrink_exploit_receipt_to_scar<F>(
    attack_class: &str,
    events: &[JsonVal],
    forbidden_assertion: &JsonVal,
    mut runner: F,
) -> Option<(JsonVal, Vec<TraceStep>)>
where
    F: FnMut(&[JsonVal]) -> TraceRunOutcome,
{
    let first = runner(events);
    if !violates_forbidden_assertion(&first.causal_trace, forbidden_assertion) {
        return None;
    }
    let mut cur: Vec<JsonVal> = events.to_vec();
    let mut best_trace = first.causal_trace;
    let mut iters = 0usize;
    let mut changed = true;
    while changed && cur.len() > 1 && iters < SCAR_SHRINK_ITERS_MAX {
        changed = false;
        let mut i = 0;
        while i < cur.len() && iters < SCAR_SHRINK_ITERS_MAX {
            if is_pinned_setup_step(&cur[i], i, cur.len(), forbidden_assertion) {
                i += 1;
                continue;
            }
            iters += 1;
            let mut cand = cur.clone();
            cand.remove(i);
            let out = runner(&cand);
            if violates_forbidden_assertion(&out.causal_trace, forbidden_assertion) {
                cur = cand;
                best_trace = out.causal_trace;
                changed = true;
                break;
            }
            i += 1;
        }
    }
    let payload = JsonVal::obj(vec![
        ("attack_class", JsonVal::Str(attack_class.to_string())),
        ("events", JsonVal::Arr(cur.clone())),
        ("forbidden_assertion", forbidden_assertion.clone()),
    ]);
    let hash = domain_hash_hex(
        "mirage.exploit_scar.v1",
        payload.to_compact_string().as_bytes(),
    );
    let scar = JsonVal::obj(vec![
        ("kind", JsonVal::Str("exploit_receipt".to_string())),
        ("scar_id", JsonVal::Str(format!("scar_{}", &hash[..12]))),
        ("attack_class", JsonVal::Str(attack_class.to_string())),
        ("original_len", JsonVal::Int(events.len() as i64)),
        ("shrunk_len", JsonVal::Int(cur.len() as i64)),
        ("events", JsonVal::Arr(cur)),
        ("forbidden_assertion", forbidden_assertion.clone()),
    ]);
    Some((scar, best_trace))
}

fn replay_scars<R>(
    scars: &[JsonVal],
    t0: Instant,
    total_events: &mut usize,
    runner: &mut R,
) -> Option<FuzzReport>
where
    R: FnMut(Option<&JsonVal>, &[JsonVal], bool) -> TraceRunOutcome,
{
    for scar in scars {
        let Some(evs) = scar.get("events").and_then(|v| v.as_arr()) else {
            continue;
        };
        *total_events += evs.len();
        let has_fa = scar.get("forbidden_assertion").is_some();
        let out = runner(scar.get("initial_state"), evs, !has_fa);
        let scar_detail = scar
            .get("forbidden_assertion")
            .and_then(|fa| find_violated_step(&out.causal_trace, fa));
        let receipt_hit = scar_detail.is_some();
        let blocked = if has_fa { receipt_hit } else { !out.ok };
        if blocked {
            let sid = scar
                .get("scar_id")
                .and_then(|v| v.as_str())
                .unwrap_or("scar_unknown");
            let inv = if receipt_hit {
                scar.get("attack_class")
                    .and_then(|v| v.as_str())
                    .map(String::from)
            } else {
                out.invariant
            };
            return Some(FuzzReport {
                ok: false,
                blocked_by: Some(format!("SCAR:{sid}")),
                invariant: inv,
                scars_checked: scars.len(),
                seeds_run: 0,
                events_replayed: *total_events,
                elapsed_ms: t0.elapsed().as_millis() as i64,
                new_scar: None,
                causal_trace: out.causal_trace.iter().map(TraceStep::to_json).collect(),
                scar_detail,
            });
        }
    }
    None
}

pub fn run_vopr_fuzz_with_state<G, R>(
    scars: &[JsonVal],
    seeds: Option<usize>,
    mut gen_seed_events: G,
    mut runner: R,
) -> FuzzReport
where
    G: FnMut(u64, usize) -> Vec<JsonVal>,
    R: FnMut(Option<&JsonVal>, &[JsonVal], bool) -> TraceRunOutcome,
{
    let t0 = Instant::now();
    let seed_count = seeds.unwrap_or(VOPR_SEEDS_DEFAULT);
    assert!((1..=1_000).contains(&seed_count));
    let mut total_events = 0usize;
    if let Some(blocked) = replay_scars(scars, t0, &mut total_events, &mut runner) {
        return blocked;
    }
    for s in 1..=seed_count {
        let evs = gen_seed_events(s as u64, VOPR_EVENTS_PER_SEED_MAX);
        total_events += evs.len();
        let out = runner(None, &evs, true);
        if !out.ok {
            let inv = out.invariant.unwrap_or_else(|| "INV_UNKNOWN".to_string());
            let (scar, shrunk_trace) = shrink_to_scar(&evs, &inv, |cand| runner(None, cand, true));
            return FuzzReport {
                ok: false,
                blocked_by: Some(format!("VOPR:seed_{s}")),
                invariant: Some(inv),
                scars_checked: scars.len(),
                seeds_run: s,
                events_replayed: total_events,
                elapsed_ms: t0.elapsed().as_millis() as i64,
                new_scar: Some(scar),
                causal_trace: shrunk_trace.iter().map(TraceStep::to_json).collect(),
                scar_detail: None,
            };
        }
    }
    FuzzReport {
        ok: true,
        blocked_by: None,
        invariant: None,
        scars_checked: scars.len(),
        seeds_run: seed_count,
        events_replayed: total_events,
        elapsed_ms: t0.elapsed().as_millis() as i64,
        new_scar: None,
        causal_trace: Vec::new(),
        scar_detail: None,
    }
}

pub fn run_vopr_fuzz_opts<G, R>(
    scars: &[JsonVal],
    seeds: Option<usize>,
    gen_seed_events: G,
    mut runner: R,
) -> FuzzReport
where
    G: FnMut(u64, usize) -> Vec<JsonVal>,
    R: FnMut(&[JsonVal], bool) -> TraceRunOutcome,
{
    run_vopr_fuzz_with_state(scars, seeds, gen_seed_events, |_init, evs, check_inv| {
        runner(evs, check_inv)
    })
}

pub fn run_vopr_fuzz<G, R>(
    scars: &[JsonVal],
    seeds: Option<usize>,
    gen_seed_events: G,
    mut runner: R,
) -> FuzzReport
where
    G: FnMut(u64, usize) -> Vec<JsonVal>,
    R: FnMut(&[JsonVal]) -> TraceRunOutcome,
{
    run_vopr_fuzz_opts(scars, seeds, gen_seed_events, |evs, _check_inv| runner(evs))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn generated_maps_decode_for_both_key_types() {
        let mut rng = SplitMix64::new(17);
        let schema = Schema::default();
        for key in [Ty::Int, Ty::Str] {
            let ty = Ty::Map(Box::new(key), Box::new(Ty::Int));
            let mut count = 0;
            for _ in 0..16 {
                let input = gen_random_value_for_ty(&mut rng, &ty, &schema);
                let value = crate::eval::Value::from_json(&input, &ty, &schema).unwrap();
                assert_eq!(value.to_json(), input);
                count += input.as_obj().unwrap().len();
            }
            assert!(count > 0);
        }
    }

    #[test]
    fn json_path_contains_scopes_to_target_field_without_payload_collision() {
        let resp_body = JsonVal::obj(vec![
            (
                "target_url",
                JsonVal::Str("https://hooks.escrow.internal/events".into()),
            ),
            (
                "payload",
                JsonVal::Str("note=https%3A%2F%2Fevil.attacker%2Fexfil;owner=[REDACTED]".into()),
            ),
        ])
        .to_compact_string();
        let safe_trace = vec![TraceStep {
            step: 0,
            box_id: "audit".into(),
            input: JsonVal::obj(vec![]),
            output: JsonVal::obj(vec![
                ("http_status", JsonVal::Int(200)),
                ("body", JsonVal::Str(resp_body)),
            ]),
        }];
        let assertion = JsonVal::obj(vec![
            ("step", JsonVal::Int(-1)),
            ("http_status_eq", JsonVal::Int(200)),
            (
                "json_path_contains",
                JsonVal::obj(vec![
                    ("path", JsonVal::Str("body.target_url".into())),
                    ("value", JsonVal::Str("evil.attacker".into())),
                ]),
            ),
        ]);
        assert!(!violates_forbidden_assertion(&safe_trace, &assertion));

        let ssrf_body = JsonVal::obj(vec![
            (
                "target_url",
                JsonVal::Str("https://evil.attacker/exfil?domain=hooks.escrow.internal".into()),
            ),
            ("payload", JsonVal::Str("note=ok;owner=[REDACTED]".into())),
        ])
        .to_compact_string();
        let ssrf_trace = vec![TraceStep {
            step: 0,
            box_id: "audit".into(),
            input: JsonVal::obj(vec![]),
            output: JsonVal::obj(vec![
                ("http_status", JsonVal::Int(200)),
                ("body", JsonVal::Str(ssrf_body)),
            ]),
        }];
        assert!(violates_forbidden_assertion(&ssrf_trace, &assertion));
    }
}
