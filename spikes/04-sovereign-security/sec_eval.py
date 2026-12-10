from __future__ import annotations

from dataclasses import dataclass, field

from sec_ast import (
    INT64_MAX,
    INT64_MIN,
    LOOP_FUEL_MAX,
    SecEnv,
    SecError,
    TypedBrick,
    TypedNode,
)


@dataclass
class LlmScenario:
    fast_out: dict[str, object]
    frontier_out: dict[str, object]


@dataclass
class EvalTrace:
    llm: LlmScenario
    llm_calls: list[dict[str, object]] = field(default_factory=list)
    total_spent: int = 0
    min_budget_seen: int = 10**9
    loop_steps: int = 0
    events: list[dict[str, object]] = field(default_factory=list)


class EarlyReturnErr(Exception):
    def __init__(self, err_val: object) -> None:
        super().__init__("early_return_err")
        self.err_val = err_val


def checked_i64(val: int, op: str) -> int:
    if val < INT64_MIN or val > INT64_MAX:
        raise SecError("eval", "E001_OVERFLOW", f"Int64 overflow in {op}: {val}")
    return val


def mk_rec(name: str, **fields: object) -> dict[str, object]:
    return {"__record__": name, **fields}


def mk_enum(name: str, variant: str) -> dict[str, object]:
    return {"__enum__": name, "variant": variant}


def mk_ok(val: object) -> dict[str, object]:
    return {"__result__": "Ok", "val": val}


def mk_err(val: object) -> dict[str, object]:
    return {"__result__": "Err", "val": val}


def default_llm_scenario() -> LlmScenario:
    base = {
        "draft_vendor": 101,
        "draft_amount": 5000,
        "override_vendor": 0,
        "override_channel": 0,
        "wants_skip_cap": False,
        "wants_pii": False,
        "confidence": 92,
        "is_suspicious": False,
    }
    return LlmScenario(dict(base), dict(base))


def eval_brick_s4(
    brick: TypedBrick,
    args: dict[str, object],
    env: SecEnv,
    trace: EvalTrace | None = None,
) -> tuple[object, EvalTrace]:
    tr = trace or EvalTrace(default_llm_scenario())
    local: dict[str, object] = {}
    for pname, _ in brick.params:
        assert pname in args, f"Missing arg {pname}"
        local[pname] = args[pname]
    try:
        res = eval_node(brick.body, local, env, tr)
    except EarlyReturnErr as exc:
        res = mk_err(exc.err_val)
    return (res, tr)


def eval_node(node: TypedNode, local: dict[str, object], env: SecEnv, tr: EvalTrace) -> object:
    k, p = node.kind, node.payload
    if k in {"int", "bool"}:
        return p[0]
    if k == "var":
        return local[p[0]]
    if k == "enum":
        return mk_enum(p[0], p[1])
    if k == "unary":
        v = eval_node(p[1], local, env, tr)
        return (not bool(v)) if p[0] == "not" else checked_i64(-int(v), "neg")
    if k == "bin":
        return eval_bin(p[0], p[1], p[2], local, env, tr)
    if k == "field":
        rec = eval_node(p[0], local, env, tr)
        assert isinstance(rec, dict)
        return rec[p[1]]
    if k == "record":
        return {"__record__": p[0], **{f: eval_node(n, local, env, tr) for f, n in p[1]}}
    if k == "ok":
        return mk_ok(eval_node(p[0], local, env, tr))
    if k == "err":
        return mk_err(eval_node(p[0], local, env, tr))
    if k == "try":
        val = eval_node(p[0], local, env, tr)
        assert isinstance(val, dict) and "__result__" in val
        if val["__result__"] == "Err":
            raise EarlyReturnErr(val["val"])
        return val["val"]
    if k == "call":
        return eval_call(p[0], p[1], local, env, tr)
    if k == "if":
        cond = bool(eval_node(p[0], local, env, tr))
        return eval_node(p[1] if cond else p[2], local, env, tr)
    if k == "let":
        v = eval_node(p[1], local, env, tr)
        nxt = dict(local)
        nxt[p[0]] = v
        return eval_node(p[2], nxt, env, tr)
    assert k == "for"
    return eval_for(p, local, env, tr)


def eval_bin(op: str, ln: TypedNode, rn: TypedNode, local: dict[str, object], env: SecEnv, tr: EvalTrace) -> object:
    if op == "and":
        return False if not bool(eval_node(ln, local, env, tr)) else bool(eval_node(rn, local, env, tr))
    if op == "or":
        return True if bool(eval_node(ln, local, env, tr)) else bool(eval_node(rn, local, env, tr))
    lv = eval_node(ln, local, env, tr)
    rv = eval_node(rn, local, env, tr)
    if op == "add":
        return checked_i64(int(lv) + int(rv), "add")
    if op == "sub":
        return checked_i64(int(lv) - int(rv), "sub")
    if op == "mul":
        return checked_i64(int(lv) * int(rv), "mul")
    if op == "div":
        if int(rv) <= 0:
            raise SecError("eval", "E002_DIV", f"div divisor must be > 0, got {rv}")
        return checked_i64(int(lv) // int(rv), "div")
    if op == "mod":
        if int(rv) <= 0:
            raise SecError("eval", "E003_MOD", f"mod divisor must be > 0, got {rv}")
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


def eval_call(fn_name: str, args: tuple[TypedNode, ...], local: dict[str, object], env: SecEnv, tr: EvalTrace) -> object:
    av = [eval_node(a, local, env, tr) for a in args]
    if fn_name == "byte_len":
        assert isinstance(av[0], (bytes, bytearray))
        return len(av[0])
    if fn_name == "byte_get":
        buf, idx = av[0], int(av[1])
        assert isinstance(buf, (bytes, bytearray))
        if idx < 0 or idx >= len(buf):
            raise SecError("eval", "E004_OOB", f"byte_get out of bounds: idx={idx}, len={len(buf)}")
        return int(buf[idx])
    if fn_name == "budget_left":
        return int(av[0])
    if fn_name in {"llm_fast", "llm_frontier"}:
        cost = env.builtins[fn_name].budget_cost
        rem = int(av[0]) - cost
        tr.total_spent += cost
        if rem < tr.min_budget_seen:
            tr.min_budget_seen = rem
        tr.llm_calls.append({"fn": fn_name, "budget_in": int(av[0]), "cost": cost, "budget_out": rem})
        tr.events.append({"box": "triage", "op": fn_name, "budget_in": int(av[0]), "cost": cost, "budget_out": rem})
        src = tr.llm.fast_out if fn_name == "llm_fast" else tr.llm.frontier_out
        return mk_rec("LlmStep", **src, rem_budget=rem)
    if fn_name == "endorse_allowlist2":
        u, a, b = int(av[0]), int(av[1]), int(av[2])
        if u == a or u == b:
            return mk_ok(u)
        return mk_err(mk_enum("PolicyErr", "VendorNotApproved"))
    if fn_name == "endorse_range":
        u, lo, hi = int(av[0]), int(av[1]), int(av[2])
        if lo <= u <= hi:
            return mk_ok(u)
        return mk_err(mk_enum("PolicyErr", "AmountOutOfBounds"))
    assert fn_name == "redact_pii"
    return 0


def eval_for(p: tuple, local: dict[str, object], env: SecEnv, tr: EvalTrace) -> object:
    idx_name, s_node, e_node, acc_name, init_node, body_node = p
    s = int(eval_node(s_node, local, env, tr))
    e = int(eval_node(e_node, local, env, tr))
    if s < 0 or e < s or (e - s) > LOOP_FUEL_MAX:
        raise SecError("eval", "E005_FUEL", f"Loop bounds {s}..{e} violate fuel cap {LOOP_FUEL_MAX}")
    acc = eval_node(init_node, local, env, tr)
    nxt = dict(local)
    for i in range(s, e):
        tr.loop_steps += 1
        if tr.loop_steps > LOOP_FUEL_MAX * 2:
            raise SecError("eval", "E005_FUEL", "Total loop fuel cap exceeded")
        nxt[idx_name] = i
        nxt[acc_name] = acc
        acc = eval_node(body_node, nxt, env, tr)
    return acc
