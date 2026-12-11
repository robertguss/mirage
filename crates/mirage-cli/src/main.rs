use mirage_cli::commands::{
    cmd_check, cmd_eval, cmd_spec_probe, cmd_world_admit_scar, cmd_world_commit, cmd_world_fuzz,
    cmd_world_init, cmd_world_rewind, cmd_world_rollback, cmd_world_scope, cmd_world_status,
    cmd_world_swap, read_text_file,
};
use mirage_cli::mcp::run_mcp_stdio;
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use std::io::{self, Read};
use std::path::Path;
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

fn dispatch_world(cmd: &str, args: &[String]) -> Result<JsonVal, MirageError> {
    let dir = args.get(1).ok_or_else(|| MirageError::new("CLI001_USAGE", format!("mirage {cmd} <dir> ...")))?;
    match cmd {
        "init" => {
            let sf = args.get(2).ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing schema file"))?;
            let mut boxes = Vec::new();
            for spec in args.iter().skip(3) {
                let (bname, bpath) = spec.split_once('=').ok_or_else(|| MirageError::new("CLI001_USAGE", "Box arg must be name=file"))?;
                boxes.push((bname.to_string(), read_text_file(bpath)?));
            }
            cmd_world_init(Path::new(dir), &read_text_file(sf)?, &boxes)
        }
        "status" => cmd_world_status(Path::new(dir)),
        "scope" => {
            let box_id = args.get(2).ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing box name"))?;
            cmd_world_scope(Path::new(dir), box_id)
        }
        "swap" => {
            let box_id = args.get(2).ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing box name"))?;
            let src = read_source_arg(args)?;
            cmd_world_swap(Path::new(dir), box_id, &src, !args.iter().any(|a| a == "--no-z3"))
        }
        "fuzz" => dispatch_fuzz(Path::new(dir), args),
        "commit" => cmd_world_commit(Path::new(dir)),
        "rollback" => cmd_world_rollback(Path::new(dir)),
        "rewind" => cmd_world_rewind(Path::new(dir)),
        "admit-scar" => cmd_world_admit_scar(Path::new(dir), &read_source_arg(args)?),
        _ => unreachable!(),
    }
}

fn dispatch(args: &[String]) -> Result<JsonVal, MirageError> {
    let Some(cmd) = args.first().map(String::as_str) else {
        return Err(MirageError::new(
            "CLI001_USAGE",
            "Usage: mirage <check|eval|spec-probe|init|status|scope|swap|fuzz|commit|rollback|rewind|admit-scar|mcp>",
        ));
    };
    match cmd {
        "check" => {
            let file = args.get(1).ok_or_else(|| MirageError::new("CLI001_USAGE", "mirage check <file> [--z3] [--audit-rules] [--allow-holes]"))?;
            let z3 = args.iter().any(|a| a == "--z3");
            let audit = args.iter().any(|a| a == "--audit-rules");
            let holes = args.iter().any(|a| a == "--allow-holes");
            cmd_check(&read_text_file(file)?, z3, audit, holes)
        }
        "eval" => {
            let file = args.get(1).ok_or_else(|| MirageError::new("CLI001_USAGE", "mirage eval <file> <brick> <args_json>"))?;
            let brick = args.get(2).ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing brick name"))?;
            let ajson = args.get(3).ok_or_else(|| MirageError::new("CLI001_USAGE", "Missing JSON args array"))?;
            cmd_eval(&read_text_file(file)?, brick, ajson)
        }
        "spec-probe" => {
            let fa = args.get(1).ok_or_else(|| MirageError::new("CLI001_USAGE", "mirage spec-probe <spec_a.json> [--union <spec_b.json>]"))?;
            let union_idx = args.iter().position(|a| a == "--union");
            let sb = match union_idx.and_then(|i| args.get(i + 1)) {
                Some(fb) => Some(read_text_file(fb)?),
                None => None,
            };
            cmd_spec_probe(&read_text_file(fa)?, sb.as_deref())
        }
        "init" | "status" | "scope" | "swap" | "fuzz" | "commit" | "rollback" | "rewind" | "admit-scar" => {
            dispatch_world(cmd, args)
        }
        _ => Err(MirageError::new("CLI001_USAGE", format!("Unknown subcommand '{cmd}'"))),
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.first().map(String::as_str) == Some("mcp") {
        return ExitCode::from(run_mcp_stdio() as u8);
    }
    match dispatch(&args) {
        Ok(jv) => {
            println!("{}", jv.to_pretty_string());
            let ok = jv.get("ok").and_then(|v| v.as_bool()).unwrap_or(true);
            if ok { ExitCode::SUCCESS } else { ExitCode::from(1) }
        }
        Err(err) => {
            println!("{}", err.to_json().to_pretty_string());
            ExitCode::from(1)
        }
    }
}
