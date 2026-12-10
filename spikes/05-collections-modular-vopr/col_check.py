from __future__ import annotations

from dataclasses import dataclass

from col_ast import (
    BIN_ARITH_OPS,
    BIN_BOOL_OPS,
    BIN_EQ_OPS,
    BIN_ORD_OPS,
    EXPR_DEPTH_MAX,
    INT64_MAX,
    INT64_MIN,
    NODE_COUNT_MAX,
    Bin,
    BoolLit,
    BrickAST,
    Call,
    ColEnv,
    ColError,
    EnumLit,
    ErrVal,
    Expr,
    FieldGet,
    ForFold,
    IfExpr,
    IntLit,
    LetExpr,
    OkVal,
    RecordMake,
    StrLit,
    TryExpr,
    TypedBrick,
    TypedNode,
    Unary,
    Var,
    compute_alpha_merkle_hash,
    split_list_type,
    split_map_type,
    split_result_type,
)

BUILTIN_NAMES = frozenset(
    {
        "map_contains",
        "map_get_or",
        "map_put",
        "map_len",
        "map_sum_values",
        "list_len",
        "list_get",
        "list_push",
        "list_push_front",
        "list_tail",
        "list_head_or",
        "list_contains",
        "list_contains_tx",
        "str_len",
        "str_starts_with",
        "str_contains",
        "str_concat",
    }
)


@dataclass
class CheckCtx5:
    env: ColEnv
    ret_ty: str
    scope: dict[str, str]
    node_count: int = 0

    def bump(self) -> None:
        self.node_count += 1
        if self.node_count > NODE_COUNT_MAX:
            raise ColError("type", "T001_NODES", "AST node count limit exceeded")


def valid_type(ty: str, env: ColEnv) -> bool:
    if ty in {"Int", "Bool", "Str"} or ty in env.records or ty in env.enums:
        return True
    lt = split_list_type(ty)
    if lt is not None:
        return valid_type(lt, env)
    mp = split_map_type(ty)
    if mp is not None:
        return mp[0] in {"Int", "Str"} and valid_type(mp[1], env)
    rp = split_result_type(ty)
    if rp is not None:
        return valid_type(rp[0], env) and valid_type(rp[1], env)
    return False


def check_brick_s5(
    ast: BrickAST,
    expected_name: str | None,
    expected_params: tuple[tuple[str, str], ...] | None,
    expected_ret: str | None,
    env: ColEnv,
) -> TypedBrick:
    if expected_name is not None and ast.name != expected_name:
        raise ColError("type", "T020_NAME", f"Expected brick name {expected_name}, got {ast.name}")
    if expected_params is not None:
        if len(ast.params) != len(expected_params):
            raise ColError("type", "T021_SIG", f"Expected {len(expected_params)} params, got {len(ast.params)}")
        for (gn, gt), (en, et) in zip(ast.params, expected_params):
            if gn != en or gt != et:
                raise ColError("type", "T021_SIG", f"Param mismatch: expected {en}: {et}, got {gn}: {gt}")
    if expected_ret is not None and ast.return_ty != expected_ret:
        raise ColError("type", "T021_SIG", f"Return mismatch: expected {expected_ret}, got {ast.return_ty}")
    scope: dict[str, str] = {}
    for pn, pt in ast.params:
        if not valid_type(pt, env):
            raise ColError("type", "T002_TYPE", f"Unknown parameter type {pt}")
        scope[pn] = pt
    if not valid_type(ast.return_ty, env):
        raise ColError("type", "T002_TYPE", f"Unknown return type {ast.return_ty}")
    ctx = CheckCtx5(env, ast.return_ty, scope)
    body = check_expr(ast.body, ctx, ast.return_ty, 0)
    if body.ty != ast.return_ty:
        raise ColError("type", "T008_MISMATCH", f"Brick body returned {body.ty}, expected {ast.return_ty}")
    callee_hashes = {name: sig.merkle_hash for name, sig in env.helper_sigs.items()}
    h = compute_alpha_merkle_hash(ast.params, ast.return_ty, body, callee_hashes)
    return TypedBrick(ast.name, ast.params, ast.return_ty, body, h, ctx.node_count)


def check_expr(expr: Expr, ctx: CheckCtx5, expected_ty: str | None, depth: int) -> TypedNode:
    if depth > EXPR_DEPTH_MAX:
        raise ColError("type", "T003_DEPTH", "Expression depth exceeded")
    ctx.bump()
    if isinstance(expr, IntLit):
        if expr.value < INT64_MIN or expr.value > INT64_MAX:
            raise ColError("type", "T004_INT64", f"Int literal out of Int64 range: {expr.value}")
        return TypedNode("int", "Int", (expr.value,))
    if isinstance(expr, BoolLit):
        return TypedNode("bool", "Bool", (expr.value,))
    if isinstance(expr, StrLit):
        return TypedNode("str", "Str", (expr.value,))
    if isinstance(expr, Var):
        if expr.name not in ctx.scope:
            raise ColError("type", "T005_UNBOUND", f"Unbound variable '{expr.name}'", {"in_scope": sorted(ctx.scope.keys())})
        return TypedNode("var", ctx.scope[expr.name], (expr.name,))
    if isinstance(expr, Unary):
        return check_unary(expr, ctx, depth)
    if isinstance(expr, Bin):
        return check_bin(expr, ctx, depth)
    if isinstance(expr, FieldGet):
        return check_field(expr, ctx, depth)
    if isinstance(expr, EnumLit):
        return check_enum(expr, ctx)
    if isinstance(expr, Call):
        return check_call(expr, ctx, depth)
    if isinstance(expr, RecordMake):
        return check_record(expr, ctx, depth)
    if isinstance(expr, OkVal):
        return check_ok_err(expr, True, ctx, expected_ty, depth)
    if isinstance(expr, ErrVal):
        return check_ok_err(expr, False, ctx, expected_ty, depth)
    if isinstance(expr, TryExpr):
        return check_try(expr, ctx, depth)
    if isinstance(expr, IfExpr):
        return check_if(expr, ctx, expected_ty, depth)
    if isinstance(expr, LetExpr):
        return check_let(expr, ctx, expected_ty, depth)
    assert isinstance(expr, ForFold)
    return check_for(expr, ctx, depth)


def check_unary(expr: Unary, ctx: CheckCtx5, depth: int) -> TypedNode:
    a = check_expr(expr.arg, ctx, None, depth + 1)
    if expr.op == "not":
        if a.ty != "Bool":
            raise ColError("type", "T008_MISMATCH", f"'not' expects Bool, got {a.ty}")
        return TypedNode("unary", "Bool", ("not", a))
    if a.ty != "Int":
        raise ColError("type", "T008_MISMATCH", f"Unary '-' expects Int, got {a.ty}")
    return TypedNode("unary", "Int", ("neg", a))


def check_bin(expr: Bin, ctx: CheckCtx5, depth: int) -> TypedNode:
    l = check_expr(expr.left, ctx, None, depth + 1)
    r = check_expr(expr.right, ctx, None, depth + 1)
    if expr.op in BIN_ARITH_OPS:
        if l.ty != "Int" or r.ty != "Int":
            raise ColError("type", "T008_MISMATCH", f"Op {expr.op} expects Int, got {l.ty} and {r.ty}")
        return TypedNode("bin", "Int", (expr.op, l, r))
    if expr.op in BIN_ORD_OPS:
        if l.ty != "Int" or r.ty != "Int":
            raise ColError("type", "T008_MISMATCH", f"Op {expr.op} expects Int, got {l.ty} and {r.ty}")
        return TypedNode("bin", "Bool", (expr.op, l, r))
    if expr.op in BIN_BOOL_OPS:
        if l.ty != "Bool" or r.ty != "Bool":
            raise ColError("type", "T008_MISMATCH", f"Op {expr.op} expects Bool, got {l.ty} and {r.ty}")
        return TypedNode("bin", "Bool", (expr.op, l, r))
    assert expr.op in BIN_EQ_OPS
    if l.ty != r.ty or (l.ty not in {"Int", "Bool", "Str"} and l.ty not in ctx.env.enums):
        raise ColError("type", "T008_MISMATCH", f"Equality expects matching Int/Bool/Str/Enum, got {l.ty} and {r.ty}")
    return TypedNode("bin", "Bool", (expr.op, l, r))


def check_field(expr: FieldGet, ctx: CheckCtx5, depth: int) -> TypedNode:
    t = check_expr(expr.target, ctx, None, depth + 1)
    if t.ty not in ctx.env.records:
        raise ColError("type", "T010_NOT_REC", f"Cannot access .{expr.field_name} on non-record {t.ty}")
    fmap = dict(ctx.env.records[t.ty].fields)
    if expr.field_name not in fmap:
        raise ColError("type", "T011_FIELD", f"Record {t.ty} has no field .{expr.field_name}", {"fields": sorted(fmap.keys())})
    return TypedNode("field", fmap[expr.field_name], (t, expr.field_name))


def check_enum(expr: EnumLit, ctx: CheckCtx5) -> TypedNode:
    if expr.enum_name not in ctx.env.enums:
        raise ColError("type", "T012_ENUM", f"Unknown enum {expr.enum_name}")
    if expr.variant_name not in ctx.env.enums[expr.enum_name].variants:
        raise ColError("type", "T013_VARIANT", f"Enum {expr.enum_name} has no variant {expr.variant_name}")
    return TypedNode("enum", expr.enum_name, (expr.enum_name, expr.variant_name))


def check_call(expr: Call, ctx: CheckCtx5, depth: int) -> TypedNode:
    args = tuple(check_expr(a, ctx, None, depth + 1) for a in expr.args)
    if expr.fn_name in ctx.env.helper_sigs:
        sig = ctx.env.helper_sigs[expr.fn_name]
        if len(args) != len(sig.params):
            raise ColError("type", "T015_ARITY", f"{sig.name} expects {len(sig.params)} args, got {len(args)}")
        for (pn, pt), an in zip(sig.params, args):
            if an.ty != pt:
                raise ColError("type", "T008_MISMATCH", f"{sig.name}({pn}) expects {pt}, got {an.ty}")
        return TypedNode("call", sig.return_ty, (sig.name, args))
    if expr.fn_name.startswith("map_"):
        return check_map_builtin(expr.fn_name, args)
    if expr.fn_name.startswith("list_"):
        return check_list_builtin(expr.fn_name, args, ctx.env)
    if expr.fn_name.startswith("str_"):
        return check_str_builtin(expr.fn_name, args)
    raise ColError("type", "T014_CALL", f"Unknown function '{expr.fn_name}'", {"available": sorted(BUILTIN_NAMES | set(ctx.env.helper_sigs.keys()))})


def check_map_builtin(fn: str, args: tuple[TypedNode, ...]) -> TypedNode:
    if fn == "map_len" and len(args) == 1:
        mp = split_map_type(args[0].ty)
        if mp is None:
            raise ColError("type", "T008_MISMATCH", f"map_len expects Map<K, V>, got {args[0].ty}")
        return TypedNode("call", "Int", (fn, args))
    if fn == "map_sum_values" and len(args) == 1:
        mp = split_map_type(args[0].ty)
        if mp is None or mp[1] != "Int":
            raise ColError("type", "T008_MISMATCH", f"map_sum_values expects Map<K, Int>, got {args[0].ty}")
        return TypedNode("call", "Int", (fn, args))
    if fn == "map_contains" and len(args) == 2:
        mp = split_map_type(args[0].ty)
        if mp is None or args[1].ty != mp[0]:
            raise ColError("type", "T008_MISMATCH", f"map_contains type mismatch: {args[0].ty}, {args[1].ty}")
        return TypedNode("call", "Bool", (fn, args))
    if fn == "map_get_or" and len(args) == 3:
        mp = split_map_type(args[0].ty)
        if mp is None or args[1].ty != mp[0] or args[2].ty != mp[1]:
            raise ColError("type", "T008_MISMATCH", f"map_get_or mismatch: {args[0].ty}, {args[1].ty}, {args[2].ty}")
        return TypedNode("call", mp[1], (fn, args))
    if fn == "map_put" and len(args) == 3:
        mp = split_map_type(args[0].ty)
        if mp is None or args[1].ty != mp[0] or args[2].ty != mp[1]:
            raise ColError("type", "T008_MISMATCH", f"map_put mismatch: {args[0].ty}, {args[1].ty}, {args[2].ty}")
        return TypedNode("call", args[0].ty, (fn, args))
    raise ColError("type", "T015_ARITY", f"Invalid map builtin call {fn} with {len(args)} args")


def check_list_builtin(fn: str, args: tuple[TypedNode, ...], env: ColEnv) -> TypedNode:
    if fn == "list_len" and len(args) == 1:
        lt = split_list_type(args[0].ty)
        if lt is None:
            raise ColError("type", "T008_MISMATCH", f"list_len expects List<T>, got {args[0].ty}")
        return TypedNode("call", "Int", (fn, args))
    if fn == "list_get" and len(args) == 2:
        lt = split_list_type(args[0].ty)
        if lt is None or args[1].ty != "Int":
            raise ColError("type", "T008_MISMATCH", f"list_get expects (List<T>, Int), got ({args[0].ty}, {args[1].ty})")
        return TypedNode("call", lt, (fn, args))
    if fn in {"list_push", "list_push_front"} and len(args) == 2:
        lt = split_list_type(args[0].ty)
        if lt is None or args[1].ty != lt:
            raise ColError("type", "T008_MISMATCH", f"{fn} expects (List<T>, T), got ({args[0].ty}, {args[1].ty})")
        return TypedNode("call", args[0].ty, (fn, args))
    if fn == "list_tail" and len(args) == 1:
        lt = split_list_type(args[0].ty)
        if lt is None:
            raise ColError("type", "T008_MISMATCH", f"list_tail expects List<T>, got {args[0].ty}")
        return TypedNode("call", args[0].ty, (fn, args))
    if fn == "list_head_or" and len(args) == 2:
        lt = split_list_type(args[0].ty)
        if lt is None or args[1].ty != lt:
            raise ColError("type", "T008_MISMATCH", f"list_head_or expects (List<T>, T), got ({args[0].ty}, {args[1].ty})")
        return TypedNode("call", lt, (fn, args))
    if fn == "list_contains" and len(args) == 2:
        lt = split_list_type(args[0].ty)
        if lt is None or args[1].ty != lt:
            raise ColError("type", "T008_MISMATCH", f"list_contains expects (List<T>, T), got ({args[0].ty}, {args[1].ty})")
        return TypedNode("call", "Bool", (fn, args))
    if fn == "list_contains_tx" and len(args) == 2:
        lt = split_list_type(args[0].ty)
        if lt != "QueueItem" or args[1].ty != "Str" or "QueueItem" not in env.records:
            raise ColError("type", "T008_MISMATCH", f"list_contains_tx expects (List<QueueItem>, Str), got ({args[0].ty}, {args[1].ty})")
        return TypedNode("call", "Bool", (fn, args))
    raise ColError("type", "T015_ARITY", f"Invalid list builtin call {fn} with {len(args)} args")


def check_str_builtin(fn: str, args: tuple[TypedNode, ...]) -> TypedNode:
    if fn == "str_len" and len(args) == 1 and args[0].ty == "Str":
        return TypedNode("call", "Int", (fn, args))
    if fn in {"str_starts_with", "str_contains"} and len(args) == 2 and args[0].ty == "Str" and args[1].ty == "Str":
        return TypedNode("call", "Bool", (fn, args))
    if fn == "str_concat" and len(args) == 2 and args[0].ty == "Str" and args[1].ty == "Str":
        return TypedNode("call", "Str", (fn, args))
    raise ColError("type", "T015_ARITY", f"Invalid str builtin call {fn} with {[a.ty for a in args]}")


def check_record(expr: RecordMake, ctx: CheckCtx5, depth: int) -> TypedNode:
    if expr.type_name not in ctx.env.records:
        raise ColError("type", "T016_REC", f"Unknown record {expr.type_name}")
    rdef = ctx.env.records[expr.type_name]
    gmap = dict(expr.fields)
    exp = [f for f, _ in rdef.fields]
    if set(gmap.keys()) != set(exp):
        raise ColError("type", "T017_FIELDS", f"Record {expr.type_name} field mismatch", {"expected": exp, "got": sorted(gmap.keys())})
    out: list[tuple[str, TypedNode]] = []
    for fn, ft in rdef.fields:
        nd = check_expr(gmap[fn], ctx, ft, depth + 1)
        if nd.ty != ft:
            raise ColError("type", "T008_MISMATCH", f"{expr.type_name}.{fn} expects {ft}, got {nd.ty}")
        out.append((fn, nd))
    return TypedNode("record", expr.type_name, (expr.type_name, tuple(out)))


def check_ok_err(expr: OkVal | ErrVal, is_ok: bool, ctx: CheckCtx5, expected_ty: str | None, depth: int) -> TypedNode:
    rty = expected_ty or ctx.ret_ty
    pair = split_result_type(rty)
    if pair is None:
        raise ColError("type", "T018_RESULT", f"{'Ok' if is_ok else 'Err'} used outside Result type {rty}")
    target = pair[0] if is_ok else pair[1]
    inner = check_expr(expr.inner, ctx, target, depth + 1)
    if inner.ty != target:
        raise ColError("type", "T008_MISMATCH", f"{'Ok' if is_ok else 'Err'} expects {target}, got {inner.ty}")
    return TypedNode("ok" if is_ok else "err", rty, (inner,))


def check_try(expr: TryExpr, ctx: CheckCtx5, depth: int) -> TypedNode:
    inner = check_expr(expr.inner, ctx, None, depth + 1)
    p = split_result_type(inner.ty)
    rp = split_result_type(ctx.ret_ty)
    if p is None or rp is None or p[1] != rp[1]:
        raise ColError("type", "T018_TRY", f"Invalid '?' on {inner.ty} inside {ctx.ret_ty}")
    return TypedNode("try", p[0], (inner,))


def check_if(expr: IfExpr, ctx: CheckCtx5, expected_ty: str | None, depth: int) -> TypedNode:
    c = check_expr(expr.cond, ctx, "Bool", depth + 1)
    if c.ty != "Bool":
        raise ColError("type", "T008_MISMATCH", f"if cond expects Bool, got {c.ty}")
    t = check_expr(expr.then_expr, ctx, expected_ty, depth + 1)
    e = check_expr(expr.else_expr, ctx, expected_ty or t.ty, depth + 1)
    if t.ty != e.ty:
        raise ColError("type", "T019_IF_MISMATCH", f"if branches differ: {t.ty} vs {e.ty}")
    return TypedNode("if", t.ty, (c, t, e))


def check_let(expr: LetExpr, ctx: CheckCtx5, expected_ty: str | None, depth: int) -> TypedNode:
    v = check_expr(expr.val_expr, ctx, None, depth + 1)
    prev = ctx.scope.get(expr.name)
    ctx.scope[expr.name] = v.ty
    b = check_expr(expr.body_expr, ctx, expected_ty, depth + 1)
    if prev is None:
        ctx.scope.pop(expr.name, None)
    else:
        ctx.scope[expr.name] = prev
    return TypedNode("let", b.ty, (expr.name, v, b))


def check_for(expr: ForFold, ctx: CheckCtx5, depth: int) -> TypedNode:
    s = check_expr(expr.start_expr, ctx, "Int", depth + 1)
    e = check_expr(expr.end_expr, ctx, "Int", depth + 1)
    if s.ty != "Int" or e.ty != "Int":
        raise ColError("type", "T022_FOR", f"for bounds must be Int, got {s.ty}..{e.ty}")
    init = check_expr(expr.init_expr, ctx, None, depth + 1)
    saved = dict(ctx.scope)
    ctx.scope[expr.idx_name] = "Int"
    ctx.scope[expr.acc_name] = init.ty
    body = check_expr(expr.body_expr, ctx, init.ty, depth + 1)
    ctx.scope = saved
    if body.ty != init.ty:
        raise ColError("type", "T022_FOR", f"for body type {body.ty} must match init {init.ty}")
    return TypedNode("for", init.ty, (expr.idx_name, s, e, expr.acc_name, init, body))
