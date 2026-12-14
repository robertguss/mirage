use super::*;

pub(super) fn groups() -> Vec<JsonVal> {
    let mut groups = strings();
    groups.extend(ranges());
    groups.push(argument_order());
    groups.extend(lists());
    groups.push(budgets());
    for group in &groups {
        check_runs(group);
    }
    groups
}

fn strings() -> Vec<JsonVal> {
    let pairs = [
        ("", ""),
        ("", "é"),
        ("abc", ""),
        ("a\0b", "\0"),
        ("é", "é"),
        ("e\u{301}", "é"),
        ("é界🦀", "界"),
        ("é界🦀", "é"),
        ("é界🦀", "🦀"),
        ("🦀🦀", "🦀🦀"),
        ("ababa", "aba"),
        ("A_b!9λ", "_b"),
    ];
    let mut groups = Vec::new();
    let program = compile(
        r#"
record Text { size: Int, joined: Str, equal: Bool, found: Bool, starts: Bool, ends: Bool }
brick echo(s: Str) -> Str { s }
brick entry(s: Str, t: Str) -> Text {
    Text {
        size: str_len(str_concat(echo(s), t)), joined: str_concat(s, t),
        equal: str_eq(s, t), found: str_contains(s, t),
        starts: str_starts_with(s, t), ends: str_ends_with(s, t)
    }
}
"#,
    );
    let inputs = pairs.map(|(s, t)| vec![Value::Str(s.into()), Value::Str(t.into())]);
    groups.push(cases("utf8", &program, inputs.to_vec()));
    let compare =
        compile("brick entry(s: Str, t: Str) -> Pii<Bool> { pii_eq(pii_wrap(s), pii_wrap(t)) }");
    groups.push(cases("pii-equality", &compare, inputs.to_vec()));
    for (name, param, ty, expr) in [
        (
            "untrusted-size",
            "Untrusted<Str>",
            "Int",
            "untrusted_len(s)",
        ),
        (
            "clean",
            "Untrusted<Str>",
            "Str",
            "unwrap_trusted(sanitize_alnum(s))",
        ),
        (
            "validate-alnum",
            "Untrusted<Str>",
            "Option<Trusted<Str>>",
            "validate_alnum(s)",
        ),
        ("private-size", "Pii<Str>", "Pii<Int>", "pii_len(s)"),
        ("redact", "Pii<Str>", "Str", "redact_pii(s)"),
        ("trust", "Str", "Str", "unwrap_trusted(trust_literal(s))"),
    ] {
        let program = compile(&format!("brick entry(s: {param}) -> {ty} {{ {expr} }}"));
        let args = pairs.map(|(s, _)| vec![Value::Str(s.into())]);
        groups.push(cases(name, &program, args.into()));
    }
    groups
}

fn ranges() -> Vec<JsonVal> {
    let mut inputs = Vec::new();
    for x in [i64::MIN, -2, -1, 0, 1, 2, i64::MAX] {
        for (lo, hi) in [
            (i64::MIN, i64::MAX),
            (-1, 1),
            (0, 0),
            (1, -1),
            (i64::MAX, i64::MIN),
        ] {
            inputs.push(vec![Value::Int(x), Value::Int(lo), Value::Int(hi)]);
        }
    }
    let bounds = compile(
        r#"
record Bounds { small: Int, large: Int, clipped: Int }
brick entry(x: Int, lo: Int, hi: Int) -> Bounds {
    Bounds { small: int_min(x, lo), large: int_max(x, hi), clipped: int_clamp(x, lo, hi) }
}
"#,
    );
    let sanitize = compile(
        r#"
brick entry(x: Untrusted<Int>, lo: Int, hi: Int) -> Trusted<Int> { sanitize_int_range(x, lo, hi) }
"#,
    );
    let validate = compile(
        r#"
brick entry(x: Untrusted<Int>, lo: Int, hi: Int) -> Option<Trusted<Int>> { validate_int_range(x, lo, hi) }
"#,
    );
    vec![
        cases("bounds", &bounds, inputs.clone()),
        cases("sanitize", &sanitize, inputs.clone()),
        cases("validate-range", &validate, inputs),
    ]
}

fn argument_order() -> JsonVal {
    let program = compile(
        r#"
brick divide(x: Int) -> Int { 10 / x }
brick negate(x: Int) -> Int { -x }
brick increment(x: Int) -> Int { x + 1 }
brick entry(x: Int, y: Int, z: Int) -> Int {
    int_clamp(divide(x), negate(y), increment(z))
}
"#,
    );
    let mut inputs = Vec::new();
    for x in [0, 2] {
        for y in [i64::MIN, -10, 1] {
            for z in [0, 5, i64::MAX] {
                inputs.push(vec![Value::Int(x), Value::Int(y), Value::Int(z)]);
            }
        }
    }
    cases("builtin-order", &program, inputs)
}

fn lists() -> Vec<JsonVal> {
    let mut inputs = Vec::new();
    for xs in [vec![], vec![0], vec![2, 1, 0]] {
        for i in [i64::MIN, -1, 0, 1, 2, 3, i64::MAX] {
            inputs.push(vec![
                Value::List(xs.iter().copied().map(Value::Int).collect()),
                Value::Int(i),
            ]);
        }
    }
    let mut groups = Vec::new();
    for (name, ty, expr) in [
        ("push", "List<Int>", "list_push(xs, i)"),
        ("contains", "Bool", "list_contains(xs, i)"),
        ("get", "Int", "list_get(xs, i)"),
        ("get-opt", "Option<Int>", "list_get_opt(xs, i)"),
        ("is-some", "Bool", "option_is_some(list_get_opt(xs, i))"),
        (
            "eager-default",
            "Int",
            "option_unwrap_or(list_get_opt(xs, i), 12 / i)",
        ),
    ] {
        let src = format!("brick entry(xs: List<Int>, i: Int) -> {ty} {{ {expr} }}");
        groups.push(cases(name, &compile(&src), inputs.clone()));
    }
    let empty = compile("brick entry() -> Int { let xs: List<Int> = list_empty(); list_len(xs) }");
    groups.push(cases("empty", &empty, vec![vec![]]));
    groups
}

fn budgets() -> JsonVal {
    let program = compile(
        r#"
record Receipt { before: Int, after: Int }
brick entry(b: Budget, cost: Int) -> Receipt {
    let start = budget_remaining(b);
    let next = budget_spend(b, cost);
    Receipt { before: start, after: budget_close(next) }
}
"#,
    );
    let mut inputs = Vec::new();
    for remaining in [0, 1, 10, i64::MAX] {
        for cost in [-1, 0, 1, 10, 11, i64::MAX] {
            inputs.push(vec![Value::Budget(remaining), Value::Int(cost)]);
        }
    }
    cases("budget", &program, inputs)
}

fn check_runs(group: &JsonVal) {
    let name = group.get("name").unwrap().as_str().unwrap();
    for run in group.get("runs").unwrap().as_arr().unwrap() {
        let args = run.get("args").unwrap().as_arr().unwrap();
        let result = run.get("outcome").unwrap();
        let (cost, error) = match name {
            "utf8" => {
                let bytes = args
                    .iter()
                    .map(|v| v.as_str().unwrap().len())
                    .sum::<usize>();
                let fields = result.get("value").unwrap().get("fields").unwrap();
                assert_eq!(fields.get("size"), Some(&Int(bytes as i64)), "{args:?}");
                (22, None)
            }
            "pii-equality" => (5, None),
            "clean" | "trust" => (3, None),
            "private-size" | "untrusted-size" | "redact" | "validate-alnum" => (2, None),
            "bounds" | "sanitize" | "validate-range" => {
                let reversed = args[1].as_i64().unwrap() > args[2].as_i64().unwrap();
                (
                    if name == "bounds" { 11 } else { 4 },
                    reversed.then_some("E009_BOUNDS"),
                )
            }
            "builtin-order" => match args {
                [Int(0), _, _] => (6, Some("E006_DIV_ZERO")),
                [_, Int(i64::MIN), _] => (10, Some("E003_OVERFLOW")),
                [_, _, Int(i64::MAX)] => (15, Some("E003_OVERFLOW")),
                [_, Int(y), Int(z)] => (15, (-y > z + 1).then_some("E009_BOUNDS")),
                _ => unreachable!(),
            },
            "budget" => {
                let balance = args[0].get("budget").unwrap().as_i64().unwrap();
                let cost = args[1].as_i64().unwrap();
                if (0..=balance).contains(&cost) {
                    (11, None)
                } else {
                    (7, Some("E010_BUDGET_EXHAUSTED"))
                }
            }
            "empty" => (6, None),
            _ => list_expectation(name, args),
        };
        assert_eq!(
            result.get("error").and_then(JsonVal::as_str),
            error,
            "{name} {args:?}"
        );
        assert_eq!(run.get("fuel"), Some(&Int(cost)), "{name} {args:?}");
    }
}

fn list_expectation(name: &str, args: &[JsonVal]) -> (i64, Option<&'static str>) {
    let len = args[0].as_arr().unwrap().len() as i64;
    let index = args[1].as_i64().unwrap();
    match name {
        "push" | "contains" => (4 + len, None),
        "get" if !(0..len).contains(&index) => (3, Some("E009_BOUNDS")),
        "get" | "get-opt" => (4, None),
        "is-some" => (5, None),
        "eager-default" => (8, (index == 0).then_some("E006_DIV_ZERO")),
        _ => unreachable!(),
    }
}
