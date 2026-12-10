from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass, field

from kernel2 import (
    BIN_ARITH_OPS,
    BIN_BOOL_OPS,
    BIN_EQ_OPS,
    BIN_ORD_OPS,
    INT64_MAX,
    INT64_MIN,
    Bin,
    BoolLit,
    BrickAST,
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
    check_brick_strict,
    format_expr_r4,
    parse_expr_r4,
    split_result_type,
)
from wb_ast import (
    collect_hole_ids,
    collect_reachable_types,
    did_you_mean,
    expr_to_json,
    json_to_expr,
    replace_at_ast_path,
    smt_py_to_runtime,
    substitute_hole,
    trace_counterexample_leaf,
)
from world_lib import Spike2Task
from z3_verify2 import verify_full_z3, verify_partial_z3


@dataclass
class PartialState:
    env: LibraryEnv
    default_res: str | None
    next_hole_num: int
    holes: list[dict[str, object]] = field(default_factory=list)
    diagnostics: list[dict[str, object]] = field(default_factory=list)

    def fresh_hole(self, prefix: str) -> str:
        hid = f"?{prefix}_{self.next_hole_num}"
        self.next_hole_num += 1
        return hid


def shrink_to_hole(
    state: PartialState,
    prefix: str,
    expected_ty: str | None,
    scope: dict[str, str],
    path_conds: tuple[str, ...],
    deriv: tuple[str, ...],
    code: str,
    message: str,
    extra: dict[str, object] | None = None,
) -> tuple[Expr, TypedNode]:
    hid = state.fresh_hole(prefix)
    hole_ty = expected_ty or "Any"
    diag: dict[str, object] = {
        "hole_id": hid,
        "code": code,
        "message": message,
        "expected_type": hole_ty,
        "derivation_stack": list(deriv),
    }
    if extra:
        diag.update(extra)
    state.diagnostics.append(diag)
    state.holes.append(
        {
            "hole_id": hid,
            "expected_type": hole_ty,
            "in_scope": dict(scope),
            "path_conditions": list(path_conds),
            "origin": "compiler_shrunk",
        }
    )
    return (Hole(hid), TypedNode("hole", hole_ty, (hid,)))


def enforce_expected(
    expr: Expr,
    node: TypedNode,
    expected_ty: str | None,
    scope: dict[str, str],
    path_conds: tuple[str, ...],
    deriv: tuple[str, ...],
    state: PartialState,
) -> tuple[Expr, TypedNode]:
    if expected_ty is None or node.ty == expected_ty or node.ty == "Any" or expected_ty == "Any":
        return (expr, node)
    return shrink_to_hole(
        state,
        "fix",
        expected_ty,
        scope,
        path_conds,
        deriv,
        "T008_MISMATCH",
        f"Type mismatch: expected {expected_ty}, got {node.ty}",
        {"found_type": node.ty, "found_expr": format_expr_r4(expr)},
    )


def check_partial(
    expr: Expr,
    scope: dict[str, str],
    expected_ty: str | None,
    path_conds: tuple[str, ...],
    deriv: tuple[str, ...],
    state: PartialState,
) -> tuple[Expr, TypedNode]:
    if isinstance(expr, Hole):
        hole_ty = expected_ty or "Any"
        state.holes.append(
            {
                "hole_id": expr.hole_id,
                "expected_type": hole_ty,
                "in_scope": dict(scope),
                "path_conditions": list(path_conds),
                "origin": "user",
            }
        )
        return (expr, TypedNode("hole", hole_ty, (expr.hole_id,)))
    if isinstance(expr, IntLit):
        if expr.value < INT64_MIN or expr.value > INT64_MAX:
            return shrink_to_hole(state, "fix", expected_ty or "Int", scope, path_conds, deriv, "T006_INT_RANGE", f"Int64 overflow literal: {expr.value}")
        return enforce_expected(expr, TypedNode("int", "Int", (expr.value,)), expected_ty, scope, path_conds, deriv, state)
    if isinstance(expr, BoolLit):
        return enforce_expected(expr, TypedNode("bool", "Bool", (expr.value,)), expected_ty, scope, path_conds, deriv, state)
    if isinstance(expr, Var):
        if expr.name not in scope:
            sug = did_you_mean(expr.name, list(scope.keys()))
            return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T007_UNBOUND", f"Unbound identifier '{expr.name}'", {"did_you_mean": sug, "in_scope_names": list(scope.keys())})
        return enforce_expected(expr, TypedNode("var", scope[expr.name], (expr.name,)), expected_ty, scope, path_conds, deriv, state)
    if isinstance(expr, Unary):
        return check_partial_unary(expr, scope, expected_ty, path_conds, deriv, state)
    if isinstance(expr, Bin):
        return check_partial_bin(expr, scope, expected_ty, path_conds, deriv, state)
    if isinstance(expr, Call):
        return check_partial_call(expr, scope, expected_ty, path_conds, deriv, state)
    if isinstance(expr, RecordMake):
        return check_partial_record(expr, scope, expected_ty, path_conds, deriv, state)
    if isinstance(expr, FieldGet):
        return check_partial_field(expr, scope, expected_ty, path_conds, deriv, state)
    if isinstance(expr, EnumLit):
        return check_partial_enum(expr, scope, expected_ty, path_conds, deriv, state)
    if isinstance(expr, (OkVal, ErrVal)):
        return check_partial_res(expr, scope, expected_ty, path_conds, deriv, state)
    if isinstance(expr, IfExpr):
        return check_partial_if(expr, scope, expected_ty, path_conds, deriv, state)
    assert isinstance(expr, LetExpr)
    rv, vn = check_partial(expr.value, scope, None, path_conds, deriv + (f"let {expr.name} value",), state)
    nxt = dict(scope)
    nxt[expr.name] = vn.ty
    rb, bn = check_partial(expr.body, nxt, expected_ty, path_conds, deriv + (f"body after let {expr.name}",), state)
    return (LetExpr(expr.name, rv, rb), TypedNode("let", bn.ty, (expr.name, vn.ty, vn, bn)))


def check_partial_unary(
    expr: Unary, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    want = "Bool" if expr.op == "not" else "Int"
    ra, an = check_partial(expr.arg, scope, want, path_conds, deriv + (f"unary {expr.op} operand expects {want}",), state)
    return enforce_expected(Unary(expr.op, ra), TypedNode("unary", want, (expr.op, an)), expected_ty, scope, path_conds, deriv, state)


def check_partial_bin(
    expr: Bin, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    if expr.op in BIN_ARITH_OPS or expr.op in BIN_ORD_OPS:
        out_ty = "Int" if expr.op in BIN_ARITH_OPS else "Bool"
        rl, ln = check_partial(expr.left, scope, "Int", path_conds, deriv + (f"'{expr.op}' lhs expects Int",), state)
        rr, rn = check_partial(expr.right, scope, "Int", path_conds, deriv + (f"'{expr.op}' rhs expects Int",), state)
        return enforce_expected(Bin(expr.op, rl, rr), TypedNode("bin", out_ty, (expr.op, ln, rn)), expected_ty, scope, path_conds, deriv, state)
    if expr.op in BIN_BOOL_OPS:
        rl, ln = check_partial(expr.left, scope, "Bool", path_conds, deriv + (f"'{expr.op}' lhs expects Bool",), state)
        rr, rn = check_partial(expr.right, scope, "Bool", path_conds, deriv + (f"'{expr.op}' rhs expects Bool",), state)
        return enforce_expected(Bin(expr.op, rl, rr), TypedNode("bin", "Bool", (expr.op, ln, rn)), expected_ty, scope, path_conds, deriv, state)
    assert expr.op in BIN_EQ_OPS
    rl, ln = check_partial(expr.left, scope, None, path_conds, deriv + (f"'{expr.op}' lhs",), state)
    want_r = ln.ty if ln.ty != "Any" else None
    rr, rn = check_partial(expr.right, scope, want_r, path_conds, deriv + (f"'{expr.op}' rhs must match {want_r or 'lhs'}",), state)
    if ln.ty != "Any" and ln.ty not in {"Int", "Bool"} and ln.ty not in state.env.enums:
        return shrink_to_hole(state, "fix", expected_ty or "Bool", scope, path_conds, deriv, "T008_MISMATCH", f"Equality only supports Int/Bool/Enum, got {ln.ty}")
    return enforce_expected(Bin(expr.op, rl, rr), TypedNode("bin", "Bool", (expr.op, ln, rn)), expected_ty, scope, path_conds, deriv, state)


def check_partial_call(
    expr: Call, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    if expr.fn_name not in state.env.sigs:
        sug = did_you_mean(expr.fn_name, list(state.env.sigs.keys()))
        return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T009_UNKNOWN_FN", f"Unknown brick '{expr.fn_name}'", {"did_you_mean": sug, "available_bricks": list(state.env.sigs.keys())})
    sig = state.env.sigs[expr.fn_name]
    sig_str = f"{sig.name}({', '.join(f'{p}: {t}' for p, t in sig.params)}) -> {sig.return_ty}"
    if len(expr.args) != len(sig.params):
        return shrink_to_hole(state, "fix", expected_ty or sig.return_ty, scope, path_conds, deriv, "T010_ARITY", f"{expr.fn_name} expects {len(sig.params)} args, got {len(expr.args)}", {"signature": sig_str})
    rep_args: list[Expr] = []
    typed_args: list[TypedNode] = []
    for (pname, pty), aexpr in zip(sig.params, expr.args):
        ra, an = check_partial(aexpr, scope, pty, path_conds, deriv + (f"call {expr.fn_name} arg '{pname}: {pty}'",), state)
        rep_args.append(ra)
        typed_args.append(an)
    return enforce_expected(Call(expr.fn_name, tuple(rep_args)), TypedNode("call", sig.return_ty, (expr.fn_name, tuple(typed_args))), expected_ty, scope, path_conds, deriv, state)


def check_partial_record(
    expr: RecordMake, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    if expr.type_name not in state.env.records:
        sug = did_you_mean(expr.type_name, list(state.env.records.keys()))
        return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T011_UNKNOWN_REC", f"Unknown record '{expr.type_name}'", {"did_you_mean": sug})
    rdef = state.env.records[expr.type_name]
    valid_map = dict(rdef.fields)
    provided: dict[str, Expr] = {}
    for fname, fval in expr.fields:
        if fname not in valid_map:
            sug = did_you_mean(fname, list(valid_map.keys()))
            state.diagnostics.append({"hole_id": None, "code": "T013_EXTRA_FIELD", "message": f"Record {expr.type_name} has no field '{fname}' (dropped)", "did_you_mean": sug, "derivation_stack": list(deriv)})
        elif fname not in provided:
            provided[fname] = fval
    rep_fields: list[tuple[str, Expr]] = []
    typed_fields: list[tuple[str, TypedNode]] = []
    for fname, fty in rdef.fields:
        f_deriv = deriv + (f"record {expr.type_name}.{fname}: {fty}",)
        if fname not in provided:
            rh, hn = shrink_to_hole(state, "fix", fty, scope, path_conds, f_deriv, "T013_MISSING_FIELD", f"Missing required field '{fname}: {fty}' on {expr.type_name}")
            rep_fields.append((fname, rh))
            typed_fields.append((fname, hn))
        else:
            rf, fn = check_partial(provided[fname], scope, fty, path_conds, f_deriv, state)
            rep_fields.append((fname, rf))
            typed_fields.append((fname, fn))
    return enforce_expected(RecordMake(expr.type_name, tuple(rep_fields)), TypedNode("record", expr.type_name, (expr.type_name, tuple(typed_fields))), expected_ty, scope, path_conds, deriv, state)


def check_partial_field(
    expr: FieldGet, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    rt, tn = check_partial(expr.target, scope, None, path_conds, deriv + (f"receiver of '.{expr.field_name}'",), state)
    if tn.ty == "Any":
        return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T014_UNKNOWN_REC", f"Cannot access '.{expr.field_name}' on untyped hole")
    if tn.ty not in state.env.records:
        return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T014_NOT_REC", f"Field '.{expr.field_name}' on non-record type {tn.ty}")
    rdef = state.env.records[tn.ty]
    for fname, fty in rdef.fields:
        if fname == expr.field_name:
            return enforce_expected(FieldGet(rt, fname), TypedNode("field", fty, (tn, fname)), expected_ty, scope, path_conds, deriv, state)
    fnames = [f for f, _ in rdef.fields]
    sug = did_you_mean(expr.field_name, fnames)
    return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T015_NO_FIELD", f"Record {tn.ty} has no field '{expr.field_name}'", {"did_you_mean": [f"{format_expr_r4(rt)}.{s}" for s in sug], "record_fields": {f: t for f, t in rdef.fields}})


def check_partial_enum(
    expr: EnumLit, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    if expr.enum_name not in state.env.enums:
        sug = did_you_mean(expr.enum_name, list(state.env.enums.keys()))
        return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T016_UNKNOWN_ENUM", f"Unknown enum '{expr.enum_name}'", {"did_you_mean": sug})
    edef = state.env.enums[expr.enum_name]
    if expr.variant_name not in edef.variants:
        sug = did_you_mean(expr.variant_name, list(edef.variants))
        return shrink_to_hole(state, "fix", expected_ty or expr.enum_name, scope, path_conds, deriv, "T017_NO_VARIANT", f"Enum {expr.enum_name} has no variant '{expr.variant_name}'", {"valid_variants": list(edef.variants), "did_you_mean": sug})
    return enforce_expected(expr, TypedNode("enum", expr.enum_name, (expr.enum_name, expr.variant_name)), expected_ty, scope, path_conds, deriv, state)


def check_partial_res(
    expr: OkVal | ErrVal, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    is_ok = isinstance(expr, OkVal)
    label = "ok" if is_ok else "err"
    rty = expected_ty or state.default_res
    pair = split_result_type(rty) if rty else None
    if pair is None:
        return shrink_to_hole(state, "fix", expected_ty, scope, path_conds, deriv, "T018_NO_RES", f"{label.title()}(...) requires a Result type, expected {expected_ty}")
    want = pair[0] if is_ok else pair[1]
    ri, in_n = check_partial(expr.inner, scope, want, path_conds, deriv + (f"{label.title()} payload expects {want}",), state)
    rebuilt = OkVal(ri) if is_ok else ErrVal(ri)
    return (rebuilt, TypedNode(label, rty, (in_n,)))


def check_partial_if(
    expr: IfExpr, scope: dict[str, str], expected_ty: str | None, path_conds: tuple[str, ...], deriv: tuple[str, ...], state: PartialState
) -> tuple[Expr, TypedNode]:
    rc, cn = check_partial(expr.cond, scope, "Bool", path_conds, deriv + ("if condition expects Bool",), state)
    cond_txt = format_expr_r4(rc)
    rt, tn = check_partial(expr.then_expr, scope, expected_ty, path_conds + (cond_txt,), deriv + (f"if ({cond_txt}) then-branch",), state)
    else_want = expected_ty or (tn.ty if tn.ty != "Any" else None)
    re, en = check_partial(expr.else_expr, scope, else_want, path_conds + (f"not ({cond_txt})",), deriv + (f"if ({cond_txt}) else-branch",), state)
    out_ty = expected_ty or (tn.ty if tn.ty != "Any" else en.ty)
    return (IfExpr(rc, rt, re), TypedNode("if", out_ty, (cn, tn, en)))


def build_world_summary(task: Spike2Task, env: LibraryEnv) -> dict[str, object]:
    seeds = [t for _, t in task.params] + [task.return_ty]
    reach, rel_bricks = collect_reachable_types(seeds, env)
    recs = {n: {f: t for f, t in env.records[n].fields} for n in sorted(reach) if n in env.records}
    enums = {n: list(env.enums[n].variants) for n in sorted(reach) if n in env.enums}
    bricks = {}
    for bname in rel_bricks:
        sig = env.sigs[bname]
        ps = ", ".join(f"{p}: {t}" for p, t in sig.params)
        bricks[bname] = f"({ps}) -> {sig.return_ty}  |  {sig.summary}"
    return {"records": recs, "enums": enums, "library_bricks": bricks}


def draft_path(state_dir: pathlib.Path, task_id: str) -> pathlib.Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / f"{task_id}.json"


def save_draft(state_dir: pathlib.Path, task_id: str, body: Expr, next_hole_num: int, sealed: bool, mhash: str) -> None:
    payload = {
        "task_id": task_id,
        "next_hole_num": next_hole_num,
        "sealed": sealed,
        "merkle_hash": mhash,
        "body": expr_to_json(body),
    }
    draft_path(state_dir, task_id).write_text(json.dumps(payload, indent=2) + "\n")


def load_draft(state_dir: pathlib.Path, task: Spike2Task) -> tuple[Expr, int, bool, str]:
    p = draft_path(state_dir, task.task_id)
    if not p.exists():
        save_draft(state_dir, task.task_id, Hole("?0"), 1, False, "")
        return (Hole("?0"), 1, False, "")
    raw = json.loads(p.read_text())
    return (json_to_expr(raw["body"]), int(raw["next_hole_num"]), bool(raw["sealed"]), str(raw["merkle_hash"]))


def format_brick_sig(task: Spike2Task) -> str:
    ps = ", ".join(f"{p}: {t}" for p, t in task.params)
    return f"brick {task.brick_name}({ps}) -> {task.return_ty}"


def run_partial_analysis(
    body: Expr, task: Spike2Task, env: LibraryEnv, next_hole_num: int
) -> tuple[Expr, TypedNode, PartialState]:
    scope = dict(task.params)
    default_res = task.return_ty if split_result_type(task.return_ty) is not None else None
    state = PartialState(env, default_res, next_hole_num)
    rep_body, typed_body = check_partial(body, scope, task.return_ty, (), (f"brick {task.brick_name} -> {task.return_ty}",), state)
    return (rep_body, typed_body, state)


def locate_z3_shrink_path(z3_res: dict[str, object], typed_body: TypedNode, task: Spike2Task, env: LibraryEnv) -> tuple[str, ...]:
    raw_path = tuple(str(s) for s in z3_res.get("ast_path", []))
    if len(raw_path) > 0:
        return raw_path
    inputs = z3_res.get("inputs", {})
    if not isinstance(inputs, dict):
        return ()
    try:
        rt_local = {p: smt_py_to_runtime(inputs[p], pty, env) for p, pty in task.params if p in inputs}
        return trace_counterexample_leaf(typed_body, rt_local, env, ())
    except Exception:
        return ()


def wb_open(state_dir: pathlib.Path, task: Spike2Task, env: LibraryEnv) -> dict[str, object]:
    body, next_num, sealed, mhash = load_draft(state_dir, task)
    rep_body, typed_body, state = run_partial_analysis(body, task, env, next_num)
    z3_shrunk = False
    if not sealed:
        rep_body, typed_body, state, z3_shrunk = apply_partial_z3_shrink(rep_body, typed_body, state, task, env)
        if len(state.diagnostics) > 0 or z3_shrunk:
            save_draft(state_dir, task.task_id, rep_body, state.next_hole_num, False, "")
    out: dict[str, object] = {
        "status": "SEALED" if sealed else ("PARTIAL_ACCEPTED" if len(state.diagnostics) > 0 else "OPEN"),
        "task_id": task.task_id,
        "brick_signature": format_brick_sig(task),
        "merkle_hash": mhash if sealed else None,
        "skeleton": format_expr_r4(rep_body),
        "open_holes": state.holes,
        "world": build_world_summary(task, env),
    }
    if len(state.diagnostics) > 0:
        out["diagnostics"] = state.diagnostics
    return out


def wb_inspect(state_dir: pathlib.Path, task: Spike2Task, env: LibraryEnv, hole_id: str | None = None) -> dict[str, object]:
    res = wb_open(state_dir, task, env)
    if hole_id is not None:
        res["open_holes"] = [h for h in res["open_holes"] if h["hole_id"] == hole_id]
    return res


MAX_Z3_SHRINKS = 4


def apply_partial_z3_shrink(
    rep_body: Expr,
    typed_body: TypedNode,
    state: PartialState,
    task: Spike2Task,
    env: LibraryEnv,
) -> tuple[Expr, TypedNode, PartialState, bool]:
    z3_shrunk = False
    for _ in range(MAX_Z3_SHRINKS):
        if any(h["expected_type"] == "Any" for h in state.holes):
            break
        z3_res = verify_partial_z3(task.params, task.return_ty, typed_body, task, env)
        if z3_res["proved"]:
            break
        z3_shrunk = True
        z3_path = locate_z3_shrink_path(z3_res, typed_body, task, env)
        zhid = state.fresh_hole("z3")
        rep_body = replace_at_ast_path(rep_body, z3_path, Hole(zhid))
        rep_body, typed_body, state2 = run_partial_analysis(rep_body, task, env, state.next_hole_num)
        state.diagnostics.append(
            {
                "hole_id": zhid,
                "code": "Z002_SAFETY_FAIL" if str(z3_res["obligation"]).startswith("safety_") else "Z003_CONTRACT_FAIL",
                "obligation": z3_res["obligation"],
                "counterexample_inputs": z3_res["inputs"],
                "actual_output": z3_res["actual_output"],
                "shrunk_path": list(z3_path),
            }
        )
        state.holes = state2.holes
        state.next_hole_num = state2.next_hole_num
        if len(z3_path) == 0:
            break
    return (rep_body, typed_body, state, z3_shrunk)


def wb_fill_batch(state_dir: pathlib.Path, task: Spike2Task, env: LibraryEnv, patches: dict[str, str]) -> dict[str, object]:
    body, next_num, sealed, _ = load_draft(state_dir, task)
    if sealed:
        return {"status": "SEALED", "message": "Brick is already sealed.", "task_id": task.task_id}
    merged = body
    for hid, expr_text in patches.items():
        stripped = expr_text.strip()
        if stripped.startswith("brick "):
            return {"status": "PARSE_ERROR", "code": "P008_NO_HEADER", "message": f"Hole {hid}: pass only expression body, not 'brick ...' header."}
        try:
            frag = parse_expr_r4(stripped, allow_holes=True)
        except KernelError as exc:
            return {"status": "PARSE_ERROR", "code": exc.code, "message": f"Hole {hid}: {exc.message}", "skeleton": format_expr_r4(body)}
        merged, replaced = substitute_hole(merged, hid, frag)
        if replaced == 0:
            cur_holes: list[str] = []
            collect_hole_ids(merged, cur_holes)
            return {"status": "ERROR", "code": "H004_UNKNOWN_HOLE", "message": f"Hole '{hid}' not found", "open_hole_ids": cur_holes}
    return finalize_merged_fill(state_dir, task, env, merged, next_num)


def finalize_merged_fill(state_dir: pathlib.Path, task: Spike2Task, env: LibraryEnv, merged: Expr, next_num: int) -> dict[str, object]:
    all_hids: list[str] = []
    collect_hole_ids(merged, all_hids)
    if len(all_hids) != len(set(all_hids)):
        return {"status": "ERROR", "code": "H002_DUP_HOLE", "message": "Duplicate hole names in draft; use unique names like ?a, ?b.", "hole_ids": all_hids}
    rep_body, typed_body, state = run_partial_analysis(merged, task, env, next_num)
    rep_body, typed_body, state, z3_shrunk = apply_partial_z3_shrink(rep_body, typed_body, state, task, env)
    had_shrinks = len(state.diagnostics) > 0
    if len(state.holes) == 0 and not z3_shrunk:
        ast = BrickAST(task.brick_name, task.params, task.return_ty, rep_body)
        tb = check_brick_strict(ast, env)
        z3_full = verify_full_z3(tb, task, env)
        save_draft(state_dir, task.task_id, rep_body, state.next_hole_num, True, tb.merkle_hash)
        return {
            "status": "SEALED",
            "task_id": task.task_id,
            "merkle_hash": tb.merkle_hash,
            "node_count": tb.node_count,
            "obligations_proved": z3_full["obligations_checked"],
            "open_holes": [],
        }
    save_draft(state_dir, task.task_id, rep_body, state.next_hole_num, False, "")
    return {
        "status": "PARTIAL_ACCEPTED" if had_shrinks else "OPEN_HOLES",
        "task_id": task.task_id,
        "partial_accepted": had_shrinks,
        "skeleton": format_expr_r4(rep_body),
        "diagnostics": state.diagnostics,
        "open_holes": state.holes,
    }


def wb_fill(state_dir: pathlib.Path, task: Spike2Task, env: LibraryEnv, hole_id: str, expr_text: str) -> dict[str, object]:
    return wb_fill_batch(state_dir, task, env, {hole_id: expr_text})


def wb_seal(state_dir: pathlib.Path, task: Spike2Task, env: LibraryEnv) -> dict[str, object]:
    body, next_num, sealed, mhash = load_draft(state_dir, task)
    if sealed:
        return {"status": "SEALED", "task_id": task.task_id, "merkle_hash": mhash}
    rep_body, _, state = run_partial_analysis(body, task, env, next_num)
    if len(state.holes) > 0:
        return {"status": "OPEN_HOLES", "message": "Cannot seal while holes remain.", "open_holes": state.holes, "diagnostics": state.diagnostics}
    ast = BrickAST(task.brick_name, task.params, task.return_ty, rep_body)
    tb = check_brick_strict(ast, env)
    z3_full = verify_full_z3(tb, task, env)
    save_draft(state_dir, task.task_id, rep_body, state.next_hole_num, True, tb.merkle_hash)
    return {
        "status": "SEALED",
        "task_id": task.task_id,
        "merkle_hash": tb.merkle_hash,
        "node_count": tb.node_count,
        "obligations_proved": z3_full["obligations_checked"],
    }
