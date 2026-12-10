from __future__ import annotations

CELL_IDS = ("r1_e1", "r1_e2", "r2_e1", "r2_e2", "r3_e1", "r3_e2", "r4_e1", "r4_e2")

COMMON_SEMANTICS = """## Shared Kernel Semantics
- **Primitive types:** `Int` (checked signed 64-bit; overflow is a Z3 proof failure), `Bool`, `Bytes` (immutable byte array, elements `0..255`).
- **Compound types:** Task-declared `Record` types, `Enum` types, and `Result<OkType, ErrType>`.
- **Operations:**
  - Arithmetic (`Int, Int -> Int`): `add`, `sub`, `mul`, `div` (floor div, Z3 requires divisor `> 0`), `mod` (Euclidean mod, Z3 requires divisor `> 0`), unary `neg`.
  - Comparisons (`Int, Int -> Bool`): `lt`, `le`, `gt`, `ge`.
  - Equality (`T, T -> Bool` for `Int`, `Bool`, `Enum`): `eq`, `ne`.
  - Boolean logic (`Bool, Bool -> Bool`, short-circuiting): `and`, `or`, unary `not`.
  - Bytes: `byte_len(buf) -> Int`, `byte_get(buf, idx) -> Int` (Z3 requires `0 <= idx < byte_len(buf)`).
  - Records, Enums, Results, Conditionals (`if`), and immutable local bindings.
- **No loops, no mutation, no comments, no implicit coercions.**
"""


def build_ssa_guide(explicit: bool) -> str:
    mode = "E1 (Explicit Types Everywhere)" if explicit else "E2 (Boundary Types Only)"
    if explicit:
        rules = (
            "## Wire Format: R1 Flat SSA / ANF — E1 (Explicit Types Everywhere)\n"
            "- Header: `brick name(p1: T1, p2: T2) -> RetType`\n"
            "- One flat statement per line; op arguments must be atoms (`Int` literal, `true`, `false`, param name, or `%var`). No nested expressions.\n"
            "- **Mandatory types (`E1`):** Every binding MUST declare its type (`%x: Type = ...`), every `if` MUST write `if<Type> <cond>`, and `ok`/`err` MUST write `ok<Result<O, E>> <atom>` / `err<Result<O, E>> <atom>`.\n"
            "- Ops: `add a b`, `sub a b`, `mul a b`, `div a b`, `mod a b`, `eq a b`, `ne a b`, `lt a b`, `le a b`, `gt a b`, `ge a b`, `and a b`, `or a b`, `not a`, `neg a`, `byte_len b`, `byte_get b i`, `field rec fname`, `record RecName { f1: a1, f2: a2 }`, `enum EnumName.Variant`, `ok<Result<O, E>> a`, `err<Result<O, E>> a`.\n"
            "- Blocks end with either `yield <atom>` or a tail `if<Type> <cond> ... else ... end`.\n\n"
            "## Worked Example (`clamp_add`)\n"
            "```text\n"
            "brick clamp_add(a: Int, b: Int, lim: Int) -> Result<Int, DemoErr>\n"
            "%bad: Bool = lt lim 0\n"
            "if<Result<Int, DemoErr>> %bad\n"
            "  %e: DemoErr = enum DemoErr.NegLimit\n"
            "  %r: Result<Int, DemoErr> = err<Result<Int, DemoErr>> %e\n"
            "  yield %r\n"
            "else\n"
            "  %s: Int = add a b\n"
            "  %over: Bool = gt %s lim\n"
            "  %val: Int = if<Int> %over\n"
            "    yield lim\n"
            "  else\n"
            "    yield %s\n"
            "  end\n"
            "  %okv: Result<Int, DemoErr> = ok<Result<Int, DemoErr>> %val\n"
            "  yield %okv\n"
            "end\n"
            "```\n"
        )
    else:
        rules = (
            "## Wire Format: R1 Flat SSA / ANF — E2 (Boundary Types Only)\n"
            "- Header: `brick name(p1: T1, p2: T2) -> RetType`\n"
            "- One flat statement per line; op arguments must be atoms (`Int` literal, `true`, `false`, param name, or `%var`). No nested expressions.\n"
            "- **Boundary-only types (`E2`):** Do NOT annotate `%x`, `if`, `ok`, or `err` with types; the compiler infers and materializes them.\n"
            "- Ops: `add a b`, `sub a b`, `mul a b`, `div a b`, `mod a b`, `eq a b`, `ne a b`, `lt a b`, `le a b`, `gt a b`, `ge a b`, `and a b`, `or a b`, `not a`, `neg a`, `byte_len b`, `byte_get b i`, `field rec fname`, `record RecName { f1: a1, f2: a2 }`, `enum EnumName.Variant`, `ok a`, `err a`.\n"
            "- Blocks end with either `yield <atom>` or a tail `if <cond> ... else ... end`.\n\n"
            "## Worked Example (`clamp_add`)\n"
            "```text\n"
            "brick clamp_add(a: Int, b: Int, lim: Int) -> Result<Int, DemoErr>\n"
            "%bad = lt lim 0\n"
            "if %bad\n"
            "  %e = enum DemoErr.NegLimit\n"
            "  %r = err %e\n"
            "  yield %r\n"
            "else\n"
            "  %s = add a b\n"
            "  %over = gt %s lim\n"
            "  %val = if %over\n"
            "    yield lim\n"
            "  else\n"
            "    yield %s\n"
            "  end\n"
            "  %okv = ok %val\n"
            "  yield %okv\n"
            "end\n"
            "```\n"
        )
    return f"# Mirage Spike 01 Guide — `r1` SSA / {mode}\n\n{COMMON_SEMANTICS}\n{rules}"


def build_sexpr_guide(explicit: bool) -> str:
    mode = "E1 (Explicit Types Everywhere)" if explicit else "E2 (Boundary Types Only)"
    if explicit:
        rules = (
            "## Wire Format: R2 Prefix S-Expressions — E1 (Explicit Types Everywhere)\n"
            "- Header: `(brick name ((p1 T1) (p2 T2)) RetType body)` where `Result` type is `(Result OkT ErrT)`.\n"
            "- **Mandatory types (`E1`):** `(let ((x Type expr) ...) body)`, `(if Type cond then else)`, `(ok (Result O E) expr)`, `(err (Result O E) expr)`.\n"
            "- Ops: `(add a b)` .. `(or a b)`, `(not a)`, `(neg a)`, `(byte_len b)`, `(byte_get b i)`, `(record Name (f1 e1) (f2 e2))`, `(field target fname)`, `(enum Name Variant)`.\n\n"
            "## Worked Example (`clamp_add`)\n"
            "```lisp\n"
            "(brick clamp_add ((a Int) (b Int) (lim Int)) (Result Int DemoErr)\n"
            "  (if (Result Int DemoErr) (lt lim 0)\n"
            "    (err (Result Int DemoErr) (enum DemoErr NegLimit))\n"
            "    (let ((s Int (add a b))\n"
            "          (val Int (if Int (gt s lim) lim s)))\n"
            "      (ok (Result Int DemoErr) val))))\n"
            "```\n"
        )
    else:
        rules = (
            "## Wire Format: R2 Prefix S-Expressions — E2 (Boundary Types Only)\n"
            "- Header: `(brick name ((p1 T1) (p2 T2)) RetType body)` where `Result` type is `(Result OkT ErrT)`.\n"
            "- **Boundary-only types (`E2`):** Do NOT write types on `let`, `if`, `ok`, or `err`: `(let ((x expr) ...) body)`, `(if cond then else)`, `(ok expr)`, `(err expr)`.\n"
            "- Ops: `(add a b)` .. `(or a b)`, `(not a)`, `(neg a)`, `(byte_len b)`, `(byte_get b i)`, `(record Name (f1 e1) (f2 e2))`, `(field target fname)`, `(enum Name Variant)`.\n\n"
            "## Worked Example (`clamp_add`)\n"
            "```lisp\n"
            "(brick clamp_add ((a Int) (b Int) (lim Int)) (Result Int DemoErr)\n"
            "  (if (lt lim 0)\n"
            "    (err (enum DemoErr NegLimit))\n"
            "    (let ((s (add a b))\n"
            "          (val (if (gt s lim) lim s)))\n"
            "      (ok val))))\n"
            "```\n"
        )
    return f"# Mirage Spike 01 Guide — `r2` S-Expr / {mode}\n\n{COMMON_SEMANTICS}\n{rules}"


def build_json_guide(explicit: bool) -> str:
    mode = "E1 (Explicit Types Everywhere)" if explicit else "E2 (Boundary Types Only)"
    if explicit:
        rules = (
            "## Wire Format: R3 Compact JSON Micro-Trees — E1 (Explicit Types Everywhere)\n"
            '- Root: `{"brick": "name", "params": [["p1", "T1"]], "returns": "Result<O, E>", "body": <expr>}`\n'
            '- Atoms: `{"int": 42}`, `{"bool": true}`, `{"var": "x"}`\n'
            '- Ops: `{"op": "add"|"sub"|"mul"|"div"|"mod"|"eq"|"ne"|"lt"|"le"|"gt"|"ge"|"and"|"or", "a": E, "b": E}`, `{"op": "not"|"neg", "a": E}`, `{"op": "byte_len", "buf": E}`, `{"op": "byte_get", "buf": E, "idx": E}`, `{"op": "record", "name": "R", "fields": {"f": E}}`, `{"op": "field", "target": E, "name": "f"}`, `{"op": "enum", "name": "E", "variant": "V"}`.\n'
            '- **Mandatory types (`E1`):** `let` binds MUST be `["name", "Type", expr]`; `if`, `ok`, and `err` MUST include `"ty": "Type"`.\n\n'
            "## Worked Example (`clamp_add`)\n"
            "```json\n"
            "{\n"
            '  "brick": "clamp_add",\n'
            '  "params": [["a", "Int"], ["b", "Int"], ["lim", "Int"]],\n'
            '  "returns": "Result<Int, DemoErr>",\n'
            '  "body": {\n'
            '    "op": "if", "ty": "Result<Int, DemoErr>",\n'
            '    "cond": {"op": "lt", "a": {"var": "lim"}, "b": {"int": 0}},\n'
            '    "then": {"op": "err", "ty": "Result<Int, DemoErr>", "val": {"op": "enum", "name": "DemoErr", "variant": "NegLimit"}},\n'
            '    "else": {\n'
            '      "op": "let",\n'
            '      "binds": [\n'
            '        ["s", "Int", {"op": "add", "a": {"var": "a"}, "b": {"var": "b"}}],\n'
            '        ["val", "Int", {"op": "if", "ty": "Int", "cond": {"op": "gt", "a": {"var": "s"}, "b": {"var": "lim"}}, "then": {"var": "lim"}, "else": {"var": "s"}}]\n'
            "      ],\n"
            '      "in": {"op": "ok", "ty": "Result<Int, DemoErr>", "val": {"var": "val"}}\n'
            "    }\n"
            "  }\n"
            "}\n"
            "```\n"
        )
    else:
        rules = (
            "## Wire Format: R3 Compact JSON Micro-Trees — E2 (Boundary Types Only)\n"
            '- Root: `{"brick": "name", "params": [["p1", "T1"]], "returns": "Result<O, E>", "body": <expr>}`\n'
            '- Atoms: `{"int": 42}`, `{"bool": true}`, `{"var": "x"}`\n'
            '- Ops: `{"op": "add"|"sub"|"mul"|"div"|"mod"|"eq"|"ne"|"lt"|"le"|"gt"|"ge"|"and"|"or", "a": E, "b": E}`, `{"op": "not"|"neg", "a": E}`, `{"op": "byte_len", "buf": E}`, `{"op": "byte_get", "buf": E, "idx": E}`, `{"op": "record", "name": "R", "fields": {"f": E}}`, `{"op": "field", "target": E, "name": "f"}`, `{"op": "enum", "name": "E", "variant": "V"}`.\n'
            '- **Boundary-only types (`E2`):** `let` binds MUST be `["name", expr]`; do NOT include `"ty"` on `if`, `ok`, or `err`.\n\n'
            "## Worked Example (`clamp_add`)\n"
            "```json\n"
            "{\n"
            '  "brick": "clamp_add",\n'
            '  "params": [["a", "Int"], ["b", "Int"], ["lim", "Int"]],\n'
            '  "returns": "Result<Int, DemoErr>",\n'
            '  "body": {\n'
            '    "op": "if",\n'
            '    "cond": {"op": "lt", "a": {"var": "lim"}, "b": {"int": 0}},\n'
            '    "then": {"op": "err", "val": {"op": "enum", "name": "DemoErr", "variant": "NegLimit"}},\n'
            '    "else": {\n'
            '      "op": "let",\n'
            '      "binds": [\n'
            '        ["s", {"op": "add", "a": {"var": "a"}, "b": {"var": "b"}}],\n'
            '        ["val", {"op": "if", "cond": {"op": "gt", "a": {"var": "s"}, "b": {"var": "lim"}}, "then": {"var": "lim"}, "else": {"var": "s"}}]\n'
            "      ],\n"
            '      "in": {"op": "ok", "val": {"var": "val"}}\n'
            "    }\n"
            "  }\n"
            "}\n"
            "```\n"
        )
    return f"# Mirage Spike 01 Guide — `r3` JSON / {mode}\n\n{COMMON_SEMANTICS}\n{rules}"


def build_text_guide(explicit: bool) -> str:
    mode = "E1 (Explicit Types Everywhere)" if explicit else "E2 (Boundary Types Only)"
    if explicit:
        rules = (
            "## Wire Format: R4 Minimal Explicit Text — E1 (Explicit Types Everywhere)\n"
            "- Header: `brick name(p1: T1, p2: T2) -> RetType { <let statements>; <final expr> }`\n"
            "- Operators: `+ - * / %`, `== != < <= > >=`, `and`, `or`, `not`, unary `-`, `byte_len(b)`, `byte_get(b, i)`, `Record { f: e }`, `rec.f`, `Enum::Variant`.\n"
            "- **Mandatory types (`E1`):** `let x: Type = expr;`, `if<Type> (cond) { ... } else { ... }`, `Ok<Result<O, E>>(expr)`, `Err<Result<O, E>>(expr)`.\n\n"
            "## Worked Example (`clamp_add`)\n"
            "```text\n"
            "brick clamp_add(a: Int, b: Int, lim: Int) -> Result<Int, DemoErr> {\n"
            "  if<Result<Int, DemoErr>> (lim < 0) {\n"
            "    Err<Result<Int, DemoErr>>(DemoErr::NegLimit)\n"
            "  } else {\n"
            "    let s: Int = a + b;\n"
            "    let val: Int = if<Int> (s > lim) { lim } else { s };\n"
            "    Ok<Result<Int, DemoErr>>(val)\n"
            "  }\n"
            "}\n"
            "```\n"
        )
    else:
        rules = (
            "## Wire Format: R4 Minimal Explicit Text — E2 (Boundary Types Only)\n"
            "- Header: `brick name(p1: T1, p2: T2) -> RetType { <let statements>; <final expr> }`\n"
            "- Operators: `+ - * / %`, `== != < <= > >=`, `and`, `or`, `not`, unary `-`, `byte_len(b)`, `byte_get(b, i)`, `Record { f: e }`, `rec.f`, `Enum::Variant`.\n"
            "- **Boundary-only types (`E2`):** Do NOT annotate `let`, `if`, `Ok`, or `Err` with types (`let x = expr;`, `if (cond) { ... } else { ... }`, `Ok(expr)`, `Err(expr)`).\n\n"
            "## Worked Example (`clamp_add`)\n"
            "```text\n"
            "brick clamp_add(a: Int, b: Int, lim: Int) -> Result<Int, DemoErr> {\n"
            "  if (lim < 0) {\n"
            "    Err(DemoErr::NegLimit)\n"
            "  } else {\n"
            "    let s = a + b;\n"
            "    let val = if (s > lim) { lim } else { s };\n"
            "    Ok(val)\n"
            "  }\n"
            "}\n"
            "```\n"
        )
    return f"# Mirage Spike 01 Guide — `r4` Minimal Text / {mode}\n\n{COMMON_SEMANTICS}\n{rules}"


def get_guide(cell: str) -> str:
    assert cell in CELL_IDS
    rep, exp = cell.split("_")
    explicit = exp == "e1"
    if rep == "r1":
        return build_ssa_guide(explicit)
    if rep == "r2":
        return build_sexpr_guide(explicit)
    if rep == "r3":
        return build_json_guide(explicit)
    assert rep == "r4"
    return build_text_guide(explicit)
