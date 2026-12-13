use super::{CallRequest, OrgWalEntry, digest, extract_state_update};
use mirage_core::bounds::PARAMS_MAX;
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone)]
pub struct StateInput {
    pub index: usize,
    pub key: String,
}

pub(super) fn resolve_inputs(
    state: &BTreeMap<String, JsonVal>,
    req: &CallRequest,
    extra: &[StateInput],
) -> Result<(Vec<JsonVal>, Vec<StateInput>), MirageError> {
    let invalid = |msg| MirageError::new("W014_DEPENDENCY", msg);
    if extra.len() + usize::from(req.state_arg_index.is_some()) > PARAMS_MAX {
        return Err(invalid("Too many state inputs"));
    }
    let mut inputs = extra.to_vec();
    if let Some(index) = req.state_arg_index {
        let key = req
            .state_key
            .clone()
            .ok_or_else(|| invalid("state_arg_index requires state_key"))?;
        inputs.push(StateInput { index, key });
    }
    if req
        .read_keys
        .iter()
        .chain(&req.write_keys)
        .chain(&req.state_key)
        .any(|s| s.is_empty())
    {
        return Err(invalid("Dependency keys cannot be empty"));
    }
    inputs.sort_by_key(|input| input.index);
    let mut args = req.args.clone();
    let mut prior = None;
    for input in &inputs {
        if prior == Some(input.index) || input.index > args.len() || input.key.is_empty() {
            return Err(invalid("Invalid or duplicate state argument binding"));
        }
        let value = state
            .get(&input.key)
            .ok_or_else(|| invalid("State input key not found"))?;
        args.insert(input.index, value.clone());
        prior = Some(input.index);
    }
    Ok((args, inputs))
}

fn keys<'a>(items: impl Iterator<Item = &'a String>) -> JsonVal {
    JsonVal::Arr(
        items
            .collect::<BTreeSet<_>>()
            .into_iter()
            .cloned()
            .map(JsonVal::Str)
            .collect(),
    )
}

impl OrgWalEntry {
    fn reads(&self) -> impl Iterator<Item = &String> {
        self.read_keys
            .iter()
            .chain(self.state_inputs.iter().map(|v| &v.key))
    }

    fn writes(&self) -> impl Iterator<Item = &String> {
        self.write_keys
            .iter()
            .chain(self.state_key.iter().filter(|_| self.ok))
    }

    pub(super) fn effect(&self) -> Option<(&String, &JsonVal)> {
        let key = self.state_key.as_ref().filter(|_| self.ok)?;
        Some((key, extract_state_update(&self.output)?))
    }

    pub(super) fn dependencies(&self) -> JsonVal {
        let inputs = self
            .state_inputs
            .iter()
            .map(|input| {
                JsonVal::obj(vec![
                    ("key", JsonVal::Str(input.key.clone())),
                    ("index", JsonVal::Int(input.index as i64)),
                    (
                        "hash",
                        self.args
                            .get(input.index)
                            .map(digest)
                            .unwrap_or(JsonVal::Null),
                    ),
                ])
            })
            .collect();
        JsonVal::obj(vec![
            ("declared_reads", keys(self.read_keys.iter())),
            ("declared_writes", keys(self.write_keys.iter())),
            ("read_keys", keys(self.reads())),
            ("write_keys", keys(self.writes())),
            (
                "inferred_reads",
                keys(
                    self.state_inputs
                        .iter()
                        .map(|v| &v.key)
                        .filter(|k| !self.read_keys.contains(k)),
                ),
            ),
            (
                "inferred_writes",
                keys(
                    self.state_key
                        .iter()
                        .filter(|k| self.ok && !self.write_keys.contains(k)),
                ),
            ),
            ("state_inputs", JsonVal::Arr(inputs)),
            (
                "effect_hash",
                self.effect()
                    .map(|(_, v)| digest(v))
                    .unwrap_or(JsonVal::Null),
            ),
        ])
    }
}

fn scan_cone<S>(
    len: usize,
    target: usize,
    mut tainted: S,
    touches: impl Fn(usize, &S) -> bool,
    mut remove: impl FnMut(usize, &mut S),
) {
    for i in target..len {
        if i == target || touches(i, &tainted) {
            remove(i, &mut tainted);
        }
    }
}

pub fn compute_causal_cone(wal: &[OrgWalEntry], target_idx: usize) -> BTreeSet<usize> {
    let mut removed = BTreeSet::new();
    scan_cone(
        wal.len(),
        target_idx,
        BTreeSet::new(),
        |i, dirty: &BTreeSet<&String>| {
            wal[i]
                .reads()
                .chain(wal[i].writes())
                .any(|k| dirty.contains(k))
        },
        |i, dirty| {
            removed.insert(i);
            dirty.extend(wal[i].writes());
        },
    );
    removed
}

#[cfg(kani)]
#[kani::proof]
#[kani::unwind(6)]
fn cone_matches_forward_reachability() {
    let reads: [u8; 4] = kani::any();
    let writes: [u8; 4] = kani::any();
    let target: usize = kani::any();
    let mut actual = [false; 4];
    scan_cone(
        4,
        target,
        0u8,
        |i, dirty| (reads[i] | writes[i]) & dirty != 0,
        |i, dirty| {
            actual[i] = true;
            *dirty |= writes[i];
        },
    );
    let mut reachable = [false; 4];
    for i in 0..4 {
        reachable[i] = i == target;
        for j in 0..i {
            if reachable[j] && writes[j] & (reads[i] | writes[i]) != 0 {
                reachable[i] = true;
            }
        }
    }
    assert_eq!(actual, reachable);
    kani::cover!(
        target == 0
            && actual == [true, false, true, true]
            && writes[0] & (reads[3] | writes[3]) == 0
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    fn event(
        declared: Option<&str>,
        input: Option<&str>,
        output: Option<&str>,
        ok: bool,
    ) -> OrgWalEntry {
        OrgWalEntry {
            seq: 0,
            action: "f".into(),
            cred_id: None,
            args: vec![JsonVal::Int(1)],
            state_inputs: input
                .into_iter()
                .map(|key| StateInput {
                    index: 0,
                    key: key.into(),
                })
                .collect(),
            read_keys: declared.into_iter().map(String::from).collect(),
            write_keys: vec![],
            state_key: output.map(String::from),
            budget_cost: 0,
            ok,
            output: if ok {
                JsonVal::Int(1)
            } else {
                JsonVal::obj(vec![("err", JsonVal::Null)])
            },
            ts_ms: 0,
        }
    }

    #[test]
    fn concrete_dependencies_match_all_four_call_paths() {
        let mut external = event(None, None, None, true);
        external.write_keys.push("a".into());
        let cases = [
            (event(None, None, None, true), 0, 0),
            (event(None, None, Some("a"), true), 0, 1),
            (event(None, None, Some("b"), true), 0, 2),
            (event(None, Some("a"), Some("b"), true), 1, 2),
            (event(Some("b"), None, Some("a"), true), 2, 1),
            (event(None, Some("b"), Some("a"), false), 2, 0),
            (event(Some("a"), Some("b"), None, true), 3, 0),
            (external, 0, 1),
        ];
        for pattern in 0..4096usize {
            let mut wal = Vec::new();
            let mut edges = [[false; 4]; 4];
            for j in 0..4 {
                let (entry, reads, writes) = &cases[(pattern >> (3 * j)) & 7];
                wal.push(entry.clone());
                edges[j][j] = true;
                for i in 0..j {
                    let earlier = cases[(pattern >> (3 * i)) & 7].2;
                    edges[i][j] = earlier & (reads | writes) != 0;
                }
            }
            for k in 0..4 {
                for i in 0..4 {
                    for j in 0..4 {
                        edges[i][j] |= edges[i][k] && edges[k][j];
                    }
                }
            }
            for (target, row) in edges.iter().enumerate() {
                let expected = (0..4).filter(|&i| row[i]).collect::<BTreeSet<_>>();
                assert_eq!(
                    compute_causal_cone(&wal, target),
                    expected,
                    "{pattern} at {target}"
                );
            }
        }
    }
}
