use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use mirage_memory::log::MemoryStore;
use mirage_memory::model::{FactEvent, mem_err};
use mirage_memory::query::{
    ContextOptions, memory_context, memory_drift, memory_speculate, memory_status,
};
use std::path::Path;

pub fn parse_events_input(raw: &str) -> Result<Vec<FactEvent>, MirageError> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err(mem_err("Empty memory event input"));
    }
    if let Ok(jv) = parse_json(trimmed) {
        if let Some(arr) = jv.as_arr() {
            return arr.iter().map(FactEvent::from_json).collect();
        }
        return Ok(vec![FactEvent::from_json(&jv)?]);
    }
    let mut events = Vec::new();
    for (idx, line) in trimmed.lines().enumerate() {
        let l = line.trim();
        if l.is_empty() {
            continue;
        }
        let jv = parse_json(l).map_err(|e| {
            mem_err(format!(
                "Invalid JSONL event on line {}: {}",
                idx + 1,
                e.message
            ))
        })?;
        events.push(FactEvent::from_json(&jv)?);
    }
    Ok(events)
}

pub fn cmd_memory_init(dir: &Path) -> Result<JsonVal, MirageError> {
    MemoryStore::open(dir).init()
}

pub fn cmd_memory_status(dir: &Path) -> Result<JsonVal, MirageError> {
    memory_status(&MemoryStore::open(dir))
}

pub fn cmd_memory_lock_owner(
    dir: &Path,
    new_token: &str,
    current_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    MemoryStore::open(dir).lock_owner(new_token, current_token)
}

pub fn cmd_memory_put(
    dir: &Path,
    raw: &str,
    owner_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let events = parse_events_input(raw)?;
    let committed = MemoryStore::open(dir).append_events(events, owner_token)?;
    let last_tx = committed.last().map(|e| e.tx).unwrap_or(0);
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("appended_count", JsonVal::Int(committed.len() as i64)),
        ("latest_tx", JsonVal::Int(last_tx)),
        (
            "events",
            JsonVal::Arr(committed.iter().map(FactEvent::to_json).collect()),
        ),
    ]))
}

pub fn cmd_memory_resolve(
    dir: &Path,
    question_id: &str,
    decision_id: Option<&str>,
    choice: &str,
    rationale: &str,
    owner_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    if choice.trim().is_empty() || rationale.trim().is_empty() {
        return Err(mem_err(
            "Resolving a question requires non-empty --choice and --rationale",
        ));
    }
    let dec_id = match decision_id {
        Some(s) if !s.trim().is_empty() => s.trim().to_string(),
        _ => format!("dec_{question_id}"),
    };
    let committed = MemoryStore::open(dir).resolve_question(
        question_id,
        &dec_id,
        choice,
        rationale,
        owner_token,
    )?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("question_id", JsonVal::Str(question_id.to_string())),
        ("decision_id", JsonVal::Str(dec_id)),
        ("appended_count", JsonVal::Int(committed.len() as i64)),
        (
            "latest_tx",
            JsonVal::Int(committed.last().map(|e| e.tx).unwrap_or(0)),
        ),
    ]))
}

pub fn cmd_memory_reopen(
    dir: &Path,
    question_id: &str,
    decision_id: Option<&str>,
    rationale: &str,
    owner_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let (retracted_dec, committed) =
        MemoryStore::open(dir).reopen_question(question_id, decision_id, rationale, owner_token)?;
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("question_id", JsonVal::Str(question_id.to_string())),
        ("retracted_decision_id", JsonVal::Str(retracted_dec)),
        ("appended_count", JsonVal::Int(committed.len() as i64)),
        (
            "latest_tx",
            JsonVal::Int(committed.last().map(|e| e.tx).unwrap_or(0)),
        ),
    ]))
}

pub fn cmd_memory_context(dir: &Path, opts: &ContextOptions) -> Result<JsonVal, MirageError> {
    memory_context(&MemoryStore::open(dir), opts)
}

pub fn cmd_memory_drift(dir: &Path) -> Result<JsonVal, MirageError> {
    memory_drift(&MemoryStore::open(dir))
}

pub fn cmd_memory_speculate(dir: &Path, raw: &str) -> Result<JsonVal, MirageError> {
    let events = parse_events_input(raw)?;
    memory_speculate(&MemoryStore::open(dir), events)
}

fn prop(ty: &str, desc: &str) -> JsonVal {
    JsonVal::obj(vec![
        ("type", JsonVal::Str(ty.to_string())),
        ("description", JsonVal::Str(desc.to_string())),
    ])
}

fn schema_obj(props: Vec<(&str, JsonVal)>, required: &[&str]) -> JsonVal {
    JsonVal::obj(vec![
        ("type", JsonVal::Str("object".to_string())),
        ("properties", JsonVal::obj(props)),
        (
            "required",
            JsonVal::Arr(
                required
                    .iter()
                    .map(|s| JsonVal::Str((*s).to_string()))
                    .collect(),
            ),
        ),
        ("additionalProperties", JsonVal::Bool(false)),
    ])
}

fn tool_def(name: &str, desc: &str, input_schema: JsonVal) -> JsonVal {
    JsonVal::obj(vec![
        ("name", JsonVal::Str(name.to_string())),
        ("description", JsonVal::Str(desc.to_string())),
        ("inputSchema", input_schema),
    ])
}

fn put_def() -> JsonVal {
    tool_def(
        "mirage_memory_put",
        "Append typed 6-bucket App Memory facts (assert_node, assert_edge, retract, supersede) to .mirage/facts.jsonl and sync SQLite WAL",
        schema_obj(
            vec![
                (
                    "world_dir",
                    prop("string", "Repository or world directory path"),
                ),
                (
                    "events_json",
                    prop(
                        "string",
                        "JSON object, JSON array, or JSONL of FactEvent records",
                    ),
                ),
                (
                    "owner_token",
                    prop(
                        "string",
                        "Optional owner token for authorized/superseded writes on locked worlds",
                    ),
                ),
            ],
            &["world_dir", "events_json"],
        ),
    )
}

fn context_def() -> JsonVal {
    tool_def(
        "mirage_memory_context",
        "Query a compact, staleness-checked App Memory subgraph (entities, capabilities, decisions, promises, open questions, impl_links) via FTS5 + recursive graph traversal",
        schema_obj(
            vec![
                (
                    "world_dir",
                    prop("string", "Repository or world directory path"),
                ),
                (
                    "focus",
                    prop(
                        "string",
                        "Optional node ID or keyword search query; omit for full active map",
                    ),
                ),
                (
                    "depth",
                    prop(
                        "integer",
                        "Graph hop depth from focus seeds (default 2, max 5)",
                    ),
                ),
                (
                    "as_of",
                    prop(
                        "integer",
                        "Optional transaction counter for point-in-time queries",
                    ),
                ),
                (
                    "valid_at",
                    prop("integer", "Optional Unix ms valid-time filter"),
                ),
                (
                    "include_superseded",
                    prop("boolean", "Include superseded nodes (default false)"),
                ),
                (
                    "compact",
                    prop(
                        "boolean",
                        "Omit verbose timestamps/actor metadata and emit compact edge tuples (default false)",
                    ),
                ),
            ],
            &["world_dir"],
        ),
    )
}

fn drift_and_speculate_defs() -> Vec<JsonVal> {
    vec![
        tool_def(
            "mirage_memory_drift",
            "Check SHA-256 hashes of active impl_link files on disk and return affected conceptual entities, capabilities, promises, and decisions",
            schema_obj(
                vec![(
                    "world_dir",
                    prop("string", "Repository or world directory path"),
                )],
                &["world_dir"],
            ),
        ),
        tool_def(
            "mirage_memory_speculate",
            "Run a read-only SQLite SAVEPOINT speculative diff of candidate App Memory changes and return multi-hop blast radius without mutating facts.jsonl",
            schema_obj(
                vec![
                    (
                        "world_dir",
                        prop("string", "Repository or world directory path"),
                    ),
                    (
                        "events_json",
                        prop(
                            "string",
                            "JSON object, JSON array, or JSONL of candidate FactEvent records",
                        ),
                    ),
                ],
                &["world_dir", "events_json"],
            ),
        ),
    ]
}

pub fn memory_tool_defs() -> Vec<JsonVal> {
    let mut defs = vec![put_def(), context_def()];
    defs.extend(drift_and_speculate_defs());
    defs
}

fn req_arg<'a>(args: &'a JsonVal, key: &str) -> Result<&'a str, MirageError> {
    args.get(key)
        .and_then(JsonVal::as_str)
        .ok_or_else(|| MirageError::new("MCP001_ARG", format!("Missing string arg '{key}'")))
}

pub fn dispatch_memory_tool(name: &str, args: &JsonVal) -> Option<Result<JsonVal, MirageError>> {
    match name {
        "mirage_memory_put" => Some((|| {
            let dir = Path::new(req_arg(args, "world_dir")?);
            let raw = req_arg(args, "events_json")?;
            let tok = args
                .get("owner_token")
                .and_then(JsonVal::as_str)
                .map(String::from)
                .or_else(|| std::env::var("MIRAGE_OWNER_TOKEN").ok());
            cmd_memory_put(dir, raw, tok.as_deref())
        })()),
        "mirage_memory_context" => Some((|| {
            let dir = Path::new(req_arg(args, "world_dir")?);
            let opts = ContextOptions {
                focus: args
                    .get("focus")
                    .and_then(JsonVal::as_str)
                    .map(String::from),
                depth: args
                    .get("depth")
                    .and_then(JsonVal::as_i64)
                    .and_then(|n| usize::try_from(n).ok())
                    .unwrap_or(2),
                as_of: args.get("as_of").and_then(JsonVal::as_i64),
                valid_at: args.get("valid_at").and_then(JsonVal::as_i64),
                include_superseded: args
                    .get("include_superseded")
                    .and_then(JsonVal::as_bool)
                    .unwrap_or(false),
                compact: args
                    .get("compact")
                    .and_then(JsonVal::as_bool)
                    .unwrap_or(false),
            };
            cmd_memory_context(dir, &opts)
        })()),
        "mirage_memory_drift" => Some((|| {
            cmd_memory_drift(Path::new(req_arg(args, "world_dir")?))
        })()),
        "mirage_memory_speculate" => Some((|| {
            cmd_memory_speculate(
                Path::new(req_arg(args, "world_dir")?),
                req_arg(args, "events_json")?,
            )
        })()),
        _ => None,
    }
}
