use super::*;

pub(super) fn groups() -> Vec<JsonVal> {
    let mut unary = Vec::new();
    let mut inputs = Vec::new();
    for keys in [vec![], vec!["é"], vec!["🦀", "é", "a", ""]] {
        let items = keys.into_iter().enumerate().map(|(i, k)| (k.into(), Value::Int(10 + i as i64)));
        let map = Value::Map(items.collect());
        unary.push(vec![map.clone()]);
        for key in ["", "a", "e\u{301}", "é", "界", "🦀"] {
            for n in [0, 3] {
                inputs.push(vec![map.clone(), Value::Str(key.into()), Value::Int(n)]);
            }
        }
    }
    let src = "brick entry() -> Map<Str, Int> { map_empty() }";
    let mut groups = vec![cases("map-empty", &compile(src), vec![vec![]])];
    for (name, ty, expr) in [
        ("map-len", "Int", "map_len(m)"),
        ("map-keys", "List<Str>", "map_keys(m)"),
    ] {
        let src = format!("brick entry(m: Map<Str, Int>) -> {ty} {{ {expr} }}");
        groups.push(cases(name, &compile(&src), unary.clone()));
    }
    for (name, ty, expr) in [
        ("map-contains", "Bool", "map_contains(m, k)"),
        ("map-lookup", "Option<Int>", "map_lookup(m, k)"),
        ("map-default", "Int", "map_get(m, k, 12 / n)"),
        ("map-put", "Map<Str, Int>", "map_put(m, k, n)"),
        ("map-put-keys", "List<Str>", "map_keys(map_put(m, k, n))"),
    ] {
        let src = format!("brick entry(m: Map<Str, Int>, k: Str, n: Int) -> {ty} {{ {expr} }}");
        groups.push(cases(name, &compile(&src), inputs.clone()));
    }
    for group in &groups {
        let name = group.get("name").unwrap().as_str().unwrap();
        for run in group.get("runs").unwrap().as_arr().unwrap() {
            let args = run.get("args").unwrap().as_arr().unwrap();
            let (fuel, expected) = expectation(name, args);
            let outcome = run.get("outcome").unwrap();
            match expected {
                Some(v) => assert_eq!(outcome.get("value"), Some(&v), "{name} {args:?}"),
                None => assert_eq!(outcome.get("error").unwrap().as_str(), Some("E006_DIV_ZERO")),
            }
            assert_eq!(run.get("fuel"), Some(&Int(fuel)), "{name} {args:?}");
        }
    }
    groups
}

fn expectation(name: &str, args: &[JsonVal]) -> (i64, Option<JsonVal>) {
    let wrap = |m| JsonVal::obj(vec![("map", JsonVal::Obj(m))]);
    let keys = |m: &BTreeMap<String, JsonVal>| Arr(m.keys().cloned().map(Str).collect());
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
    let k = args[1].as_str().unwrap();
    let found = m.get(k);
    let n = args[2].as_i64().unwrap();
    match name {
        "map-contains" => (5, Some(JsonVal::Bool(found.is_some()))),
        "map-lookup" => (5, Some(found.map_or(JsonVal::Null, |v| JsonVal::obj(vec![("some", v.clone())])))),
        "map-default" if n == 0 => (6, None),
        "map-default" => (8, Some(found.cloned().unwrap_or(Int(12 / n)))),
        "map-put" | "map-put-keys" => {
            let mut updated = m.clone();
            updated.insert(k.into(), Int(n));
            if name == "map-put" {
                (5 + len, Some(wrap(updated)))
            } else {
                (7 + len + updated.len() as i64, Some(keys(&updated)))
            }
        }
        _ => unreachable!(),
    }
}
