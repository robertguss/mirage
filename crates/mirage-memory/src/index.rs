use crate::log::MemoryStore;
use crate::model::{
    Authority, EdgeOrigin, EdgeRel, FactEvent, FactOp, default_edge_id, mem_err, searchable_text,
};
use mirage_core::error::MirageError;
use rusqlite::{Connection, OptionalExtension, params};
use std::fs;
use std::path::Path;

const SCHEMA_SQL: &str = r#"
CREATE TABLE IF NOT EXISTS meta (
  k TEXT PRIMARY KEY,
  v TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
  id TEXT NOT NULL,
  tx INTEGER NOT NULL,
  kind TEXT NOT NULL,
  authority TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  searchable TEXT NOT NULL,
  valid_from INTEGER NOT NULL,
  valid_to INTEGER,
  recorded_at INTEGER NOT NULL,
  actor TEXT NOT NULL,
  retracted_tx INTEGER,
  PRIMARY KEY (id, tx)
);
CREATE INDEX IF NOT EXISTS idx_nodes_kind_auth ON nodes(kind, authority);
CREATE TABLE IF NOT EXISTS edges (
  edge_id TEXT NOT NULL,
  tx INTEGER NOT NULL,
  from_id TEXT NOT NULL,
  rel TEXT NOT NULL,
  to_id TEXT NOT NULL,
  label TEXT NOT NULL,
  origin TEXT NOT NULL,
  valid_from INTEGER NOT NULL,
  valid_to INTEGER,
  recorded_at INTEGER NOT NULL,
  actor TEXT NOT NULL,
  retracted_tx INTEGER,
  PRIMARY KEY (edge_id, tx)
);
CREATE INDEX IF NOT EXISTS idx_edges_from ON edges(from_id, tx);
CREATE INDEX IF NOT EXISTS idx_edges_to ON edges(to_id, tx);
CREATE VIRTUAL TABLE IF NOT EXISTS nodes_fts USING fts5(
  id UNINDEXED,
  kind UNINDEXED,
  searchable
);
"#;

pub fn sql_err(e: rusqlite::Error) -> MirageError {
    MirageError::new("M002_SQLITE", format!("SQLite error: {e}"))
}

pub fn open_connection(path: &Path) -> Result<Connection, MirageError> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|e| MirageError::new("IO010_WRITE", format!("mkdir failed: {e}")))?;
    }
    let conn = Connection::open(path).map_err(sql_err)?;
    conn.execute_batch(
        "PRAGMA journal_mode = WAL;
         PRAGMA synchronous = NORMAL;
         PRAGMA busy_timeout = 5000;",
    )
    .map_err(sql_err)?;
    conn.execute_batch(SCHEMA_SQL).map_err(sql_err)?;
    Ok(conn)
}

fn read_meta(conn: &Connection, key: &str) -> Result<Option<String>, MirageError> {
    conn.query_row("SELECT v FROM meta WHERE k = ?1", [key], |r| r.get(0))
        .optional()
        .map_err(sql_err)
}

#[allow(clippy::too_many_arguments)]
fn insert_node_row(
    conn: &Connection,
    id: &str,
    tx: i64,
    kind: &str,
    authority: &str,
    pjson: &str,
    search: &str,
    valid_from: i64,
    valid_to: Option<i64>,
    recorded_at: i64,
    actor: &str,
) -> Result<(), MirageError> {
    conn.execute(
        "INSERT OR REPLACE INTO nodes
         (id, tx, kind, authority, payload_json, searchable, valid_from, valid_to, recorded_at, actor, retracted_tx)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, NULL)",
        params![
            id, tx, kind, authority, pjson, search, valid_from, valid_to, recorded_at, actor
        ],
    )
    .map_err(sql_err)?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn insert_edge_row(
    conn: &Connection,
    edge_id: &str,
    tx: i64,
    from_id: &str,
    rel: &str,
    to_id: &str,
    label: &str,
    origin: &str,
    valid_from: i64,
    valid_to: Option<i64>,
    recorded_at: i64,
    actor: &str,
) -> Result<(), MirageError> {
    conn.execute(
        "INSERT OR REPLACE INTO edges
         (edge_id, tx, from_id, rel, to_id, label, origin, valid_from, valid_to, recorded_at, actor, retracted_tx)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, NULL)",
        params![
            edge_id, tx, from_id, rel, to_id, label, origin, valid_from, valid_to, recorded_at,
            actor
        ],
    )
    .map_err(sql_err)?;
    Ok(())
}

pub fn apply_event(conn: &Connection, ev: &FactEvent) -> Result<(), MirageError> {
    match &ev.op {
        FactOp::AssertNode {
            id,
            kind,
            authority,
            payload,
        } => insert_node_row(
            conn,
            id,
            ev.tx,
            kind.as_str(),
            authority.as_str(),
            &payload.to_compact_string(),
            &searchable_text(id, *kind, payload),
            ev.valid_from_ms,
            ev.valid_to_ms,
            ev.recorded_at_ms,
            &ev.actor,
        ),
        FactOp::AssertEdge {
            edge_id,
            from_id,
            rel,
            to_id,
            label,
            origin,
        } => insert_edge_row(
            conn,
            edge_id,
            ev.tx,
            from_id,
            rel.as_str(),
            to_id,
            label,
            origin.as_str(),
            ev.valid_from_ms,
            ev.valid_to_ms,
            ev.recorded_at_ms,
            &ev.actor,
        ),
        FactOp::Retract {
            target_kind,
            target_id,
            ..
        } => apply_retract(conn, target_kind, target_id, ev.tx),
        FactOp::Supersede {
            old_id,
            new_id,
            kind,
            authority,
            payload,
            rationale,
        } => apply_supersede(
            conn, ev, old_id, new_id, *kind, *authority, payload, rationale,
        ),
    }
}

fn apply_retract(
    conn: &Connection,
    target_kind: &str,
    target_id: &str,
    tx: i64,
) -> Result<(), MirageError> {
    if target_kind == "node" {
        conn.execute(
            "UPDATE nodes SET retracted_tx = ?1 WHERE id = ?2 AND retracted_tx IS NULL",
            params![tx, target_id],
        )
        .map_err(sql_err)?;
    } else {
        conn.execute(
            "UPDATE edges SET retracted_tx = ?1 WHERE edge_id = ?2 AND retracted_tx IS NULL",
            params![tx, target_id],
        )
        .map_err(sql_err)?;
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn apply_supersede(
    conn: &Connection,
    ev: &FactEvent,
    old_id: &str,
    new_id: &str,
    kind: crate::model::NodeKind,
    authority: Authority,
    payload: &mirage_core::json::JsonVal,
    rationale: &str,
) -> Result<(), MirageError> {
    let old_row: Option<(String, String, String, i64)> = conn
        .query_row(
            "SELECT kind, payload_json, searchable, valid_from FROM nodes
             WHERE id = ?1 AND retracted_tx IS NULL ORDER BY tx DESC LIMIT 1",
            [old_id],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
        )
        .optional()
        .map_err(sql_err)?;
    let (old_kind, old_payload, old_search, old_vf) =
        old_row.ok_or_else(|| mem_err(format!("Cannot supersede missing node '{old_id}'")))?;
    insert_node_row(
        conn,
        old_id,
        ev.tx,
        &old_kind,
        "superseded",
        &old_payload,
        &old_search,
        old_vf,
        Some(ev.valid_from_ms),
        ev.recorded_at_ms,
        &ev.actor,
    )?;
    insert_node_row(
        conn,
        new_id,
        ev.tx,
        kind.as_str(),
        authority.as_str(),
        &payload.to_compact_string(),
        &searchable_text(new_id, kind, payload),
        ev.valid_from_ms,
        ev.valid_to_ms,
        ev.recorded_at_ms,
        &ev.actor,
    )?;
    let edge_id = default_edge_id(new_id, EdgeRel::Supersedes, old_id, rationale);
    insert_edge_row(
        conn,
        &edge_id,
        ev.tx,
        new_id,
        "supersedes",
        old_id,
        rationale,
        EdgeOrigin::Explicit.as_str(),
        ev.valid_from_ms,
        None,
        ev.recorded_at_ms,
        &ev.actor,
    )
}

pub fn rebuild_fts(conn: &Connection) -> Result<(), MirageError> {
    conn.execute("DELETE FROM nodes_fts", []).map_err(sql_err)?;
    conn.execute(
        "INSERT INTO nodes_fts(id, kind, searchable)
         SELECT n.id, n.kind, n.searchable
         FROM nodes n
         INNER JOIN (SELECT id, MAX(tx) AS max_tx FROM nodes GROUP BY id) latest
           ON n.id = latest.id AND n.tx = latest.max_tx
         WHERE n.retracted_tx IS NULL",
        [],
    )
    .map_err(sql_err)?;
    Ok(())
}

pub fn sync_index(store: &MemoryStore) -> Result<Connection, MirageError> {
    let conn = open_connection(&store.index_path())?;
    let (facts, sha, byte_len) = store.read_facts()?;
    let cur_sha = read_meta(&conn, "facts_sha256")?;
    let cur_len = read_meta(&conn, "facts_len")?;
    if cur_sha.as_deref() == Some(sha.as_str())
        && cur_len.as_deref() == Some(byte_len.to_string().as_str())
    {
        return Ok(conn);
    }
    conn.execute_batch("BEGIN IMMEDIATE").map_err(sql_err)?;
    let res = (|| -> Result<(), MirageError> {
        conn.execute("DELETE FROM nodes", []).map_err(sql_err)?;
        conn.execute("DELETE FROM edges", []).map_err(sql_err)?;
        for ev in &facts {
            apply_event(&conn, ev)?;
        }
        rebuild_fts(&conn)?;
        let latest_tx = facts.last().map(|e| e.tx).unwrap_or(0);
        conn.execute(
            "INSERT OR REPLACE INTO meta(k, v) VALUES ('facts_sha256', ?1)",
            [&sha],
        )
        .map_err(sql_err)?;
        conn.execute(
            "INSERT OR REPLACE INTO meta(k, v) VALUES ('facts_len', ?1)",
            [byte_len.to_string()],
        )
        .map_err(sql_err)?;
        conn.execute(
            "INSERT OR REPLACE INTO meta(k, v) VALUES ('latest_tx', ?1)",
            [latest_tx.to_string()],
        )
        .map_err(sql_err)?;
        Ok(())
    })();
    match res {
        Ok(()) => {
            conn.execute_batch("COMMIT").map_err(sql_err)?;
            Ok(conn)
        }
        Err(e) => {
            let _ = conn.execute_batch("ROLLBACK");
            Err(e)
        }
    }
}
