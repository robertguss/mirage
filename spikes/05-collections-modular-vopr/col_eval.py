from __future__ import annotations

from col_ast import (
    INT64_MAX,
    INT64_MIN,
    LOOP_FUEL_MAX,
    ColEnv,
    ColError,
    TypedBrick,
    TypedNode,
)


class EarlyErr5(Exception):
    def __init__(self, val: object) -> None:
        super().__init__("early_err")
        self.val = val


def checked_i64(val: int, op: str) -> int:
    if val < INT64_MIN or val > INT64_MAX:
        raise ColError("eval", "E001_OVERFLOW", f"Int64 overflow in {op}: {val}")
    return val


def mk_rec(name: str, **fields: object) -> dict[str, object]:
    return {"__record__": name, **fields}


def mk_enum(name: str, variant: str) -> dict[str, object]:
    return {"__enum__": name, "variant": variant}


def mk_ok(val: object) -> dict[str, object]:
    return {"__result__": "Ok", "val": val}


def mk_err(val: object) -> dict[str, object]:
    return {"__result__": "Err", "val": val}


def eval_brick_s5(brick: TypedBrick, args: dict[str, object], env: ColEnv) -> object:
    local: dict[str, object] = {}
    for pn, _ in brick.params:
        assert pn in args, f"Missing param {pn}"
        local[pn] = args[pn]
    try:
        return eval_node(brick.body, local, env)
    except EarlyErr5 as exc:
        return mk_err(exc.val)


def eval_node(node: TypedNode, local: dict[str, object], env: ColEnv) -> object:
    k, p = node.kind, node.payload
    if k in {"int", "bool", "str"}:
        return p[0]
    if k == "var":
        return local[p[0]]
    if k == "enum":
        return mk_enum(p[0], p[1])
    if k == "unary":
        v = eval_node(p[1], local, env)
        return (not bool(v)) if p[0] == "not" else checked_i64(-int(v), "neg")
    if k == "bin":
        return eval_bin(p[0], p[1], p[2], local, env)
    if k == "field":
        rec = eval_node(p[0], local, env)
        assert isinstance(rec, dict)
        return rec[p[1]]
    if k == "record":
        return {"__record__": p[0], **{f: eval_node(n, local, env) for f, n in p[1]}}
    if k == "ok":
        return mk_ok(eval_node(p[0], local, env))
    if k == "err":
        return mk_err(eval_node(p[0], local, env))
    if k == "try":
        val = eval_node(p[0], local, env)
        assert isinstance(val, dict) and "__result__" in val
        if val["__result__"] == "Err":
            raise EarlyErr5(val["val"])
        return val["val"]
    if k == "call":
        return eval_call(p[0], p[1], local, env)
    if k == "if":
        cond = bool(eval_node(p[0], local, env))
        return eval_node(p[1] if cond else p[2], local, env)
    if k == "let":
        v = eval_node(p[1], local, env)
        nxt = dict(local)
        nxt[p[0]] = v
        return eval_node(p[2], nxt, env)
    assert k == "for"
    return eval_for(p, local, env)


def eval_bin(op: str, ln: TypedNode, rn: TypedNode, local: dict[str, object], env: ColEnv) -> object:
    if op == "and":
        return False if not bool(eval_node(ln, local, env)) else bool(eval_node(rn, local, env))
    if op == "or":
        return True if bool(eval_node(ln, local, env)) else bool(eval_node(rn, local, env))
    lv = eval_node(ln, local, env)
    rv = eval_node(rn, local, env)
    if op == "add":
        return checked_i64(int(lv) + int(rv), "add")
    if op == "sub":
        return checked_i64(int(lv) - int(rv), "sub")
    if op == "mul":
        return checked_i64(int(lv) * int(rv), "mul")
    if op == "div":
        if int(rv) <= 0:
            raise ColError("eval", "E002_DIV", f"div divisor must be > 0, got {rv}")
        return checked_i64(int(lv) // int(rv), "div")
    if op == "mod":
        if int(rv) <= 0:
            raise ColError("eval", "E003_MOD", f"mod divisor must be > 0, got {rv}")
        return checked_i64(int(lv) % int(rv), "mod")
    if op == "lt":
        return int(lv) < int(rv)
    if op == "le":
        return int(lv) <= int(rv)
    if op == "gt":
        return int(lv) > int(rv)
    if op == "ge":
        return int(lv) >= int(rv)
    return (lv == rv) if op == "eq" else (lv != rv)


def eval_call(fn: str, args: tuple[TypedNode, ...], local: dict[str, object], env: ColEnv) -> object:
    av = [eval_node(a, local, env) for a in args]
    if fn in env.helpers:
        callee = env.helpers[fn]
        cargs = {pn: val for (pn, _), val in zip(callee.params, av)}
        return eval_brick_s5(callee, cargs, env)
    if fn == "map_len":
        assert isinstance(av[0], dict)
        return len(av[0])
    if fn == "map_sum_values":
        assert isinstance(av[0], dict)
        return checked_i64(sum(int(v) for v in av[0].values()), "map_sum_values")
    if fn == "map_contains":
        assert isinstance(av[0], dict)
        return av[1] in av[0]
    if fn == "map_get_or":
        assert isinstance(av[0], dict)
        return av[0].get(av[1], av[2])
    if fn == "map_put":
        assert isinstance(av[0], dict)
        out = dict(av[0])
        out[av[1]] = av[2]
        return out
    return eval_list_or_str_call(fn, av)


def eval_list_or_str_call(fn: str, av: list[object]) -> object:
    if fn == "list_len":
        assert isinstance(av[0], tuple)
        return len(av[0])
    if fn == "list_get":
        assert isinstance(av[0], tuple)
        idx = int(av[1])
        if idx < 0 or idx >= len(av[0]):
            raise ColError("eval", "E004_OOB", f"list_get out of bounds: {idx} >= {len(av[0])}")
        return av[0][idx]
    if fn == "list_push":
        assert isinstance(av[0], tuple)
        return av[0] + (av[1],)
    if fn == "list_push_front":
        assert isinstance(av[0], tuple)
        return (av[1],) + av[0]
    if fn == "list_tail":
        assert isinstance(av[0], tuple)
        return av[0][1:] if len(av[0]) > 0 else ()
    if fn == "list_head_or":
        assert isinstance(av[0], tuple)
        return av[0][0] if len(av[0]) > 0 else av[1]
    if fn == "list_contains":
        assert isinstance(av[0], tuple)
        return av[1] in av[0]
    if fn == "list_contains_tx":
        assert isinstance(av[0], tuple)
        return any(isinstance(it, dict) and it.get("tx_id") == av[1] for it in av[0])
    if fn == "str_len":
        return len(str(av[0]))
    if fn == "str_starts_with":
        return str(av[0]).startswith(str(av[1]))
    if fn == "str_contains":
        return str(av[1]) in str(av[0])
    assert fn == "str_concat"
    return str(av[0]) + str(av[1])


def eval_for(p: tuple, local: dict[str, object], env: ColEnv) -> object:
    idx_name, sn, en, acc_name, init_n, body_n = p
    s = int(eval_node(sn, local, env))
    e = int(eval_node(en, local, env))
    if s < 0 or e < s or (e - s) > LOOP_FUEL_MAX:
        raise ColError("eval", "E005_FUEL", f"Loop bounds {s}..{e} exceed fuel cap {LOOP_FUEL_MAX}")
    acc = eval_node(init_n, local, env)
    nxt = dict(local)
    for i in range(s, e):
        nxt[idx_name] = i
        nxt[acc_name] = acc
        acc = eval_node(body_n, nxt, env)
    return acc
