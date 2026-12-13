use super::*;

pub(super) fn groups() -> Vec<JsonVal> {
    let mut groups = map_cases(
        "Str",
        [vec![], vec!["é"], vec!["🦀", "é", "a", ""]],
        ["", "a", "e\u{301}", "é", "界", "🦀"].map(|s| Value::Str(s.into())),
    );
    groups.extend(map_cases(
        "Int",
        [vec![], vec!["10"], vec!["2", "10", "0", "-1"]],
        [i64::MIN, -1, 0, 2, 10, i64::MAX].map(Value::Int),
    ));
    groups
}

fn map_cases(kind: &str, samples: [Vec<&str>; 3], keys: [Value; 6]) -> Vec<JsonVal> {
    let mut unary = Vec::new();
    let mut inputs = Vec::new();
    for sample in samples {
        let items = sample
            .into_iter()
            .enumerate()
            .map(|(i, k)| (k.into(), Value::Int(10 + i as i64)));
        let map = Value::Map(items.collect());
        unary.push(vec![map.clone()]);
        for key in &keys {
            for n in [0, 3] {
                inputs.push(vec![map.clone(), key.clone(), Value::Int(n)]);
            }
        }
    }
    let ty = format!("Map<{kind}, Int>");
    let list = format!("List<{kind}>");
    let src = format!("brick entry() -> {ty} {{ map_empty() }}");
    let mut groups = vec![cases(
        &format!("map-empty-{kind}"),
        &compile(&src),
        vec![vec![]],
    )];
    for (name, ret, expr) in [
        ("map-len", "Int", "map_len(m)"),
        ("map-keys", list.as_str(), "map_keys(m)"),
    ] {
        let src = format!("brick entry(m: {ty}) -> {ret} {{ {expr} }}");
        groups.push(cases(
            &format!("{name}-{kind}"),
            &compile(&src),
            unary.clone(),
        ));
    }
    for (name, ret, expr) in [
        ("map-contains", "Bool", "map_contains(m, k)"),
        ("map-lookup", "Option<Int>", "map_lookup(m, k)"),
        ("map-default", "Int", "map_get(m, k, 12 / n)"),
        ("map-put", ty.as_str(), "map_put(m, k, n)"),
        ("map-put-keys", list.as_str(), "map_keys(map_put(m, k, n))"),
    ] {
        let src = format!("brick entry(m: {ty}, k: {kind}, n: Int) -> {ret} {{ {expr} }}");
        groups.push(cases(
            &format!("{name}-{kind}"),
            &compile(&src),
            inputs.clone(),
        ));
    }
    for group in &groups {
        let name = group.get("name").unwrap().as_str().unwrap();
        for run in group.get("runs").unwrap().as_arr().unwrap() {
            let args = run.get("args").unwrap().as_arr().unwrap();
            let (fuel, expected) = expectation(name.rsplit_once('-').unwrap().0, kind, args);
            let outcome = run.get("outcome").unwrap();
            match expected {
                Some(v) => assert_eq!(outcome.get("value"), Some(&v), "{name} {args:?}"),
                None => assert_eq!(
                    outcome.get("error").unwrap().as_str(),
                    Some("E006_DIV_ZERO")
                ),
            }
            assert_eq!(run.get("fuel"), Some(&Int(fuel)), "{name} {args:?}");
        }
    }
    groups
}

fn expectation(name: &str, kind: &str, args: &[JsonVal]) -> (i64, Option<JsonVal>) {
    let wrap = |m| JsonVal::obj(vec![("map", JsonVal::Obj(m))]);
    let keys = |m: &BTreeMap<String, JsonVal>| {
        Arr(m
            .keys()
            .map(|k| {
                if kind == "Int" {
                    Int(k.parse().unwrap())
                } else {
                    Str(k.clone())
                }
            })
            .collect())
    };
    if name == "map-empty" {
        return (2, Some(wrap(BTreeMap::new())));
    }
    let m = args[0].get("map").unwrap().as_obj().unwrap();
    let len = m.len() as i64;
    match name {
        "map-len" => return (3, Some(Int(len))),
        "map-keys" => return (3 + len, Some(keys(m))),
        _ => {}
    }
    let k = match &args[1] {
        Str(k) => k.clone(),
        Int(n) => n.to_string(),
        _ => unreachable!(),
    };
    let found = m.get(&k);
    let n = args[2].as_i64().unwrap();
    match name {
        "map-contains" => (5, Some(JsonVal::Bool(found.is_some()))),
        "map-lookup" => (
            5,
            Some(found.map_or(JsonVal::Null, |v| JsonVal::obj(vec![("some", v.clone())]))),
        ),
        "map-default" if n == 0 => (6, None),
        "map-default" => (8, Some(found.cloned().unwrap_or(Int(12 / n)))),
        "map-put" | "map-put-keys" => {
            let mut updated = m.clone();
            updated.insert(k, Int(n));
            if name == "map-put" {
                (5 + len, Some(wrap(updated)))
            } else {
                (7 + len + updated.len() as i64, Some(keys(&updated)))
            }
        }
        _ => unreachable!(),
    }
}
