use crate::cas::WorldManifest;
use mirage_core::error::MirageError;
use mirage_core::fs_lock::{atomic_write_bytes, sync_parent};
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::domain_hash_hex;
use std::fs::{self, File, OpenOptions};
use std::io::{self, ErrorKind, Write};
use std::os::unix::fs::FileExt;
use std::path::Path;

const REDO: &str = "admission.redo";
const ADMISSION: &str = "mirage.admission.redo.v1";
const UNDO: &str = "checkpoint.undo";
const DOMAIN: &str = "mirage.checkpoint.undo.v1";
const RECOVERY_ERROR: &str = "W012_RECOVERY";

fn invalid(msg: impl ToString) -> MirageError {
    MirageError::new(
        RECOVERY_ERROR,
        format!("Checkpoint recovery required: {}", msg.to_string()),
    )
}

fn recovery_error(err: MirageError) -> MirageError {
    if err.code == RECOVERY_ERROR {
        err
    } else {
        invalid(err)
    }
}

fn optional(path: &Path) -> io::Result<Option<String>> {
    match fs::read_to_string(path) {
        Ok(s) => Ok(Some(s)),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(None),
        Err(e) => Err(e),
    }
}

pub(crate) fn pending(root: &Path) -> Result<bool, MirageError> {
    Ok(root.join(UNDO).try_exists().map_err(invalid)?
        || root.join(REDO).try_exists().map_err(invalid)?)
}

fn check_boundary(wal: &File, len: u64) -> Result<(), MirageError> {
    let mut byte = [0];
    if len == 0 || wal.read_at(&mut byte, len - 1).map_err(invalid)? != 1 || byte != *b"\n" {
        return Err(invalid("missing or incomplete WAL prefix"));
    }
    Ok(())
}

fn save_undo(root: &Path) -> Result<(), MirageError> {
    let read = |name| fs::read_to_string(root.join(name)).map_err(invalid);
    let world = read("world.json")?;
    let current = read("snapshot.json")?;
    let scars = read("scars.json")?;
    let previous = optional(&root.join("snapshot_prev.json")).map_err(invalid)?;
    let manifest = WorldManifest::from_json(&parse_json(&world)?)?;
    parse_json(&current)?;
    parse_json(&scars)?;
    if manifest.prev_active_hashes.is_some() || previous.is_some() {
        parse_json(previous.as_deref().unwrap_or(""))?;
    }
    let wal = File::open(root.join("wal.jsonl")).map_err(invalid)?;
    let len = wal.metadata().map_err(invalid)?.len();
    check_boundary(&wal, len)?;
    let body = format!(
        "{len} {} {} {}\n{world}{current}{scars}{}",
        world.len(),
        current.len(),
        scars.len(),
        previous.as_deref().unwrap_or("")
    );
    let digest = domain_hash_hex(DOMAIN, body.as_bytes());
    atomic_write_bytes(&root.join(UNDO), format!("{digest}\n{body}").as_bytes())
}

fn parse_undo_record(record: &str) -> Result<(u64, &str, &str, &str, &str), MirageError> {
    let (digest, body) = record
        .split_once('\n')
        .ok_or_else(|| invalid("missing checksum"))?;
    if domain_hash_hex(DOMAIN, body.as_bytes()) != digest {
        return Err(invalid("undo checksum mismatch"));
    }
    let (header, images) = body
        .split_once('\n')
        .ok_or_else(|| invalid("missing undo header"))?;
    let fields: Vec<_> = header.split(' ').collect();
    let [len, world_len, current_len, scars_len] = fields.as_slice() else {
        return Err(invalid("malformed undo header"));
    };
    let len = len.parse::<u64>().map_err(invalid)?;
    let (world, rest) = images
        .split_at_checked(world_len.parse().map_err(invalid)?)
        .ok_or_else(|| invalid("invalid manifest length"))?;
    let (current, rest) = rest
        .split_at_checked(current_len.parse().map_err(invalid)?)
        .ok_or_else(|| invalid("invalid snapshot length"))?;
    let (scars, previous) = rest
        .split_at_checked(scars_len.parse().map_err(invalid)?)
        .ok_or_else(|| invalid("invalid scars length"))?;
    Ok((len, world, current, scars, previous))
}

fn restore(root: &Path, record: &str) -> Result<(), MirageError> {
    let (len, world, current, scars, previous) = parse_undo_record(record)?;
    let wal = OpenOptions::new()
        .read(true)
        .write(true)
        .open(root.join("wal.jsonl"))
        .map_err(invalid)?;
    check_boundary(&wal, len)?;
    let prev_path = root.join("snapshot_prev.json");
    if previous.is_empty() {
        match fs::remove_file(&prev_path) {
            Ok(()) => sync_parent(&prev_path)?,
            Err(e) if e.kind() == ErrorKind::NotFound => (),
            Err(e) => return Err(invalid(e)),
        }
    } else {
        atomic_write_bytes(&prev_path, previous.as_bytes())?;
    }
    boundary("restore_previous");
    atomic_write_bytes(&root.join("scars.json"), scars.as_bytes())?;
    atomic_write_bytes(&root.join("snapshot.json"), current.as_bytes())?;
    boundary("restore_snapshot");
    atomic_write_bytes(&root.join("world.json"), world.as_bytes())?;
    boundary("restore_manifest");
    wal.set_len(len).map_err(invalid)?;
    wal.sync_all().map_err(invalid)?;
    boundary("restore_wal");
    fs::remove_file(root.join(UNDO)).map_err(invalid)?;
    sync_parent(&root.join(UNDO))?;
    boundary("restored");
    Ok(())
}

pub(crate) fn recover(root: &Path) -> Result<(), MirageError> {
    let redo = optional(&root.join(REDO)).map_err(invalid)?;
    if let Some(record) = optional(&root.join(UNDO)).map_err(invalid)? {
        if redo.is_some() {
            return Err(invalid("conflicting recovery records"));
        }
        restore(root, &record).map_err(recovery_error)?;
    } else if let Some(record) = redo {
        sync_parent(&root.join(REDO)).map_err(recovery_error)?;
        finish_admission(root, &record).map_err(recovery_error)?;
    }
    Ok(())
}

pub(crate) fn admit(
    root: &Path,
    scars: &JsonVal,
    manifest: &JsonVal,
    snapshot: Option<&JsonVal>,
    entry: &JsonVal,
) -> Result<(), MirageError> {
    let wal = File::open(root.join("wal.jsonl")).map_err(invalid)?;
    let len = wal.metadata().map_err(invalid)?.len();
    check_boundary(&wal, len)?;
    let mut body = format!("{len}\n");
    for value in [Some(scars), Some(manifest), snapshot, Some(entry)] {
        if let Some(v) = value {
            let line = v.to_compact_string();
            parse_json(&line)?;
            body.push_str(&line);
        }
        body.push('\n');
    }
    let digest = domain_hash_hex(ADMISSION, body.as_bytes());
    let record = format!("{digest}\n{body}");
    boundary("before_admission");
    atomic_write_bytes(&root.join(REDO), record.as_bytes()).map_err(recovery_error)?;
    boundary("admission");
    finish_admission(root, &record).map_err(recovery_error)
}

fn finish_admission(root: &Path, record: &str) -> Result<(), MirageError> {
    let (digest, body) = record
        .split_once('\n')
        .ok_or_else(|| invalid("missing admission checksum"))?;
    if domain_hash_hex(ADMISSION, body.as_bytes()) != digest {
        return Err(invalid("admission checksum mismatch"));
    }
    let fields: Vec<_> = body.lines().collect();
    let [offset, scars, manifest, snapshot, entry] = fields.as_slice() else {
        return Err(invalid("malformed admission record"));
    };
    let offset = offset.parse::<u64>().map_err(invalid)?;
    let line = format!("{entry}\n");
    let mut wal = OpenOptions::new()
        .read(true)
        .append(true)
        .open(root.join("wal.jsonl"))
        .map_err(invalid)?;
    check_boundary(&wal, offset)?;
    let tail = wal
        .metadata()
        .map_err(invalid)?
        .len()
        .checked_sub(offset)
        .filter(|&n| n <= line.len() as u64)
        .ok_or_else(|| invalid("unexpected admission log length"))?;
    let mut existing = vec![0; tail as usize];
    wal.read_exact_at(&mut existing, offset).map_err(invalid)?;
    if !line.as_bytes().starts_with(&existing) {
        return Err(invalid("unexpected admission log suffix"));
    }
    let replace =
        |name, value| atomic_write_bytes(&root.join(name), format!("{value}\n").as_bytes());
    replace("scars.json", scars)?;
    boundary("admit_scars");
    replace("world.json", manifest)?;
    boundary("admit_manifest");
    wal.write_all(&line.as_bytes()[existing.len()..])
        .map_err(invalid)?;
    wal.sync_all().map_err(invalid)?;
    boundary("admit_wal");
    if !snapshot.is_empty() {
        replace("snapshot.json", snapshot)?;
        boundary("admit_snapshot");
    }
    fs::remove_file(root.join(REDO)).map_err(invalid)?;
    sync_parent(&root.join(REDO))?;
    boundary("admitted");
    Ok(())
}

pub(crate) fn publish(
    root: &Path,
    update: impl FnOnce() -> Result<(), MirageError>,
) -> Result<(), MirageError> {
    boundary("begin");
    save_undo(root).map_err(recovery_error)?;
    boundary("undo");
    let undo = root.join(UNDO);
    if let Err(e) = update().and_then(|()| fs::remove_file(&undo).map_err(invalid)) {
        recover(root)?;
        return Err(e);
    }
    boundary("unlinked");
    sync_parent(&undo).map_err(invalid)?;
    boundary("published");
    Ok(())
}

pub(crate) fn boundary(_name: &str) {
    #[cfg(test)]
    if std::env::var("MIRAGE_CRASH_AT").as_deref() == Ok(_name) {
        std::process::exit(86);
    }
}

#[cfg(test)]
mod tests;
