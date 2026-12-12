use crate::cas::WorldManifest;
use mirage_core::error::MirageError;
use mirage_core::fs_lock::{atomic_write_bytes, sync_parent};
use mirage_core::json::parse_json;
use mirage_core::sha256::domain_hash_hex;
use std::fs::{self, File, OpenOptions};
use std::io::{self, ErrorKind};
use std::os::unix::fs::FileExt;
use std::path::Path;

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
    root.join(UNDO).try_exists().map_err(invalid)
}

fn check_boundary(wal: &File, len: u64) -> Result<(), MirageError> {
    let mut byte = [0];
    if len == 0 || wal.read_at(&mut byte, len - 1).map_err(invalid)? != 1 || byte != [b'\n'] {
        return Err(invalid("missing or incomplete WAL prefix"));
    }
    Ok(())
}

fn save_undo(root: &Path) -> Result<(), MirageError> {
    let read = |name| fs::read_to_string(root.join(name)).map_err(invalid);
    let world = read("world.json")?;
    let current = read("snapshot.json")?;
    let previous = optional(&root.join("snapshot_prev.json")).map_err(invalid)?;
    let manifest = WorldManifest::from_json(&parse_json(&world)?)?;
    parse_json(&current)?;
    if manifest.prev_active_hashes.is_some() || previous.is_some() {
        parse_json(previous.as_deref().unwrap_or(""))?;
    }
    let wal = File::open(root.join("wal.jsonl")).map_err(invalid)?;
    let len = wal.metadata().map_err(invalid)?.len();
    check_boundary(&wal, len)?;
    let body = format!(
        "{len} {} {}\n{world}{current}{}",
        world.len(),
        current.len(),
        previous.as_deref().unwrap_or("")
    );
    let digest = domain_hash_hex(DOMAIN, body.as_bytes());
    atomic_write_bytes(&root.join(UNDO), format!("{digest}\n{body}").as_bytes())
}

fn restore(root: &Path, record: &str) -> Result<(), MirageError> {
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
    let [len, world_len, current_len] = fields.as_slice() else {
        return Err(invalid("malformed undo header"));
    };
    let len = len.parse::<u64>().map_err(invalid)?;
    let (world, rest) = images
        .split_at_checked(world_len.parse().map_err(invalid)?)
        .ok_or_else(|| invalid("invalid manifest length"))?;
    let (current, previous) = rest
        .split_at_checked(current_len.parse().map_err(invalid)?)
        .ok_or_else(|| invalid("invalid snapshot length"))?;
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
    if let Some(record) = optional(&root.join(UNDO)).map_err(invalid)? {
        restore(root, &record).map_err(recovery_error)?;
    }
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
