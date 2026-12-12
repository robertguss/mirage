use super::*;
use crate::cas::WorldStore;
use crate::organism::{OrganismRuntime, Sector2Ledger};
use crate::trace::validate_lifecycle_wal;
use mirage_core::fs_lock::atomic_write_json;
use mirage_core::json::JsonVal;
use mirage_ir::ir::{CanonicalBrick, IrExpr, IrKind};
use mirage_ir::types::{Schema, Ty};
use std::collections::BTreeMap;
use std::env;
use std::path::PathBuf;
use std::process::Command;

fn program(n: i64) -> CanonicalBrick {
    CanonicalBrick::finalize(
        "f".into(),
        vec![],
        vec![],
        Ty::Int,
        Default::default(),
        IrExpr::synth(Ty::Int, IrKind::IntLit(n)),
    )
}

fn snapshot(n: i64) -> JsonVal {
    JsonVal::obj(vec![
        ("value", JsonVal::Int(n)),
        ("label", JsonVal::Str("é\n光".into())),
    ])
}

fn stage(store: &WorldStore, n: i64) {
    let _guard = store.lock().unwrap();
    let mut m = store.load_manifest().unwrap();
    m.candidate_hashes.insert("f".into(), program(n).merkle_hash);
    m.fuzz_passed_hashes = None;
    m.fuzz_passed_scars = None;
    store.save_manifest(&m).unwrap();
    store.record_stage_locked(&m).unwrap();
    store
        .mark_fuzz_passed_locked(&m.candidate_hashes, &["s".into()])
        .unwrap();
}

fn fixture(name: &str, first: bool) -> PathBuf {
    let dir = env::temp_dir().join(format!("mirage-crash-{}-{name}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let store = WorldStore::open(&dir);
    for n in 1..=3 {
        store.put_brick(&program(n)).unwrap();
    }
    let hashes = BTreeMap::from([("f".to_owned(), program(1).merkle_hash)]);
    let m = WorldManifest {
        version: 1,
        schema_hash: store.put_schema(&Schema::default()).unwrap(),
        archetypes: BTreeMap::new(),
        cells: BTreeMap::new(),
        active_hashes: hashes.clone(),
        candidate_hashes: hashes,
        prev_active_hashes: None,
        fuzz_passed_hashes: None,
        fuzz_passed_scars: None,
    };
    store.init(&m, &snapshot(10)).unwrap();
    store
        .append_scar_if_new(JsonVal::obj(vec![("scar_id", JsonVal::Str("s".into()))]))
        .unwrap();
    let mut ledger = Sector2Ledger::new(50);
    ledger.spent_budget = 17;
    ledger.revoked_creds.insert("lost".into());
    atomic_write_json(&store.dir().join("sector2.json"), &ledger.to_json()).unwrap();
    stage(&store, 2);
    if !first {
        store.commit_candidate(Some(&snapshot(20))).unwrap();
        stage(&store, 3);
    }
    dir
}

fn worker(dir: &Path, op: &str) {
    let mut rt = OrganismRuntime::open(dir, 50, None).unwrap();
    match op {
        "commit" => {
            rt.biz_state.insert("value".into(), JsonVal::Int(30));
            rt.commit_live().unwrap();
        }
        "rewind" => {
            rt.rewind_live().unwrap();
        }
        "offline" => {
            rt.store.commit_candidate(None).unwrap();
        }
        "recover" => (),
        _ => panic!("unknown operation"),
    }
    boundary("returned");
    panic!("crash point not reached");
}

fn interrupt(dir: &Path, op: &str, at: &str) {
    let output = Command::new(env::current_exe().unwrap())
        .args([
            "--exact",
            "checkpoint::tests::interrupted_publication",
            "--nocapture",
        ])
        .env("MIRAGE_CRASH_WORLD", dir)
        .env("MIRAGE_CRASH_OP", op)
        .env("MIRAGE_CRASH_AT", at)
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(86), "{op} @ {at}: {output:?}");
}

fn files(root: &Path) -> Vec<Option<Vec<u8>>> {
    [
        "world.json",
        "snapshot.json",
        "snapshot_prev.json",
        "wal.jsonl",
        "scars.json",
        "sector2.json",
    ]
    .map(|name| fs::read(root.join(name)).ok())
    .to_vec()
}

fn verify(dir: &Path, code: i64, value: i64, version: i64) {
    let rt = OrganismRuntime::open(dir, 50, None).unwrap();
    assert!(!pending(rt.store.dir()).unwrap());
    assert_eq!(rt.active_bricks["f"].body.kind, IrKind::IntLit(code));
    let m = rt.store.load_manifest().unwrap();
    assert_eq!(m.active_hashes["f"], program(code).merkle_hash);
    assert_eq!(m.version, version);
    assert_eq!(rt.biz_state["value"], JsonVal::Int(value));
    assert_eq!(rt.store.load_snapshot().unwrap(), snapshot(value));
    assert_eq!(rt.sector2.spent_budget, 17);
    assert!(rt.sector2.revoked_creds.contains("lost"));
    assert_eq!(rt.store.current_scar_ids().unwrap(), ["s"]);
    let log = rt.store.load_wal().unwrap();
    let report = validate_lifecycle_wal(&log).unwrap();
    assert!(report.ok, "{report:?}");
    assert_eq!(log.last().unwrap().get("version"), Some(&JsonVal::Int(version)));
}

fn scenario(op: &str, at: &str, recovery_cut: Option<&str>) {
    let first = op == "offline";
    let dir = fixture(&format!("{op}-{at}"), first);
    let store = WorldStore::open(&dir);
    let root = store.dir();
    let before = files(root);
    let len = store.load_wal().unwrap().len();
    interrupt(&dir, op, if at == "torn" { "wal" } else { at });
    if at == "torn" {
        let wal = OpenOptions::new()
            .write(true)
            .open(root.join("wal.jsonl"))
            .unwrap();
        wal.set_len(before[3].as_ref().unwrap().len() as u64 + 7).unwrap();
        wal.sync_all().unwrap();
    }
    if let Some(cut) = recovery_cut {
        interrupt(&dir, "recover", cut);
    }
    let published = matches!(at, "unlinked" | "published" | "returned");
    let expected = match (published, op) {
        (true, "rewind") => (1, 10, 3),
        (true, "commit") => (3, 30, 3),
        (true, "offline") => (2, 10, 2),
        (false, "offline") => (1, 10, 1),
        _ => (2, 20, 2),
    };
    for _ in 0..2 {
        verify(&dir, expected.0, expected.1, expected.2);
        let after = files(root);
        if !published {
            assert_eq!(before, after);
        } else {
            assert_eq!(before[4..], after[4..]);
            let log = store.load_wal().unwrap();
            assert_eq!(log.len(), len + 1);
            let event = if op == "rewind" { "REWIND" } else { "COMMIT" };
            assert_eq!(log[len].get("op").unwrap().as_str(), Some(event));
        }
    }
    if (first && !published) || (op == "rewind" && published) {
        assert_eq!(store.rewind().unwrap_err().code, "W005_NO_REWIND");
    } else {
        store.rewind().unwrap();
        let prev = if op == "commit" && published { 2 } else { 1 };
        verify(&dir, prev, prev * 10, expected.2 + 1);
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn interrupted_publication() {
    if let Some(dir) = env::var_os("MIRAGE_CRASH_WORLD") {
        return worker(Path::new(&dir), &env::var("MIRAGE_CRASH_OP").unwrap());
    }
    for op in ["commit", "rewind", "offline"] {
        for at in [
            "begin",
            "undo",
            "previous",
            "snapshot",
            "manifest",
            "torn",
            "wal",
            "unlinked",
            "published",
            "returned",
        ] {
            if (op, at) != ("rewind", "previous") && (op, at) != ("offline", "snapshot") {
                scenario(op, at, None);
            }
        }
        for cut in [
            "restore_previous",
            "restore_snapshot",
            "restore_manifest",
            "restore_wal",
            "restored",
        ] {
            scenario(op, "torn", Some(cut));
        }
    }
}

#[test]
fn damaged_recovery_inputs_block_open_and_readers() {
    for file in [UNDO, "wal.jsonl"] {
        let dir = fixture(file, false);
        let store = WorldStore::open(&dir);
        interrupt(&dir, "commit", "wal");
        let path = store.dir().join(file);
        let original = fs::read(&path).unwrap();
        fs::write(&path, &original[..20]).unwrap();
        let before = files(store.dir());
        assert!(OrganismRuntime::open(&dir, 50, None).is_err());
        let err = store.load_snapshot().unwrap_err();
        assert_eq!(err.code, RECOVERY_ERROR);
        assert_eq!(err.message.matches("Checkpoint recovery required").count(), 1);
        assert_eq!(store.load_wal().unwrap_err().code, RECOVERY_ERROR);
        assert_eq!(store.load_manifest().unwrap_err().code, RECOVERY_ERROR);
        assert_eq!(before, files(store.dir()));
        fs::write(path, original).unwrap();
        assert_eq!(store.load_manifest().unwrap().version, 2);
        verify(&dir, 2, 20, 2);
        fs::remove_dir_all(dir).unwrap();
    }
}

#[test]
fn failed_write_rolls_back_before_unlock() {
    let dir = fixture("io", false);
    let store = WorldStore::open(&dir);
    let root = store.dir();
    let _guard = store.lock().unwrap();
    let before = files(root);
    let err = publish(root, || {
        atomic_write_json(&root.join("snapshot.json"), &snapshot(99))?;
        Err(MirageError::new("IO005_WRITE", "injected write error"))
    })
    .unwrap_err();
    assert_eq!(err.code, "IO005_WRITE");
    assert_eq!(before, files(root));
    assert!(!pending(root).unwrap());
    drop(_guard);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn commit_preflight_leaves_the_checkpoint_intact() {
    let dir = fixture("preflight", false);
    let mut rt = OrganismRuntime::open(&dir, 50, None).unwrap();
    let store = WorldStore::open(&dir);
    let hash = program(3).merkle_hash;
    let path = store.dir().join("cas").join(format!("{hash}.mirb"));
    let bytes = fs::read(&path).unwrap();
    fs::remove_file(&path).unwrap();
    let before = files(store.dir());
    assert_eq!(rt.commit_live().unwrap_err().code, "W008_CAS_MISS");
    assert_eq!(rt.active_bricks["f"].body.kind, IrKind::IntLit(2));
    assert_eq!(files(store.dir()), before);
    fs::write(path, bytes).unwrap();
    let mut m = store.load_manifest().unwrap();
    m.version = i64::MAX;
    store.save_manifest(&m).unwrap();
    let before = files(store.dir());
    assert_eq!(rt.commit_live().unwrap_err().code, "W001_MANIFEST");
    assert_eq!(files(store.dir()), before);
    assert!(!pending(store.dir()).unwrap());
    fs::remove_dir_all(dir).unwrap();
}
