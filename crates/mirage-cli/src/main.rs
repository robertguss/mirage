use mirage_cli::commands::{
    cmd_check, cmd_diff_oracle, cmd_eval, cmd_spec_probe_signature, cmd_spec_probe_with_signature,
    cmd_world_admit_scar, cmd_world_clone, cmd_world_commit, cmd_world_diff_reality,
    cmd_world_fuzz, cmd_world_init, cmd_world_rewind, cmd_world_rollback, cmd_world_scope,
    cmd_world_status, cmd_world_swap, cmd_world_why_not, read_text_file,
};
use mirage_cli::compare::{CompareOptions, CompareTarget, cmd_compare, split_cmd_line};
use mirage_cli::help::try_handle_help;
use mirage_cli::mcp::run_mcp_stdio;
use mirage_cli::memory::{
    cmd_memory_context, cmd_memory_drift, cmd_memory_init, cmd_memory_lock_owner, cmd_memory_put,
    cmd_memory_resolve, cmd_memory_speculate, cmd_memory_status,
};
use mirage_cli::phase2::{
    cmd_world_diff_histories_with_alts, cmd_world_impact, cmd_world_obligate_add_with_auth,
    cmd_world_obligate_approve, cmd_world_obligate_list, cmd_world_obligate_lock_owner,
    cmd_world_obligate_migrate, cmd_world_obligate_review, cmd_world_obligate_status_with_auth,
    cmd_world_obligate_verify, cmd_world_schema,
};
use mirage_cli::serve::run_serve_with_auth;
use mirage_cli::templates::cmd_world_init_template;
use mirage_cli::ui::run_ui;
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_memory::query::ContextOptions;
use std::io::{self, Read};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

fn read_stdin() -> Result<String, MirageError> {
    let mut buf = String::new();
    io::stdin()
        .read_to_string(&mut buf)
        .map_err(|e| MirageError::new("IO009_READ", format!("stdin read failed: {e}")))?;
    Ok(buf)
}

fn read_source_arg(args: &[String]) -> Result<String, MirageError> {
    if args.iter().any(|a| a == "--stdin") {
        read_stdin()
    } else {
        let fidx = args
            .iter()
            .position(|a| a == "--file")
            .ok_or_else(|| MirageError::new("CLI001_USAGE", "Need --file or --stdin"))?;
        let path = args
            .get(fidx + 1)
            .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing path after --file"))?;
        read_text_file(path)
    }
}

fn dispatch_fuzz(dir: &Path, args: &[String]) -> Result<JsonVal, MirageError> {
    let seeds = match args.iter().position(|a| a == "--seeds") {
        Some(i) => {
            let raw = args
                .get(i + 1)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing integer after --seeds"))?;
            let n = raw
                .parse::<usize>()
                .map_err(|_| MirageError::new("CLI001_USAGE", "Invalid integer for --seeds"))?;
            Some(n)
        }
        None => None,
    };
    let box_filter = match args.iter().position(|a| a == "--box") {
        Some(i) => Some(
            args.get(i + 1)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing box name after --box"))?
                .as_str(),
        ),
        None => None,
    };
    cmd_world_fuzz(dir, seeds, box_filter)
}

fn dispatch_init(args: &[String]) -> Result<JsonVal, MirageError> {
    let mut template: Option<String> = None;
    let mut positional: Vec<String> = Vec::new();
    let mut idx = 1;
    while idx < args.len() {
        let a = &args[idx];
        if let Some(val) = a.strip_prefix("--template=") {
            template = Some(val.to_string());
        } else if a == "--template" {
            let val = args.get(idx + 1).ok_or_else(|| {
                MirageError::new("CLI001_USAGE", "Missing template name after --template")
            })?;
            template = Some(val.clone());
            idx += 1;
        } else {
            positional.push(a.clone());
        }
        idx += 1;
    }
    if let Some(tmpl) = template {
        let dir = positional.first().ok_or_else(|| {
            MirageError::new(
                "CLI001_USAGE",
                "mirage init --template <policy|triage> <dir>",
            )
        })?;
        return cmd_world_init_template(Path::new(dir), &tmpl);
    }
    let dir = positional.first().ok_or_else(|| {
        MirageError::new(
            "CLI001_USAGE",
            "mirage init <dir> <schema.mir> <box=file.mir> [...] | --template <policy|triage> <dir>",
        )
    })?;
    let sf = positional
        .get(1)
        .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing schema file"))?;
    let mut boxes = Vec::new();
    for spec in positional.iter().skip(2) {
        let (bname, bpath) = spec
            .split_once('=')
            .ok_or_else(|| MirageError::new("CLI001_USAGE", "Box arg must be name=file"))?;
        boxes.push((bname.to_string(), read_text_file(bpath)?));
    }
    cmd_world_init(Path::new(dir), &read_text_file(sf)?, &boxes)
}

fn dispatch_world(cmd: &str, args: &[String]) -> Result<JsonVal, MirageError> {
    let dir = args
        .get(1)
        .ok_or_else(|| MirageError::new("CLI001_USAGE", format!("mirage {cmd} <dir> ...")))?;
    match cmd {
        "status" => cmd_world_status(Path::new(dir)),
        "schema" => cmd_world_schema(Path::new(dir), &read_source_arg(args)?),
        "scope" => {
            let box_id = args
                .get(2)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing box name"))?;
            cmd_world_scope(Path::new(dir), box_id)
        }
        "swap" => {
            let box_id = args
                .get(2)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing box name"))?;
            let src = read_source_arg(args)?;
            cmd_world_swap(
                Path::new(dir),
                box_id,
                &src,
                !args.iter().any(|a| a == "--no-z3"),
            )
        }
        "fuzz" => dispatch_fuzz(Path::new(dir), args),
        "commit" => cmd_world_commit(Path::new(dir)),
        "rollback" => cmd_world_rollback(Path::new(dir)),
        "rewind" => cmd_world_rewind(Path::new(dir)),
        "admit-scar" => cmd_world_admit_scar(Path::new(dir), &read_source_arg(args)?),
        _ => dispatch_world_analysis(cmd, Path::new(dir), args),
    }
}

fn dispatch_world_analysis(cmd: &str, dir: &Path, args: &[String]) -> Result<JsonVal, MirageError> {
    match cmd {
        "why-not" => {
            let box_id = args
                .get(2)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing box name"))?;
            let ajson = args
                .get(3)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing JSON args array"))?;
            let want = flag_val(args, "--want");
            cmd_world_why_not(dir, box_id, ajson, want)
        }
        "diff-reality" => {
            let bf = flag_val(args, "--box");
            let z3_frame = args.iter().any(|a| a == "--z3-frame");
            cmd_world_diff_reality(dir, bf, z3_frame)
        }
        "diff-histories" => {
            let spec = match flag_val(args, "--spec") {
                Some(path) => Some(read_text_file(path)?),
                None => None,
            };
            let alt_a = match flag_val(args, "--alt-a") {
                Some(path) => Some(read_text_file(path)?),
                None => None,
            };
            let alt_b = match flag_val(args, "--alt-b") {
                Some(path) => Some(read_text_file(path)?),
                None => None,
            };
            let sf = flag_val(args, "--slot").or_else(|| flag_val(args, "--box"));
            let visible: Vec<String> = flag_val(args, "--visible")
                .map(|raw| {
                    raw.split(',')
                        .map(str::trim)
                        .filter(|s| !s.is_empty())
                        .map(String::from)
                        .collect()
                })
                .unwrap_or_default();
            cmd_world_diff_histories_with_alts(
                dir,
                spec.as_deref(),
                sf,
                &visible,
                alt_a.as_deref(),
                alt_b.as_deref(),
            )
        }
        "impact" => {
            let mp = flag_val(args, "--manifest").map(Path::new);
            let record = args.iter().any(|a| a == "--record-hashes");
            let run_z3 = !args.iter().any(|a| a == "--no-z3");
            cmd_world_impact(dir, mp, record, run_z3)
        }
        "clone" => {
            let dst = args.get(2).ok_or_else(|| {
                MirageError::new("CLI001_USAGE", "mirage clone <src> <dst> [--scrub-pii]")
            })?;
            let scrub = args.iter().any(|a| a == "--scrub-pii");
            cmd_world_clone(dir, Path::new(dst), scrub)
        }
        _ => unreachable!(),
    }
}

fn flag_val<'a>(args: &'a [String], flag: &str) -> Option<&'a str> {
    args.iter()
        .position(|a| a == flag)
        .and_then(|i| args.get(i + 1))
        .map(String::as_str)
}

fn flag_vals(args: &[String], flag: &str) -> Result<Vec<String>, MirageError> {
    let mut out = Vec::new();
    let mut i = 0usize;
    while i < args.len() {
        if args[i] == flag {
            let val = args.get(i + 1).ok_or_else(|| {
                MirageError::new("CLI001_USAGE", format!("Missing value after {flag}"))
            })?;
            out.push(val.clone());
            i += 2;
        } else {
            i += 1;
        }
    }
    Ok(out)
}

fn dispatch_serve(args: &[String]) -> Result<(), MirageError> {
    let dir = args
        .get(1)
        .ok_or_else(|| MirageError::new("CLI001_USAGE", "mirage serve <world_dir> [--port N]"))?;
    let host = flag_val(args, "--host").unwrap_or("127.0.0.1");
    let port: u16 = flag_val(args, "--port")
        .and_then(|s| s.parse().ok())
        .unwrap_or(18901);
    let max_budget: i64 = flag_val(args, "--max-budget")
        .and_then(|s| s.parse().ok())
        .unwrap_or(100_000);
    let trace_path = flag_val(args, "--trace").map(PathBuf::from);
    let admin_token = flag_val(args, "--admin-token")
        .map(String::from)
        .or_else(|| std::env::var("MIRAGE_ADMIN_TOKEN").ok())
        .filter(|t| !t.is_empty());
    run_serve_with_auth(
        Path::new(dir),
        host,
        port,
        max_budget,
        trace_path,
        admin_token,
    )
}

fn dispatch_ui(args: &[String]) -> Result<(), MirageError> {
    let dir = args
        .get(1)
        .ok_or_else(|| MirageError::new("CLI001_USAGE", "mirage ui <dir> [--port N]"))?;
    let host = flag_val(args, "--host").unwrap_or("127.0.0.1");
    let port: u16 = flag_val(args, "--port")
        .and_then(|s| s.parse().ok())
        .unwrap_or(18902);
    let admin_token = flag_val(args, "--admin-token")
        .map(String::from)
        .or_else(|| std::env::var("MIRAGE_ADMIN_TOKEN").ok())
        .filter(|t| !t.is_empty());
    run_ui(Path::new(dir), host, port, admin_token)
}

fn resolve_owner_token(args: &[String]) -> Option<String> {
    flag_val(args, "--owner-token")
        .map(String::from)
        .or_else(|| std::env::var("MIRAGE_OWNER_TOKEN").ok())
        .filter(|t| !t.is_empty())
}

fn dispatch_obligate_approve(
    dir: &Path,
    args: &[String],
    owner_token: Option<&str>,
) -> Result<JsonVal, MirageError> {
    let all_provisional = args.iter().any(|a| a == "--all-provisional");
    let ids = flag_vals(args, "--id")?;
    if all_provisional && !ids.is_empty() {
        return Err(MirageError::new(
            "CLI001_USAGE",
            "Use either --all-provisional or --id <id>, not both",
        ));
    }
    if !all_provisional && ids.is_empty() {
        return Err(MirageError::new(
            "CLI001_USAGE",
            "mirage obligate approve <dir> (--all-provisional | --id <id>...) --rationale \"...\" [--owner-token <tok>]",
        ));
    }
    let rationale = flag_val(args, "--rationale").unwrap_or("");
    let target_ids = (!all_provisional).then_some(ids.as_slice());
    cmd_world_obligate_approve(dir, target_ids, rationale, owner_token)
}

fn dispatch_obligate(args: &[String]) -> Result<JsonVal, MirageError> {
    let sub = args.get(1).map(String::as_str).ok_or_else(|| {
        MirageError::new(
            "CLI001_USAGE",
            "Usage: mirage obligate <add|list|status|verify|migrate|lock-owner|review|approve> <dir> ...",
        )
    })?;
    let dir = args.get(2).ok_or_else(|| {
        MirageError::new("CLI001_USAGE", format!("mirage obligate {sub} <dir> ..."))
    })?;
    let owner_token = resolve_owner_token(args);
    match sub {
        "add" => cmd_world_obligate_add_with_auth(
            Path::new(dir),
            &read_source_arg(args)?,
            owner_token.as_deref(),
        ),
        "list" => cmd_world_obligate_list(
            Path::new(dir),
            flag_val(args, "--status"),
            flag_val(args, "--slot"),
        ),
        "status" => {
            let id = args
                .get(3)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing obligation id"))?;
            let st = args
                .get(4)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing target status"))?;
            cmd_world_obligate_status_with_auth(
                Path::new(dir),
                id,
                st,
                flag_val(args, "--rationale").unwrap_or(""),
                flag_val(args, "--superseded-by"),
                owner_token.as_deref(),
            )
        }
        "verify" => cmd_world_obligate_verify(
            Path::new(dir),
            flag_val(args, "--slot"),
            flag_val(args, "--tag"),
        ),
        "migrate" => cmd_world_obligate_migrate(
            Path::new(dir),
            &flag_vals(args, "--fill")?,
            args.iter().any(|a| a == "--dry-run"),
        ),
        "lock-owner" => {
            let new_tok = owner_token.ok_or_else(|| {
                MirageError::new(
                    "CLI001_USAGE",
                    "Need --owner-token <tok> or MIRAGE_OWNER_TOKEN",
                )
            })?;
            cmd_world_obligate_lock_owner(
                Path::new(dir),
                &new_tok,
                flag_val(args, "--current-token"),
            )
        }
        "review" => cmd_world_obligate_review(Path::new(dir), flag_val(args, "--slot")),
        "approve" => dispatch_obligate_approve(Path::new(dir), args, owner_token.as_deref()),
        _ => Err(MirageError::new(
            "CLI001_USAGE",
            format!("Unknown obligate subcommand '{sub}'"),
        )),
    }
}

fn dispatch_memory(args: &[String]) -> Result<JsonVal, MirageError> {
    let sub = args.get(1).map(String::as_str).ok_or_else(|| {
        MirageError::new(
            "CLI001_USAGE",
            "mirage memory <init|status|put|resolve|context|drift|speculate|lock-owner> <dir> ...",
        )
    })?;
    let dir = args.get(2).ok_or_else(|| {
        MirageError::new("CLI001_USAGE", format!("mirage memory {sub} <dir> ..."))
    })?;
    let owner_token = flag_val(args, "--owner-token")
        .map(String::from)
        .or_else(|| std::env::var("MIRAGE_OWNER_TOKEN").ok());
    match sub {
        "init" => cmd_memory_init(Path::new(dir)),
        "status" => cmd_memory_status(Path::new(dir)),
        "put" => cmd_memory_put(
            Path::new(dir),
            &read_source_arg(args)?,
            owner_token.as_deref(),
        ),
        "drift" => cmd_memory_drift(Path::new(dir)),
        "speculate" => cmd_memory_speculate(Path::new(dir), &read_source_arg(args)?),
        "lock-owner" => {
            let new_tok = owner_token.ok_or_else(|| {
                MirageError::new(
                    "CLI001_USAGE",
                    "Need --owner-token <tok> or MIRAGE_OWNER_TOKEN",
                )
            })?;
            cmd_memory_lock_owner(Path::new(dir), &new_tok, flag_val(args, "--current-token"))
        }
        "resolve" => {
            let qid = args
                .get(3)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing question id"))?;
            cmd_memory_resolve(
                Path::new(dir),
                qid,
                flag_val(args, "--decision-id"),
                flag_val(args, "--choice").unwrap_or(""),
                flag_val(args, "--rationale").unwrap_or(""),
                owner_token.as_deref(),
            )
        }
        "context" => {
            let opts = ContextOptions {
                focus: flag_val(args, "--focus").map(String::from),
                depth: flag_val(args, "--depth")
                    .and_then(|s| s.parse::<usize>().ok())
                    .unwrap_or(2),
                as_of: flag_val(args, "--as-of").and_then(|s| s.parse::<i64>().ok()),
                valid_at: flag_val(args, "--valid-at").and_then(|s| s.parse::<i64>().ok()),
                include_superseded: args.iter().any(|a| a == "--include-superseded"),
                compact: args.iter().any(|a| a == "--compact"),
            };
            cmd_memory_context(Path::new(dir), &opts)
        }
        _ => Err(MirageError::new(
            "CLI001_USAGE",
            format!("Unknown memory subcommand '{sub}'"),
        )),
    }
}

fn dispatch_compare(args: &[String]) -> Result<JsonVal, MirageError> {
    let dir = args.get(1).ok_or_else(|| {
        MirageError::new(
            "CLI001_USAGE",
            "mirage compare <dir> --corpus <file.jsonl> (--baseline-url <u1> | --baseline-cmd <c1> | --recorded-baseline) (--candidate-url <u2> | --candidate-cmd <c2>) [--ignore-path <p>...] [--save <name>]",
        )
    })?;
    let corpus = flag_val(args, "--corpus")
        .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing --corpus <requests.jsonl>"))?;
    let baseline = if args.iter().any(|a| a == "--recorded-baseline") {
        CompareTarget::Recorded
    } else if let Some(u) = flag_val(args, "--baseline-url") {
        CompareTarget::Http(u.to_string())
    } else if let Some(c) = flag_val(args, "--baseline-cmd") {
        CompareTarget::Command(split_cmd_line(c)?)
    } else {
        return Err(MirageError::new(
            "CLI001_USAGE",
            "Need --baseline-url, --baseline-cmd, or --recorded-baseline",
        ));
    };
    let candidate = if let Some(u) = flag_val(args, "--candidate-url") {
        CompareTarget::Http(u.to_string())
    } else if let Some(c) = flag_val(args, "--candidate-cmd") {
        CompareTarget::Command(split_cmd_line(c)?)
    } else {
        return Err(MirageError::new(
            "CLI001_USAGE",
            "Need --candidate-url or --candidate-cmd",
        ));
    };
    let timeout_ms = flag_val(args, "--timeout-ms")
        .and_then(|s| s.parse::<u64>().ok())
        .unwrap_or(5000);
    let opts = CompareOptions {
        corpus_path: PathBuf::from(corpus),
        baseline,
        candidate,
        ignore_paths: flag_vals(args, "--ignore-path")?,
        timeout_ms,
        save_name: flag_val(args, "--save").map(String::from),
    };
    cmd_compare(Some(Path::new(dir)), &opts)
}

fn dispatch_spec_probe(args: &[String]) -> Result<JsonVal, MirageError> {
    if args.get(1).map(String::as_str) == Some("--emit-signature") {
        let dir = args.get(2).ok_or_else(|| {
            MirageError::new(
                "CLI001_USAGE",
                "mirage spec-probe --emit-signature <dir> <box>",
            )
        })?;
        let box_id = args.get(3).ok_or_else(|| {
            MirageError::new(
                "CLI001_USAGE",
                "mirage spec-probe --emit-signature <dir> <box>",
            )
        })?;
        return cmd_spec_probe_signature(Path::new(dir), box_id);
    }
    let fa = args.get(1).ok_or_else(|| {
        MirageError::new(
            "CLI001_USAGE",
            "mirage spec-probe <spec_a.json> [--union <spec_b.json>] [--signature <sig.json>]",
        )
    })?;
    let sb = match flag_val(args, "--union") {
        Some(fb) => Some(read_text_file(fb)?),
        None => None,
    };
    let sig = match flag_val(args, "--signature") {
        Some(fs) => Some(read_text_file(fs)?),
        None => None,
    };
    cmd_spec_probe_with_signature(&read_text_file(fa)?, sb.as_deref(), sig.as_deref())
}

fn dispatch(args: &[String]) -> Result<JsonVal, MirageError> {
    let Some(cmd) = args.first().map(String::as_str) else {
        return Err(MirageError::new(
            "CLI001_USAGE",
            "Usage: mirage <check|eval|spec-probe|init|status|schema|scope|swap|fuzz|commit|rollback|rewind|admit-scar|obligate|why-not|diff-reality|diff-histories|impact|clone|serve|mcp>",
        ));
    };
    match cmd {
        "check" => {
            let file = args.get(1).ok_or_else(|| {
                MirageError::new(
                    "CLI001_USAGE",
                    "mirage check <file> [--z3] [--audit-rules] [--allow-holes]",
                )
            })?;
            let z3 = args.iter().any(|a| a == "--z3");
            let audit = args.iter().any(|a| a == "--audit-rules");
            let holes = args.iter().any(|a| a == "--allow-holes");
            cmd_check(&read_text_file(file)?, z3, audit, holes)
        }
        "eval" => {
            let file = args.get(1).ok_or_else(|| {
                MirageError::new("CLI001_USAGE", "mirage eval <file> <brick> <args_json>")
            })?;
            let brick = args
                .get(2)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing brick name"))?;
            let ajson = args
                .get(3)
                .ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing JSON args array"))?;
            cmd_eval(&read_text_file(file)?, brick, ajson)
        }
        "spec-probe" => dispatch_spec_probe(args),
        "diff-oracle" => cmd_diff_oracle(&read_stdin()?),
        "obligate" => dispatch_obligate(args),
        "memory" => dispatch_memory(args),
        "compare" => dispatch_compare(args),
        "init" => dispatch_init(args),
        "status" | "schema" | "scope" | "swap" | "fuzz" | "commit" | "rollback" | "rewind"
        | "admit-scar" | "why-not" | "diff-reality" | "diff-histories" | "impact" | "clone" => {
            dispatch_world(cmd, args)
        }
        _ => Err(MirageError::new(
            "CLI001_USAGE",
            format!("Unknown subcommand '{cmd}'"),
        )),
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if let Some(help_text) = try_handle_help(&args) {
        print!("{help_text}");
        return ExitCode::SUCCESS;
    }
    if args.first().map(String::as_str) == Some("mcp") {
        return ExitCode::from(run_mcp_stdio() as u8);
    }
    if args.first().map(String::as_str) == Some("serve") {
        return match dispatch_serve(&args) {
            Ok(()) => ExitCode::SUCCESS,
            Err(e) => {
                eprintln!("{}", e.to_json().to_compact_string());
                ExitCode::from(1)
            }
        };
    }
    if args.first().map(String::as_str) == Some("ui") {
        return match dispatch_ui(&args) {
            Ok(()) => ExitCode::SUCCESS,
            Err(e) => {
                eprintln!("{}", e.to_json().to_compact_string());
                ExitCode::from(1)
            }
        };
    }
    match dispatch(&args) {
        Ok(jv) => {
            println!("{}", jv.to_pretty_string());
            let ok = jv.get("ok").and_then(|v| v.as_bool()).unwrap_or(true);
            if ok {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(1)
            }
        }
        Err(err) => {
            println!("{}", err.to_json().to_pretty_string());
            ExitCode::from(1)
        }
    }
}
