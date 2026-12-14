use crate::index::{apply_event, rebuild_fts, sql_err, sync_index};
use crate::log::{MemoryStore, now_unix_ms};
use crate::model::{FactEvent, FactOp, NodeKind};
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_core::sha256::sha256_hex;
use rusqlite::{Connection, params};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

#[derive(Debug, Clone)]
pub struct NodeRow {
    pub id: String,
    pub tx: i64,
    pub kind: NodeKind,
    pub authority: String,
    pub payload: JsonVal,
    pub valid_from: i64,
    pub valid_to: Option<i64>,
    pub recorded_at: i64,
    pub actor: String,
}

#[derive(Debug, Clone)]
pub struct EdgeRow {
    pub edge_id: String,
    pub tx: i64,
    pub from_id: String,
    pub rel: String,
    pub to_id: String,
    pub label: String,
    pub origin: String,
}

#[derive(Debug, Clone, Default)]
pub struct ContextOptions {
    pub focus: Option<String>,
    pub depth: usize,
    pub as_of: Option<i64>,
    pub valid_at: Option<i64>,
    pub include_superseded: bool,
    pub compact: bool,
}

fn latest_tx(conn: &Connection) -> Result<i64, MirageError> {
    let n: i64 = conn
        .query_row(
            "SELECT COALESCE(MAX(tx), 0) FROM (
               SELECT tx FROM nodes
               UNION ALL SELECT tx FROM edges
               UNION ALL SELECT retracted_tx AS tx FROM nodes WHERE retracted_tx IS NOT NULL
               UNION ALL SELECT retracted_tx AS tx FROM edges WHERE retracted_tx IS NOT NULL
             )",
            [],
            |r| r.get(0),
        )
        .map_err(sql_err)?;
    Ok(n)
}

fn load_active_nodes(
    conn: &Connection,
    as_of: i64,
    valid_at: Option<i64>,
    include_superseded: bool,
) -> Result<Vec<NodeRow>, MirageError> {
    let mut stmt = conn
        .prepare(
            "SELECT n.id, n.tx, n.kind, n.authority, n.payload_json,
                    n.valid_from, n.valid_to, n.recorded_at, n.actor
             FROM nodes n
             INNER JOIN (
               SELECT id, MAX(tx) AS max_tx FROM nodes WHERE tx <= ?1 GROUP BY id
             ) latest ON n.id = latest.id AND n.tx = latest.max_tx
             WHERE (n.retracted_tx IS NULL OR n.retracted_tx > ?1)",
        )
        .map_err(sql_err)?;
    let rows = stmt
        .query_map([as_of], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, i64>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, String>(3)?,
                r.get::<_, String>(4)?,
                r.get::<_, i64>(5)?,
                r.get::<_, Option<i64>>(6)?,
                r.get::<_, i64>(7)?,
                r.get::<_, String>(8)?,
            ))
        })
        .map_err(sql_err)?;
    let mut out = Vec::new();
    for item in rows {
        let (id, tx, kstr, auth, pjson, vf, vt, rec, actor) = item.map_err(sql_err)?;
        if !include_superseded && auth == "superseded" {
            continue;
        }
        if let Some(v) = valid_at {
            if vf > v || vt.is_some_and(|end| end <= v) {
                continue;
            }
        } else if !include_superseded && vt.is_some() {
            continue;
        }
        let kind = NodeKind::parse(&kstr)?;
        let payload = parse_json(&pjson)?;
        out.push(NodeRow {
            id,
            tx,
            kind,
            authority: auth,
            payload,
            valid_from: vf,
            valid_to: vt,
            recorded_at: rec,
            actor,
        });
    }
    Ok(out)
}

fn load_active_edges(
    conn: &Connection,
    as_of: i64,
    valid_at: Option<i64>,
) -> Result<Vec<EdgeRow>, MirageError> {
    let mut stmt = conn
        .prepare(
            "SELECT e.edge_id, e.tx, e.from_id, e.rel, e.to_id, e.label, e.origin,
                    e.valid_from, e.valid_to
             FROM edges e
             INNER JOIN (
               SELECT edge_id, MAX(tx) AS max_tx FROM edges WHERE tx <= ?1 GROUP BY edge_id
             ) latest ON e.edge_id = latest.edge_id AND e.tx = latest.max_tx
             WHERE (e.retracted_tx IS NULL OR e.retracted_tx > ?1)",
        )
        .map_err(sql_err)?;
    let rows = stmt
        .query_map([as_of], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, i64>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, String>(3)?,
                r.get::<_, String>(4)?,
                r.get::<_, String>(5)?,
                r.get::<_, String>(6)?,
                r.get::<_, i64>(7)?,
                r.get::<_, Option<i64>>(8)?,
            ))
        })
        .map_err(sql_err)?;
    let mut out = Vec::new();
    for item in rows {
        let (edge_id, tx, from_id, rel, to_id, label, origin, vf, vt) = item.map_err(sql_err)?;
        if let Some(v) = valid_at {
            if vf > v || vt.is_some_and(|end| end <= v) {
                continue;
            }
        } else if vt.is_some() {
            continue;
        }
        out.push(EdgeRow {
            edge_id,
            tx,
            from_id,
            rel,
            to_id,
            label,
            origin,
        });
    }
    Ok(out)
}

fn impl_drift_status(root: &Path, node: &NodeRow) -> Option<(&'static str, Option<String>)> {
    if node.kind != NodeKind::ImplLink {
        return None;
    }
    let rel_path = node.payload.get("path").and_then(JsonVal::as_str)?;
    let recorded = node
        .payload
        .get("sha256")
        .and_then(JsonVal::as_str)
        .unwrap_or("");
    let full = root.join(rel_path);
    match fs::read(&full) {
        Ok(bytes) => {
            let current = sha256_hex(&bytes);
            if recorded.is_empty() || current == recorded {
                Some(("fresh", Some(current)))
            } else {
                Some(("changed", Some(current)))
            }
        }
        Err(_) => Some(("missing", None)),
    }
}

fn node_to_json(root: &Path, n: &NodeRow) -> JsonVal {
    let mut fields = vec![
        ("id", JsonVal::Str(n.id.clone())),
        ("kind", JsonVal::Str(n.kind.as_str().to_string())),
        ("authority", JsonVal::Str(n.authority.clone())),
        ("tx", JsonVal::Int(n.tx)),
        ("valid_from_ms", JsonVal::Int(n.valid_from)),
        (
            "valid_to_ms",
            match n.valid_to {
                Some(t) => JsonVal::Int(t),
                None => JsonVal::Null,
            },
        ),
        ("recorded_at_ms", JsonVal::Int(n.recorded_at)),
        ("actor", JsonVal::Str(n.actor.clone())),
        ("payload", n.payload.clone()),
    ];
    if let Some((status, current_sha)) = impl_drift_status(root, n) {
        fields.push(("drift_status", JsonVal::Str(status.to_string())));
        if let Some(sha) = current_sha {
            fields.push(("current_sha256", JsonVal::Str(sha)));
        }
    }
    JsonVal::obj(fields)
}

fn edge_to_json(e: &EdgeRow) -> JsonVal {
    JsonVal::obj(vec![
        ("edge_id", JsonVal::Str(e.edge_id.clone())),
        ("tx", JsonVal::Int(e.tx)),
        ("from_id", JsonVal::Str(e.from_id.clone())),
        ("rel", JsonVal::Str(e.rel.clone())),
        ("to_id", JsonVal::Str(e.to_id.clone())),
        ("label", JsonVal::Str(e.label.clone())),
        ("origin", JsonVal::Str(e.origin.clone())),
    ])
}

fn node_to_compact_json(root: &Path, n: &NodeRow) -> JsonVal {
    let mut fields = vec![
        ("id", JsonVal::Str(n.id.clone())),
        ("kind", JsonVal::Str(n.kind.as_str().to_string())),
        ("authority", JsonVal::Str(n.authority.clone())),
        ("payload", n.payload.clone()),
    ];
    if let Some((status, _)) = impl_drift_status(root, n)
        && status != "fresh"
    {
        fields.push(("drift_status", JsonVal::Str(status.to_string())));
    }
    JsonVal::obj(fields)
}

fn edge_to_compact_json(e: &EdgeRow) -> JsonVal {
    let mut items = vec![
        JsonVal::Str(e.from_id.clone()),
        JsonVal::Str(e.rel.clone()),
        JsonVal::Str(e.to_id.clone()),
    ];
    if !e.label.is_empty() {
        items.push(JsonVal::Str(e.label.clone()));
    }
    JsonVal::Arr(items)
}

fn sanitize_fts_query(raw: &str) -> String {
    let tokens: Vec<String> = raw
        .split(|c: char| !c.is_ascii_alphanumeric() && c != '_')
        .filter(|t| !t.is_empty())
        .map(|t| format!("\"{t}\""))
        .collect();
    tokens.join(" OR ")
}

fn find_seeds(
    conn: &Connection,
    active_ids: &BTreeSet<String>,
    focus: &str,
) -> Result<Vec<String>, MirageError> {
    let trimmed = focus.trim();
    if active_ids.contains(trimmed) {
        return Ok(vec![trimmed.to_string()]);
    }
    let mut seeds = Vec::new();
    let fts_q = sanitize_fts_query(trimmed);
    if !fts_q.is_empty()
        && let Ok(mut stmt) = conn.prepare(
            "SELECT id FROM nodes_fts WHERE nodes_fts MATCH ?1 ORDER BY bm25(nodes_fts) LIMIT 20",
        )
        && let Ok(rows) = stmt.query_map([&fts_q], |r| r.get::<_, String>(0))
    {
        for id in rows.flatten() {
            if active_ids.contains(&id) && !seeds.contains(&id) {
                seeds.push(id);
            }
        }
    }
    if seeds.is_empty() {
        let like = format!("%{}%", trimmed.to_ascii_lowercase());
        let mut stmt = conn
            .prepare("SELECT DISTINCT id FROM nodes WHERE lower(id) LIKE ?1 OR lower(searchable) LIKE ?1 LIMIT 20")
            .map_err(sql_err)?;
        let rows = stmt
            .query_map([&like], |r| r.get::<_, String>(0))
            .map_err(sql_err)?;
        for id in rows.flatten() {
            if active_ids.contains(&id) && !seeds.contains(&id) {
                seeds.push(id);
            }
        }
    }
    Ok(seeds)
}

fn traverse_hops(
    conn: &Connection,
    seeds: &[String],
    as_of: i64,
    depth: usize,
) -> Result<BTreeSet<String>, MirageError> {
    let mut visited: BTreeSet<String> = seeds.iter().cloned().collect();
    if seeds.is_empty() || depth == 0 {
        return Ok(visited);
    }
    let max_depth = depth.min(5) as i64;
    let mut stmt = conn
        .prepare(
            "WITH RECURSIVE active_e AS (
               SELECT e.from_id, e.to_id
               FROM edges e
               INNER JOIN (
                 SELECT edge_id, MAX(tx) AS max_tx FROM edges WHERE tx <= ?1 GROUP BY edge_id
               ) l ON e.edge_id = l.edge_id AND e.tx = l.max_tx
               WHERE (e.retracted_tx IS NULL OR e.retracted_tx > ?1)
                 AND e.valid_to IS NULL
             ),
             walk(node_id, d) AS (
               SELECT ?2, 0
               UNION
               SELECT CASE WHEN ae.from_id = w.node_id THEN ae.to_id ELSE ae.from_id END, w.d + 1
               FROM walk w
               JOIN active_e ae ON ae.from_id = w.node_id OR ae.to_id = w.node_id
               WHERE w.d < ?3
             )
             SELECT DISTINCT node_id FROM walk",
        )
        .map_err(sql_err)?;
    for seed in seeds {
        let rows = stmt
            .query_map(params![as_of, seed, max_depth], |r| r.get::<_, String>(0))
            .map_err(sql_err)?;
        for id in rows.flatten() {
            visited.insert(id);
        }
    }
    Ok(visited)
}

pub fn memory_status(store: &MemoryStore) -> Result<JsonVal, MirageError> {
    let conn = sync_index(store)?;
    let tx = latest_tx(&conn)?;
    let nodes = load_active_nodes(&conn, tx, None, false)?;
    let edges = load_active_edges(&conn, tx, None)?;
    let mut by_kind: BTreeMap<&'static str, i64> = BTreeMap::new();
    let mut open_questions = 0i64;
    let mut drifted = 0i64;
    for n in &nodes {
        *by_kind.entry(n.kind.as_str()).or_insert(0) += 1;
        if n.kind == NodeKind::Question
            && n.payload.get("status").and_then(JsonVal::as_str) != Some("resolved")
        {
            open_questions += 1;
        }
        if let Some((st, _)) = impl_drift_status(store.root(), n)
            && st != "fresh"
        {
            drifted += 1;
        }
    }
    let (_, sha, _) = store.read_facts()?;
    let owner_locked = store.read_owner_hash()?.is_some();
    let kind_obj = JsonVal::obj(
        by_kind
            .into_iter()
            .map(|(k, v)| (k, JsonVal::Int(v)))
            .collect(),
    );
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("latest_tx", JsonVal::Int(tx)),
        ("active_nodes", JsonVal::Int(nodes.len() as i64)),
        ("active_edges", JsonVal::Int(edges.len() as i64)),
        ("open_questions", JsonVal::Int(open_questions)),
        ("drifted_impl_links", JsonVal::Int(drifted)),
        ("by_kind", kind_obj),
        ("owner_locked", JsonVal::Bool(owner_locked)),
        ("facts_sha256", JsonVal::Str(sha)),
    ]))
}

fn serialize_context_graph(
    root: &Path,
    picked: &[&NodeRow],
    all_edges: &[EdgeRow],
    compact: bool,
) -> (Vec<JsonVal>, Vec<JsonVal>, Vec<JsonVal>) {
    let picked_ids: BTreeSet<&str> = picked.iter().map(|n| n.id.as_str()).collect();
    let mut drifted_ids = Vec::new();
    let nodes_json = picked
        .iter()
        .map(|n| {
            if let Some((st, _)) = impl_drift_status(root, n)
                && st != "fresh"
            {
                drifted_ids.push(JsonVal::Str(n.id.clone()));
            }
            if compact {
                node_to_compact_json(root, n)
            } else {
                node_to_json(root, n)
            }
        })
        .collect();
    let edges_json = all_edges
        .iter()
        .filter(|e| {
            picked_ids.contains(e.from_id.as_str()) && picked_ids.contains(e.to_id.as_str())
        })
        .map(|e| {
            if compact {
                edge_to_compact_json(e)
            } else {
                edge_to_json(e)
            }
        })
        .collect();
    (nodes_json, edges_json, drifted_ids)
}

pub fn memory_context(store: &MemoryStore, opts: &ContextOptions) -> Result<JsonVal, MirageError> {
    let conn = sync_index(store)?;
    let as_of = match opts.as_of {
        Some(t) => t,
        None => latest_tx(&conn)?,
    };
    let all_nodes = load_active_nodes(&conn, as_of, opts.valid_at, opts.include_superseded)?;
    let all_edges = load_active_edges(&conn, as_of, opts.valid_at)?;
    let active_ids: BTreeSet<String> = all_nodes.iter().map(|n| n.id.clone()).collect();
    let depth = if opts.depth == 0 { 2 } else { opts.depth };
    let (seeds, selected_ids) = match opts.focus.as_deref().map(str::trim) {
        Some(q) if !q.is_empty() => {
            let s = find_seeds(&conn, &active_ids, q)?;
            let reach = traverse_hops(&conn, &s, as_of, depth)?;
            (s, reach)
        }
        _ => (Vec::new(), active_ids.clone()),
    };
    let mut picked: Vec<&NodeRow> = all_nodes
        .iter()
        .filter(|n| selected_ids.contains(&n.id))
        .collect();
    picked.sort_by(|a, b| {
        a.kind
            .sort_rank()
            .cmp(&b.kind.sort_rank())
            .then_with(|| a.id.cmp(&b.id))
    });
    let (nodes_json, edges_json, drifted_ids) =
        serialize_context_graph(store.root(), &picked, &all_edges, opts.compact);
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("as_of_tx", JsonVal::Int(as_of)),
        (
            "focus",
            match &opts.focus {
                Some(f) => JsonVal::Str(f.clone()),
                None => JsonVal::Null,
            },
        ),
        (
            "seeds",
            JsonVal::Arr(seeds.into_iter().map(JsonVal::Str).collect()),
        ),
        ("nodes", JsonVal::Arr(nodes_json)),
        ("edges", JsonVal::Arr(edges_json)),
        ("drifted_impl_links", JsonVal::Arr(drifted_ids)),
    ]))
}

fn drift_link_json(n: &NodeRow, status: &str, current_sha: Option<String>) -> JsonVal {
    JsonVal::obj(vec![
        ("id", JsonVal::Str(n.id.clone())),
        (
            "path",
            JsonVal::Str(
                n.payload
                    .get("path")
                    .and_then(JsonVal::as_str)
                    .unwrap_or("")
                    .to_string(),
            ),
        ),
        ("status", JsonVal::Str(status.to_string())),
        ("authority", JsonVal::Str(n.authority.clone())),
        (
            "requires_owner_to_retire",
            JsonVal::Bool(n.authority == "authorized" || n.authority == "superseded"),
        ),
        (
            "recorded_sha256",
            JsonVal::Str(
                n.payload
                    .get("sha256")
                    .and_then(JsonVal::as_str)
                    .unwrap_or("")
                    .to_string(),
            ),
        ),
        (
            "current_sha256",
            match current_sha {
                Some(s) => JsonVal::Str(s),
                None => JsonVal::Null,
            },
        ),
    ])
}

pub fn memory_drift(store: &MemoryStore) -> Result<JsonVal, MirageError> {
    let conn = sync_index(store)?;
    let tx = latest_tx(&conn)?;
    let all_nodes = load_active_nodes(&conn, tx, None, false)?;
    let mut drifted_links = Vec::new();
    let mut drifted_seeds = Vec::new();
    for n in &all_nodes {
        if let Some((status, current_sha)) = impl_drift_status(store.root(), n)
            && status != "fresh"
        {
            drifted_seeds.push(n.id.clone());
            drifted_links.push(drift_link_json(n, status, current_sha));
        }
    }
    let reach = traverse_hops(&conn, &drifted_seeds, tx, 2)?;
    let affected: Vec<JsonVal> = all_nodes
        .iter()
        .filter(|n| n.kind != NodeKind::ImplLink && reach.contains(&n.id))
        .map(|n| {
            JsonVal::obj(vec![
                ("id", JsonVal::Str(n.id.clone())),
                ("kind", JsonVal::Str(n.kind.as_str().to_string())),
                ("authority", JsonVal::Str(n.authority.clone())),
            ])
        })
        .collect();
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(drifted_links.is_empty())),
        ("drifted_count", JsonVal::Int(drifted_links.len() as i64)),
        ("drifted_impl_links", JsonVal::Arr(drifted_links)),
        ("affected_nodes", JsonVal::Arr(affected)),
    ]))
}

pub fn memory_speculate(
    store: &MemoryStore,
    mut candidates: Vec<FactEvent>,
) -> Result<JsonVal, MirageError> {
    let conn = sync_index(store)?;
    let base_tx = latest_tx(&conn)?;
    let before_nodes = load_active_nodes(&conn, base_tx, None, false)?;
    let now = now_unix_ms();
    conn.execute_batch("SAVEPOINT mirage_speculate")
        .map_err(sql_err)?;
    let result = (|| -> Result<JsonVal, MirageError> {
        let mut cur_tx = base_tx;
        let mut touched = BTreeSet::new();
        for ev in &mut candidates {
            cur_tx += 1;
            ev.tx = cur_tx;
            if ev.recorded_at_ms <= 0 {
                ev.recorded_at_ms = now;
            }
            if ev.valid_from_ms <= 0 {
                ev.valid_from_ms = ev.recorded_at_ms;
            }
            collect_touched(&ev.op, &mut touched);
            apply_event(&conn, ev)?;
        }
        rebuild_fts(&conn)?;
        let after_nodes = load_active_nodes(&conn, cur_tx, None, false)?;
        let seed_vec: Vec<String> = touched.into_iter().collect();
        let blast = traverse_hops(&conn, &seed_vec, cur_tx, 3)?;
        Ok(build_speculate_response(
            store.root(),
            base_tx,
            cur_tx,
            &before_nodes,
            &after_nodes,
            &seed_vec,
            &blast,
        ))
    })();
    let _ = conn.execute_batch("ROLLBACK TO mirage_speculate; RELEASE mirage_speculate;");
    result
}

fn build_speculate_response(
    root: &Path,
    base_tx: i64,
    cur_tx: i64,
    before_nodes: &[NodeRow],
    after_nodes: &[NodeRow],
    seeds: &[String],
    blast: &BTreeSet<String>,
) -> JsonVal {
    let before_map: BTreeMap<&str, &NodeRow> =
        before_nodes.iter().map(|n| (n.id.as_str(), n)).collect();
    let after_map: BTreeMap<&str, &NodeRow> =
        after_nodes.iter().map(|n| (n.id.as_str(), n)).collect();
    let mut added_ids = Vec::new();
    let mut added_details = Vec::new();
    let mut modified_details = Vec::new();
    for (id, after) in &after_map {
        match before_map.get(id) {
            None => {
                added_ids.push(JsonVal::Str((*id).to_string()));
                added_details.push(node_to_json(root, after));
            }
            Some(before)
                if before.authority != after.authority
                    || before.payload.to_compact_string() != after.payload.to_compact_string() =>
            {
                modified_details.push(JsonVal::obj(vec![
                    ("id", JsonVal::Str((*id).to_string())),
                    ("before", node_to_json(root, before)),
                    ("after", node_to_json(root, after)),
                ]));
            }
            Some(_) => {}
        }
    }
    let mut removed_ids = Vec::new();
    let mut removed_details = Vec::new();
    for (id, before) in &before_map {
        if !after_map.contains_key(id) {
            removed_ids.push(JsonVal::Str((*id).to_string()));
            removed_details.push(node_to_json(root, before));
        }
    }
    let affected: Vec<JsonVal> = after_nodes
        .iter()
        .filter(|n| blast.contains(&n.id))
        .map(|n| node_to_json(root, n))
        .collect();
    JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("speculative_only", JsonVal::Bool(true)),
        ("base_tx", JsonVal::Int(base_tx)),
        ("simulated_tx", JsonVal::Int(cur_tx)),
        ("added_nodes", JsonVal::Arr(added_ids)),
        ("added_node_details", JsonVal::Arr(added_details)),
        ("removed_or_superseded_nodes", JsonVal::Arr(removed_ids)),
        ("removed_node_details", JsonVal::Arr(removed_details)),
        ("modified_nodes", JsonVal::Arr(modified_details)),
        (
            "touched_ids",
            JsonVal::Arr(seeds.iter().cloned().map(JsonVal::Str).collect()),
        ),
        ("blast_radius_nodes", JsonVal::Arr(affected)),
    ])
}

fn collect_touched(op: &FactOp, out: &mut BTreeSet<String>) {
    match op {
        FactOp::AssertNode { id, .. } => {
            out.insert(id.clone());
        }
        FactOp::AssertEdge { from_id, to_id, .. } => {
            out.insert(from_id.clone());
            out.insert(to_id.clone());
        }
        FactOp::Retract {
            target_kind,
            target_id,
            ..
        } if target_kind == "node" => {
            out.insert(target_id.clone());
        }
        FactOp::Supersede { old_id, new_id, .. } => {
            out.insert(old_id.clone());
            out.insert(new_id.clone());
        }
        _ => {}
    }
}
