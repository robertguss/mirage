use crate::commands::cmd_world_init;
use crate::phase2::{cmd_world_impact, cmd_world_obligate_add_with_auth};
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use std::fs;
use std::path::Path;

struct TemplateSpec {
    name: &'static str,
    capability: &'static str,
    proposal: &'static str,
    slot_id: &'static str,
    slot_file: &'static str,
    schema_src: &'static str,
    slot_src: &'static str,
    agents_md: &'static str,
    obligations: &'static [&'static str],
}

const POLICY_SCHEMA: &str = r#"enum Status { Open, Approved, Cancelled }
enum Action { Approve, Cancel, Reopen }

record PolicyState {
  status: Status,
  revision: Int[0..=1000]
}
"#;

const POLICY_SLOT: &str = r#"brick step(state: PolicyState, action: Action) -> PolicyState
  requires state.revision >= 0
  requires state.revision <= 1000
  ensures result.revision >= state.revision
  ensures result.revision <= 1000
  ensures !(action == Action::Approve && state.status == Status::Open) || result.status == Status::Approved
  ensures !(action == Action::Cancel && state.status == Status::Open) || result.status == Status::Cancelled
  ensures !(action == Action::Reopen && state.status == Status::Cancelled) || result.status == Status::Open
{
  match action {
    Action::Approve => {
      if (state.status == Status::Open) {
        let next_rev = if (state.revision < 1000) { state.revision + 1 } else { 1000 };
        PolicyState { ..state, status: Status::Approved, revision: next_rev }
      } else {
        state
      }
    },
    Action::Cancel => {
      if (state.status == Status::Open) {
        let next_rev = if (state.revision < 1000) { state.revision + 1 } else { 1000 };
        PolicyState { ..state, status: Status::Cancelled, revision: next_rev }
      } else {
        state
      }
    },
    Action::Reopen => {
      if (state.status == Status::Cancelled) {
        let next_rev = if (state.revision < 1000) { state.revision + 1 } else { 1000 };
        PolicyState { ..state, status: Status::Open, revision: next_rev }
      } else {
        state
      }
    }
  }
}
"#;

const POLICY_OB_1: &str = r#"{
  "id": "ob_approve_open",
  "title": "Approving an Open record moves it to Approved and increments revision",
  "status": "authorized",
  "rationale": "Starter capability obligation for Policy.step approval transition.",
  "scope": { "slots": ["Policy.step"], "tags": ["starter", "lifecycle"] },
  "kind": "capability",
  "trajectory": {
    "initial_state": { "record": { "status": "Open", "revision": 0 } },
    "steps": [
      { "box": "Policy.step", "state_key": "record", "state_arg_index": 0, "args": ["Approve"] }
    ]
  },
  "expected_assertion": {
    "step": 0,
    "json_path_eq": { "path": "status", "value": "Approved" }
  }
}"#;

const POLICY_OB_2: &str = r#"{
  "id": "ob_cancel_then_reopen",
  "title": "Cancelling then reopening returns to Open at revision 2",
  "status": "authorized",
  "rationale": "Starter multi-step stateful trajectory proving cancel -> reopen roundtrip.",
  "scope": { "slots": ["Policy.step"], "tags": ["starter", "lifecycle"] },
  "kind": "capability",
  "trajectory": {
    "initial_state": { "record": { "status": "Open", "revision": 0 } },
    "steps": [
      { "box": "Policy.step", "state_key": "record", "state_arg_index": 0, "args": ["Cancel"] },
      { "box": "Policy.step", "state_key": "record", "state_arg_index": 0, "args": ["Reopen"] }
    ]
  },
  "expected_assertion": {
    "step": 1,
    "json_path_eq": { "path": "revision", "value": 2 }
  }
}"#;

const POLICY_AGENTS: &str = r#"# Working in this Mirage Policy World

This directory was scaffolded with `mirage init --template policy`.

## Files
- `mirage/schema.mir` — Shared enum and bounded record types (`PolicyState`).
- `mirage/policy.mir` — Pure decision slot `Policy.step`.
- `.mirage/obligations.json` — Executable stateful obligations.
- `.mirage/impact.json` — Slot, watched-file hashes, and optional downstream consumer probes.

## Change Loop
1. Inspect scope and starter ambiguity signature:
   `mirage scope . Policy.step`
   `mirage spec-probe --emit-signature . Policy.step`
2. Evolve schema (if needed) and stage candidate code:
   `mirage schema . --file mirage/schema.mir`
   `mirage swap . Policy.step --file mirage/policy.mir`
3. Verify Z3, obligations, and watched files:
   `mirage impact . --record-hashes`
4. Fuzz and commit atomically (or `mirage rollback .` / `mirage rewind .`):
   `mirage fuzz . && mirage commit .`
5. Optional owner authority gate:
   `mirage obligate lock-owner . --owner-token "$MIRAGE_OWNER_TOKEN"`
   `mirage obligate review .`
   `mirage obligate approve . --all-provisional --rationale "Owner approved"`
"#;

const TRIAGE_SCHEMA: &str = r#"enum Verdict { Approved, Rejected }

record ExternalRequest {
  requested_cents: Untrusted<Int>,
  reference_code: Untrusted<Str>
}

record SubjectPrivate {
  subject_id: Pii<Str>
}

record TriageDecision {
  verdict: Verdict,
  approved_cents: Int[0..=10000],
  remaining_budget: Int[0..=1000000],
  clean_code: Trusted<Str>,
  redacted_subject: Str
}
"#;

const TRIAGE_SLOT: &str = r#"brick decide(req: ExternalRequest, private_info: SubjectPrivate, budget: Budget, budget_cents: Int) -> TriageDecision
  requires budget_cents >= 0
  requires budget_cents <= 1000000
  requires budget_remaining(budget) == budget_cents
  spend_limit 10000
  ensures result.approved_cents >= 0
  ensures result.approved_cents <= 10000
  ensures result.approved_cents + result.remaining_budget == budget_cents
  ensures result.verdict == Verdict::Approved || result.approved_cents == 0
  ensures result.verdict == Verdict::Rejected || result.approved_cents >= 1
{
  let safe_subject = redact_pii(private_info.subject_id);
  match validate_alnum(req.reference_code) {
    Some(code) => {
      if (!str_eq(unwrap_trusted(code), "")) {
        match validate_int_range(req.requested_cents, 1, 10000) {
          Some(amt) => {
            let cents = unwrap_trusted(amt);
            if (budget_remaining(budget) >= cents) {
              let next_budget = budget_spend(budget, cents);
              let rem = budget_close(next_budget);
              TriageDecision {
                verdict: Verdict::Approved,
                approved_cents: cents,
                remaining_budget: rem,
                clean_code: code,
                redacted_subject: safe_subject
              }
            } else {
              let rem = budget_close(budget);
              TriageDecision {
                verdict: Verdict::Rejected,
                approved_cents: 0,
                remaining_budget: rem,
                clean_code: trust_literal("REJECTED"),
                redacted_subject: safe_subject
              }
            }
          },
          None => {
            let rem = budget_close(budget);
            TriageDecision {
              verdict: Verdict::Rejected,
              approved_cents: 0,
              remaining_budget: rem,
              clean_code: trust_literal("REJECTED"),
              redacted_subject: safe_subject
            }
          }
        }
      } else {
        let rem = budget_close(budget);
        TriageDecision {
          verdict: Verdict::Rejected,
          approved_cents: 0,
          remaining_budget: rem,
          clean_code: trust_literal("REJECTED"),
          redacted_subject: safe_subject
        }
      }
    },
    None => {
      let rem = budget_close(budget);
      TriageDecision {
        verdict: Verdict::Rejected,
        approved_cents: 0,
        remaining_budget: rem,
        clean_code: trust_literal("REJECTED"),
        redacted_subject: safe_subject
      }
    }
  }
}
"#;

const TRIAGE_OB_1: &str = r#"{
  "id": "ob_approve_valid_request",
  "title": "Valid request with clean code deducts exact cents from budget",
  "status": "authorized",
  "rationale": "Starter capability obligation for Triage.decide valid request path.",
  "scope": { "slots": ["Triage.decide"], "tags": ["starter", "budget"] },
  "kind": "capability",
  "trajectory": {
    "initial_state": {},
    "steps": [
      {
        "box": "Triage.decide",
        "args": [
          { "requested_cents": 2500, "reference_code": "REF_2026" },
          { "subject_id": "sub_9912" },
          50000,
          50000
        ]
      }
    ]
  },
  "expected_assertion": {
    "step": 0,
    "json_path_eq": { "path": "remaining_budget", "value": 47500 }
  }
}"#;

const TRIAGE_OB_2: &str = r#"{
  "id": "ob_reject_malformed_code",
  "title": "Malformed reference code is rejected with zero spend",
  "status": "authorized",
  "rationale": "Starter CaMeL validation obligation ensuring validate_alnum rejects injected characters.",
  "scope": { "slots": ["Triage.decide"], "tags": ["starter", "security"] },
  "kind": "capability",
  "trajectory": {
    "initial_state": {},
    "steps": [
      {
        "box": "Triage.decide",
        "args": [
          { "requested_cents": 2500, "reference_code": "BAD;DROP" },
          { "subject_id": "sub_9912" },
          50000,
          50000
        ]
      }
    ]
  },
  "expected_assertion": {
    "step": 0,
    "json_path_eq": { "path": "remaining_budget", "value": 50000 }
  }
}"#;

const TRIAGE_AGENTS: &str = r#"# Working in this Mirage Security & Triage World

This directory was scaffolded with `mirage init --template triage`.

## Membranes Enforced at Compile Time
- `Untrusted<T>` -> `Trusted<T>` via `validate_alnum` / `validate_int_range` (`S001_UNTRUSTED_CONTROL`).
- `Pii<T>` -> `redact_pii` (`S003_PII_LEAK` blocks direct and implicit branch leaks).
- Linear `Budget` + `spend_limit 10000` (`L001`/`L002`/`L003` + Z3 `Z010_SPEND_LIMIT`).

## Change Loop
1. Inspect scope and starter ambiguity signature:
   `mirage scope . Triage.decide`
   `mirage spec-probe --emit-signature . Triage.decide`
2. Evolve schema (if needed) and stage candidate code:
   `mirage schema . --file mirage/schema.mir`
   `mirage swap . Triage.decide --file mirage/triage.mir`
3. Verify Z3, obligations, and watched files:
   `mirage impact . --record-hashes`
4. Fuzz and commit atomically (or `mirage rollback .` / `mirage rewind .`):
   `mirage fuzz . && mirage commit .`
5. Optional owner authority gate:
   `mirage obligate lock-owner . --owner-token "$MIRAGE_OWNER_TOKEN"`
   `mirage obligate review .`
   `mirage obligate approve . --all-provisional --rationale "Owner approved"`
"#;

fn lookup_template(name: &str) -> Result<TemplateSpec, MirageError> {
    match name {
        "policy" => Ok(TemplateSpec {
            name: "policy",
            capability: "policy.workflow",
            proposal: "Starter stateful policy decision world",
            slot_id: "Policy.step",
            slot_file: "policy.mir",
            schema_src: POLICY_SCHEMA,
            slot_src: POLICY_SLOT,
            agents_md: POLICY_AGENTS,
            obligations: &[POLICY_OB_1, POLICY_OB_2],
        }),
        "triage" => Ok(TemplateSpec {
            name: "triage",
            capability: "triage.decision",
            proposal: "Starter CaMeL + PII + linear Budget triage world",
            slot_id: "Triage.decide",
            slot_file: "triage.mir",
            schema_src: TRIAGE_SCHEMA,
            slot_src: TRIAGE_SLOT,
            agents_md: TRIAGE_AGENTS,
            obligations: &[TRIAGE_OB_1, TRIAGE_OB_2],
        }),
        _ => Err(MirageError::new(
            "CLI001_USAGE",
            format!("Unknown template '{name}'. Supported templates: policy, triage"),
        )),
    }
}

fn write_text(path: &Path, content: &str) -> Result<(), MirageError> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| {
            MirageError::new(
                "IO010_WRITE",
                format!("Failed creating '{}': {e}", parent.display()),
            )
        })?;
    }
    fs::write(path, content).map_err(|e| {
        MirageError::new(
            "IO010_WRITE",
            format!("Failed writing '{}': {e}", path.display()),
        )
    })
}

fn build_impact_manifest(spec: &TemplateSpec) -> JsonVal {
    let slot_rel = format!("mirage/{}", spec.slot_file);
    JsonVal::obj(vec![
        ("capability", JsonVal::Str(spec.capability.to_string())),
        ("slot", JsonVal::Str(spec.slot_id.to_string())),
        ("proposal", JsonVal::Str(spec.proposal.to_string())),
        (
            "watched_files",
            JsonVal::Arr(vec![
                JsonVal::obj(vec![
                    ("path", JsonVal::Str("mirage/schema.mir".to_string())),
                    ("sha256", JsonVal::Str(String::new())),
                ]),
                JsonVal::obj(vec![
                    ("path", JsonVal::Str(slot_rel)),
                    ("sha256", JsonVal::Str(String::new())),
                ]),
            ]),
        ),
        ("consumers", JsonVal::Arr(Vec::new())),
    ])
}

pub fn cmd_world_init_template(dir: &Path, template: &str) -> Result<JsonVal, MirageError> {
    let spec = lookup_template(template)?;
    if dir.join(".mirage").join("world.json").exists() {
        return Err(MirageError::new(
            "IO010_EXISTS",
            format!("Mirage world already exists in '{}'", dir.display()),
        ));
    }
    let schema_path = dir.join("mirage").join("schema.mir");
    let slot_path = dir.join("mirage").join(spec.slot_file);
    let agents_path = dir.join("AGENTS.md");
    write_text(&schema_path, spec.schema_src)?;
    write_text(&slot_path, spec.slot_src)?;
    write_text(&agents_path, spec.agents_md)?;

    let boxes = vec![(spec.slot_id.to_string(), spec.slot_src.to_string())];
    let init = cmd_world_init(dir, spec.schema_src, &boxes)?;
    for ob_json in spec.obligations {
        cmd_world_obligate_add_with_auth(dir, ob_json, None)?;
    }
    let impact_path = dir.join(".mirage").join("impact.json");
    write_text(
        &impact_path,
        &build_impact_manifest(&spec).to_pretty_string(),
    )?;
    let recorded = cmd_world_impact(dir, None, true, false)?;
    let obligations_ok = recorded
        .get("obligations")
        .and_then(|o| o.get("ok"))
        .and_then(JsonVal::as_bool)
        .unwrap_or(false);
    if !obligations_ok {
        return Err(MirageError::new(
            "W016_OBLIGATION",
            format!("Template '{}' starter obligations failed", spec.name),
        ));
    }
    Ok(JsonVal::obj(vec![
        ("ok", JsonVal::Bool(true)),
        ("template", JsonVal::Str(spec.name.to_string())),
        ("world_dir", JsonVal::Str(dir.display().to_string())),
        ("slot", JsonVal::Str(spec.slot_id.to_string())),
        (
            "files",
            JsonVal::Arr(vec![
                JsonVal::Str("mirage/schema.mir".to_string()),
                JsonVal::Str(format!("mirage/{}", spec.slot_file)),
                JsonVal::Str("AGENTS.md".to_string()),
                JsonVal::Str(".mirage/impact.json".to_string()),
            ]),
        ),
        (
            "obligations_seeded",
            JsonVal::Int(spec.obligations.len() as i64),
        ),
        (
            "schema_hash",
            init.get("schema_hash").cloned().unwrap_or(JsonVal::Null),
        ),
    ]))
}
