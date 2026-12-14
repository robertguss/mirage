pub fn try_handle_help(args: &[String]) -> Option<String> {
    let first = args.first().map(String::as_str)?;
    if first == "--version" || first == "-V" {
        return Some(concat!("mirage ", env!("CARGO_PKG_VERSION"), "\n").to_string());
    }
    if first == "--help" || first == "-h" {
        return Some(root_help().to_string());
    }
    if first == "help" {
        let sub = args.get(1).map(String::as_str);
        let sub2 = args.get(2).map(String::as_str);
        return Some(match sub {
            Some(cmd) => subcommand_help(cmd, sub2).to_string(),
            None => root_help().to_string(),
        });
    }
    if args.iter().any(|a| a == "--help" || a == "-h") {
        let sub2 = args
            .get(1)
            .filter(|a| *a != "--help" && *a != "-h")
            .map(String::as_str);
        return Some(subcommand_help(first, sub2).to_string());
    }
    None
}

fn root_help() -> &'static str {
    concat!(
        "Mirage 0.1.0 - Executable Obligation & Decision Kernel\n\n",
        "Usage:\n",
        "  mirage <subcommand> [args...]\n",
        "  mirage help [subcommand]\n",
        "  mirage <subcommand> --help\n",
        "  mirage --version\n\n",
        "Check & Eval:\n",
        "  check          Check Mirage R4-E2 source (Layer-1 + optional --z3 / --audit-rules)\n",
        "  eval           Evaluate a brick deterministically on JSON args\n",
        "  spec-probe     Probe Loose-Spec JSON via Z3 o1 != o2 ambiguity check\n\n",
        "World & Schema Evolution:\n",
        "  init           Initialize .mirage/ world (from schema+boxes or --template policy|triage)\n",
        "  status         Show world version, hashes, scars, and obligation counts\n",
        "  scope          Emit minimal transitive schema/signatures for one box\n",
        "  schema         Stage candidate schema evolution without wiping obligations\n",
        "  swap           Compile, Z3-check, and stage candidate box source\n",
        "  fuzz           Run VOPR, Scars, and Authorized obligations against candidate\n",
        "  commit         Atomically promote candidate code and schema after fuzz pass\n",
        "  rollback       Discard staged candidate code, schema, and draft scars\n",
        "  rewind         Restore previous committed snapshot, code, and schema\n",
        "  admit-scar     Admit a permanent Sector 2 Scar JSON\n\n",
        "Obligations, Memory, Diffing & Cross-Stack Impact:\n",
        "  memory         Manage Living App Memory (init|status|put|resolve|context|drift|speculate|lock-owner)\n",
        "  obligate       Manage Scoped Obligations (add|list|status|verify|migrate|lock-owner|review|approve)\n",
        "  diff-histories Find minimal visible disagreement (WAL, BFS, or --alt-a/--alt-b)\n",
        "  impact         Run Z3 + obligations + watched-file hashes + consumer probes\n",
        "  why-not        Z3 MaxSMT counterfactual explaining why an input was rejected\n",
        "  diff-reality   Replay runtime WAL against active vs candidate (+ --z3-frame)\n",
        "  clone          Clone world directory (optionally --scrub-pii)\n\n",
        "Runtime & MCP:\n",
        "  serve          Start Two-Sector HTTP daemon (POST /api/step, /api/_mirage/*)\n",
        "  mcp            Start stdio MCP JSON-RPC server (31 tools)\n"
    )
}

fn obligate_help(sub: Option<&str>) -> &'static str {
    match sub {
        Some("add") => concat!(
            "Usage: mirage obligate add <dir> (--file <ob.json> | --stdin) [--owner-token <tok>]\n\n",
            "Upserts a Scoped Obligation (forbidden, capability, or paired_equivalence).\n",
            "On owner-locked worlds, agents without --owner-token / MIRAGE_OWNER_TOKEN must use status \"provisional\".\n",
            "Example JSON:\n",
            "  {\"id\":\"ob_1\",\"title\":\"...\",\"status\":\"provisional\",\"rationale\":\"...\",\n",
            "   \"scope\":{\"slots\":[\"Coffee.step\"]},\"kind\":\"capability\",\n",
            "   \"trajectory\":{\"initial_state\":{...},\"steps\":[{\"box\":\"Coffee.step\",\"state_key\":\"order\",\"state_arg_index\":0,\"args\":[\"Place\",1]}]},\n",
            "   \"expected_assertion\":{\"step\":0,\"json_path_eq\":{\"path\":\"state.phase\",\"value\":\"Waiting\"}}}\n"
        ),
        Some("list") => {
            "Usage: mirage obligate list <dir> [--status observed|provisional|authorized|superseded] [--slot <box>]\n"
        }
        Some("status") => concat!(
            "Usage: mirage obligate status <dir> <id> <status> --rationale \"...\" [--superseded-by <new_id>] [--owner-token <tok>]\n\n",
            "Transitions status (authorized and superseded require non-empty --rationale and owner token on locked worlds).\n"
        ),
        Some("verify") => "Usage: mirage obligate verify <dir> [--slot <box>] [--tag <tag>]\n",
        Some("migrate") => concat!(
            "Usage: mirage obligate migrate <dir> --fill Record.field=json [--fill ...] [--dry-run]\n\n",
            "Backfills schema-typed additive record defaults across non-superseded obligations,\n",
            "without overwriting existing fields or weakening assertions, then verifies all obligations.\n",
            "Example:\n",
            "  mirage obligate migrate . --fill OrderState.recall_count=0\n"
        ),
        Some("lock-owner") => concat!(
            "Usage: mirage obligate lock-owner <dir> --owner-token <tok> [--current-token <old>]\n\n",
            "Enables (or rotates) SHA-256 hashed owner authorization for Authorized/Superseded obligations.\n",
            "Also accepts MIRAGE_OWNER_TOKEN from the environment.\n"
        ),
        Some("review") => concat!(
            "Usage: mirage obligate review <dir> [--slot <box>]\n\n",
            "Evaluates pending Provisional obligations against the candidate world and prints\n",
            "a compact owner review packet with live step-by-step causal traces.\n"
        ),
        Some("approve") => concat!(
            "Usage: mirage obligate approve <dir> (--all-provisional | --id <id>...) --rationale \"...\" [--owner-token <tok>]\n\n",
            "Atomically authorizes pending Provisional obligations with owner rationale and owner token.\n"
        ),
        _ => concat!(
            "Usage: mirage obligate <add|list|status|verify|migrate|lock-owner|review|approve> <dir> ...\n\n",
            "Subcommands:\n",
            "  add        Add or update an obligation from --file or --stdin\n",
            "  list       List obligations with optional --status / --slot filters\n",
            "  status     Transition lifecycle status with --rationale\n",
            "  verify     Replay obligations against current candidate slots\n",
            "  migrate    Backfill additive --fill Record.field=json defaults and re-verify\n",
            "  lock-owner Lock Authorized/Superseded transitions to an owner token hash\n",
            "  review     Inspect pending Provisional obligations with live causal traces\n",
            "  approve    Atomically authorize Provisional obligations (--all-provisional or --id)\n"
        ),
    }
}

fn analysis_help(cmd: &str) -> Option<&'static str> {
    match cmd {
        "diff-histories" => Some(concat!(
            "Usage:\n",
            "  mirage diff-histories <dir> [--slot <box>] [--visible path1,path2]\n",
            "  mirage diff-histories <dir> --spec <explore.json> [--slot <box>] [--alt-a <a.mir>] [--alt-b <b.mir>]\n\n",
            "Compares active vs candidate (or two in-memory proposals --alt-a / --alt-b for --slot)\n",
            "without mutating .mirage/ and emits minimal visible witnesses + provisional obligation drafts.\n"
        )),
        "impact" => Some(concat!(
            "Usage: mirage impact <dir> [--manifest <impact.json>] [--record-hashes] [--no-z3]\n\n",
            "Runs Z3 on manifest slot, Scoped Obligations, watched-file SHA-256 staleness checks,\n",
            "and declared HTTP/command consumer probes, returning ship_ready verdict.\n"
        )),
        "why-not" => Some("Usage: mirage why-not <dir> <box> <args_json> [--want <json>]\n"),
        "diff-reality" => Some("Usage: mirage diff-reality <dir> [--box <box>] [--z3-frame]\n"),
        "clone" => Some("Usage: mirage clone <src_dir> <dst_dir> [--scrub-pii]\n"),
        _ => None,
    }
}

fn subcommand_help(cmd: &str, sub: Option<&str>) -> &'static str {
    if cmd == "obligate" {
        return obligate_help(sub);
    }
    if cmd == "memory" {
        return memory_help();
    }
    if let Some(txt) = analysis_help(cmd) {
        return txt;
    }
    match cmd {
        "check" => "Usage: mirage check <file.mir> [--z3] [--audit-rules] [--allow-holes]\n",
        "eval" => "Usage: mirage eval <file.mir> <brick> <args_json>\n",
        "spec-probe" => concat!(
            "Usage:\n",
            "  mirage spec-probe <spec_a.json> [--union <spec_b.json>] [--signature <sig.json>]\n",
            "  mirage spec-probe --emit-signature <dir> <box>\n\n",
            "Runs Z3 o1 != o2 ambiguity probing on a Loose-Spec JSON (or vocabulary-checked dual-translator union),\n",
            "or emits a canonical starter signature (inputs, bounds preconditions, enum_legend) from a world slot.\n",
            "Example JSON:\n",
            "  {\"inputs\":[{\"name\":\"base_fee\",\"ty\":\"Int\"},{\"name\":\"is_member\",\"ty\":\"Bool\"}],\n",
            "   \"preconditions\":[{\"op\":\">\",\"args\":[\"base_fee\",0]}],\n",
            "   \"rules\":[{\"when\":\"is_member\",\"allowed_outputs\":[0,\"base_fee\"]},\n",
            "            {\"when\":{\"op\":\"not\",\"args\":[\"is_member\"]},\"allowed_outputs\":[\"base_fee\"]}]}\n"
        ),
        "init" => concat!(
            "Usage:\n",
            "  mirage init --template <policy|triage> <dir>\n",
            "  mirage init <dir> <schema.mir> <box=file.mir> [...]\n\n",
            "Templates scaffold mirage/schema.mir, mirage/<slot>.mir, AGENTS.md, starter Authorized\n",
            "obligations, and .mirage/impact.json with recorded watched-file hashes.\n"
        ),
        "status" => "Usage: mirage status <dir>\n",
        "scope" => "Usage: mirage scope <dir> <box>\n",
        "schema" => {
            "Usage: mirage schema <dir> (--file <schema.mir> | --stdin)\n\nStages candidate schema in CAS without erasing Scars or Obligations.\n"
        }
        "swap" => {
            "Usage: mirage swap <dir> <box> (--file <box.mir> | --stdin) [--no-z3]\n\nCompiles, Z3-checks, and stages candidate box against candidate schema.\n"
        }
        "fuzz" => "Usage: mirage fuzz <dir> [--seeds N] [--box <box>]\n",
        "commit" => "Usage: mirage commit <dir>\n",
        "rollback" => "Usage: mirage rollback <dir>\n",
        "rewind" => "Usage: mirage rewind <dir>\n",
        "admit-scar" => "Usage: mirage admit-scar <dir> (--file <scar.json> | --stdin)\n",
        "serve" => {
            "Usage: mirage serve <dir> [--host 127.0.0.1] [--port 18901] [--max-budget 100000] [--trace <file>] [--admin-token <tok>]\n"
        }
        "mcp" => {
            "Usage: mirage mcp\n\nStarts JSON-RPC stdio MCP server exposing 31 Mirage tools.\n"
        }
        _ => root_help(),
    }
}

fn memory_help() -> &'static str {
    concat!(
        "Usage: mirage memory <init|status|put|resolve|context|drift|speculate|lock-owner> <dir> ...\n\n",
        "Subcommands:\n",
        "  init        Create .mirage/facts.jsonl + disposable SQLite WAL index on any repo\n",
        "  status      Show active 6-bucket node counts, edges, open questions, and drift count\n",
        "  put         Append FactEvent(s) (--file or --stdin) to .mirage/facts.jsonl\n",
        "  resolve     Resolve an open question into an authorized decision (--choice --rationale)\n",
        "  context     Query compact graph context (--focus <id|query> [--depth N] [--as-of tx])\n",
        "  drift       Check SHA-256 staleness of impl_link files and list affected nodes\n",
        "  speculate   Run a read-only SAVEPOINT blast-radius diff (--file or --stdin)\n",
        "  lock-owner  Enable owner-token protection for standalone App Memory repos\n"
    )
}
