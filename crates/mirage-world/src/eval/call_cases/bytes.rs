use super::*;

pub(super) fn encoded(bs: &[u8]) -> JsonVal {
    JsonVal::obj(vec![(
        "bytes",
        Arr(bs.iter().map(|&b| Int(i64::from(b))).collect()),
    )])
}

pub(super) fn groups() -> Vec<JsonVal> {
    let samples = [
        vec![],
        vec![0],
        vec![0xff],
        vec![0xfe],
        vec![0, 127, 128, 255],
        "🦀".as_bytes().to_vec(),
    ];
    let mut groups = vec![all_octets()];
    for (name, param, ret, body) in [
        ("byte-identity", "Bytes", "Bytes", "bs"),
        ("byte-length", "Bytes", "Int", "bytes_len(bs)"),
        (
            "byte-untrusted",
            "Untrusted<Bytes>",
            "Int",
            "untrusted_len(bs)",
        ),
        ("byte-private", "Pii<Bytes>", "Pii<Int>", "pii_len(bs)"),
    ] {
        let program = compile(&format!("brick entry(bs: {param}) -> {ret} {{ {body} }}"));
        let args = samples
            .iter()
            .map(|bs| vec![Value::Bytes(bs.clone())])
            .collect();
        let group = cases(name, &program, args);
        for (run, bs) in runs(&group).iter().zip(&samples) {
            if name == "byte-identity" {
                check(run, 1, Some(encoded(bs)));
            } else {
                check(run, 2, Some(Int(bs.len() as i64)));
            }
        }
        groups.push(group);
    }
    let eq = compile("brick entry(bs: Bytes, other: Bytes) -> Bool { bytes_eq(bs, other) }");
    let get = compile(
        r#"
brick echo(bs: Bytes) -> Bytes { bs }
brick entry(bs: Bytes, i: Int) -> Int { bytes_get(echo(bs), i) }
"#,
    );
    let mut pairs = Vec::new();
    let mut indexed = Vec::new();
    for bs in &samples {
        for other in &samples {
            pairs.push(vec![Value::Bytes(bs.clone()), Value::Bytes(other.clone())]);
        }
        for i in [i64::MIN, -1, 0, 1, 2, 3, 4, i64::MAX] {
            indexed.push(vec![Value::Bytes(bs.clone()), Value::Int(i)]);
        }
    }
    let equal = cases("byte-equality", &eq, pairs);
    for run in runs(&equal) {
        let args = run.get("args").unwrap().as_arr().unwrap();
        check(run, 3, Some(JsonVal::Bool(args[0] == args[1])));
    }
    let lookup = cases("byte-index", &get, indexed);
    for run in runs(&lookup) {
        let args = run.get("args").unwrap().as_arr().unwrap();
        let bs = args[0].get("bytes").unwrap().as_arr().unwrap();
        let i = args[1].as_i64().unwrap();
        check(
            run,
            5,
            if (0..bs.len() as i64).contains(&i) {
                Some(bs[i as usize].clone())
            } else {
                None
            },
        );
    }
    groups.extend([equal, lookup]);
    groups
}

fn all_octets() -> JsonVal {
    let mut program = compile(r#"brick entry(i: Int) -> Int { bytes_get(b"", i) }"#);
    let mut entry = program["entry"].clone();
    let IrKind::Builtin { args, .. } = &mut entry.body.kind else {
        unreachable!()
    };
    args[0].kind = IrKind::BytesLit((0..=255).collect());
    replace_entry(&mut program, entry);
    let group = cases(
        "byte-literal",
        &program,
        (-1..=256).map(|i| vec![Value::Int(i)]).collect(),
    );
    for (i, run) in (-1..=256).zip(runs(&group)) {
        check(run, 3, (0..=255).contains(&i).then_some(Int(i)));
    }
    group
}

fn runs(group: &JsonVal) -> &[JsonVal] {
    group.get("runs").unwrap().as_arr().unwrap()
}

fn check(run: &JsonVal, cost: i64, expected: Option<JsonVal>) {
    let outcome = run.get("outcome").unwrap();
    match expected {
        Some(v) => assert_eq!(outcome.get("value"), Some(&v), "{run:?}"),
        None => assert_eq!(
            outcome.get("error").unwrap().as_str(),
            Some("E009_BOUNDS"),
            "{run:?}"
        ),
    }
    assert_eq!(run.get("fuel"), Some(&Int(cost)), "{run:?}");
}
