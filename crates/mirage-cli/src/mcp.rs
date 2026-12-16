use crate::commands::{
    cmd_check, cmd_eval, cmd_spec_probe_signature, cmd_spec_probe_with_signature,
    cmd_world_admit_scar, cmd_world_clone, cmd_world_commit, cmd_world_diff_reality,
    cmd_world_fuzz, cmd_world_init, cmd_world_rewind, cmd_world_rollback, cmd_world_scope,
    cmd_world_status, cmd_world_swap, cmd_world_why_not,
};
use crate::compare::{compare_tool_def, dispatch_compare_tool};
use crate::memory::{dispatch_memory_tool, memory_tool_defs};
use crate::phase2::{
    cmd_world_diff_histories_with_alts, cmd_world_impact, cmd_world_obligate_add_with_auth,
    cmd_world_obligate_approve, cmd_world_obligate_list, cmd_world_obligate_lock_owner,
    cmd_world_obligate_migrate, cmd_world_obligate_review, cmd_world_obligate_status_with_auth,
    cmd_world_obligate_verify, cmd_world_schema,
};
use crate::templates::cmd_world_init_template;
use mirage_core::error::MirageError;
use mirage_core::json::{JsonVal, parse_json};
use std::io::{self, BufRead, Write};
use std::path::Path;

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

fn core_check_and_eval_defs() -> Vec<JsonVal> {
    vec![
        tool_def(
            "mirage_check",
            "Check Mirage source (Layer-1 types/CaMeL/PII/Budget + optional Layer-2 Z3 & rule audit)",
            schema_obj(
                vec![
                    ("source", prop("string", "Mirage R4-E2 source code")),
                    (
                        "z3",
                        prop("boolean", "Run Layer-2 Z3 verification (default false)"),
                    ),
                    (
                        "audit_rules",
                        prop("boolean", "Run mutation-based rule audit (default false)"),
                    ),
                    (
                        "allow_holes",
                        prop("boolean", "Allow typed holes ?name (default false)"),
                    ),
                ],
                &["source"],
            ),
        ),
        tool_def(
            "mirage_eval",
            "Evaluate a Mirage brick deterministically on JSON arguments",
            schema_obj(
                vec![
                    ("source", prop("string", "Mirage R4-E2 source code")),
                    (
                        "brick",
                        prop("string", "Brick or Cell.action name to execute"),
                    ),
                    (
                        "args_json",
                        prop("string", "JSON array string of arguments"),
                    ),
                ],
                &["source", "brick", "args_json"],
            ),
        ),
    ]
}

fn core_tool_defs() -> Vec<JsonVal> {
    let mut defs = core_check_and_eval_defs();
    defs.push(tool_def(
        "mirage_spec_probe",
        "Probe Loose-Spec JSON (or vocabulary-checked dual-translator union) via Z3 o1!=o2",
        schema_obj(
            vec![
                ("spec_a", prop("string", "Primary Loose-Spec JSON string")),
                (
                    "spec_b",
                    prop("string", "Optional second Loose-Spec JSON string to union"),
                ),
                (
                    "signature_json",
                    prop(
                        "string",
                        "Optional canonical signature JSON emitted by mirage_spec_probe_signature",
                    ),
                ),
            ],
            &["spec_a"],
        ),
    ));
    defs.push(tool_def(
        "mirage_spec_probe_signature",
        "Emit canonical Loose-Spec inputs, bounds preconditions, and enum_legend for a world slot",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                ("box", prop("string", "Target slot/box identifier")),
            ],
            &["world_dir", "box"],
        ),
    ));
    defs.push(tool_def(
        "mirage_world_init",
        "Initialize a canonical binary IrExpr Mirage World from schema+boxes or a built-in template (policy|triage)",
        schema_obj(
            vec![
                (
                    "world_dir",
                    prop("string", "Directory path to initialize .mirage/ in"),
                ),
                (
                    "template",
                    prop(
                        "string",
                        "Optional starter template ('policy' or 'triage'); omits schema_src and boxes",
                    ),
                ),
                (
                    "schema_src",
                    prop("string", "Mirage schema declarations (enums/records)"),
                ),
                (
                    "boxes",
                    prop("object", "Map of box or Cell name to Mirage brick source"),
                ),
            ],
            &["world_dir"],
        ),
    ));
    defs
}

fn world_edit_tool_defs() -> Vec<JsonVal> {
    vec![
        tool_def(
            "mirage_world_scope",
            "Project minimal transitive schema scope, sibling signatures, and R4 wire view for one Box or Cell.action slot",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    ("box", prop("string", "Box or Cell.action slot identifier")),
                ],
                &["world_dir", "box"],
            ),
        ),
        tool_def(
            "mirage_world_swap",
            "Compile, Z3-check, store canonical IrExpr in CAS, relink callers, and stage a candidate slot swap",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    ("box", prop("string", "Box or Cell.action slot identifier")),
                    ("source", prop("string", "Candidate Mirage brick source")),
                    (
                        "z3",
                        prop("boolean", "Run Layer-2 Z3 verification (default true)"),
                    ),
                ],
                &["world_dir", "box", "source"],
            ),
        ),
        tool_def(
            "mirage_world_fuzz",
            "Replay all Scars and run deterministic SplitMix64 VOPR fuzzing against candidate World slots",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    (
                        "seeds",
                        prop("integer", "Number of VOPR seeds (1..=1000, default 80)"),
                    ),
                    (
                        "box",
                        prop("string", "Optional single slot identifier to target"),
                    ),
                ],
                &["world_dir"],
            ),
        ),
    ]
}

fn world_tool_defs() -> Vec<JsonVal> {
    let dir_only = || {
        schema_obj(
            vec![("world_dir", prop("string", "World directory path"))],
            &["world_dir"],
        )
    };
    let mut defs = vec![tool_def(
        "mirage_world_status",
        "Inspect durable Mirage World status, Merkle hashes, cells, and Scars",
        dir_only(),
    )];
    defs.extend(world_edit_tool_defs());
    defs.extend([
        tool_def("mirage_world_commit", "Atomically commit candidate World hashes verified against all current Scars", dir_only()),
        tool_def("mirage_world_rollback", "Discard staged candidate edits and restore candidate pointers to active hashes", dir_only()),
        tool_def("mirage_world_rewind", "Instant bit-for-bit rewind to previous committed World checkpoint (preserves Sector 2 Scars)", dir_only()),
        tool_def(
            "mirage_world_admit_scar",
            "Admit a permanent Sector 2 Scar under flock and invalidate stale fuzz_passed hashes",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    ("scar_json", prop("string", "Scar JSON object string with non-empty scar_id")),
                ],
                &["world_dir", "scar_json"],
            ),
        ),
    ]);
    defs
}

fn reality_tool_defs() -> Vec<JsonVal> {
    vec![
        tool_def(
            "mirage_why_not",
            "Trace causal branches and solve Z3 Weighted MaxSMT minimal counterfactual input deltas to flip a rejection",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    ("box", prop("string", "Box or Cell.action slot identifier")),
                    (
                        "args_json",
                        prop("string", "JSON array string of concrete arguments"),
                    ),
                    (
                        "want_json",
                        prop(
                            "string",
                            "Optional JSON target value (defaults to Result::Ok / Option::Some / true)",
                        ),
                    ),
                ],
                &["world_dir", "box", "args_json"],
            ),
        ),
        tool_def(
            "mirage_diff_reality",
            "Replay recorded runtime WAL traffic against active vs candidate slots and optionally prove Z3 frame equivalence",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    ("box", prop("string", "Optional single slot identifier")),
                    (
                        "z3_frame",
                        prop(
                            "boolean",
                            "Run Z3 frame-equivalence / divergence-witness proof (default true)",
                        ),
                    ),
                ],
                &["world_dir"],
            ),
        ),
        tool_def(
            "mirage_world_clone",
            "Create a zero-mock clone of a Mirage World, optionally scrubbing all schema-declared Pii fields",
            schema_obj(
                vec![
                    ("src_dir", prop("string", "Source World directory path")),
                    (
                        "dst_dir",
                        prop("string", "Destination World directory path"),
                    ),
                    (
                        "scrub_pii",
                        prop(
                            "boolean",
                            "Deterministically scrub all schema Pii fields (default true)",
                        ),
                    ),
                ],
                &["src_dir", "dst_dir"],
            ),
        ),
    ]
}

fn obligation_tool_defs() -> Vec<JsonVal> {
    vec![
        tool_def(
            "mirage_obligate_add",
            "Upsert a durable Scoped Obligation (Forbidden, Capability, or PairedEquivalence) in .mirage/obligations.json",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    (
                        "obligation_json",
                        prop("string", "Obligation JSON object string"),
                    ),
                    (
                        "owner_token",
                        prop("string", "Optional owner token when world is owner-locked"),
                    ),
                ],
                &["world_dir", "obligation_json"],
            ),
        ),
        tool_def(
            "mirage_obligate_list",
            "List stored Scoped Obligations with optional status and slot filters",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    ("status", prop("string", "Optional status filter")),
                    ("slot", prop("string", "Optional slot filter")),
                ],
                &["world_dir"],
            ),
        ),
        obligate_status_tool_def(),
        tool_def(
            "mirage_obligate_verify",
            "Evaluate Scoped Obligations against candidate slots using stateful causal replay",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    ("slot", prop("string", "Optional slot filter")),
                    ("tag", prop("string", "Optional scope tag filter")),
                ],
                &["world_dir"],
            ),
        ),
        obligate_migrate_tool_def(),
        obligate_lock_owner_tool_def(),
        obligate_review_tool_def(),
        obligate_approve_tool_def(),
    ]
}

fn obligate_status_tool_def() -> JsonVal {
    tool_def(
        "mirage_obligate_status",
        "Transition an obligation status (observed|provisional|authorized|superseded) with owner rationale",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                ("id", prop("string", "Obligation identifier")),
                ("status", prop("string", "Target lifecycle status")),
                ("rationale", prop("string", "Owner decision rationale")),
                (
                    "superseded_by",
                    prop("string", "Optional replacement obligation id"),
                ),
                (
                    "owner_token",
                    prop("string", "Optional owner token when world is owner-locked"),
                ),
            ],
            &["world_dir", "id", "status", "rationale"],
        ),
    )
}

fn obligate_review_tool_def() -> JsonVal {
    tool_def(
        "mirage_obligate_review",
        "Evaluate pending Provisional obligations against candidate slots and return compact owner review traces",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                ("slot", prop("string", "Optional slot filter")),
            ],
            &["world_dir"],
        ),
    )
}

fn obligate_approve_tool_def() -> JsonVal {
    tool_def(
        "mirage_obligate_approve",
        "Atomically authorize pending Provisional obligations with owner rationale and owner token",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                (
                    "all_provisional",
                    prop(
                        "boolean",
                        "Approve all currently Provisional obligations (default false)",
                    ),
                ),
                (
                    "ids",
                    JsonVal::obj(vec![
                        ("type", JsonVal::Str("array".to_string())),
                        (
                            "description",
                            JsonVal::Str(
                                "Explicit list of Provisional obligation IDs to authorize"
                                    .to_string(),
                            ),
                        ),
                        (
                            "items",
                            JsonVal::obj(vec![("type", JsonVal::Str("string".to_string()))]),
                        ),
                    ]),
                ),
                ("rationale", prop("string", "Owner approval rationale")),
                (
                    "owner_token",
                    prop("string", "Owner token when world is owner-locked"),
                ),
            ],
            &["world_dir", "rationale"],
        ),
    )
}

fn obligate_lock_owner_tool_def() -> JsonVal {
    tool_def(
        "mirage_obligate_lock_owner",
        "Enable or rotate SHA-256 hashed owner authorization for Authorized/Superseded obligations in .mirage/world.json",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                (
                    "owner_token",
                    prop("string", "New owner token to hash and lock"),
                ),
                (
                    "current_token",
                    prop(
                        "string",
                        "Current owner token (required only when rotating an existing lock)",
                    ),
                ),
            ],
            &["world_dir", "owner_token"],
        ),
    )
}

fn obligate_migrate_tool_def() -> JsonVal {
    tool_def(
        "mirage_obligate_migrate",
        "Backfill schema-typed additive record defaults across non-superseded obligations without overwriting existing values or weakening assertions",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                (
                    "fills",
                    JsonVal::obj(vec![
                        ("type", JsonVal::Str("array".to_string())),
                        (
                            "description",
                            JsonVal::Str(
                                "Array of 'Record.field=json' additive default specifications"
                                    .to_string(),
                            ),
                        ),
                        (
                            "items",
                            JsonVal::obj(vec![("type", JsonVal::Str("string".to_string()))]),
                        ),
                    ]),
                ),
                (
                    "dry_run",
                    prop(
                        "boolean",
                        "Preview migration and verification without writing .mirage/obligations.json (default false)",
                    ),
                ),
            ],
            &["world_dir", "fills"],
        ),
    )
}

fn diff_histories_tool_def() -> JsonVal {
    tool_def(
        "mirage_diff_histories",
        "Compare active vs candidate rules (or two in-memory proposals via alt_a_source / alt_b_source) across bounded stateful BFS histories or stateful WAL replay",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                (
                    "spec_json",
                    prop(
                        "string",
                        "Optional ExploreSpec JSON string (omit for stateful WAL replay)",
                    ),
                ),
                (
                    "slot",
                    prop(
                        "string",
                        "Optional slot filter (required with alt_a_source or alt_b_source)",
                    ),
                ),
                (
                    "visible_paths",
                    prop(
                        "string",
                        "Optional comma-separated visible output paths for stateful WAL replay",
                    ),
                ),
                (
                    "alt_a_source",
                    prop(
                        "string",
                        "Optional Mirage source overriding side A for slot without mutating .mirage/",
                    ),
                ),
                (
                    "alt_b_source",
                    prop(
                        "string",
                        "Optional Mirage source overriding side B for slot without mutating .mirage/",
                    ),
                ),
            ],
            &["world_dir"],
        ),
    )
}

fn phase2_analysis_tool_defs() -> Vec<JsonVal> {
    vec![
        diff_histories_tool_def(),
        tool_def(
            "mirage_impact",
            "Run local Z3, Scoped Obligations, watched-file SHA-256 staleness checks, and declared downstream HTTP/command consumer probes",
            schema_obj(
                vec![
                    ("world_dir", prop("string", "World directory path")),
                    (
                        "manifest_path",
                        prop(
                            "string",
                            "Optional impact manifest path (defaults to .mirage/impact.json)",
                        ),
                    ),
                    (
                        "record_hashes",
                        prop(
                            "boolean",
                            "Compute and record watched file SHA-256 hashes (default false)",
                        ),
                    ),
                    (
                        "z3",
                        prop(
                            "boolean",
                            "Run Layer-2 Z3 check on manifest slot (default true)",
                        ),
                    ),
                ],
                &["world_dir"],
            ),
        ),
    ]
}

fn schema_tool_def() -> JsonVal {
    tool_def(
        "mirage_world_schema",
        "Stage a candidate schema evolution (new enum variants or record fields) in CAS without erasing Scars or Scoped Obligations",
        schema_obj(
            vec![
                ("world_dir", prop("string", "World directory path")),
                (
                    "schema_src",
                    prop("string", "Mirage schema declarations (enums/records)"),
                ),
            ],
            &["world_dir", "schema_src"],
        ),
    )
}

fn tool_defs() -> JsonVal {
    let mut defs = core_tool_defs();
    defs.extend(world_tool_defs());
    defs.extend(reality_tool_defs());
    defs.extend(obligation_tool_defs());
    defs.extend(phase2_analysis_tool_defs());
    defs.push(schema_tool_def());
    defs.extend(memory_tool_defs());
    defs.push(compare_tool_def());
    JsonVal::Arr(defs)
}

fn extract_boxes_arg(args: &JsonVal) -> Result<Vec<(String, String)>, MirageError> {
    let obj = args
        .get("boxes")
        .and_then(|v| v.as_obj())
        .ok_or_else(|| MirageError::new("MCP001_ARG", "Missing object arg 'boxes'"))?;
    let mut out = Vec::with_capacity(obj.len());
    for (k, v) in obj {
        let s = v.as_str().ok_or_else(|| {
            MirageError::new("MCP001_ARG", format!("Box '{k}' value must be string"))
        })?;
        out.push((k.clone(), s.to_string()));
    }
    Ok(out)
}

fn arg_str<'a>(args: &'a JsonVal, key: &str) -> Result<&'a str, MirageError> {
    args.get(key)
        .and_then(|v| v.as_str())
        .ok_or_else(|| MirageError::new("MCP001_ARG", format!("Missing string arg '{key}'")))
}

fn arg_bool(args: &JsonVal, key: &str, default: bool) -> bool {
    args.get(key).and_then(|v| v.as_bool()).unwrap_or(default)
}

fn dispatch_reality_tool(name: &str, args: &JsonVal) -> Option<Result<JsonVal, MirageError>> {
    match name {
        "mirage_why_not" => Some(cmd_world_why_not(
            Path::new(match arg_str(args, "world_dir") {
                Ok(v) => v,
                Err(e) => return Some(Err(e)),
            }),
            match arg_str(args, "box") {
                Ok(v) => v,
                Err(e) => return Some(Err(e)),
            },
            match arg_str(args, "args_json") {
                Ok(v) => v,
                Err(e) => return Some(Err(e)),
            },
            args.get("want_json").and_then(|v| v.as_str()),
        )),
        "mirage_diff_reality" => Some(cmd_world_diff_reality(
            Path::new(match arg_str(args, "world_dir") {
                Ok(v) => v,
                Err(e) => return Some(Err(e)),
            }),
            args.get("box").and_then(|v| v.as_str()),
            arg_bool(args, "z3_frame", true),
        )),
        "mirage_world_clone" => Some(cmd_world_clone(
            Path::new(match arg_str(args, "src_dir") {
                Ok(v) => v,
                Err(e) => return Some(Err(e)),
            }),
            Path::new(match arg_str(args, "dst_dir") {
                Ok(v) => v,
                Err(e) => return Some(Err(e)),
            }),
            arg_bool(args, "scrub_pii", true),
        )),
        _ => None,
    }
}

fn dispatch_obligate_tool(name: &str, args: &JsonVal) -> Option<Result<JsonVal, MirageError>> {
    let dir = || arg_str(args, "world_dir").map(Path::new);
    match name {
        "mirage_obligate_add" => Some((|| {
            cmd_world_obligate_add_with_auth(
                dir()?,
                arg_str(args, "obligation_json")?,
                args.get("owner_token").and_then(JsonVal::as_str),
            )
        })()),
        "mirage_obligate_list" => Some((|| {
            cmd_world_obligate_list(
                dir()?,
                args.get("status").and_then(JsonVal::as_str),
                args.get("slot").and_then(JsonVal::as_str),
            )
        })()),
        "mirage_obligate_status" => Some((|| {
            cmd_world_obligate_status_with_auth(
                dir()?,
                arg_str(args, "id")?,
                arg_str(args, "status")?,
                arg_str(args, "rationale")?,
                args.get("superseded_by").and_then(JsonVal::as_str),
                args.get("owner_token").and_then(JsonVal::as_str),
            )
        })()),
        "mirage_obligate_verify" => Some((|| {
            cmd_world_obligate_verify(
                dir()?,
                args.get("slot").and_then(JsonVal::as_str),
                args.get("tag").and_then(JsonVal::as_str),
            )
        })()),
        "mirage_obligate_migrate" => Some(dispatch_obligate_migrate(args)),
        "mirage_obligate_lock_owner" => Some((|| {
            cmd_world_obligate_lock_owner(
                dir()?,
                arg_str(args, "owner_token")?,
                args.get("current_token").and_then(JsonVal::as_str),
            )
        })()),
        "mirage_obligate_review" => Some((|| {
            cmd_world_obligate_review(dir()?, args.get("slot").and_then(JsonVal::as_str))
        })()),
        "mirage_obligate_approve" => Some(dispatch_obligate_approve_mcp(args)),
        _ => None,
    }
}

fn dispatch_obligate_approve_mcp(args: &JsonVal) -> Result<JsonVal, MirageError> {
    let dir = Path::new(arg_str(args, "world_dir")?);
    let rationale = arg_str(args, "rationale")?;
    let all_provisional = arg_bool(args, "all_provisional", false);
    let owner_token = args.get("owner_token").and_then(JsonVal::as_str);
    let parsed_ids = match args.get("ids") {
        Some(JsonVal::Arr(arr)) => Some(
            arr.iter()
                .map(|v| {
                    v.as_str().map(String::from).ok_or_else(|| {
                        MirageError::new("MCP001_ARGS", "'ids' elements must be strings")
                    })
                })
                .collect::<Result<Vec<_>, _>>()?,
        ),
        Some(JsonVal::Null) | None => None,
        _ => {
            return Err(MirageError::new(
                "MCP001_ARGS",
                "'ids' must be an array of strings",
            ));
        }
    };
    if all_provisional && parsed_ids.as_ref().is_some_and(|v| !v.is_empty()) {
        return Err(MirageError::new(
            "MCP001_ARGS",
            "Specify either 'all_provisional: true' or 'ids', not both",
        ));
    }
    if !all_provisional && parsed_ids.is_none() {
        return Err(MirageError::new(
            "MCP001_ARGS",
            "Specify 'all_provisional: true' or non-empty 'ids'",
        ));
    }
    let ids_slice = (!all_provisional)
        .then_some(parsed_ids.as_deref())
        .flatten();
    cmd_world_obligate_approve(dir, ids_slice, rationale, owner_token)
}

fn dispatch_phase2_tool(name: &str, args: &JsonVal) -> Option<Result<JsonVal, MirageError>> {
    if let Some(res) = dispatch_obligate_tool(name, args) {
        return Some(res);
    }
    let dir = || arg_str(args, "world_dir").map(Path::new);
    match name {
        "mirage_diff_histories" => Some((|| {
            let visible: Vec<String> = args
                .get("visible_paths")
                .and_then(JsonVal::as_str)
                .map(|raw| {
                    raw.split(',')
                        .map(str::trim)
                        .filter(|s| !s.is_empty())
                        .map(String::from)
                        .collect()
                })
                .unwrap_or_default();
            cmd_world_diff_histories_with_alts(
                dir()?,
                args.get("spec_json").and_then(JsonVal::as_str),
                args.get("slot").and_then(JsonVal::as_str),
                &visible,
                args.get("alt_a_source").and_then(JsonVal::as_str),
                args.get("alt_b_source").and_then(JsonVal::as_str),
            )
        })()),
        "mirage_impact" => Some((|| {
            cmd_world_impact(
                dir()?,
                args.get("manifest_path")
                    .and_then(JsonVal::as_str)
                    .map(Path::new),
                arg_bool(args, "record_hashes", false),
                arg_bool(args, "z3", true),
            )
        })()),
        "mirage_world_schema" => {
            Some((|| cmd_world_schema(dir()?, arg_str(args, "schema_src")?))())
        }
        _ => None,
    }
}

fn dispatch_obligate_migrate(args: &JsonVal) -> Result<JsonVal, MirageError> {
    let dir = Path::new(arg_str(args, "world_dir")?);
    let raw_fills = args
        .get("fills")
        .and_then(JsonVal::as_arr)
        .ok_or_else(|| {
            MirageError::new(
                "MCP001_ARGS",
                "Missing 'fills' array of 'Record.field=json' strings",
            )
        })?
        .iter()
        .map(|v| {
            v.as_str()
                .map(String::from)
                .ok_or_else(|| MirageError::new("MCP001_ARGS", "'fills' elements must be strings"))
        })
        .collect::<Result<Vec<_>, _>>()?;
    cmd_world_obligate_migrate(dir, &raw_fills, arg_bool(args, "dry_run", false))
}

fn dispatch_tool(name: &str, args: &JsonVal) -> Result<JsonVal, MirageError> {
    if let Some(res) = dispatch_reality_tool(name, args) {
        return res;
    }
    if let Some(res) = dispatch_phase2_tool(name, args) {
        return res;
    }
    if let Some(res) = dispatch_memory_tool(name, args) {
        return res;
    }
    if let Some(res) = dispatch_compare_tool(name, args) {
        return res;
    }
    let dir = || arg_str(args, "world_dir").map(Path::new);
    match name {
        "mirage_check" => cmd_check(
            arg_str(args, "source")?,
            arg_bool(args, "z3", false),
            arg_bool(args, "audit_rules", false),
            arg_bool(args, "allow_holes", false),
        ),
        "mirage_eval" => cmd_eval(
            arg_str(args, "source")?,
            arg_str(args, "brick")?,
            arg_str(args, "args_json")?,
        ),
        "mirage_spec_probe" => cmd_spec_probe_with_signature(
            arg_str(args, "spec_a")?,
            args.get("spec_b").and_then(|v| v.as_str()),
            args.get("signature_json").and_then(|v| v.as_str()),
        ),
        "mirage_spec_probe_signature" => cmd_spec_probe_signature(dir()?, arg_str(args, "box")?),
        "mirage_world_init" => {
            if let Some(tmpl) = args.get("template").and_then(|v| v.as_str()) {
                cmd_world_init_template(dir()?, tmpl)
            } else {
                cmd_world_init(
                    dir()?,
                    arg_str(args, "schema_src")?,
                    &extract_boxes_arg(args)?,
                )
            }
        }
        "mirage_world_status" => cmd_world_status(dir()?),
        "mirage_world_scope" => cmd_world_scope(dir()?, arg_str(args, "box")?),
        "mirage_world_swap" => cmd_world_swap(
            dir()?,
            arg_str(args, "box")?,
            arg_str(args, "source")?,
            arg_bool(args, "z3", true),
        ),
        "mirage_world_fuzz" => {
            let seeds = args
                .get("seeds")
                .and_then(|v| v.as_i64())
                .and_then(|n| usize::try_from(n).ok());
            cmd_world_fuzz(dir()?, seeds, args.get("box").and_then(|v| v.as_str()))
        }
        "mirage_world_commit" => cmd_world_commit(dir()?),
        "mirage_world_rollback" => cmd_world_rollback(dir()?),
        "mirage_world_rewind" => cmd_world_rewind(dir()?),
        "mirage_world_admit_scar" => cmd_world_admit_scar(dir()?, arg_str(args, "scar_json")?),
        _ => Err(MirageError::new(
            "MCP002_TOOL",
            format!("Unknown MCP tool '{name}'"),
        )),
    }
}

fn initialize_result() -> JsonVal {
    JsonVal::obj(vec![
        ("protocolVersion", JsonVal::Str("2025-03-26".to_string())),
        (
            "serverInfo",
            JsonVal::obj(vec![
                ("name", JsonVal::Str("mirage".to_string())),
                (
                    "version",
                    JsonVal::Str(env!("CARGO_PKG_VERSION").to_string()),
                ),
            ]),
        ),
        (
            "capabilities",
            JsonVal::obj(vec![("tools", JsonVal::obj(vec![]))]),
        ),
    ])
}

pub fn handle_mcp_request(raw_line: &str) -> JsonVal {
    let req = match parse_json(raw_line) {
        Ok(v) => v,
        Err(e) => {
            return JsonVal::obj(vec![
                ("jsonrpc", JsonVal::Str("2.0".to_string())),
                ("id", JsonVal::Null),
                ("error", e.to_json()),
            ]);
        }
    };
    let id = req.get("id").cloned().unwrap_or(JsonVal::Null);
    let method = req.get("method").and_then(|v| v.as_str()).unwrap_or("");
    if method == "notifications/initialized" {
        return JsonVal::Null;
    }
    let result = match method {
        "initialize" => initialize_result(),
        "tools/list" => JsonVal::obj(vec![("tools", tool_defs())]),
        "tools/call" => {
            let params = req.get("params").cloned().unwrap_or(JsonVal::Null);
            let tname = params.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let targs = params
                .get("arguments")
                .cloned()
                .unwrap_or(JsonVal::obj(vec![]));
            let body = match dispatch_tool(tname, &targs) {
                Ok(v) => v,
                Err(e) => e.to_json(),
            };
            JsonVal::obj(vec![(
                "content",
                JsonVal::Arr(vec![JsonVal::obj(vec![
                    ("type", JsonVal::Str("text".to_string())),
                    ("text", JsonVal::Str(body.to_compact_string())),
                ])]),
            )])
        }
        _ => {
            return JsonVal::obj(vec![
                ("jsonrpc", JsonVal::Str("2.0".to_string())),
                ("id", id),
                (
                    "error",
                    MirageError::new("MCP003_METHOD", format!("Unknown method '{method}'"))
                        .to_json(),
                ),
            ]);
        }
    };
    JsonVal::obj(vec![
        ("jsonrpc", JsonVal::Str("2.0".to_string())),
        ("id", id),
        ("result", result),
    ])
}

pub fn run_mcp_stdio() -> i32 {
    let stdin = io::stdin();
    let mut stdout = io::stdout();
    for line_res in stdin.lock().lines() {
        let Ok(line) = line_res else {
            break;
        };
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let resp = handle_mcp_request(trimmed);
        if resp == JsonVal::Null {
            continue;
        }
        if writeln!(stdout, "{}", resp.to_compact_string()).is_err() {
            return 1;
        }
        let _ = stdout.flush();
    }
    0
}
