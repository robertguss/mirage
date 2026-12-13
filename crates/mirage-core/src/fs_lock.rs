use crate::error::MirageError;
use crate::json::JsonVal;
use std::fs::{self, File, OpenOptions};
use std::io::Write;
use std::os::unix::io::AsRawFd;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

const LOCK_EX: i32 = 2;
const LOCK_UN: i32 = 8;

unsafe extern "C" {
    fn flock(fd: i32, operation: i32) -> i32;
}

pub struct FileLock {
    file: File,
}

impl FileLock {
    pub fn acquire(lock_path: &Path) -> Result<Self, MirageError> {
        if let Some(parent) = lock_path.parent() {
            fs::create_dir_all(parent).map_err(|e| {
                MirageError::new("IO001_DIR", format!("create_dir_all failed: {e}"))
            })?;
        }
        let file = OpenOptions::new()
            .create(true)
            .read(true)
            .write(true)
            .truncate(false)
            .open(lock_path)
            .map_err(|e| MirageError::new("IO002_LOCK_OPEN", format!("lock open failed: {e}")))?;
        let rc = unsafe { flock(file.as_raw_fd(), LOCK_EX) };
        if rc != 0 {
            return Err(MirageError::new(
                "IO003_LOCK_ACQUIRE",
                "flock LOCK_EX failed",
            ));
        }
        Ok(Self { file })
    }
}

impl Drop for FileLock {
    fn drop(&mut self) {
        let _ = unsafe { flock(self.file.as_raw_fd(), LOCK_UN) };
    }
}

pub fn atomic_write_bytes(path: &Path, data: &[u8]) -> Result<(), MirageError> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|e| MirageError::new("IO001_DIR", format!("create_dir_all failed: {e}")))?;
    }
    let pid = std::process::id();
    let nanos = now_unix_nanos();
    let file_name = path
        .file_name()
        .and_then(|s| s.to_str())
        .ok_or_else(|| MirageError::new("IO004_PATH", "Invalid target file path"))?;
    let tmp = path.with_file_name(format!(".{file_name}.{pid}.{nanos}.tmp"));
    let mut fh = File::create(&tmp)
        .map_err(|e| MirageError::new("IO005_WRITE", format!("tmp create failed: {e}")))?;
    fh.write_all(data)
        .map_err(|e| MirageError::new("IO005_WRITE", format!("tmp write failed: {e}")))?;
    fh.sync_all()
        .map_err(|e| MirageError::new("IO006_SYNC", format!("tmp sync failed: {e}")))?;
    drop(fh);
    fs::rename(&tmp, path)
        .map_err(|e| MirageError::new("IO007_RENAME", format!("atomic rename failed: {e}")))?;
    sync_parent(path)
}

pub fn sync_parent(path: &Path) -> Result<(), MirageError> {
    let dir = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    File::open(dir)
        .and_then(|fh| fh.sync_all())
        .map_err(|e| MirageError::new("IO006_SYNC", format!("directory sync failed: {e}")))
}

pub fn atomic_write_json(path: &Path, val: &JsonVal) -> Result<(), MirageError> {
    let mut text = val.to_pretty_string();
    text.push('\n');
    atomic_write_bytes(path, text.as_bytes())
}

pub fn append_jsonl(path: &Path, val: &JsonVal) -> Result<(), MirageError> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|e| MirageError::new("IO001_DIR", format!("create_dir_all failed: {e}")))?;
    }
    let mut fh = OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map_err(|e| MirageError::new("IO008_APPEND", format!("append open failed: {e}")))?;
    let mut line = val.to_compact_string();
    line.push('\n');
    fh.write_all(line.as_bytes())
        .map_err(|e| MirageError::new("IO008_APPEND", format!("append write failed: {e}")))?;
    fh.sync_all()
        .map_err(|e| MirageError::new("IO006_SYNC", format!("append sync failed: {e}")))?;
    Ok(())
}

pub fn now_unix_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0)
}

fn now_unix_nanos() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0)
}
