from __future__ import annotations

import difflib

from kernel2 import (
    Bin,
    BoolLit,
    Call,
    EnumLit,
    ErrVal,
    Expr,
    FieldGet,
    Hole,
    IfExpr,
    IntLit,
    KernelError,
    LetExpr,
    LibraryEnv,
    OkVal,
    RecordMake,
    TypedNode,
    Unary,
    Var,
    eval_bin,
    eval_brick,
    split_result_type,
)

PRIMITIVE_TYPES = frozenset({"Int", "Bool"})


def expr_to_json(expr: Expr) -> dict:
    if isinstance(expr, IntLit):
        return {"k": "int", "v": expr.value}
    if isinstance(expr, BoolLit):
        return {"k": "bool", "v": expr.value}
    if isinstance(expr, Var):
        return {"k": "var", "n": expr.name}
    if isinstance(expr, Hole):
        return {"k": "hole", "id": expr.hole_id}
    if isinstance(expr, Unary):
        return {"k": "unary", "op": expr.op, "a": expr_to_json(expr.arg)}
    if isinstance(expr, Bin):
        return {"k": "bin", "op": expr.op, "l": expr_to_json(expr.left), "r": expr_to_json(expr.right)}
    if isinstance(expr, Call):
        return {"k": "call", "fn": expr.fn_name, "args": [expr_to_json(a) for a in expr.args]}
    if isinstance(expr, RecordMake):
        return {"k": "rec", "t": expr.type_name, "fs": [[f, expr_to_json(v)] for f, v in expr.fields]}
    if isinstance(expr, FieldGet):
        return {"k": "field", "t": expr_to_json(expr.target), "f": expr.field_name}
    if isinstance(expr, EnumLit):
        return {"k": "enum", "e": expr.enum_name, "v": expr.variant_name}
    if isinstance(expr, OkVal):
        return {"k": "ok", "v": expr_to_json(expr.inner)}
    if isinstance(expr, ErrVal):
        return {"k": "err", "v": expr_to_json(expr.inner)}
    if isinstance(expr, IfExpr):
        return {"k": "if", "c": expr_to_json(expr.cond), "t": expr_to_json(expr.then_expr), "e": expr_to_json(expr.else_expr)}
    assert isinstance(expr, LetExpr)
    return {"k": "let", "n": expr.name, "v": expr_to_json(expr.value), "b": expr_to_json(expr.body)}


def json_to_expr(data: dict) -> Expr:
    k = data["k"]
    if k == "int":
        return IntLit(int(data["v"]))
    if k == "bool":
        return BoolLit(bool(data["v"]))
    if k == "var":
        return Var(str(data["n"]))
    if k == "hole":
        return Hole(str(data["id"]))
    if k == "unary":
        return Unary(str(data["op"]), json_to_expr(data["a"]))
    if k == "bin":
        return Bin(str(data["op"]), json_to_expr(data["l"]), json_to_expr(data["r"]))
    if k == "call":
        return Call(str(data["fn"]), tuple(json_to_expr(a) for a in data["args"]))
    if k == "rec":
        return RecordMake(str(data["t"]), tuple((str(f), json_to_expr(v)) for f, v in data["fs"]))
    if k == "field":
        return FieldGet(json_to_expr(data["t"]), str(data["f"]))
    if k == "enum":
        return EnumLit(str(data["e"]), str(data["v"]))
    if k == "ok":
        return OkVal(json_to_expr(data["v"]))
    if k == "err":
        return ErrVal(json_to_expr(data["v"]))
    if k == "if":
        return IfExpr(json_to_expr(data["c"]), json_to_expr(data["t"]), json_to_expr(data["e"]))
    assert k == "let"
    return LetExpr(str(data["n"]), json_to_expr(data["v"]), json_to_expr(data["b"]))


def collect_hole_ids(expr: Expr, out: list[str]) -> None:
    if isinstance(expr, Hole):
        out.append(expr.hole_id)
        return
    if isinstance(expr, (IntLit, BoolLit, Var, EnumLit)):
        return
    if isinstance(expr, Unary):
        collect_hole_ids(expr.arg, out)
    elif isinstance(expr, Bin):
        collect_hole_ids(expr.left, out)
        collect_hole_ids(expr.right, out)
    elif isinstance(expr, Call):
        for a in expr.args:
            collect_hole_ids(a, out)
    elif isinstance(expr, RecordMake):
        for _, v in expr.fields:
            collect_hole_ids(v, out)
    elif isinstance(expr, FieldGet):
        collect_hole_ids(expr.target, out)
    elif isinstance(expr, (OkVal, ErrVal)):
        collect_hole_ids(expr.inner, out)
    elif isinstance(expr, IfExpr):
        collect_hole_ids(expr.cond, out)
        collect_hole_ids(expr.then_expr, out)
        collect_hole_ids(expr.else_expr, out)
    else:
        assert isinstance(expr, LetExpr)
        collect_hole_ids(expr.value, out)
        collect_hole_ids(expr.body, out)


def substitute_hole(expr: Expr, target_id: str, replacement: Expr) -> tuple[Expr, int]:
    if isinstance(expr, Hole):
        return (replacement, 1) if expr.hole_id == target_id else (expr, 0)
    if isinstance(expr, (IntLit, BoolLit, Var, EnumLit)):
        return (expr, 0)
    if isinstance(expr, Unary):
        a, c = substitute_hole(expr.arg, target_id, replacement)
        return (Unary(expr.op, a), c)
    if isinstance(expr, Bin):
        l, cl = substitute_hole(expr.left, target_id, replacement)
        r, cr = substitute_hole(expr.right, target_id, replacement)
        return (Bin(expr.op, l, r), cl + cr)
    if isinstance(expr, Call):
        res_a, tot = [], 0
        for a in expr.args:
            na, ca = substitute_hole(a, target_id, replacement)
            res_a.append(na)
            tot += ca
        return (Call(expr.fn_name, tuple(res_a)), tot)
    if isinstance(expr, RecordMake):
        res_f, tot = [], 0
        for f, v in expr.fields:
            nv, cv = substitute_hole(v, target_id, replacement)
            res_f.append((f, nv))
            tot += cv
        return (RecordMake(expr.type_name, tuple(res_f)), tot)
    if isinstance(expr, FieldGet):
        t, c = substitute_hole(expr.target, target_id, replacement)
        return (FieldGet(t, expr.field_name), c)
    if isinstance(expr, OkVal):
        v, c = substitute_hole(expr.inner, target_id, replacement)
        return (OkVal(v), c)
    if isinstance(expr, ErrVal):
        v, c = substitute_hole(expr.inner, target_id, replacement)
        return (ErrVal(v), c)
    if isinstance(expr, IfExpr):
        c_e, cc = substitute_hole(expr.cond, target_id, replacement)
        t_e, ct = substitute_hole(expr.then_expr, target_id, replacement)
        e_e, ce = substitute_hole(expr.else_expr, target_id, replacement)
        return (IfExpr(c_e, t_e, e_e), cc + ct + ce)
    assert isinstance(expr, LetExpr)
    v_e, cv = substitute_hole(expr.value, target_id, replacement)
    b_e, cb = substitute_hole(expr.body, target_id, replacement)
    return (LetExpr(expr.name, v_e, b_e), cv + cb)


def replace_at_ast_path(expr: Expr, path: tuple[str, ...], replacement: Expr) -> Expr:
    if len(path) == 0:
        return replacement
    step = path[0]
    rest = path[1:]
    if isinstance(expr, Unary) and step == "arg":
        return Unary(expr.op, replace_at_ast_path(expr.arg, rest, replacement))
    if isinstance(expr, Bin):
        if step == "left":
            return Bin(expr.op, replace_at_ast_path(expr.left, rest, replacement), expr.right)
        if step == "right":
            return Bin(expr.op, expr.left, replace_at_ast_path(expr.right, rest, replacement))
    if isinstance(expr, Call) and step.startswith("arg:"):
        idx = int(step[4:])
        new_args = list(expr.args)
        new_args[idx] = replace_at_ast_path(new_args[idx], rest, replacement)
        return Call(expr.fn_name, tuple(new_args))
    if isinstance(expr, RecordMake) and step.startswith("field:"):
        fname = step[6:]
        new_fs = tuple((f, replace_at_ast_path(v, rest, replacement) if f == fname else v) for f, v in expr.fields)
        return RecordMake(expr.type_name, new_fs)
    if isinstance(expr, FieldGet) and step == "target":
        return FieldGet(replace_at_ast_path(expr.target, rest, replacement), expr.field_name)
    if isinstance(expr, OkVal) and step == "ok":
        return OkVal(replace_at_ast_path(expr.inner, rest, replacement))
    if isinstance(expr, ErrVal) and step == "err":
        return ErrVal(replace_at_ast_path(expr.inner, rest, replacement))
    if isinstance(expr, IfExpr):
        if step == "cond":
            return IfExpr(replace_at_ast_path(expr.cond, rest, replacement), expr.then_expr, expr.else_expr)
        if step == "then":
            return IfExpr(expr.cond, replace_at_ast_path(expr.then_expr, rest, replacement), expr.else_expr)
        if step == "else":
            return IfExpr(expr.cond, expr.then_expr, replace_at_ast_path(expr.else_expr, rest, replacement))
    if isinstance(expr, LetExpr):
        if step == "val":
            return LetExpr(expr.name, replace_at_ast_path(expr.value, rest, replacement), expr.body)
        if step == "body":
            return LetExpr(expr.name, expr.value, replace_at_ast_path(expr.body, rest, replacement))
    return replacement


def did_you_mean(query: str, candidates: list[str]) -> list[str]:
    return difflib.get_close_matches(query, candidates, n=3, cutoff=0.45)


def collect_reachable_types(seed_types: list[str], env: LibraryEnv) -> tuple[set[str], list[str]]:
    reach: set[str] = set()
    queue = list(seed_types)
    while queue:
        ty = queue.pop()
        if ty in reach or ty in PRIMITIVE_TYPES or ty == "Any":
            continue
        pair = split_result_type(ty)
        if pair is not None:
            queue.append(pair[0])
            queue.append(pair[1])
            continue
        if ty in env.records:
            reach.add(ty)
            for _, fty in env.records[ty].fields:
                queue.append(fty)
        elif ty in env.enums:
            reach.add(ty)
    rel_bricks: list[str] = []
    changed = True
    while changed:
        changed = False
        for name, sig in env.sigs.items():
            if name in rel_bricks:
                continue
            non_prim_params = [pt for _, pt in sig.params if pt not in PRIMITIVE_TYPES]
            if len(non_prim_params) > 0:
                if all(pt in reach for pt in non_prim_params):
                    rel_bricks.append(name)
                    if sig.return_ty not in reach and sig.return_ty not in PRIMITIVE_TYPES:
                        extra, _ = collect_reachable_types_once([sig.return_ty], env, reach)
                        if extra:
                            changed = True
            else:
                if sig.return_ty in PRIMITIVE_TYPES or sig.return_ty in reach:
                    rel_bricks.append(name)
    return (reach, rel_bricks)


def collect_reachable_types_once(types: list[str], env: LibraryEnv, reach: set[str]) -> tuple[bool, set[str]]:
    added = False
    queue = list(types)
    while queue:
        ty = queue.pop()
        if ty in reach or ty in PRIMITIVE_TYPES:
            continue
        pair = split_result_type(ty)
        if pair is not None:
            queue.extend(pair)
            continue
        if ty in env.records:
            reach.add(ty)
            added = True
            for _, fty in env.records[ty].fields:
                queue.append(fty)
        elif ty in env.enums:
            reach.add(ty)
            added = True
    return (added, reach)


def smt_py_to_runtime(val: object, ty: str, env: LibraryEnv) -> object:
    if ty in PRIMITIVE_TYPES:
        return val
    if ty in env.enums:
        assert isinstance(val, str) and "::" in val
        ename, vname = val.split("::", 1)
        return {"__enum__": ename, "variant": vname}
    if ty in env.records:
        assert isinstance(val, dict)
        rdef = env.records[ty]
        out: dict[str, object] = {"__record__": ty}
        for fname, fty in rdef.fields:
            out[fname] = smt_py_to_runtime(val[fname], fty, env)
        return out
    return val


def trace_counterexample_leaf(
    node: TypedNode,
    local: dict[str, object],
    env: LibraryEnv,
    ast_path: tuple[str, ...],
) -> tuple[str, ...]:
    k, p = node.kind, node.payload
    if k == "if":
        cond_val = eval_partial_node(p[0], local, env)
        if cond_val is True:
            return trace_counterexample_leaf(p[1], local, env, ast_path + ("then",))
        return trace_counterexample_leaf(p[2], local, env, ast_path + ("else",))
    if k == "let":
        val = eval_partial_node(p[2], local, env)
        nxt = dict(local)
        nxt[p[0]] = val
        return trace_counterexample_leaf(p[3], nxt, env, ast_path + ("body",))
    return ast_path


def eval_partial_node(node: TypedNode, local: dict[str, object], env: LibraryEnv) -> object:
    k, p = node.kind, node.payload
    if k == "hole":
        raise KernelError("hole", "H003_EVAL_HOLE", f"Reached hole {p[0]} during trace")
    if k in {"int", "bool"}:
        return p[0]
    if k == "var":
        return local[p[0]]
    if k == "unary":
        v = eval_partial_node(p[1], local, env)
        return (not bool(v)) if p[0] == "not" else -int(v)
    if k == "bin":
        return eval_bin(p[0], p[1], p[2], local, env)
    if k == "call":
        callee = env.bricks[p[0]]
        cargs = {pn: eval_partial_node(an, local, env) for (pn, _), an in zip(callee.params, p[1])}
        return eval_brick(callee, cargs, env)
    if k == "record":
        return {"__record__": p[0], **{f: eval_partial_node(n, local, env) for f, n in p[1]}}
    if k == "field":
        rec = eval_partial_node(p[0], local, env)
        assert isinstance(rec, dict)
        return rec[p[1]]
    if k == "enum":
        return {"__enum__": p[0], "variant": p[1]}
    if k == "ok":
        return {"__result__": "Ok", "val": eval_partial_node(p[0], local, env)}
    if k == "err":
        return {"__result__": "Err", "val": eval_partial_node(p[0], local, env)}
    if k == "if":
        return eval_partial_node(p[1], local, env) if eval_partial_node(p[0], local, env) else eval_partial_node(p[2], local, env)
    assert k == "let"
    val = eval_partial_node(p[2], local, env)
    nxt = dict(local)
    nxt[p[0]] = val
    return eval_partial_node(p[3], nxt, env)
