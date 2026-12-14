use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_core::sha256::sha256_hex;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum NodeKind {
    Entity,
    Capability,
    Decision,
    Promise,
    Observation,
    Question,
    ImplLink,
}

impl NodeKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Entity => "entity",
            Self::Capability => "capability",
            Self::Decision => "decision",
            Self::Promise => "promise",
            Self::Observation => "observation",
            Self::Question => "question",
            Self::ImplLink => "impl_link",
        }
    }

    pub fn parse(s: &str) -> Result<Self, MirageError> {
        match s {
            "entity" => Ok(Self::Entity),
            "capability" => Ok(Self::Capability),
            "decision" => Ok(Self::Decision),
            "promise" => Ok(Self::Promise),
            "observation" => Ok(Self::Observation),
            "question" => Ok(Self::Question),
            "impl_link" => Ok(Self::ImplLink),
            _ => Err(mem_err(format!("Unknown node kind '{s}'"))),
        }
    }

    pub fn sort_rank(self) -> u8 {
        match self {
            Self::Question => 0,
            Self::Decision => 1,
            Self::Promise => 2,
            Self::Entity => 3,
            Self::Capability => 4,
            Self::Observation => 5,
            Self::ImplLink => 6,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Authority {
    Observed,
    Inferred,
    Provisional,
    Authorized,
    Superseded,
}

impl Authority {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Observed => "observed",
            Self::Inferred => "inferred",
            Self::Provisional => "provisional",
            Self::Authorized => "authorized",
            Self::Superseded => "superseded",
        }
    }

    pub fn parse(s: &str) -> Result<Self, MirageError> {
        match s {
            "observed" => Ok(Self::Observed),
            "inferred" => Ok(Self::Inferred),
            "provisional" => Ok(Self::Provisional),
            "authorized" => Ok(Self::Authorized),
            "superseded" => Ok(Self::Superseded),
            _ => Err(mem_err(format!("Unknown authority '{s}'"))),
        }
    }

    pub fn requires_owner(self) -> bool {
        matches!(self, Self::Authorized | Self::Superseded)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EdgeRel {
    RelatesTo,
    Reads,
    Writes,
    JustifiedBy,
    ConstrainedBy,
    VerifiedBy,
    EvidencedBy,
    Supersedes,
    Raises,
    ImplementedBy,
}

impl EdgeRel {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::RelatesTo => "relates_to",
            Self::Reads => "reads",
            Self::Writes => "writes",
            Self::JustifiedBy => "justified_by",
            Self::ConstrainedBy => "constrained_by",
            Self::VerifiedBy => "verified_by",
            Self::EvidencedBy => "evidenced_by",
            Self::Supersedes => "supersedes",
            Self::Raises => "raises",
            Self::ImplementedBy => "implemented_by",
        }
    }

    pub fn parse(s: &str) -> Result<Self, MirageError> {
        match s {
            "relates_to" => Ok(Self::RelatesTo),
            "reads" => Ok(Self::Reads),
            "writes" => Ok(Self::Writes),
            "justified_by" => Ok(Self::JustifiedBy),
            "constrained_by" => Ok(Self::ConstrainedBy),
            "verified_by" => Ok(Self::VerifiedBy),
            "evidenced_by" => Ok(Self::EvidencedBy),
            "supersedes" => Ok(Self::Supersedes),
            "raises" => Ok(Self::Raises),
            "implemented_by" => Ok(Self::ImplementedBy),
            _ => Err(mem_err(format!("Unknown edge relation '{s}'"))),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EdgeOrigin {
    Explicit,
    Inferred,
    Observed,
}

impl EdgeOrigin {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Explicit => "explicit",
            Self::Inferred => "inferred",
            Self::Observed => "observed",
        }
    }

    pub fn parse(s: &str) -> Result<Self, MirageError> {
        match s {
            "explicit" => Ok(Self::Explicit),
            "inferred" => Ok(Self::Inferred),
            "observed" => Ok(Self::Observed),
            _ => Err(mem_err(format!("Unknown edge origin '{s}'"))),
        }
    }
}

#[derive(Debug, Clone)]
pub enum FactOp {
    AssertNode {
        id: String,
        kind: NodeKind,
        authority: Authority,
        payload: JsonVal,
    },
    AssertEdge {
        edge_id: String,
        from_id: String,
        rel: EdgeRel,
        to_id: String,
        label: String,
        origin: EdgeOrigin,
    },
    Retract {
        target_kind: String,
        target_id: String,
        reason: String,
    },
    Supersede {
        old_id: String,
        new_id: String,
        kind: NodeKind,
        authority: Authority,
        payload: JsonVal,
        rationale: String,
    },
}

#[derive(Debug, Clone)]
pub struct FactEvent {
    pub tx: i64,
    pub recorded_at_ms: i64,
    pub valid_from_ms: i64,
    pub valid_to_ms: Option<i64>,
    pub actor: String,
    pub op: FactOp,
}

pub fn mem_err(msg: impl Into<String>) -> MirageError {
    MirageError::new("M001_MEMORY", msg)
}

pub fn req_str(jv: &JsonVal, key: &str) -> Result<String, MirageError> {
    let s = jv
        .get(key)
        .and_then(JsonVal::as_str)
        .map(str::trim)
        .filter(|v| !v.is_empty())
        .ok_or_else(|| mem_err(format!("Missing non-empty string field '{key}'")))?;
    Ok(s.to_string())
}

pub fn opt_str(jv: &JsonVal, key: &str) -> String {
    jv.get(key)
        .and_then(JsonVal::as_str)
        .map(|s| s.trim().to_string())
        .unwrap_or_default()
}

pub fn validate_node_payload(kind: NodeKind, payload: &JsonVal) -> Result<(), MirageError> {
    if payload.as_obj().is_none() {
        return Err(mem_err("Node 'payload' must be a JSON object"));
    }
    match kind {
        NodeKind::Entity | NodeKind::Capability => {
            req_str(payload, "name")?;
        }
        NodeKind::Decision => {
            req_str(payload, "title")?;
            req_str(payload, "choice")?;
            req_str(payload, "rationale")?;
        }
        NodeKind::Promise => {
            req_str(payload, "title")?;
            req_str(payload, "statement")?;
        }
        NodeKind::Observation => {
            req_str(payload, "title")?;
            req_str(payload, "evidence")?;
        }
        NodeKind::Question => {
            req_str(payload, "prompt")?;
        }
        NodeKind::ImplLink => {
            req_str(payload, "path")?;
            req_str(payload, "role")?;
        }
    }
    Ok(())
}

pub fn default_edge_id(from_id: &str, rel: EdgeRel, to_id: &str, label: &str) -> String {
    let raw = format!("{from_id}|{}|{to_id}|{label}", rel.as_str());
    format!("edge_{}", &sha256_hex(raw.as_bytes())[..16])
}

fn collect_strings(v: &JsonVal, out: &mut Vec<String>) {
    match v {
        JsonVal::Str(s) if !s.trim().is_empty() => out.push(s.trim().to_string()),
        JsonVal::Arr(xs) => {
            for item in xs {
                collect_strings(item, out);
            }
        }
        JsonVal::Obj(map) => {
            for (k, val) in map {
                if k != "sha256" {
                    collect_strings(val, out);
                }
            }
        }
        _ => {}
    }
}

pub fn searchable_text(id: &str, kind: NodeKind, payload: &JsonVal) -> String {
    let mut parts = vec![id.to_string(), kind.as_str().to_string()];
    collect_strings(payload, &mut parts);
    parts.join(" ")
}

fn parse_fact_op(jv: &JsonVal) -> Result<FactOp, MirageError> {
    let op_name = req_str(jv, "op")?;
    match op_name.as_str() {
        "assert_node" => {
            let id = req_str(jv, "id")?;
            let kind = NodeKind::parse(&req_str(jv, "kind")?)?;
            let authority = Authority::parse(
                jv.get("authority")
                    .and_then(JsonVal::as_str)
                    .unwrap_or("provisional"),
            )?;
            let payload = jv
                .get("payload")
                .cloned()
                .ok_or_else(|| mem_err("Missing 'payload' on assert_node"))?;
            validate_node_payload(kind, &payload)?;
            Ok(FactOp::AssertNode {
                id,
                kind,
                authority,
                payload,
            })
        }
        "assert_edge" => parse_assert_edge(jv),
        "retract" => parse_retract(jv),
        "supersede" => parse_supersede(jv),
        _ => Err(mem_err(format!("Unknown memory op '{op_name}'"))),
    }
}

fn parse_assert_edge(jv: &JsonVal) -> Result<FactOp, MirageError> {
    let from_id = req_str(jv, "from_id")?;
    let rel = EdgeRel::parse(&req_str(jv, "rel")?)?;
    let to_id = req_str(jv, "to_id")?;
    if from_id == to_id {
        return Err(mem_err("Self-loop edges are not allowed"));
    }
    let label = opt_str(jv, "label");
    let origin = EdgeOrigin::parse(
        jv.get("origin")
            .and_then(JsonVal::as_str)
            .unwrap_or("explicit"),
    )?;
    let edge_id = match jv.get("edge_id").and_then(JsonVal::as_str) {
        Some(s) if !s.trim().is_empty() => s.trim().to_string(),
        _ => default_edge_id(&from_id, rel, &to_id, &label),
    };
    Ok(FactOp::AssertEdge {
        edge_id,
        from_id,
        rel,
        to_id,
        label,
        origin,
    })
}

fn parse_retract(jv: &JsonVal) -> Result<FactOp, MirageError> {
    let target_kind = req_str(jv, "target_kind")?;
    if target_kind != "node" && target_kind != "edge" {
        return Err(mem_err("retract 'target_kind' must be 'node' or 'edge'"));
    }
    let target_id = req_str(jv, "target_id")?;
    let reason = req_str(jv, "reason")?;
    Ok(FactOp::Retract {
        target_kind,
        target_id,
        reason,
    })
}

fn parse_supersede(jv: &JsonVal) -> Result<FactOp, MirageError> {
    let old_id = req_str(jv, "old_id")?;
    let new_id = req_str(jv, "new_id")?;
    if old_id == new_id {
        return Err(mem_err("supersede requires distinct 'old_id' and 'new_id'"));
    }
    let kind = NodeKind::parse(&req_str(jv, "kind")?)?;
    let authority = Authority::parse(
        jv.get("authority")
            .and_then(JsonVal::as_str)
            .unwrap_or("authorized"),
    )?;
    let payload = jv
        .get("payload")
        .cloned()
        .ok_or_else(|| mem_err("Missing 'payload' on supersede"))?;
    validate_node_payload(kind, &payload)?;
    let rationale = req_str(jv, "rationale")?;
    Ok(FactOp::Supersede {
        old_id,
        new_id,
        kind,
        authority,
        payload,
        rationale,
    })
}

impl FactEvent {
    pub fn from_json(jv: &JsonVal) -> Result<Self, MirageError> {
        let tx = jv.get("tx").and_then(JsonVal::as_i64).unwrap_or(0);
        let recorded_at_ms = jv
            .get("recorded_at_ms")
            .and_then(JsonVal::as_i64)
            .unwrap_or(0);
        let valid_from_ms = jv
            .get("valid_from_ms")
            .and_then(JsonVal::as_i64)
            .unwrap_or(recorded_at_ms);
        let valid_to_ms = match jv.get("valid_to_ms") {
            None | Some(JsonVal::Null) => None,
            Some(v) => Some(
                v.as_i64()
                    .ok_or_else(|| mem_err("'valid_to_ms' must be an integer or null"))?,
            ),
        };
        let actor = match jv.get("actor").and_then(JsonVal::as_str) {
            Some(s) if !s.trim().is_empty() => s.trim().to_string(),
            _ => "agent".to_string(),
        };
        let op = parse_fact_op(jv)?;
        Ok(Self {
            tx,
            recorded_at_ms,
            valid_from_ms,
            valid_to_ms,
            actor,
            op,
        })
    }

    pub fn to_json(&self) -> JsonVal {
        let mut fields = vec![
            ("tx", JsonVal::Int(self.tx)),
            ("recorded_at_ms", JsonVal::Int(self.recorded_at_ms)),
            ("valid_from_ms", JsonVal::Int(self.valid_from_ms)),
            (
                "valid_to_ms",
                match self.valid_to_ms {
                    Some(t) => JsonVal::Int(t),
                    None => JsonVal::Null,
                },
            ),
            ("actor", JsonVal::Str(self.actor.clone())),
        ];
        append_op_json(&self.op, &mut fields);
        JsonVal::obj(fields)
    }
}

fn append_op_json(op: &FactOp, fields: &mut Vec<(&'static str, JsonVal)>) {
    match op {
        FactOp::AssertNode {
            id,
            kind,
            authority,
            payload,
        } => {
            fields.push(("op", JsonVal::Str("assert_node".to_string())));
            fields.push(("id", JsonVal::Str(id.clone())));
            fields.push(("kind", JsonVal::Str(kind.as_str().to_string())));
            fields.push(("authority", JsonVal::Str(authority.as_str().to_string())));
            fields.push(("payload", payload.clone()));
        }
        FactOp::AssertEdge {
            edge_id,
            from_id,
            rel,
            to_id,
            label,
            origin,
        } => {
            fields.push(("op", JsonVal::Str("assert_edge".to_string())));
            fields.push(("edge_id", JsonVal::Str(edge_id.clone())));
            fields.push(("from_id", JsonVal::Str(from_id.clone())));
            fields.push(("rel", JsonVal::Str(rel.as_str().to_string())));
            fields.push(("to_id", JsonVal::Str(to_id.clone())));
            fields.push(("label", JsonVal::Str(label.clone())));
            fields.push(("origin", JsonVal::Str(origin.as_str().to_string())));
        }
        FactOp::Retract {
            target_kind,
            target_id,
            reason,
        } => {
            fields.push(("op", JsonVal::Str("retract".to_string())));
            fields.push(("target_kind", JsonVal::Str(target_kind.clone())));
            fields.push(("target_id", JsonVal::Str(target_id.clone())));
            fields.push(("reason", JsonVal::Str(reason.clone())));
        }
        FactOp::Supersede {
            old_id,
            new_id,
            kind,
            authority,
            payload,
            rationale,
        } => {
            fields.push(("op", JsonVal::Str("supersede".to_string())));
            fields.push(("old_id", JsonVal::Str(old_id.clone())));
            fields.push(("new_id", JsonVal::Str(new_id.clone())));
            fields.push(("kind", JsonVal::Str(kind.as_str().to_string())));
            fields.push(("authority", JsonVal::Str(authority.as_str().to_string())));
            fields.push(("payload", payload.clone()));
            fields.push(("rationale", JsonVal::Str(rationale.clone())));
        }
    }
}
