#!/usr/bin/env python3
"""Diffo-style differential fuzzer: Lean 4 MirageCore vs. Rust crates/mirage-{lang,world}.

Runs 1,000 seeded programs plus fixed loop, byte, map and record regressions. Use --z3 to also check UTF-8, byte, range and division contracts.
  - Checked i64 arithmetic (incl. I64_MIN/-1, negation overflow, div/mod zero, short-circuit &&/||)
  - Strings (len, eq, ==, concat, contains, starts_with, ends_with)
  - Option<T> (Some, None, match, option_is_some, option_unwrap_or)
  - Records, field access, and Record { ..base, field: v } spread
  - Enums and exhaustive/non-exhaustive match
  - Bounded for-fold loops (valid + fuel exceeded + untrusted-bound CaMeL isolation)
  - guard (cond) else { alt }; rest desugaring equivalence
  - CaMeL Integrity attacks (S001: untrusted control, trust_literal, budget_spend, sanitize bounds, for-loop)
  - PII Non-Interference attacks (S003: direct leak, branch leak, direct ==, redact_pii recovery)
  - Linear Budget attacks (L001 use-after-move, L002 leak, L003 branch mismatch, E010 exhaustion)
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LEAN_BIN = ROOT / "specs/lean/.lake/build/bin/mirage-lean-oracle"
RUST_BIN = ROOT / "target/debug/mirage"

I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1


def ty_str(t: dict[str, Any]) -> str:
    k = t["kind"]
    if k in ("Int", "Bool", "Str", "Bytes", "Budget"):
        return k
    if k in ("Record", "Enum"):
        return t["name"]
    if k == "Option":
        return f"Option<{ty_str(t['inner'])}>"
    if k == "Result":
        return f"Result<{ty_str(t['ok'])}, {ty_str(t['err'])}>"
    if k == "Map":
        return f"Map<{ty_str(t['key'])}, {ty_str(t['value'])}>"
    if k == "List":
        return f"List<{ty_str(t['elem'])}>"
    if k in ("Trusted", "Untrusted", "Pii"):
        return f"{k}<{ty_str(t['inner'])}>"
    raise ValueError(f"unknown ty: {t}")


def lit_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def expr_str(e: dict[str, Any]) -> str:
    k = e["kind"]
    if k == "int":
        v = e["v"]
        if v == I64_MIN:
            return f"(-{I64_MAX} - 1)"
        return str(v)
    if k == "bool":
        return "true" if e["v"] else "false"
    if k == "str":
        return lit_str(e["v"])
    if k == "bytes":
        return "b" + lit_str(e["v"])
    if k == "var":
        return e["name"]
    if k == "unary":
        op = "-" if e["op"] == "neg" else "!"
        return f"({op}({expr_str(e['expr'])}))"
    if k == "binary":
        sym = {
            "add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "%",
            "eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">=",
            "and": "&&", "or": "||",
        }[e["op"]]
        return f"({expr_str(e['l'])} {sym} {expr_str(e['r'])})"
    if k == "let":
        ann = f": {ty_str(e['ann'])}" if e.get("ann") else ""
        return f"{{ let {e['name']}{ann} = {expr_str(e['val'])}; {expr_str(e['body'])} }}"
    if k == "if":
        return f"(if ({expr_str(e['cond'])}) {{ {expr_str(e['then'])} }} else {{ {expr_str(e['else'])} }})"
    if k == "guard":
        return f"{{ guard ({expr_str(e['cond'])}) else {{ {expr_str(e['alt'])} }}; {expr_str(e['rest'])} }}"
    if k == "match":
        arms = []
        for arm in e["arms"]:
            p = arm["pat"]
            pk = p["kind"]
            if pk == "enum":
                ps = f"{p['enum']}::{p['variant']}"
            elif pk == "ok":
                ps = f"Ok({p['binder']})"
            elif pk == "err":
                ps = f"Err({p['binder']})"
            elif pk == "some":
                ps = f"Some({p['binder']})"
            else:
                ps = "None"
            arms.append(f"{ps} => {expr_str(arm['body'])}")
        return f"(match {expr_str(e['scrutinee'])} {{ {', '.join(arms)} }})"
    if k == "for":
        return (
            f"(for {e['idx']} in {expr_str(e['lo'])}..{expr_str(e['hi'])} "
            f"max {e['fuel']} with {e['acc']} = {expr_str(e['init'])} {{ {expr_str(e['step'])} }})"
        )
    if k == "record":
        fs = ", ".join(f"{f['k']}: {expr_str(f['v'])}" for f in e["fields"])
        return f"{e['name']} {{ {fs} }}"
    if k == "spread":
        fs = ", ".join(f"{f['k']}: {expr_str(f['v'])}" for f in e["fields"])
        if fs:
            return f"{e['name']} {{ ..{expr_str(e['base'])}, {fs} }}"
        return f"{e['name']} {{ ..{expr_str(e['base'])} }}"
    if k == "field":
        return f"({expr_str(e['base'])}).{e['field']}"
    if k == "enum":
        return f"{e['enum']}::{e['variant']}"
    if k == "ok":
        return f"Ok({expr_str(e['expr'])})"
    if k == "err":
        return f"Err({expr_str(e['expr'])})"
    if k == "some":
        return f"Some({expr_str(e['expr'])})"
    if k == "none":
        return "None"
    if k == "builtin":
        args = ", ".join(expr_str(a) for a in e["args"])
        return f"{e['op']}({args})"
    raise ValueError(f"unknown expr: {e}")


def val_to_rust_json(v: dict[str, Any]) -> Any:
    k = v["kind"]
    if k in ("int", "bool", "str", "budget"):
        return v["v"]
    if k == "list":
        return [val_to_rust_json(x) for x in v["items"]]
    if k == "map":
        return {e["k"]: val_to_rust_json(e["v"]) for e in v["entries"]}
    if k == "record":
        return {f["k"]: val_to_rust_json(f["v"]) for f in v["fields"]}
    if k == "enum":
        return v["variant"]
    if k == "some":
        return {"some": val_to_rust_json(v["v"])}
    if k == "none":
        return None
    if k == "ok":
        return {"ok": val_to_rust_json(v["v"])}
    if k == "err":
        return {"err": val_to_rust_json(v["v"])}
    raise ValueError(f"unknown val: {v}")


def render_mirage_source(case: dict[str, Any], contract: str = "") -> str:
    lines: list[str] = []
    schema = case.get("schema", {})
    for en in schema.get("enums", []):
        lines.append(f"enum {en['name']} {{ {', '.join(en['variants'])} }}")
    for rec in schema.get("records", []):
        fs = ", ".join(f"{f['k']}: {ty_str(f['ty'])}" for f in rec["fields"])
        lines.append(f"record {rec['name']} {{ {fs} }}")
    params = ", ".join(f"{p['name']}: {ty_str(p['ty'])}" for p in case["params"])
    clause = f" {contract}" if contract else ""
    lines.append(f"brick {case['name']}({params}) -> {ty_str(case['return_ty'])}{clause} {{")
    lines.append(f"  {expr_str(case['body'])}")
    lines.append("}")
    return "\n".join(lines)


def make_case(
    label: str,
    params: list[tuple[str, dict[str, Any]]],
    ret_ty: dict[str, Any],
    body: dict[str, Any],
    args: list[dict[str, Any]],
    schema: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    case = {
        "schema": schema or {"records": [], "enums": []},
        "name": "f",
        "params": [{"name": n, "ty": t} for n, t in params],
        "return_ty": ret_ty,
        "body": body,
        "args": args,
    }
    return label, case


T_INT = {"kind": "Int"}
T_BOOL = {"kind": "Bool"}
T_STR = {"kind": "Str"}
T_BYTES = {"kind": "Bytes"}
T_BUD = {"kind": "Budget"}
T_OPT = lambda t: {"kind": "Option", "inner": t}
T_RES = lambda a, b: {"kind": "Result", "ok": a, "err": b}
T_MAP = lambda t, key=T_STR: {"kind": "Map", "key": key, "value": t}
T_LIST = lambda t: {"kind": "List", "elem": t}
T_TRUSTED = lambda t: {"kind": "Trusted", "inner": t}
T_UNTRUSTED = lambda t: {"kind": "Untrusted", "inner": t}
T_PII = lambda t: {"kind": "Pii", "inner": t}
T_REC = lambda n: {"kind": "Record", "name": n}
T_ENUM = lambda n: {"kind": "Enum", "name": n}

E_INT = lambda v: {"kind": "int", "v": v}
E_BOOL = lambda v: {"kind": "bool", "v": v}
E_STR = lambda v: {"kind": "str", "v": v}
E_BYTES = lambda v: {"kind": "bytes", "v": v}
E_VAR = lambda n: {"kind": "var", "name": n}
E_UN = lambda op, e: {"kind": "unary", "op": op, "expr": e}
E_BIN = lambda op, l, r: {"kind": "binary", "op": op, "l": l, "r": r}
E_LET = lambda n, val, body, ann=None: {"kind": "let", "name": n, "ann": ann, "val": val, "body": body}
E_IF = lambda c, t, el: {"kind": "if", "cond": c, "then": t, "else": el}
E_GUARD = lambda c, alt, rest: {"kind": "guard", "cond": c, "alt": alt, "rest": rest}
E_BI = lambda op, *args: {"kind": "builtin", "op": op, "args": list(args)}

V_INT = lambda v: {"kind": "int", "v": v}
V_BOOL = lambda v: {"kind": "bool", "v": v}
V_STR = lambda v: {"kind": "str", "v": v}
V_BUD = lambda v: {"kind": "budget", "v": v}


def gen_random_int_expr(rng: random.Random, vars_int: list[str], depth: int) -> dict[str, Any]:
    if depth <= 0 or rng.random() < 0.35:
        if vars_int and rng.random() < 0.65:
            return E_VAR(rng.choice(vars_int))
        return E_INT(rng.choice([-100, -7, -1, 0, 1, 2, 7, 42, 1000, I64_MAX, I64_MIN + 1]))
    choice = rng.choice(["bin", "un", "bi2", "clamp", "let", "if", "guard"])
    if choice == "bin":
        op = rng.choice(["add", "sub", "mul", "div", "mod"])
        return E_BIN(op, gen_random_int_expr(rng, vars_int, depth - 1), gen_random_int_expr(rng, vars_int, depth - 1))
    if choice == "un":
        return E_UN("neg", gen_random_int_expr(rng, vars_int, depth - 1))
    if choice == "bi2":
        return E_BI(rng.choice(["int_min", "int_max"]), gen_random_int_expr(rng, vars_int, depth - 1), gen_random_int_expr(rng, vars_int, depth - 1))
    if choice == "clamp":
        return E_BI("int_clamp", gen_random_int_expr(rng, vars_int, depth - 1), E_INT(rng.randint(-10, 5)), E_INT(rng.randint(-5, 20)))
    if choice == "let":
        vname = f"v{depth}_{rng.randint(0, 99)}"
        val = gen_random_int_expr(rng, vars_int, depth - 1)
        return E_LET(vname, val, gen_random_int_expr(rng, vars_int + [vname], depth - 1))
    cond = gen_random_bool_expr(rng, vars_int, depth - 1)
    t = gen_random_int_expr(rng, vars_int, depth - 1)
    el = gen_random_int_expr(rng, vars_int, depth - 1)
    return E_GUARD(cond, el, t) if choice == "guard" else E_IF(cond, t, el)


def gen_random_bool_expr(rng: random.Random, vars_int: list[str], depth: int) -> dict[str, Any]:
    if depth <= 0 or rng.random() < 0.3:
        op = rng.choice(["lt", "le", "gt", "ge", "eq", "ne"])
        return E_BIN(op, gen_random_int_expr(rng, vars_int, 1), gen_random_int_expr(rng, vars_int, 1))
    choice = rng.choice(["and", "or", "not", "cmp"])
    if choice == "not":
        return E_UN("not", gen_random_bool_expr(rng, vars_int, depth - 1))
    if choice in ("and", "or"):
        return E_BIN(choice, gen_random_bool_expr(rng, vars_int, depth - 1), gen_random_bool_expr(rng, vars_int, depth - 1))
    return E_BIN(rng.choice(["lt", "le", "gt", "ge", "eq", "ne"]), gen_random_int_expr(rng, vars_int, depth - 1), gen_random_int_expr(rng, vars_int, depth - 1))


def build_corpus(seed: int = 20261211) -> list[tuple[str, dict[str, Any]]]:
    rng = random.Random(seed)
    cases: list[tuple[str, dict[str, Any]]] = []

    # 1. 450 randomized checked-i64 arithmetic + let + if + guard + short-circuit expressions
    for i in range(450):
        a = rng.choice([I64_MIN, I64_MIN + 1, -1000, -7, -1, 0, 1, 3, 19, 100, I64_MAX - 1, I64_MAX])
        b = rng.choice([I64_MIN, -100, -3, -1, 0, 1, 2, 5, 42, I64_MAX])
        body = gen_random_int_expr(rng, ["a", "b"], rng.randint(1, 3))
        cases.append(make_case(f"arith_{i}", [("a", T_INT), ("b", T_INT)], T_INT, body, [V_INT(a), V_INT(b)]))

    # 2. 150 randomized string & equality expressions
    pool_s = ["", "a", "abc", "admin", "guest", "alpha_123!", "hello world", "mirage_v2", "pre_mid_suf"]
    for i in range(150):
        s1, s2 = rng.choice(pool_s), rng.choice(pool_s)
        op = rng.choice(["eq", "ne", "str_eq", "str_contains", "str_starts_with", "str_ends_with", "concat_len"])
        if op in ("eq", "ne"):
            body = E_BIN(op, E_VAR("s1"), E_VAR("s2"))
            cases.append(make_case(f"str_{i}", [("s1", T_STR), ("s2", T_STR)], T_BOOL, body, [V_STR(s1), V_STR(s2)]))
        elif op == "concat_len":
            body = E_BI("str_len", E_BI("str_concat", E_VAR("s1"), E_VAR("s2")))
            cases.append(make_case(f"str_{i}", [("s1", T_STR), ("s2", T_STR)], T_INT, body, [V_STR(s1), V_STR(s2)]))
        else:
            body = E_BI(op, E_VAR("s1"), E_VAR("s2"))
            cases.append(make_case(f"str_{i}", [("s1", T_STR), ("s2", T_STR)], T_BOOL, body, [V_STR(s1), V_STR(s2)]))

    # 3. 150 Option<Int>, Result<Int, Str>, Enum, Record + ..spread, List, and ForFold expressions
    rec_schema = {
        "enums": [{"name": "Role", "variants": ["Admin", "User", "Guest"]}],
        "records": [
            {"name": "Acct", "fields": [{"k": "id", "ty": T_INT}, {"k": "bal", "ty": T_INT}, {"k": "role", "ty": T_ENUM("Role")}]},
            {"name": "SecretAcct", "fields": [{"k": "id", "ty": T_INT}, {"k": "email", "ty": T_PII(T_STR)}]},
        ],
    }
    for i in range(50):
        v = rng.randint(-50, 50)
        is_some = rng.choice([True, False])
        arg = {"kind": "some", "v": V_INT(v)} if is_some else {"kind": "none"}
        if i % 2 == 0:
            body = {"kind": "match", "scrutinee": E_VAR("x"), "arms": [
                {"pat": {"kind": "some", "binder": "n"}, "body": E_BIN("add", E_VAR("n"), E_INT(10))},
                {"pat": {"kind": "none"}, "body": E_INT(-1)},
            ]}
        else:
            body = E_IF(E_BI("option_is_some", E_VAR("x")), E_BI("option_unwrap_or", E_VAR("x"), E_INT(0)), E_INT(-9))
        cases.append(make_case(f"opt_{i}", [("x", T_OPT(T_INT))], T_INT, body, [arg]))

    for i in range(50):
        role = rng.choice(["Admin", "User", "Guest"])
        bal = rng.randint(0, 500)
        delta = rng.randint(-50, 100)
        rec_val = {"kind": "record", "name": "Acct", "fields": [
            {"k": "id", "v": V_INT(i)}, {"k": "bal", "v": V_INT(bal)}, {"k": "role", "v": {"kind": "enum", "enum": "Role", "variant": role}},
        ]}
        body = E_LET("updated", {"kind": "spread", "name": "Acct", "base": E_VAR("a"), "fields": [
            {"k": "bal", "v": E_BIN("add", {"kind": "field", "base": E_VAR("a"), "field": "bal"}, E_VAR("d"))},
        ]}, E_LET("bonus", {"kind": "match", "scrutinee": {"kind": "field", "base": E_VAR("updated"), "field": "role"}, "arms": [
            {"pat": {"kind": "enum", "enum": "Role", "variant": "Admin"}, "body": E_INT(100)},
            {"pat": {"kind": "enum", "enum": "Role", "variant": "User"}, "body": E_INT(10)},
            {"pat": {"kind": "enum", "enum": "Role", "variant": "Guest"}, "body": E_INT(0)},
        ]}, E_BIN("add", {"kind": "field", "base": E_VAR("updated"), "field": "bal"}, E_VAR("bonus"))))
        cases.append(make_case(f"rec_spread_{i}", [("a", T_REC("Acct")), ("d", T_INT)], T_INT, body, [rec_val, V_INT(delta)], rec_schema))

    for i in range(50):
        lo = rng.randint(0, 5)
        hi = rng.randint(-2, 18)
        fuel = rng.choice([4, 10, 16])
        body = {"kind": "for", "idx": "k", "lo": E_VAR("lo"), "hi": E_VAR("hi"), "fuel": fuel, "acc": "acc",
                "init": E_INT(0), "step": E_BIN("add", E_VAR("acc"), E_BIN("mul", E_VAR("k"), E_INT(2)))}
        cases.append(make_case(f"for_{i}", [("lo", T_INT), ("hi", T_INT)], T_INT, body, [V_INT(lo), V_INT(hi)]))

    extreme_loop = {"kind": "for", "idx": "k", "lo": E_VAR("lo"), "hi": E_VAR("hi"), "fuel": 1,
                    "acc": "acc", "init": E_INT(0), "step": E_VAR("k")}
    for lo, hi in [(I64_MIN, I64_MAX), (I64_MAX, I64_MIN), (I64_MIN, I64_MIN + 1), (I64_MAX - 1, I64_MAX)]:
        cases.append(make_case(f"for_extreme_{lo}_{hi}", [("lo", T_INT), ("hi", T_INT)], T_INT,
                               extreme_loop, [V_INT(lo), V_INT(hi)]))

    # 4. 150 CaMeL Integrity (S001), PII Non-Interference (S003), and Linear Budget (L001/L002/L003/E010) tests
    for i in range(50):
        s_in = rng.choice(["abc_123", "drop;table--", "hello!@#world", "", "Admin_42"])
        n_in = rng.randint(-50, 200)
        kind = i % 7
        if kind == 0:
            # Valid sanitize_alnum -> unwrap_trusted
            body = E_BI("unwrap_trusted", E_BI("sanitize_alnum", E_VAR("u")))
            cases.append(make_case(f"camel_ok_alnum_{i}", [("u", T_UNTRUSTED(T_STR))], T_STR, body, [V_STR(s_in)]))
        elif kind == 1:
            # Valid sanitize_int_range -> unwrap_trusted
            body = E_BI("unwrap_trusted", E_BI("sanitize_int_range", E_VAR("u"), E_INT(0), E_INT(100)))
            cases.append(make_case(f"camel_ok_range_{i}", [("u", T_UNTRUSTED(T_INT))], T_INT, body, [V_INT(n_in)]))
        elif kind == 2:
            # Attack: Untrusted directly assigned to Trusted -> S001
            body = E_VAR("u")
            cases.append(make_case(f"camel_atk_direct_{i}", [("u", T_UNTRUSTED(T_STR))], T_TRUSTED(T_STR), body, [V_STR(s_in)]))
        elif kind == 3:
            # Attack: Untrusted controls if returning Trusted -> S001
            body = E_IF(E_BIN("gt", E_BI("untrusted_len", E_VAR("u")), E_INT(2)), E_BI("trust_literal", E_INT(1)), E_BI("trust_literal", E_INT(0)))
            cases.append(make_case(f"camel_atk_if_{i}", [("u", T_UNTRUSTED(T_STR))], T_TRUSTED(T_INT), body, [V_STR(s_in)]))
        elif kind == 4:
            # Attack (Lean-caught bug!): Untrusted controls for-loop returning Trusted -> S001
            body = {"kind": "for", "idx": "k", "lo": E_INT(0), "hi": E_BI("untrusted_len", E_VAR("u")), "fuel": 16,
                    "acc": "acc", "init": E_BI("trust_literal", E_INT(0)), "step": E_VAR("acc")}
            cases.append(make_case(f"camel_atk_for_{i}", [("u", T_UNTRUSTED(T_STR))], T_TRUSTED(T_INT), body, [V_STR(s_in)]))
        elif kind == 5:
            # Attack (Lean-caught bug!): Untrusted bound in sanitize_int_range -> S001
            body = E_BI("sanitize_int_range", E_VAR("un"), E_INT(0), E_BI("untrusted_len", E_VAR("us")))
            cases.append(make_case(f"camel_atk_san_bound_{i}", [("un", T_UNTRUSTED(T_INT)), ("us", T_UNTRUSTED(T_STR))], T_TRUSTED(T_INT), body, [V_INT(n_in), V_STR(s_in)]))
        else:
            body = E_BI("budget_close", E_BI("budget_spend", E_VAR("b"), E_BI("untrusted_len", E_VAR("u"))))
            cases.append(make_case(f"camel_atk_spend_{i}", [("b", T_BUD), ("u", T_UNTRUSTED(T_STR))], T_INT, body, [V_BUD(100), V_STR(s_in)]))
        if i % 4 == 0:
            body = E_BI("validate_int_range", E_VAR("un"), E_INT(0), E_BI("untrusted_len", E_VAR("us")))
            cases.append(make_case(f"camel_atk_val_bound_{i}", [("un", T_UNTRUSTED(T_INT)), ("us", T_UNTRUSTED(T_STR))], T_OPT(T_TRUSTED(T_INT)), body, [V_INT(n_in), V_STR(s_in)]))
        elif i % 4 == 1:
            body = E_BI("validate_alnum", E_VAR("u"))
            cases.append(make_case(f"camel_ok_val_alnum_{i}", [("u", T_UNTRUSTED(T_STR))], T_OPT(T_TRUSTED(T_STR)), body, [V_STR(s_in)]))
        elif i % 4 == 2:
            body = E_BI("validate_int_range", E_VAR("u"), E_INT(0), E_INT(100))
            cases.append(make_case(f"camel_ok_val_range_{i}", [("u", T_UNTRUSTED(T_INT))], T_OPT(T_TRUSTED(T_INT)), body, [V_INT(n_in)]))
        else:
            body = E_BI("validate_alnum", E_VAR("p"))
            cases.append(make_case(f"pii_atk_val_alnum_{i}", [("p", T_PII(T_STR))], T_OPT(T_TRUSTED(T_STR)), body, [V_STR(s_in)]))

    for i in range(50):
        email = f"user{i}@example.com"
        kind = i % 6
        if kind == 0:
            # Valid redact_pii
            body = E_BI("redact_pii", E_VAR("p"))
            cases.append(make_case(f"pii_ok_redact_{i}", [("p", T_PII(T_STR))], T_STR, body, [V_STR(email)]))
        elif kind == 1:
            # Valid pii_eq stays inside Pii<Bool>
            body = E_BI("redact_pii", E_BI("pii_eq", E_VAR("p"), E_BI("pii_wrap", E_STR("a@b.com"))))
            cases.append(make_case(f"pii_ok_eq_{i}", [("p", T_PII(T_STR))], T_STR, body, [V_STR(email)]))
        elif kind == 2:
            # Attack: direct return of Pii<Str> as Str -> S003
            body = E_VAR("p")
            cases.append(make_case(f"pii_atk_direct_{i}", [("p", T_PII(T_STR))], T_STR, body, [V_STR(email)]))
        elif kind == 3:
            # Attack: direct == on Pii<Str> -> S003
            body = E_BIN("eq", E_VAR("p"), E_VAR("p"))
            cases.append(make_case(f"pii_atk_eq_{i}", [("p", T_PII(T_STR))], T_BOOL, body, [V_STR(email)]))
        elif kind == 4:
            # Attack: Pii-record field flows into if controlling Int -> S003
            sec = {"kind": "record", "name": "SecretAcct", "fields": [{"k": "id", "v": V_INT(i)}, {"k": "email", "v": V_STR(email)}]}
            body = E_IF(E_BIN("gt", {"kind": "field", "base": E_VAR("s"), "field": "id"}, E_INT(5)), E_INT(1), E_INT(0))
            cases.append(make_case(f"pii_atk_branch_{i}", [("s", T_REC("SecretAcct"))], T_INT, body, [sec], rec_schema))
        else:
            # Attack (Lean-caught bug!): Pii-derived bound inside sanitize_int_range -> S003
            sec = {"kind": "record", "name": "SecretAcct", "fields": [{"k": "id", "v": V_INT(i)}, {"k": "email", "v": V_STR(email)}]}
            body = E_BI("sanitize_int_range", E_VAR("u"), E_INT(0), {"kind": "field", "base": E_VAR("s"), "field": "id"})
            cases.append(make_case(f"pii_atk_san_{i}", [("u", T_UNTRUSTED(T_INT)), ("s", T_REC("SecretAcct"))], T_TRUSTED(T_INT), body, [V_INT(5), sec], rec_schema))

    for i in range(50):
        rem = rng.randint(0, 100)
        cost = rng.randint(-10, 130)
        kind = i % 5
        if kind == 0:
            # Valid linear spend + remaining + close (may trigger E010 at runtime)
            body = E_LET("b1", E_BI("budget_spend", E_VAR("b"), E_VAR("c")), E_BIN("add", E_BI("budget_remaining", E_VAR("b1")), E_BI("budget_close", E_VAR("b1"))))
            cases.append(make_case(f"bud_valid_{i}", [("b", T_BUD), ("c", T_INT)], T_INT, body, [V_BUD(rem), V_INT(cost)]))
        elif kind == 1:
            # Attack: use-after-move L001
            body = E_BIN("add", E_BI("budget_close", E_VAR("b")), E_BI("budget_close", E_VAR("b")))
            cases.append(make_case(f"bud_atk_uam_{i}", [("b", T_BUD)], T_INT, body, [V_BUD(rem)]))
        elif kind == 2:
            # Attack: leak budget parameter L002
            body = E_INT(42)
            cases.append(make_case(f"bud_atk_leak_{i}", [("b", T_BUD)], T_INT, body, [V_BUD(rem)]))
        elif kind == 3:
            # Attack: branch mismatch L003
            body = E_IF(E_BIN("gt", E_VAR("c"), E_INT(0)), E_BI("budget_close", E_VAR("b")), E_INT(0))
            cases.append(make_case(f"bud_atk_branch_{i}", [("b", T_BUD), ("c", T_INT)], T_INT, body, [V_BUD(rem), V_INT(cost)]))
        else:
            # Valid balanced branch consumption
            body = E_IF(E_BIN("gt", E_VAR("c"), E_INT(0)), E_BI("budget_close", E_BI("budget_spend", E_VAR("b"), E_INT(1))), E_BI("budget_close", E_VAR("b")))
            cases.append(make_case(f"bud_ok_branch_{i}", [("b", T_BUD), ("c", T_INT)], T_INT, body, [V_BUD(rem), V_INT(cost)]))

    # 5. 100 additional negative type / exhaustiveness / list bounds / short-circuit edge cases
    for i in range(100):
        kind = i % 5
        if kind == 0:
            # Short-circuit && prevents div-by-zero
            d = rng.choice([0, 1, 2])
            body = E_IF(E_BIN("and", E_BIN("ne", E_VAR("d"), E_INT(0)), E_BIN("gt", E_BIN("div", E_INT(10), E_VAR("d")), E_INT(3))), E_INT(1), E_INT(0))
            cases.append(make_case(f"edge_short_and_{i}", [("d", T_INT)], T_INT, body, [V_INT(d)]))
        elif kind == 1:
            # Short-circuit || prevents div-by-zero
            d = rng.choice([0, 1, 2])
            body = E_IF(E_BIN("or", E_BIN("eq", E_VAR("d"), E_INT(0)), E_BIN("gt", E_BIN("div", E_INT(10), E_VAR("d")), E_INT(3))), E_INT(1), E_INT(0))
            cases.append(make_case(f"edge_short_or_{i}", [("d", T_INT)], T_INT, body, [V_INT(d)]))
        elif kind == 2:
            # List push + list_get_opt + list_get bounds
            idx = rng.choice([-1, 0, 1, 2])
            body = E_LET("xs", E_BI("list_push", E_BI("list_push", E_BI("list_empty"), E_INT(10)), E_INT(20)),
                         E_BI("option_unwrap_or", E_BI("list_get_opt", E_VAR("xs"), E_VAR("idx")), E_INT(-99)),
                         ann=T_LIST(T_INT))
            cases.append(make_case(f"edge_list_opt_{i}", [("idx", T_INT)], T_INT, body, [V_INT(idx)]))
        elif kind == 3:
            # Non-exhaustive enum match -> T005
            body = {"kind": "match", "scrutinee": E_VAR("r"), "arms": [
                {"pat": {"kind": "enum", "enum": "Role", "variant": "Admin"}, "body": E_INT(1)},
            ]}
            cases.append(make_case(f"edge_nonex_{i}", [("r", T_ENUM("Role"))], T_INT, body, [{"kind": "enum", "enum": "Role", "variant": "Admin"}], rec_schema))
        else:
            # Type mismatch -> T001
            body = E_BIN("add", E_INT(1), E_STR("oops"))
            cases.append(make_case(f"edge_tymis_{i}", [], T_INT, body, []))

    return cases


def contract_cases():
    for text in ("", "a", "é", "🦀"):
        bs = text.encode()
        case = make_case(f"bytes_len_{len(bs)}", [], T_INT, E_BI("bytes_len", E_BYTES(text)), [])
        yield case, {"ok": True, "value": len(bs)}, [
            (f"ensures result == {len(bs)}", None),
            (f"ensures result != {len(bs)}", "Z020_POSTCONDITION"),
        ]
        for i in range(-1, len(bs) + 1):
            body = E_BI("bytes_get", E_BYTES(text), E_INT(i))
            case = make_case(f"bytes_get_{len(bs)}_{i}", [], T_INT, body, [])
            if 0 <= i < len(bs):
                yield case, {"ok": True, "value": bs[i]}, [
                    ("ensures result >= 0 && result <= 255", None),
                    ("ensures result < 0", "Z020_POSTCONDITION"),
                ]
            else:
                yield case, {"ok": False, "stage": "eval", "code": "E009_BOUNDS"}, [("", "Z004_INDEX_BOUNDS")]


    for i, text in enumerate(["", "abc", "é", "e\u0301", "界", "🦀", "é界🦀"]):
        size = len(text.encode("utf-8"))
        for suffix in ("", "界"):
            arg = E_BI("str_concat", E_VAR("s"), E_STR(suffix)) if suffix else E_VAR("s")
            n = size + len(suffix.encode("utf-8"))
            case = make_case(f"utf8_{i}_{len(suffix)}", [("s", T_STR)], T_INT, E_BI("str_len", arg), [V_STR(text)])
            req = f"requires s == {lit_str(text)}"
            wrong = len(text + suffix) if n != len(text + suffix) else n + 1
            yield case, {"ok": True, "value": n}, [
                (f"{req} ensures result == {n}", None),
                (f"{req} ensures result == {wrong}", "Z020_POSTCONDITION"),
            ]

    for x, lo, hi in [(1, 2, 4), (3, 2, 4), (5, 2, 4), (3, 4, 4), (3, 6, 2)]:
        body = E_BI("unwrap_trusted", E_BI("sanitize_int_range", E_VAR("u"), E_INT(lo), E_INT(hi)))
        case = make_case(f"range_{x}_{lo}_{hi}", [("u", T_UNTRUSTED(T_INT))], T_INT, body, [V_INT(x)])
        if lo > hi:
            yield case, {"ok": False, "stage": "eval", "code": "E009_BOUNDS"}, [("", "Z023_CLAMP_RANGE")]
        else:
            yield case, {"ok": True, "value": max(lo, min(x, hi))}, [
                (f"ensures result >= {lo} && result <= {hi}", None),
            ]
        vbody = {
            "kind": "match",
            "scrutinee": E_BI("validate_int_range", E_VAR("u"), E_INT(lo), E_INT(hi)),
            "arms": [
                {"pat": {"kind": "some", "binder": "t"}, "body": E_BI("unwrap_trusted", E_VAR("t"))},
                {"pat": {"kind": "none"}, "body": E_INT(-1)},
            ],
        }
        vcase = make_case(f"val_range_{x}_{lo}_{hi}", [("u", T_UNTRUSTED(T_INT))], T_INT, vbody, [V_INT(x)])
        if lo > hi:
            yield vcase, {"ok": False, "stage": "eval", "code": "E009_BOUNDS"}, [("", "Z023_CLAMP_RANGE")]
        else:
            expected_val = x if lo <= x <= hi else -1
            yield vcase, {"ok": True, "value": expected_val}, [
                (f"ensures result == -1 || (result >= {lo} && result <= {hi})", None),
            ]

    for idx, s_val in enumerate(["", "abc_123", "bad;drop", "ok_9", "a b"]):
        abody = {
            "kind": "match",
            "scrutinee": E_BI("validate_alnum", E_VAR("u")),
            "arms": [
                {"pat": {"kind": "some", "binder": "t"}, "body": E_BI("unwrap_trusted", E_VAR("t"))},
                {"pat": {"kind": "none"}, "body": E_STR("REJECTED")},
            ],
        }
        acase = make_case(f"val_alnum_{idx}", [("u", T_UNTRUSTED(T_STR))], T_STR, abody, [V_STR(s_val)])
        is_ok = all(c.isascii() and (c.isalnum() or c == "_") for c in s_val)
        yield acase, {"ok": True, "value": s_val if is_ok else "REJECTED"}, []

    for a, b in [
        (7, 3), (-7, 3), (7, -3), (-7, -3), (1, -2), (-1, 2),
        (I64_MIN, -1), (I64_MIN, 1), (I64_MIN, I64_MAX), (I64_MIN, I64_MIN),
        (I64_MAX, I64_MIN), (I64_MAX, -3), (0, -1), (I64_MIN, 0),
    ]:
        req = f"requires a == {expr_str(E_INT(a))} && b == {expr_str(E_INT(b))}"
        for op in ("div", "mod"):
            case = make_case(f"{op}_{a}_{b}", [("a", T_INT), ("b", T_INT)], T_INT,
                             E_BIN(op, E_VAR("a"), E_VAR("b")), [V_INT(a), V_INT(b)])
            if b == 0 or (a == I64_MIN and b == -1):
                runtime = "E006_DIV_ZERO" if b == 0 else "E003_OVERFLOW"
                verifier = "Z002_DIV_ZERO" if b == 0 else "Z001_INT_OVERFLOW"
                yield case, {"ok": False, "stage": "eval", "code": runtime}, [(req, verifier)]
                continue
            q = abs(a) // abs(b)
            if (a < 0) != (b < 0):
                q = -q
            value = q if op == "div" else a - b * q
            yield case, {"ok": True, "value": value}, [
                (f"{req} ensures result == {expr_str(E_INT(value))}", None),
                (f"{req} ensures result != {expr_str(E_INT(value))}", "Z020_POSTCONDITION"),
            ]


def check_contracts(cases, results) -> None:
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "contract.mir"
        for ((label, case), expected, checks), actual in zip(cases, results, strict=True):
            if actual != expected:
                raise AssertionError(f"{label}: expected {expected}, got {actual}")
            for contract, error in checks:
                path.write_text(render_mirage_source(case, contract), encoding="utf-8")
                run = subprocess.run([str(RUST_BIN), "check", str(path), "--z3"], capture_output=True, text=True)
                if run.returncode != int(error is not None):
                    raise AssertionError(f"{label}: {run.stdout} {run.stderr}")
                report = json.loads(run.stdout)["bricks"][0]["z3"]
                if not report["obligations_checked"] or report["failed_code"] != error or report["ok"] != (error is None):
                    raise AssertionError(f"{label}: unexpected Z3 report {report}")
                count += 1
    print(f"CONTRACT_CHECKS oracle_cases={len(cases)} z3_checks={count}")


def byte_cases():
    def success(v):
        return {"ok": True, "value": v}

    def failure(code):
        return {"ok": False, "stage": "eval" if code.startswith("E") else "check", "code": code}

    data = E_VAR("data")
    param = [("data", T_BYTES)]
    for k, text in enumerate(["", "a", "é", "e\u0301", "界", "🦀", "a\x00b"]):
        bs = text.encode()
        args = [V_STR(text)]
        yield make_case(f"bytes_echo_{k}", param, T_BYTES, data, args), success(text)
        yield make_case(f"bytes_size_{k}", param, T_INT, E_BI("bytes_len", data), args), success(len(bs))
        for i in [I64_MIN, *range(-1, len(bs) + 1), I64_MAX]:
            case = make_case(f"bytes_at_{k}_{i}", param + [("i", T_INT)], T_INT,
                             E_BI("bytes_get", data, E_VAR("i")), args + [V_INT(i)])
            yield case, success(bs[i]) if 0 <= i < len(bs) else failure("E009_BOUNDS")
        for j, other in enumerate((text, "é")):
            case = make_case(f"bytes_eq_{k}_{j}", param + [("other", T_BYTES)], T_BOOL,
                             E_BI("bytes_eq", data, E_VAR("other")), args + [V_STR(other)])
            yield case, success(bs == other.encode())

    private = [("data", T_PII(T_BYTES))]
    untrusted = [("data", T_UNTRUSTED(T_BYTES))]
    for label, params, ty, body, expected in [
        ("literal", [], T_BYTES, E_BYTES("é🦀"), success("é🦀")),
        ("private", private, T_PII(T_INT), E_BI("pii_len", data), success(4)),
        ("private_eq", private, T_PII(T_BOOL), E_BI("pii_eq", data, E_BI("pii_wrap", E_BYTES("🦀"))), success(True)),
        ("untrusted", untrusted, T_INT, E_BI("untrusted_len", data), success(4)),
        ("leak", private, T_INT, E_BI("pii_len", data), failure("S003_PII_LEAK")),
        ("bad_type", [], T_INT, E_BI("bytes_len", E_STR("a")), failure("T001_TYPE_MISMATCH")),
        ("bad_index", param, T_INT, E_BI("bytes_get", data, E_BOOL(False)), failure("T001_TYPE_MISMATCH")),
        ("mixed_eq", param, T_BOOL, E_BI("bytes_eq", data, E_STR("x")), failure("T001_TYPE_MISMATCH")),
        ("arity", param, T_INT, E_BI("bytes_get", data), failure("T011_ARITY")),
    ]:
        yield make_case("bytes_" + label, params, ty, body, [V_STR("🦀")] if params else []), expected
    yield make_case("bytes_decode", param, T_BYTES, data, [V_INT(0)]), failure("E002_JSON_DECODE")


def map_cases():
    def entries(items):
        return {"kind": "map", "entries": [{"k": key, "v": v} for key, v in items]}

    def success(value):
        return {"ok": True, "value": value}

    def failure(code):
        return {"ok": False, "stage": "eval" if code.startswith("E") else "check", "code": code}

    m, key = E_VAR("m"), E_VAR("k")
    empty = E_BI("map_empty")
    for key_ty, inputs, keys, arg in [
        (T_STR, [[], [("a", 7)], [("🦀", 5), ("é", 4), ("", 1), ("a", 3), ("é", 8)]],
         ("", "a", "é", "e\u0301", "界", "🦀"), V_STR),
        (T_INT, [[], [(42, 7)], [(2, 5), (10, 4), (-2, 1), (-10, 3), (10, 8)]],
         (I64_MIN, -2, 0, 2, 10, I64_MAX), V_INT),
    ]:
        ty = T_MAP(T_INT, key_ty)
        prefix = f"map_{key_ty['kind']}"
        yield make_case(f"{prefix}_empty", [], ty, empty, []), success({})
        for i, pairs in enumerate(inputs):
            values = dict(pairs)
            data = entries((str(k), V_INT(v)) for k, v in pairs)
            for j, k in enumerate(keys):
                params = [("m", ty), ("k", key_ty)]
                put = E_BI("map_put", m, key, E_INT(-1))
                updated = {**values, k: -1}
                for label, ret, expr, expected in [
                    ("len", T_INT, E_BI("map_len", put), len(updated)),
                    ("contains", T_BOOL, E_BI("map_contains", m, key), k in values),
                    ("lookup", T_OPT(T_INT), E_BI("map_lookup", m, key), {"some": values[k]} if k in values else None),
                    ("get", T_INT, E_BI("map_get", m, key, E_INT(64)), values.get(k, 64)),
                    ("put", ty, put, {str(a): b for a, b in updated.items()}),
                    ("keys", T_LIST(key_ty), E_BI("map_keys", put), sorted(updated, key=str)),
                    ("replace", T_INT, E_BI("map_get", put, key, E_INT(64)), -1),
                ]:
                    yield make_case(f"{prefix}_{label}_{i}_{j}", params, ret, expr, [data, arg(k)]), success(expected)

    ints = T_MAP(T_INT, T_INT)
    first = E_BI("list_get", E_BI("map_keys", m), E_INT(0))
    populated = E_BI("map_put", E_VAR("start"), E_INT(42), E_INT(7))
    body = E_LET("start", empty, E_LET("m", populated, E_BIN("add", first, E_INT(1))), ints)
    yield make_case("map_int_key_add", [], T_INT, body, []), success(43)
    sample = entries([("2", V_INT(7)), ("10", V_INT(9))])
    yield make_case("map_int_key_reuse", [("m", ints)], T_INT,
                    E_BI("map_get", m, first, E_INT(0)), [sample]), success(9)
    yield make_case("map_int_wrong_key", [("m", ints)], T_BOOL,
                    E_BI("map_contains", m, E_STR("2")), [sample]), failure("T001_TYPE_MISMATCH")
    for i, text in enumerate(["", "abc", "01", "+1", "-0", " 1", "1 ", "1.0", str(I64_MIN - 1), str(I64_MAX + 1)]):
        data = entries([(text, V_INT(1))])
        for kind, expected in [(T_INT, failure("E002_JSON_DECODE")), (T_STR, success([text]))]:
            yield make_case(f"map_key_{kind['kind']}_{i}", [("m", T_MAP(T_INT, kind))],
                            T_LIST(kind), E_BI("map_keys", m), [data]), expected

    ty = T_MAP(T_INT)
    one = entries([("k", V_INT(3))])
    duplicate = entries([("k", V_BOOL(False)), ("k", V_INT(3))])
    yield make_case("map_duplicate", [("m", ty)], ty, m, [duplicate]), success({"k": 3})
    nested = entries([("x", one)])
    yield make_case("map_nested", [("m", T_MAP(ty))], ty,
                    E_BI("map_get", m, E_STR("x"), empty), [nested]), success({"k": 3})
    condition = E_BI("map_contains", m, E_STR("k"))
    untrusted = T_MAP(T_UNTRUSTED(T_INT))
    yield make_case("map_plain_branch", [("m", untrusted)], T_INT,
                    E_IF(condition, E_INT(1), E_INT(0)), [one]), success(1)
    for label, params, ret, body, arg, code in [
        ("eager", ty, T_INT, E_BI("map_get", m, E_STR("k"), E_BIN("div", E_INT(1), E_INT(0))), one, "E006_DIV_ZERO"),
        ("key", ty, T_BOOL, E_BI("map_contains", m, E_INT(1)), one, "T001_TYPE_MISMATCH"),
        ("value", ty, ty, E_BI("map_put", m, E_STR("k"), E_BOOL(True)), one, "T001_TYPE_MISMATCH"),
        ("decode", ty, T_INT, E_BI("map_len", m), entries([("k", V_BOOL(True))]), "E002_JSON_DECODE"),
        ("private", T_MAP(T_PII(T_INT)), T_INT, E_BI("map_len", m), one, "S003_PII_LEAK"),
        ("untrusted", untrusted, T_TRUSTED(T_INT),
         E_IF(condition, E_BI("trust_literal", E_INT(1)), E_BI("trust_literal", E_INT(0))),
         one, "S001_UNTRUSTED_CONTROL"),
    ]:
        yield make_case(f"map_{label}", [("m", params)], ret, body, [arg]), failure(code)


def record_cases():
    pair = T_REC("Pair")
    box = T_REC("Box")
    schema = {"enums": [], "records": [
        {"name": "Pair", "fields": [{"k": "z", "ty": T_INT}, {"k": "a", "ty": T_INT}]},
        {"name": "Box", "fields": [{"k": "item", "ty": T_OPT(pair)}]},
    ]}

    def record(name, *fields):
        return {"kind": "record", "name": name, "fields": [{"k": k, "v": v} for k, v in fields]}

    def field(base, key):
        return {"kind": "field", "base": base, "field": key}

    def success(value):
        return {"ok": True, "value": value}

    def failure(code):
        return {"ok": False, "stage": "check" if code.startswith("T") else "eval", "code": code}

    z, a = ("z", V_INT(3)), ("a", V_INT(7))
    literal = record("Pair", ("a", E_INT(7)), ("z", E_INT(3)))
    decode_error = failure("E002_JSON_DECODE")
    for label, fields, expected in [
        ("ordered", [z, a], success(True)),
        ("reordered", [a, z], success(True)),
        ("different", [a, ("z", V_INT(4))], success(False)),
        ("extra", [z, a, ("unused", V_BOOL(False))], success(True)),
        ("missing", [a], decode_error),
        ("wrong_type", [z, ("a", V_STR("7"))], decode_error),
    ]:
        arg = record("Pair", *fields)
        yield make_case(f"record_{label}", [("p", pair)], T_BOOL, E_BIN("eq", E_VAR("p"), literal), [arg], schema), expected

    def boxed(*fields):
        return record("Box", ("item", {"kind": "some", "v": record("Pair", *fields)}))

    for label, value, expected in [
        ("reordered", boxed(a, z), success(True)),
        ("missing", boxed(z), decode_error),
        ("different", boxed(z, ("a", V_INT(6))), success(False)),
    ]:
        yield make_case(f"nested_{label}", [("x", box), ("y", box)], T_BOOL,
                        E_BIN("eq", E_VAR("x"), E_VAR("y")), [boxed(z, a), value], schema), expected

    for label, ty, expr, code in [
        ("missing", pair, record("Pair", z), "T009_MISSING_FIELD"),
        ("duplicate", pair, record("Pair", a, z, a), "T008_DUP_FIELD"),
        ("non_record", T_INT, field(E_INT(3), "a"), "T007_UNKNOWN_FIELD"),
    ]:
        yield make_case(f"record_check_{label}", [], ty, expr, [], schema), failure(code)

    # Checking the expression precedes decoding the incomplete argument.
    yield make_case("record_check_unknown", [("p", pair)], T_INT, field(E_VAR("p"), "missing"),
                    [record("Pair", z)], schema), failure("T007_UNKNOWN_FIELD")

    body = record("Pair", ("a", E_UN("neg", E_VAR("x"))), ("z", E_BIN("div", E_INT(12), E_VAR("y"))))
    for x, y, expected in [
        (I64_MIN, 0, failure("E006_DIV_ZERO")),
        (I64_MIN, 2, failure("E003_OVERFLOW")),
        (1, -2, success(-6)),
    ]:
        yield make_case(f"field_order_{x}_{y}", [("x", T_INT), ("y", T_INT)], T_INT,
                        field(body, "z"), [V_INT(x), V_INT(y)], schema), expected


def main() -> int:
    if not LEAN_BIN.exists():
        print(f"ERROR: Lean oracle binary missing at {LEAN_BIN}", file=sys.stderr)
        return 2
    if not RUST_BIN.exists():
        print(f"ERROR: Rust mirage binary missing at {RUST_BIN}", file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser()
    parser.add_argument("--z3", action="store_true", help="check UTF-8, byte, range and division contracts with Z3")
    args = parser.parse_args()
    corpus = build_corpus()
    fixed_start = len(corpus)
    fixed = [*record_cases(), *byte_cases(), *map_cases()]
    corpus.extend(case for case, _ in fixed)
    contracts = list(contract_cases()) if args.z3 else []
    corpus.extend(case for case, _, _ in contracts)
    lean_payload = [c for _, c in corpus]
    rust_payload = [
        {"source": render_mirage_source(c), "brick": c["name"], "args": [val_to_rust_json(a) for a in c["args"]]}
        for _, c in corpus
    ]

    t0 = time.perf_counter()
    lean_proc = subprocess.run(
        [str(LEAN_BIN)],
        input=json.dumps(lean_payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        check=True,
    )
    t_lean = (time.perf_counter() - t0) * 1000.0
    lean_out = json.loads(lean_proc.stdout)

    t1 = time.perf_counter()
    rust_proc = subprocess.run(
        [str(RUST_BIN), "diff-oracle"],
        input=json.dumps(rust_payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        check=True,
    )
    t_rust = (time.perf_counter() - t1) * 1000.0
    rust_out = json.loads(rust_proc.stdout)

    assert len(lean_out) == len(corpus) and len(rust_out) == len(corpus)

    mismatches = []
    stats = {"ok": 0, "check_err": 0, "eval_err": 0}
    code_counts: dict[str, int] = {}

    for (label, case), l_res, r_res in zip(corpus, lean_out, rust_out):
        if l_res.get("ok"):
            stats["ok"] += 1
        elif l_res.get("stage") == "check":
            stats["check_err"] += 1
            code_counts[l_res["code"]] = code_counts.get(l_res["code"], 0) + 1
        else:
            stats["eval_err"] += 1
            code_counts[l_res.get("code", "UNKNOWN")] = code_counts.get(l_res.get("code", "UNKNOWN"), 0) + 1

        if l_res != r_res:
            mismatches.append((label, l_res, r_res, render_mirage_source(case), case["args"]))

    print(
        f"DIFF_FUZZ total={len(corpus)} ok={stats['ok']} check_err={stats['check_err']} "
        f"eval_err={stats['eval_err']} mismatches={len(mismatches)} "
        f"lean_ms={t_lean:.1f} rust_ms={t_rust:.1f}"
    )
    print(f"ERROR_CODES {json.dumps(dict(sorted(code_counts.items())))}")

    if mismatches:
        for label, lr, rr, src, args in mismatches[:10]:
            print(f"\nMISMATCH [{label}]:\n  LEAN: {lr}\n  RUST: {rr}\n  ARGS: {args}\n  SRC:\n{src}")
        return 1
    fixed_results = lean_out[fixed_start:fixed_start + len(fixed)]
    for ((label, _), expected), actual in zip(fixed, fixed_results, strict=True):
        if actual != expected:
            raise AssertionError(f"{label}: expected {expected}, got {actual}")
    if contracts:
        check_contracts(contracts, lean_out[-len(contracts):])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
