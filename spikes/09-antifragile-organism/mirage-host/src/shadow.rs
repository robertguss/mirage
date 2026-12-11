use crate::dispatch::{check_subledger_dispute_invariant, check_v1_conservation, dispatch_api};
use crate::http::HttpRequest;
use crate::state::{CompiledCells, OrganismHost, genesis_state, load_scars_json, save_scars_json};
use mirage_core::json::JsonVal;
use mirage_world::fuzz::{
    SplitMix64, TraceRunOutcome, TraceStep, run_vopr_fuzz_opts, shrink_exploit_receipt_to_scar,
    shrink_to_scar,
};
use std::collections::BTreeMap;
use std::time::Instant;

pub fn http_req_from_event(ev: &JsonVal) -> HttpRequest {
    let method = ev.get("method").and_then(|v| v.as_str()).unwrap_or("GET").to_ascii_uppercase();
    let raw_path = ev.get("path").and_then(|v| v.as_str()).unwrap_or("/");
    let mut query = BTreeMap::new();
    let path = if let Some((p, qs)) = raw_path.split_once('?') {
        for pair in qs.split('&') {
            if let Some((k, v)) = pair.split_once('=') {
                query.insert(k.to_string(), v.to_string());
            } else if !pair.is_empty() {
                query.insert(pair.to_string(), "1".to_string());
            }
        }
        p.to_string()
    } else {
        raw_path.to_string()
    };
    let mut headers = BTreeMap::new();
    if let Some(tok) = ev.get("token").and_then(|v| v.as_str()) {
        headers.insert("x-token".to_string(), tok.to_string());
    }
    if let Some(gid) = ev.get("grant_id_header").and_then(|v| v.as_str()) {
        headers.insert("x-grant-id".to_string(), gid.to_string());
    }
    if ev.get("harness_reset").and_then(|v| v.as_bool()) == Some(true) {
        headers.insert("x-harness-reset".to_string(), "1".to_string());
    }
    let body = match ev.get("body") {
        Some(JsonVal::Null) | None => String::new(),
        Some(JsonVal::Str(s)) => s.clone(),
        Some(other) => other.to_compact_string(),
    };
    HttpRequest { method, path, query, headers, body }
}

pub fn run_http_trace(cells: &CompiledCells, events: &[JsonVal], check_dispute: bool) -> TraceRunOutcome {
    run_http_trace_opts(cells, events, true, check_dispute)
}

pub fn run_http_trace_opts(
    cells: &CompiledCells,
    events: &[JsonVal],
    check_conservation: bool,
    check_dispute: bool,
) -> TraceRunOutcome {
    let mut st = genesis_state();
    let mut trace = Vec::with_capacity(events.len());
    for (idx, ev) in events.iter().enumerate() {
        let req = http_req_from_event(ev);
        let resp = dispatch_api(&mut st, cells, &req);
        trace.push(TraceStep {
            step: idx,
            box_id: "http".to_string(),
            input: ev.clone(),
            output: JsonVal::obj(vec![
                ("http_status", JsonVal::Int(resp.status)),
                ("body", JsonVal::Str(resp.body)),
            ]),
        });
        if check_conservation {
            if let Some(inv) = check_v1_conservation(&st) {
                return TraceRunOutcome { ok: false, invariant: Some(inv), causal_trace: trace };
            }
        }
        if check_dispute {
            if let Some(inv) = check_subledger_dispute_invariant(&st) {
                return TraceRunOutcome { ok: false, invariant: Some(inv), causal_trace: trace };
            }
        }
    }
    TraceRunOutcome { ok: true, invariant: None, causal_trace: trace }
}

pub fn run_shadow_verify(cells: &CompiledCells, scars: &[JsonVal], seeds: usize) -> JsonVal {
    let t0 = Instant::now();
    let report = run_vopr_fuzz_opts(
        scars,
        Some(seeds),
        |seed, max_len| {
            let mut rng = SplitMix64::new(seed);
            let n = (rng.next_range(1, max_len.min(10) as i64) as usize).max(2);
            let mut evs = Vec::with_capacity(n);
            for k in 0..n {
                let amt = rng.next_range(100, 15_000);
                let use_d1 = rng.next_range(0, 2) == 0;
                let tx_id = format!("vopr_{seed}_{}", if k > 0 && rng.next_range(0, 3) == 0 { k - 1 } else { k });
                let (path, tok, body) = if use_d1 {
                    (
                        "/api/vaults/vault_b_shared/transfer",
                        "tok_d1_delegate",
                        JsonVal::obj(vec![
                            ("tx_id", JsonVal::Str(tx_id)),
                            ("to_vault", JsonVal::Str("vault_a1".into())),
                            ("amount", JsonVal::Int(amt)),
                            ("now_ms", JsonVal::Int(1100 + (k as i64) * 10)),
                            ("grant_id", JsonVal::Str("grant_b_to_d1".into())),
                        ]),
                    )
                } else {
                    (
                        "/api/vaults/vault_a1/transfer",
                        "tok_a1_member",
                        JsonVal::obj(vec![
                            ("tx_id", JsonVal::Str(tx_id)),
                            ("to_vault", JsonVal::Str("vault_a_treasury".into())),
                            ("amount", JsonVal::Int(amt)),
                            ("now_ms", JsonVal::Int(1100 + (k as i64) * 10)),
                        ]),
                    )
                };
                evs.push(JsonVal::obj(vec![
                    ("method", JsonVal::Str("POST".into())),
                    ("path", JsonVal::Str(path.into())),
                    ("token", JsonVal::Str(tok.into())),
                    ("body", body),
                ]));
            }
            evs
        },
        |evs, check_invariants| run_http_trace_opts(cells, evs, check_invariants, false),
    );
    let mut obj = report.to_json();
    if let JsonVal::Obj(ref mut m) = obj {
        m.insert("shadow_elapsed_us".into(), JsonVal::Int(t0.elapsed().as_micros() as i64));
        m.insert("scars_checked".into(), JsonVal::Int(scars.len() as i64));
    }
    obj
}

pub fn admit_exploit_scar(host: &OrganismHost, payload: &JsonVal) -> JsonVal {
    let t0 = Instant::now();
    let attack_class = payload.get("attack_class").and_then(|v| v.as_str()).unwrap_or("UNKNOWN");
    let Some(events) = payload.get("events").and_then(|v| v.as_arr()) else {
        return JsonVal::obj(vec![("ok", JsonVal::Bool(false)), ("reason", JsonVal::Str("missing_events".into()))]);
    };
    let Some(assertion) = payload.get("forbidden_assertion") else {
        return JsonVal::obj(vec![("ok", JsonVal::Bool(false)), ("reason", JsonVal::Str("missing_assertion".into()))]);
    };
    let Some((scar, _)) = shrink_exploit_receipt_to_scar(attack_class, events, assertion, |evs| {
        run_http_trace_opts(&host.active, evs, false, false)
    }) else {
        return JsonVal::obj(vec![("ok", JsonVal::Bool(false)), ("reason", JsonVal::Str("did_not_reproduce".into()))]);
    };
    let scar_evs = scar.get("events").and_then(|v| v.as_arr()).unwrap_or(&[]);
    let benign_traces = payload.get("benign_smoke_traces").and_then(|v| v.as_arr()).unwrap_or(&[]);
    if is_toxic_against_benign(&host.active, scar_evs, assertion, benign_traces) {
        return JsonVal::obj(vec![
            ("ok", JsonVal::Bool(false)),
            ("reason", JsonVal::Str("toxic_scar_rejected_by_benign_smoke".into())),
        ]);
    }
    let mut scars = load_scars_json(&host.world_dir);
    let new_id = scar.get("scar_id").and_then(|v| v.as_str()).unwrap_or("");
    if !scars.iter().any(|s| s.get("scar_id").and_then(|v| v.as_str()) == Some(new_id)) {
        scars.push(scar.clone());
        if let Err(e) = save_scars_json(&host.world_dir, &scars) {
            return JsonVal::obj(vec![("ok", JsonVal::Bool(false)), ("reason", JsonVal::Str(e.message))]);
        }
    }
    JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("scar", scar),
        ("scars_total", JsonVal::Int(scars.len() as i64)),
        ("shrink_us", JsonVal::Int(t0.elapsed().as_micros() as i64)),
    ])
}


fn ev_sig(ev: &JsonVal) -> (String, String, String, String, String) {
    let m = ev.get("method").and_then(|v| v.as_str()).unwrap_or("").to_ascii_uppercase();
    let p = ev.get("path").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let t = ev.get("token").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let g = ev.get("grant_id_header").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let b = match ev.get("body") {
        None | Some(JsonVal::Null) => String::new(),
        Some(other) => other.to_compact_string(),
    };
    (m, p, t, g, b)
}

fn scar_matches_benign_subseq(scar_evs: &[JsonVal], benign_evs: &[JsonVal]) -> bool {
    if scar_evs.is_empty() || scar_evs.len() > benign_evs.len() {
        return false;
    }
    let mut si = 0usize;
    for bev in benign_evs {
        if ev_sig(&scar_evs[si]) == ev_sig(bev) {
            si += 1;
            if si == scar_evs.len() {
                return true;
            }
        }
    }
    false
}

fn is_deposit_ev(ev: &JsonVal) -> bool {
    let m = ev.get("method").and_then(|v| v.as_str()).unwrap_or("");
    let p = ev.get("path").and_then(|v| v.as_str()).unwrap_or("").split('?').next().unwrap_or("");
    m.eq_ignore_ascii_case("POST") && p.starts_with("/api/vaults/") && p.ends_with("/deposit")
}

fn dedup_deposit_events(evs: &[JsonVal]) -> Vec<JsonVal> {
    let mut seen: Vec<(String, String, Option<i64>)> = Vec::new();
    let mut out = Vec::with_capacity(evs.len());
    for ev in evs {
        if is_deposit_ev(ev) {
            let p = ev.get("path").and_then(|v| v.as_str()).unwrap_or("").split('?').next().unwrap_or("").to_string();
            let tx = ev.get("body").and_then(|b| b.get("tx_id")).and_then(|v| v.as_str()).unwrap_or("").to_string();
            let amt = ev.get("body").and_then(|b| b.get("amount")).and_then(|v| v.as_i64());
            let key = (p, tx.clone(), if tx.is_empty() { amt } else { None });
            if seen.iter().any(|k| k == &key) {
                continue;
            }
            seen.push(key);
        }
        out.push(ev.clone());
    }
    out
}

fn unique_deposit_sum(evs: &[JsonVal]) -> i64 {
    let mut total: i64 = 0;
    for ev in dedup_deposit_events(evs) {
        if is_deposit_ev(&ev) {
            if let Some(a) = ev.get("body").and_then(|b| b.get("amount")).and_then(|v| v.as_i64()) {
                if a > 0 {
                    total = total.saturating_add(a);
                }
            }
        }
    }
    total
}

fn assertion_checks_balance_or_total(assertion: &JsonVal) -> bool {
    for k in ["json_path_eq", "json_path_contains", "json_path_gt", "json_path_lt"] {
        if let Some(p) = assertion.get(k).and_then(|o| o.get("path")).and_then(|v| v.as_str()) {
            if p == "body.total_money" || p == "body.total_vault_balances" || p.starts_with("body.vaults.") {
                return true;
            }
        }
    }
    false
}

fn is_toxic_against_benign(
    cells: &CompiledCells,
    scar_evs: &[JsonVal],
    assertion: &JsonVal,
    benign_traces: &[JsonVal],
) -> bool {
    let has_specific = assertion.get("output_contains").is_some()
        || assertion.get("json_path_eq").is_some()
        || assertion.get("json_path_contains").is_some()
        || assertion.get("json_path_gt").is_some()
        || assertion.get("json_path_lt").is_some();
    let dedup_cand = dedup_deposit_events(scar_evs);
    if has_specific && dedup_cand.len() < scar_evs.len() {
        let d_out = run_http_trace_opts(cells, &dedup_cand, false, false);
        if mirage_world::fuzz::violates_forbidden_assertion(&d_out.causal_trace, assertion) {
            return true;
        }
    }
    let cand_dep = unique_deposit_sum(scar_evs);
    let checks_bal = assertion_checks_balance_or_total(assertion);
    for bt in benign_traces {
        if let Some(b_evs) = bt.as_arr() {
            if scar_matches_benign_subseq(scar_evs, b_evs) {
                return true;
            }
            if has_specific {
                let b_dep = unique_deposit_sum(b_evs);
                if b_dep > 0 && checks_bal && b_dep > cand_dep {
                    continue;
                }
                let b_dedup = dedup_deposit_events(b_evs);
                let b_out = run_http_trace_opts(cells, &b_dedup, false, false);
                for end in 1..=b_out.causal_trace.len() {
                    if mirage_world::fuzz::violates_forbidden_assertion(&b_out.causal_trace[..end], assertion) {
                        return true;
                    }
                }
            }
        }
    }
    false
}
pub fn run_retro_wal_scan(host: &mut OrganismHost) -> JsonVal {
    let t0 = Instant::now();
    let mut bad_idx: Option<usize> = None;
    let mut bad_inv = String::new();
    for (idx, entry) in host.wal.iter().enumerate() {
        if let Some(inv) = check_subledger_dispute_invariant(&entry.post_state) {
            bad_idx = Some(idx);
            bad_inv = inv;
            break;
        }
    }
    let Some(k) = bad_idx else {
        return JsonVal::obj(vec![
            ("ok", JsonVal::Bool(true)),
            ("corrupted", JsonVal::Bool(false)),
            ("wal_scanned", JsonVal::Int(host.wal.len() as i64)),
            ("scan_us", JsonVal::Int(t0.elapsed().as_micros() as i64)),
        ]);
    };
    let clean_state = host.wal[k].pre_state.clone();
    let wal_events: Vec<JsonVal> = host.wal[0..=k].iter().map(|e| e.event.clone()).collect();
    let original_wal_len = host.wal.len();
    let t_rw = Instant::now();
    host.state = clean_state;
    host.wal.truncate(k);
    host.rewind_count += 1;
    let rewind_us = t_rw.elapsed().as_micros();
    host.last_rewind_us = rewind_us;
    let (scar, _) = shrink_to_scar(&wal_events, &bad_inv, |evs| {
        run_http_trace(&host.active, evs, true)
    });
    let mut scars = load_scars_json(&host.world_dir);
    let sid = scar.get("scar_id").and_then(|v| v.as_str()).unwrap_or("");
    if !scars.iter().any(|s| s.get("scar_id").and_then(|v| v.as_str()) == Some(sid)) {
        scars.push(scar.clone());
        let _ = save_scars_json(&host.world_dir, &scars);
    }
    JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("corrupted", JsonVal::Bool(true)),
        ("invariant", JsonVal::Str(bad_inv)),
        ("first_corrupt_seq", JsonVal::Int(k as i64)),
        ("clean_txs_preserved", JsonVal::Int(k as i64)),
        ("wal_len_before", JsonVal::Int(original_wal_len as i64)),
        ("rewind_us", JsonVal::Int(rewind_us as i64)),
        ("total_scan_shrink_us", JsonVal::Int(t0.elapsed().as_micros() as i64)),
        ("scar", scar),
    ])
}
