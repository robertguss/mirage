use mirage_core::json::{JsonVal, parse_json};
use mirage_memory::log::MemoryStore;
use mirage_memory::model::FactEvent;
use mirage_memory::query::{
    ContextOptions, memory_context, memory_drift, memory_speculate, memory_status,
};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::thread;

static SEQ: AtomicU64 = AtomicU64::new(1);

fn temp_repo(tag: &str) -> PathBuf {
    let n = SEQ.fetch_add(1, Ordering::Relaxed);
    let dir = std::env::temp_dir().join(format!("mirage_mem_{tag}_{}_{}", std::process::id(), n));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

fn ev(raw: &str) -> FactEvent {
    FactEvent::from_json(&parse_json(raw).unwrap()).unwrap()
}

fn seed_library_repo(dir: &Path) -> MemoryStore {
    fs::write(dir.join("loans.py"), "def renew(due): return due + 14\n").unwrap();
    let store = MemoryStore::open(dir);
    store.init().unwrap();
    assert!(dir.join(".mirage/.gitignore").exists());
    let events = vec![
        ev(
            r#"{"op":"assert_node","id":"ent_loan","kind":"entity","authority":"authorized","payload":{"name":"Loan","summary":"Active book loan with promised due_date","fields":[{"name":"due_date","ty":"Date","required":true}]}}"#,
        ),
        ev(
            r#"{"op":"assert_node","id":"cap_renew","kind":"capability","authority":"authorized","payload":{"name":"RenewLoan","summary":"Extend a reader's current book loan"}}"#,
        ),
        ev(
            r#"{"op":"assert_node","id":"dec_short_loans","kind":"decision","authority":"authorized","payload":{"title":"Shorten new loans to 14 days","choice":"14 days for new loans","rationale":"Increase circulation velocity"}}"#,
        ),
        ev(
            r#"{"op":"assert_node","id":"prom_never_shorten","kind":"promise","authority":"authorized","payload":{"title":"Never shorten an existing due date","statement":"Asking to renew must never leave a reader with an earlier due date than their receipt"}}"#,
        ),
        ev(
            r#"{"op":"assert_node","id":"obs_june1","kind":"observation","authority":"observed","payload":{"title":"June 1 renewal edge case","evidence":"Reader holds receipt for June 30 and requests renewal on June 1","source":"circulation_desk"}}"#,
        ),
        ev(
            r#"{"op":"assert_node","id":"q_renewal_loan","kind":"question","authority":"provisional","payload":{"prompt":"Is a renewal treated as a new loan?","example_case":"14 days from June 1 = June 15 vs 14 days from June 30 = July 14","status":"open"}}"#,
        ),
        ev(
            r#"{"op":"assert_node","id":"impl_loans_py","kind":"impl_link","authority":"observed","payload":{"path":"loans.py","role":"module","symbol":"renew"}}"#,
        ),
        ev(
            r#"{"op":"assert_node","id":"ent_unrelated","kind":"entity","authority":"authorized","payload":{"name":"ParkingPass","summary":"Staff parking permit"}}"#,
        ),
        ev(
            r#"{"op":"assert_edge","from_id":"cap_renew","rel":"writes","to_id":"ent_loan","label":"updates_due_date"}"#,
        ),
        ev(
            r#"{"op":"assert_edge","from_id":"cap_renew","rel":"constrained_by","to_id":"prom_never_shorten"}"#,
        ),
        ev(
            r#"{"op":"assert_edge","from_id":"cap_renew","rel":"justified_by","to_id":"dec_short_loans"}"#,
        ),
        ev(r#"{"op":"assert_edge","from_id":"cap_renew","rel":"raises","to_id":"q_renewal_loan"}"#),
        ev(r#"{"op":"assert_edge","from_id":"obs_june1","rel":"raises","to_id":"q_renewal_loan"}"#),
        ev(
            r#"{"op":"assert_edge","from_id":"cap_renew","rel":"implemented_by","to_id":"impl_loans_py"}"#,
        ),
    ];
    store.append_events(events, None).unwrap();
    store
}

#[test]
fn bitemporal_context_rebuild_drift_and_savepoint_speculation() {
    let dir = temp_repo("bitemporal");
    let store = seed_library_repo(&dir);

    let st = memory_status(&store).unwrap();
    assert_eq!(st.get("active_nodes"), Some(&JsonVal::Int(8)));
    assert_eq!(st.get("open_questions"), Some(&JsonVal::Int(1)));
    assert_eq!(st.get("drifted_impl_links"), Some(&JsonVal::Int(0)));

    let ctx = memory_context(
        &store,
        &ContextOptions {
            focus: Some("renewal".to_string()),
            depth: 2,
            ..Default::default()
        },
    )
    .unwrap();
    let ids: Vec<&str> = ctx
        .get("nodes")
        .and_then(JsonVal::as_arr)
        .unwrap()
        .iter()
        .filter_map(|n| n.get("id").and_then(JsonVal::as_str))
        .collect();
    assert!(ids.contains(&"q_renewal_loan"));
    assert!(ids.contains(&"cap_renew"));
    assert!(ids.contains(&"prom_never_shorten"));
    assert!(ids.contains(&"ent_loan"));
    assert!(!ids.contains(&"ent_unrelated"));
    assert_eq!(ids[0], "q_renewal_loan");

    let compact_ctx = memory_context(
        &store,
        &ContextOptions {
            focus: Some("renewal".to_string()),
            depth: 2,
            compact: true,
            ..Default::default()
        },
    )
    .unwrap();
    let full_str = ctx.to_compact_string();
    let compact_str = compact_ctx.to_compact_string();
    assert!(compact_str.len() < full_str.len());
    assert!(!compact_str.contains("recorded_at_ms"));
    let first_edge = compact_ctx
        .get("edges")
        .and_then(JsonVal::as_arr)
        .and_then(|a| a.first())
        .and_then(JsonVal::as_arr)
        .unwrap();
    assert!(first_edge.len() >= 3);

    let tx_before_supersede = st.get("latest_tx").and_then(JsonVal::as_i64).unwrap();
    store
        .append_events(
            vec![ev(r#"{"op":"supersede","old_id":"dec_short_loans","new_id":"dec_short_loans_v2","kind":"decision","authority":"authorized","rationale":"Clarified renewals extend from existing due_date","payload":{"title":"14-day new loans; renewals extend from existing due_date","choice":"extend_from_due_date","rationale":"Honor receipt"}}"#)],
            None,
        )
        .unwrap();

    let current = memory_context(&store, &ContextOptions::default()).unwrap();
    let cur_ids: Vec<&str> = current
        .get("nodes")
        .and_then(JsonVal::as_arr)
        .unwrap()
        .iter()
        .filter_map(|n| n.get("id").and_then(JsonVal::as_str))
        .collect();
    assert!(cur_ids.contains(&"dec_short_loans_v2"));
    assert!(!cur_ids.contains(&"dec_short_loans"));

    let historical = memory_context(
        &store,
        &ContextOptions {
            as_of: Some(tx_before_supersede),
            ..Default::default()
        },
    )
    .unwrap();
    let hist_ids: Vec<&str> = historical
        .get("nodes")
        .and_then(JsonVal::as_arr)
        .unwrap()
        .iter()
        .filter_map(|n| n.get("id").and_then(JsonVal::as_str))
        .collect();
    assert!(hist_ids.contains(&"dec_short_loans"));
    assert!(!hist_ids.contains(&"dec_short_loans_v2"));

    let before_rebuild = current.to_compact_string();
    let _ = fs::remove_file(store.index_path());
    let _ = fs::remove_file(dir.join(".mirage/index.sqlite-wal"));
    let _ = fs::remove_file(dir.join(".mirage/index.sqlite-shm"));
    let after_rebuild = memory_context(&store, &ContextOptions::default())
        .unwrap()
        .to_compact_string();
    assert_eq!(before_rebuild, after_rebuild);

    fs::write(dir.join("loans.py"), "def renew(due): return 14\n").unwrap();
    let drift = memory_drift(&store).unwrap();
    assert_eq!(drift.get("ok"), Some(&JsonVal::Bool(false)));
    assert_eq!(drift.get("drifted_count"), Some(&JsonVal::Int(1)));
    let first_drift = drift
        .get("drifted_impl_links")
        .and_then(JsonVal::as_arr)
        .and_then(|a| a.first())
        .unwrap();
    assert_eq!(
        first_drift.get("authority"),
        Some(&JsonVal::Str("observed".to_string()))
    );
    assert_eq!(
        first_drift.get("requires_owner_to_retire"),
        Some(&JsonVal::Bool(false))
    );
    let affected: Vec<&str> = drift
        .get("affected_nodes")
        .and_then(JsonVal::as_arr)
        .unwrap()
        .iter()
        .filter_map(|n| n.get("id").and_then(JsonVal::as_str))
        .collect();
    assert!(affected.contains(&"cap_renew"));
    assert!(affected.contains(&"prom_never_shorten"));

    let sha_before = store.read_facts().unwrap().1;
    let spec = memory_speculate(
        &store,
        vec![ev(r#"{"op":"retract","target_kind":"node","target_id":"prom_never_shorten","reason":"Testing speculative removal"}"#)],
    )
    .unwrap();
    assert_eq!(spec.get("speculative_only"), Some(&JsonVal::Bool(true)));
    let removed = spec
        .get("removed_or_superseded_nodes")
        .and_then(JsonVal::as_arr)
        .unwrap();
    assert_eq!(removed, &[JsonVal::Str("prom_never_shorten".to_string())]);
    assert_eq!(
        spec.get("removed_node_details")
            .and_then(JsonVal::as_arr)
            .map(<[_]>::len),
        Some(1)
    );
    assert_eq!(store.read_facts().unwrap().1, sha_before);
    let still_present = memory_context(&store, &ContextOptions::default()).unwrap();
    assert!(
        still_present
            .get("nodes")
            .and_then(JsonVal::as_arr)
            .unwrap()
            .iter()
            .any(|n| n.get("id").and_then(JsonVal::as_str) == Some("prom_never_shorten"))
    );

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn owner_lock_and_concurrent_wal_readers_and_writer() {
    let dir = temp_repo("owner_wal");
    let store = seed_library_repo(&dir);
    let secret = "owner-secret-phase8";
    store.lock_owner(secret, None).unwrap();

    let agent_prov = store.append_events(
        vec![ev(r#"{"op":"assert_node","id":"obs_agent","kind":"observation","authority":"provisional","payload":{"title":"Latency note","evidence":"Observed 4ms median"}}"#)],
        None,
    );
    assert!(agent_prov.is_ok());

    let unauth_dec = store.append_events(
        vec![ev(r#"{"op":"assert_node","id":"dec_rogue","kind":"decision","authority":"authorized","payload":{"title":"Rogue","choice":"x","rationale":"y"}}"#)],
        None,
    );
    assert_eq!(unauth_dec.unwrap_err().code, "W020_OWNER_REQUIRED");

    let unauth_resolve = store.resolve_question(
        "q_renewal_loan",
        "dec_renewal_ok",
        "Extend from due_date",
        "Never shorten receipts",
        None,
    );
    assert_eq!(unauth_resolve.unwrap_err().code, "W020_OWNER_REQUIRED");

    store
        .resolve_question(
            "q_renewal_loan",
            "dec_renewal_ok",
            "Extend from due_date",
            "Never shorten receipts",
            Some(secret),
        )
        .unwrap();
    assert_eq!(
        memory_status(&store).unwrap().get("open_questions"),
        Some(&JsonVal::Int(0))
    );
    let tx_after_resolve = memory_status(&store)
        .unwrap()
        .get("latest_tx")
        .and_then(JsonVal::as_i64)
        .unwrap();
    let unauth_reopen = store.reopen_question("q_renewal_loan", None, "Undo without key", None);
    assert_eq!(unauth_reopen.unwrap_err().code, "W020_OWNER_REQUIRED");
    let (retracted_dec, _) = store
        .reopen_question(
            "q_renewal_loan",
            None,
            "Reconsidering option B",
            Some(secret),
        )
        .unwrap();
    assert_eq!(retracted_dec, "dec_renewal_ok");
    assert_eq!(
        memory_status(&store).unwrap().get("open_questions"),
        Some(&JsonVal::Int(1))
    );
    let past = memory_context(
        &store,
        &ContextOptions {
            as_of: Some(tx_after_resolve),
            ..Default::default()
        },
    )
    .unwrap();
    assert!(
        past.get("nodes")
            .and_then(JsonVal::as_arr)
            .unwrap()
            .iter()
            .any(|n| n.get("id").and_then(JsonVal::as_str) == Some("dec_renewal_ok"))
    );

    let shared_dir = Arc::new(dir.clone());
    let mut readers = Vec::new();
    for _ in 0..4 {
        let d = Arc::clone(&shared_dir);
        readers.push(thread::spawn(move || {
            let s = MemoryStore::open(&d);
            for _ in 0..15 {
                let res = memory_context(
                    &s,
                    &ContextOptions {
                        focus: Some("Loan".to_string()),
                        depth: 2,
                        ..Default::default()
                    },
                )
                .unwrap();
                assert_eq!(res.get("ok"), Some(&JsonVal::Bool(true)));
            }
        }));
    }
    for i in 0..10 {
        let raw = format!(
            r#"{{"op":"assert_node","id":"obs_conc_{i}","kind":"observation","authority":"observed","payload":{{"title":"Concurrent {i}","evidence":"Run {i}"}}}}"#
        );
        store.append_events(vec![ev(&raw)], None).unwrap();
    }
    for h in readers {
        h.join().unwrap();
    }
    assert!(
        memory_status(&store)
            .unwrap()
            .get("active_nodes")
            .and_then(JsonVal::as_i64)
            .unwrap()
            >= 19
    );

    let _ = fs::remove_dir_all(&dir);
}
