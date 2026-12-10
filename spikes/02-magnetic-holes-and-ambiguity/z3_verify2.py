from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

from kernel2 import INT64_MAX, INT64_MIN, KernelError, LibraryEnv, TypedBrick, TypedNode, split_result_type
from world_lib import Spike2Task

Z3_BIN_DEFAULT = "/home/exedev/.verus/verus-x86-linux/z3"
Z3_TIMEOUT_MS_MAX = 5000
INLINE_DEPTH_MAX = 8


@dataclass
class SmtBuilder2:
    env: LibraryEnv
    decls: list[str]
    obligations: list[tuple[str, str, tuple[str, ...]]]
    hole_paths: list[str]
    fresh_idx: int = 0

    def fresh(self, prefix: str) -> str:
        self.fresh_idx += 1
        return f"_{prefix}_{self.fresh_idx}"


def smt_sort(ty: str, env: LibraryEnv) -> str:
    if ty == "Int":
        return "Int"
    if ty == "Bool":
        return "Bool"
    if ty in env.records or ty in env.enums:
        return ty
    pair = split_result_type(ty)
    assert pair is not None
    return "ResTy"


def order_records(env: LibraryEnv) -> list:
    out: list = []
    seen: set[str] = set()
    for _ in range(len(env.records) + 1):
        for name, rdef in env.records.items():
            if name in seen:
                continue
            deps = [ft for _, ft in rdef.fields if ft in env.records]
            if all(d in seen for d in deps):
                out.append(rdef)
                seen.add(name)
    assert len(out) == len(env.records)
    return out


def emit_datatype_decls(env: LibraryEnv, return_ty: str) -> list[str]:
    lines: list[str] = []
    for edef in env.enums.values():
        ctors = " ".join(f"({edef.name}_{v})" for v in edef.variants)
        lines.append(f"(declare-datatype {edef.name} ({ctors}))")
    for rdef in order_records(env):
        fields = " ".join(f"({rdef.name}_{f} {smt_sort(ft, env)})" for f, ft in rdef.fields)
        lines.append(f"(declare-datatype {rdef.name} ((mk_{rdef.name} {fields})))")
    pair = split_result_type(return_ty)
    if pair is not None:
        ok_s = smt_sort(pair[0], env)
        err_s = smt_sort(pair[1], env)
        lines.append(f"(declare-datatype ResTy ((Res_Ok (res_ok_val {ok_s})) (Res_Err (res_err_val {err_s}))))")
    return lines


def smt_int(n: int) -> str:
    return f"(- {-n})" if n < 0 else str(n)


def smt_and(conds: tuple[str, ...]) -> str:
    if len(conds) == 0:
        return "true"
    if len(conds) == 1:
        return conds[0]
    return f"(and {' '.join(conds)})"


def smt_or(conds: list[str]) -> str:
    if len(conds) == 0:
        return "false"
    if len(conds) == 1:
        return conds[0]
    return f"(or {' '.join(conds)})"


def add_int64_check(builder: SmtBuilder2, path: tuple[str, ...], expr_smt: str, tag: str, ast_path: tuple[str, ...]) -> None:
    guard = smt_and(path)
    in_range = f"(and (>= {expr_smt} {smt_int(INT64_MIN)}) (<= {expr_smt} {smt_int(INT64_MAX)}))"
    builder.obligations.append((f"safety_overflow_{tag}", f"(=> {guard} {in_range})", ast_path))


def lower_node(
    node: TypedNode,
    vmap: dict[str, str],
    path: tuple[str, ...],
    ast_path: tuple[str, ...],
    inline_depth: int,
    builder: SmtBuilder2,
) -> str:
    k, p = node.kind, node.payload
    if k == "hole":
        v = builder.fresh("hole")
        builder.decls.append(f"(declare-const {v} {smt_sort(node.ty, builder.env)})")
        if node.ty == "Int":
            builder.decls.append(f"(assert (and (>= {v} {smt_int(INT64_MIN)}) (<= {v} {smt_int(INT64_MAX)})))")
        builder.hole_paths.append(smt_and(path))
        return v
    if k == "int":
        return smt_int(p[0])
    if k == "bool":
        return "true" if p[0] else "false"
    if k == "var":
        return vmap[p[0]]
    if k == "unary":
        a = lower_node(p[1], vmap, path, ast_path + ("arg",), inline_depth, builder)
        if p[0] == "not":
            return f"(not {a})"
        res = f"(- {a})"
        add_int64_check(builder, path, res, "neg", ast_path)
        return res
    if k == "bin":
        return lower_bin(p[0], p[1], p[2], vmap, path, ast_path, inline_depth, builder)
    if k == "call":
        return lower_call(p[0], p[1], vmap, path, ast_path, inline_depth, builder)
    if k == "record":
        vals = [lower_node(n, vmap, path, ast_path + (f"field:{f}",), inline_depth, builder) for f, n in p[1]]
        return f"(mk_{p[0]} {' '.join(vals)})"
    if k == "field":
        t = lower_node(p[0], vmap, path, ast_path + ("target",), inline_depth, builder)
        return f"({p[0].ty}_{p[1]} {t})"
    if k == "enum":
        return f"{p[0]}_{p[1]}"
    if k == "ok":
        return f"(Res_Ok {lower_node(p[0], vmap, path, ast_path + ('ok',), inline_depth, builder)})"
    if k == "err":
        return f"(Res_Err {lower_node(p[0], vmap, path, ast_path + ('err',), inline_depth, builder)})"
    if k == "if":
        return lower_if(node, vmap, path, ast_path, inline_depth, builder)
    assert k == "let"
    val_smt = lower_node(p[2], vmap, path, ast_path + ("val",), inline_depth, builder)
    v = builder.fresh(f"let_{p[0]}")
    builder.decls.append(f"(declare-const {v} {smt_sort(p[1], builder.env)})")
    builder.decls.append(f"(assert (= {v} {val_smt}))")
    nxt = dict(vmap)
    nxt[p[0]] = v
    return lower_node(p[3], nxt, path, ast_path + ("body",), inline_depth, builder)


def lower_if(
    node: TypedNode,
    vmap: dict[str, str],
    path: tuple[str, ...],
    ast_path: tuple[str, ...],
    inline_depth: int,
    builder: SmtBuilder2,
) -> str:
    c_node, t_node, e_node = node.payload
    c = lower_node(c_node, vmap, path, ast_path + ("cond",), inline_depth, builder)
    cv = builder.fresh("cond")
    builder.decls.append(f"(declare-const {cv} Bool)")
    builder.decls.append(f"(assert (= {cv} {c}))")
    t_val = lower_node(t_node, vmap, path + (cv,), ast_path + ("then",), inline_depth, builder)
    e_val = lower_node(e_node, vmap, path + (f"(not {cv})",), ast_path + ("else",), inline_depth, builder)
    out = builder.fresh("ifv")
    builder.decls.append(f"(declare-const {out} {smt_sort(node.ty, builder.env)})")
    builder.decls.append(f"(assert (= {out} (ite {cv} {t_val} {e_val})))")
    return out


def lower_call(
    fn_name: str,
    arg_nodes: tuple[TypedNode, ...],
    vmap: dict[str, str],
    path: tuple[str, ...],
    ast_path: tuple[str, ...],
    inline_depth: int,
    builder: SmtBuilder2,
) -> str:
    if inline_depth >= INLINE_DEPTH_MAX:
        raise KernelError("z3", "Z005_INLINE_DEPTH", f"Inlining depth exceeded at {fn_name}")
    callee = builder.env.bricks[fn_name]
    callee_vmap: dict[str, str] = {}
    for idx, ((pname, pty), anode) in enumerate(zip(callee.params, arg_nodes)):
        asmt = lower_node(anode, vmap, path, ast_path + (f"arg:{idx}",), inline_depth, builder)
        av = builder.fresh(f"arg_{fn_name}_{pname}")
        builder.decls.append(f"(declare-const {av} {smt_sort(pty, builder.env)})")
        builder.decls.append(f"(assert (= {av} {asmt}))")
        callee_vmap[pname] = av
    res_smt = lower_node(callee.body, callee_vmap, path, ast_path, inline_depth + 1, builder)
    rv = builder.fresh(f"call_{fn_name}")
    builder.decls.append(f"(declare-const {rv} {smt_sort(callee.return_ty, builder.env)})")
    builder.decls.append(f"(assert (= {rv} {res_smt}))")
    return rv


def lower_bin(
    op: str,
    left_n: TypedNode,
    right_n: TypedNode,
    vmap: dict[str, str],
    path: tuple[str, ...],
    ast_path: tuple[str, ...],
    inline_depth: int,
    builder: SmtBuilder2,
) -> str:
    if op == "and":
        ls = lower_node(left_n, vmap, path, ast_path + ("left",), inline_depth, builder)
        lv = builder.fresh("andl")
        builder.decls.append(f"(declare-const {lv} Bool)")
        builder.decls.append(f"(assert (= {lv} {ls}))")
        rs = lower_node(right_n, vmap, path + (lv,), ast_path + ("right",), inline_depth, builder)
        return f"(and {lv} {rs})"
    if op == "or":
        ls = lower_node(left_n, vmap, path, ast_path + ("left",), inline_depth, builder)
        lv = builder.fresh("orl")
        builder.decls.append(f"(declare-const {lv} Bool)")
        builder.decls.append(f"(assert (= {lv} {ls}))")
        rs = lower_node(right_n, vmap, path + (f"(not {lv})",), ast_path + ("right",), inline_depth, builder)
        return f"(or {lv} {rs})"
    ls = lower_node(left_n, vmap, path, ast_path + ("left",), inline_depth, builder)
    rs = lower_node(right_n, vmap, path, ast_path + ("right",), inline_depth, builder)
    if op in {"add", "sub", "mul"}:
        sym = {"add": "+", "sub": "-", "mul": "*"}[op]
        expr_smt = f"({sym} {ls} {rs})"
        add_int64_check(builder, path, expr_smt, op, ast_path)
        return expr_smt
    if op in {"div", "mod"}:
        guard = smt_and(path)
        builder.obligations.append((f"safety_{op}_pos_divisor", f"(=> {guard} (> {rs} 0))", ast_path))
        expr_smt = f"({op} {ls} {rs})"
        add_int64_check(builder, path, expr_smt, op, ast_path)
        return expr_smt
    if op == "ne":
        return f"(not (= {ls} {rs}))"
    sym_map = {"eq": "=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
    return f"({sym_map[op]} {ls} {rs})"


def run_z3_query(smt_script: str) -> tuple[str, str]:
    z3_bin = os.environ.get("MIRAGE_Z3", Z3_BIN_DEFAULT)
    assert os.path.isfile(z3_bin)
    proc = subprocess.run(
        [z3_bin, f"-T:{Z3_TIMEOUT_MS_MAX // 1000}", "-in"],
        input=smt_script,
        text=True,
        capture_output=True,
        check=False,
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if len(lines) == 0:
        raise KernelError("z3", "Z001_SOLVER_CRASH", f"Z3 empty output: {proc.stderr.strip()}")
    return (lines[0], "\n".join(lines[1:]))


def parse_smt_sexpr(text: str) -> list[object]:
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
        elif ch in "()":
            tokens.append(ch)
            i += 1
        else:
            j = i
            while j < n and (not text[j].isspace()) and text[j] not in "()":
                j += 1
            tokens.append(text[i:j])
            i = j
    pos = [0]
    out: list[object] = []
    while pos[0] < len(tokens):
        out.append(read_sexpr_tok(tokens, pos))
    return out


def read_sexpr_tok(tokens: list[str], pos: list[int]) -> object:
    tok = tokens[pos[0]]
    pos[0] += 1
    if tok != "(":
        return tok
    items: list[object] = []
    while pos[0] < len(tokens) and tokens[pos[0]] != ")":
        items.append(read_sexpr_tok(tokens, pos))
    if pos[0] < len(tokens):
        pos[0] += 1
    return items


def smt_sexpr_to_py(val: object, env: LibraryEnv) -> object:
    if isinstance(val, str):
        if val == "true":
            return True
        if val == "false":
            return False
        if val.isdigit():
            return int(val)
        for ename, edef in env.enums.items():
            prefix = f"{ename}_"
            if val.startswith(prefix) and val[len(prefix) :] in edef.variants:
                return f"{ename}::{val[len(prefix):]}"
        return val
    assert isinstance(val, list)
    if len(val) == 2 and val[0] == "-" and isinstance(val[1], str) and val[1].isdigit():
        return -int(val[1])
    if len(val) >= 1 and isinstance(val[0], str):
        head = val[0]
        if head == "Res_Ok" and len(val) == 2:
            return {"Ok": smt_sexpr_to_py(val[1], env)}
        if head == "Res_Err" and len(val) == 2:
            return {"Err": smt_sexpr_to_py(val[1], env)}
        if head.startswith("mk_") and head[3:] in env.records:
            rdef = env.records[head[3:]]
            return {fn: smt_sexpr_to_py(arg, env) for (fn, _), arg in zip(rdef.fields, val[1:])}
    return [smt_sexpr_to_py(x, env) for x in val]


def parse_get_value_response(raw: str, env: LibraryEnv) -> dict[str, object]:
    parsed = parse_smt_sexpr(raw)
    if len(parsed) == 0 or not isinstance(parsed[0], list):
        return {}
    out: dict[str, object] = {}
    for pair in parsed[0]:
        if isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str):
            out[pair[0]] = smt_sexpr_to_py(pair[1], env)
    return out


def build_base_script(
    params: tuple[tuple[str, str], ...],
    return_ty: str,
    body: TypedNode,
    task: Spike2Task,
    env: LibraryEnv,
) -> tuple[str, SmtBuilder2, list[tuple[str, str, tuple[str, ...]]]]:
    builder = SmtBuilder2(env, [], [], [])
    prelude = ["(set-logic ALL)"] + emit_datatype_decls(env, return_ty)
    vmap: dict[str, str] = {}
    for pname, pty in params:
        prelude.append(f"(declare-const {pname} {smt_sort(pty, env)})")
        vmap[pname] = pname
        if pty == "Int":
            prelude.append(f"(assert (and (>= {pname} {smt_int(INT64_MIN)}) (<= {pname} {smt_int(INT64_MAX)})))")
    for pre in task.preconditions_smt:
        prelude.append(f"(assert {pre})")
    result_smt = lower_node(body, vmap, (), (), 0, builder)
    prelude.extend(builder.decls)
    prelude.append("(declare-const res ResTy)")
    prelude.append(f"(assert (= res {result_smt}))")
    prelude.append("(declare-const res_is_ok Bool)")
    prelude.append("(assert (= res_is_ok ((_ is Res_Ok) res)))")
    pair = split_result_type(return_ty)
    assert pair is not None
    prelude.append(f"(declare-const res_ok {smt_sort(pair[0], env)})")
    prelude.append("(assert (=> res_is_ok (= res_ok (res_ok_val res))))")
    no_hole = f"(not {smt_or(builder.hole_paths)})" if builder.hole_paths else "true"
    all_obs: list[tuple[str, str, tuple[str, ...]]] = []
    for oname, form, apath in builder.obligations:
        guarded = f"(=> {no_hole} {form})" if builder.hole_paths else form
        all_obs.append((oname, guarded, apath))
    for cname, form in task.postconditions_smt:
        guarded = f"(=> {no_hole} {form})" if builder.hole_paths else form
        all_obs.append((f"contract_{cname}", guarded, ()))
    return ("\n".join(prelude), builder, all_obs)


def verify_partial_z3(
    params: tuple[tuple[str, str], ...],
    return_ty: str,
    body: TypedNode,
    task: Spike2Task,
    env: LibraryEnv,
) -> dict[str, object]:
    base_script, builder, all_obs = build_base_script(params, return_ty, body, task, env)
    if "true" in builder.hole_paths:
        return {"proved": True, "obligations_checked": 0, "has_holes": True}
    conj = smt_and(tuple(f for _, f, _ in all_obs))
    batch_verdict, _ = run_z3_query(f"{base_script}\n(assert (not {conj}))\n(check-sat)\n")
    if batch_verdict == "unsat":
        return {"proved": True, "obligations_checked": len(all_obs), "has_holes": len(builder.hole_paths) > 0}
    val_names = " ".join([p for p, _ in params] + ["res"])
    for ob_name, formula, apath in all_obs:
        q = f"{base_script}\n(assert (not {formula}))\n(check-sat)\n(get-value ({val_names}))\n"
        verdict, raw_vals = run_z3_query(q)
        if verdict == "unsat":
            continue
        parsed = parse_get_value_response(raw_vals, env) if verdict == "sat" else {}
        inputs = {p: parsed.get(p) for p, _ in params}
        actual = parsed.get("res")
        return {
            "proved": False,
            "obligation": ob_name,
            "verdict": verdict,
            "ast_path": list(apath),
            "inputs": inputs,
            "actual_output": actual,
            "raw_model": raw_vals[:600],
        }
    return {"proved": False, "obligation": "unknown", "verdict": batch_verdict, "ast_path": [], "inputs": {}, "actual_output": None, "raw_model": ""}


def verify_full_z3(brick: TypedBrick, task: Spike2Task, env: LibraryEnv) -> dict[str, object]:
    assert brick.name == task.brick_name
    res = verify_partial_z3(brick.params, brick.return_ty, brick.body, task, env)
    if res["proved"]:
        return {"proved": True, "obligations_checked": res["obligations_checked"]}
    ob = str(res["obligation"])
    code = "Z002_SAFETY_FAIL" if ob.startswith("safety_") else "Z003_CONTRACT_FAIL"
    raise KernelError(
        "z3",
        code,
        f"Z3 proof obligation failed: {ob} ({res['verdict']})",
        {"obligation": ob, "verdict": res["verdict"], "counterexample": res["raw_model"]},
    )
