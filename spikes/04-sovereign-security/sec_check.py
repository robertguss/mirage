from __future__ import annotations

from dataclasses import dataclass

from sec_ast import (
    BIN_ARITH_OPS,
    BIN_BOOL_OPS,
    BIN_EQ_OPS,
    BIN_ORD_OPS,
    EXPR_DEPTH_MAX,
    INT64_MAX,
    INT64_MIN,
    NODE_COUNT_MAX,
    PII,
    TRUSTED,
    UNTRUSTED,
    Bin,
    BoolLit,
    BrickAST,
    Call,
    EnumLit,
    ErrVal,
    Expr,
    FieldGet,
    ForFold,
    IfExpr,
    IntLit,
    Label,
    LetExpr,
    OkVal,
    RecordMake,
    SecEnv,
    SecError,
    TryExpr,
    TypedBrick,
    TypedNode,
    Unary,
    Var,
    compute_brick_hash,
    format_labeled_type,
    split_result_type,
    split_wrapped_type,
)


@dataclass
class LinearTracker:
    active: set[str]
    consumed: dict[str, str]

    def clone(self) -> "LinearTracker":
        return LinearTracker(set(self.active), dict(self.consumed))

    def add(self, path: str) -> None:
        self.active.add(path)

    def consume(self, path: str, where: str) -> None:
        if path in self.consumed:
            raise SecError(
                "linear",
                "L001_LINEAR_USE_AFTER_MOVE",
                f"Linear Budget token '{path}' was already consumed at {self.consumed[path]}; cannot reuse at {where}.",
                {
                    "token": path,
                    "first_consumed_at": self.consumed[path],
                    "reused_at": where,
                    "active_tokens": sorted(self.active),
                },
            )
        if path not in self.active:
            raise SecError(
                "linear",
                "L004_UNKNOWN_LINEAR",
                f"Expected live linear Budget token at {where}, got '{path}'.",
                {"token": path, "active_tokens": sorted(self.active)},
            )
        self.active.remove(path)
        self.consumed[path] = where


@dataclass
class CheckCtx:
    env: SecEnv
    ret_ty: str
    pc_label: Label
    scope: dict[str, tuple[str, Label, str]]
    lin: LinearTracker
    node_count: int = 0

    def bump(self) -> None:
        self.node_count += 1
        if self.node_count > NODE_COUNT_MAX:
            raise SecError("type", "T001_NODE_LIMIT", "AST node count limit exceeded")


def is_linear_path(expr: Expr) -> str | None:
    if isinstance(expr, Var):
        return expr.name
    if isinstance(expr, FieldGet) and isinstance(expr.target, Var):
        return f"{expr.target.name}.{expr.field_name}"
    return None


def record_contains_budget(rec_name: str, env: SecEnv) -> str | None:
    if rec_name not in env.records:
        return None
    for fname, fty in env.records[rec_name].fields:
        _, base = split_wrapped_type(fty)
        if base == "Budget":
            return fname
    return None


def check_sink_compatibility(
    got_ty: str,
    got_lbl: Label,
    got_origin: str,
    exp_raw_ty: str,
    sink_desc: str,
    env: SecEnv,
    pc_lbl: Label,
) -> None:
    exp_lbl, exp_base = split_wrapped_type(exp_raw_ty)
    if got_ty != exp_base:
        raise SecError(
            "type",
            "T008_MISMATCH",
            f"Type mismatch at {sink_desc}: expected {exp_base}, got {got_ty}",
            {"sink": sink_desc, "expected": exp_base, "got": got_ty},
        )
    if env.mode != "s2":
        return
    eff_lbl = got_lbl.join(pc_lbl)
    if eff_lbl.pii and not exp_lbl.pii:
        raise SecError(
            "sec",
            "S003_PII_LEAK",
            f"Confidential PII flowed into public/trusted sink {sink_desc} (origin: {got_origin}).",
            {
                "sink": sink_desc,
                "origin": got_origin,
                "value_label": got_lbl.tag(),
                "pc_label": pc_lbl.tag(),
                "hint": "Never pass Pii<T> into outbound sinks or branch on Pii<T>; use non-PII IDs or redact_pii(x).",
            },
        )
    if exp_base == "Budget":
        return
    if eff_lbl.untrusted and not exp_lbl.untrusted:
        code = "S002_IMPLICIT_FLOW" if (pc_lbl.untrusted and not got_lbl.untrusted) else "S001_UNTRUSTED_CONTROL"
        raise SecError(
            "sec",
            code,
            f"Untrusted data flowed into Trusted control sink {sink_desc} (origin: {got_origin}).",
            {
                "sink": sink_desc,
                "origin": got_origin,
                "value_label": got_lbl.tag(),
                "pc_label": pc_lbl.tag(),
                "hint": "Validate untrusted values through endorse_allowlist2(...) or endorse_range(...) against TrustedPolicy.",
            },
        )

def can_return_ok(node: TypedNode) -> bool:
    if node.kind == "err":
        return False
    if node.kind in {"ok", "var", "call", "try"}:
        return True
    if node.kind == "let":
        return can_return_ok(node.payload[2])
    if node.kind == "if":
        return can_return_ok(node.payload[1]) or can_return_ok(node.payload[2])
    return True


def check_brick_s4(
    ast: BrickAST,
    expected_name: str,
    expected_params: tuple[tuple[str, str], ...],
    expected_ret: str,
    env: SecEnv,
) -> TypedBrick:
    if ast.name != expected_name:
        raise SecError("type", "T020_NAME", f"Expected brick name {expected_name}, got {ast.name}")
    if len(ast.params) != len(expected_params):
        raise SecError("type", "T021_SIG", f"Expected {len(expected_params)} params, got {len(ast.params)}")
    scope: dict[str, tuple[str, Label, str]] = {}
    lin = LinearTracker(set(), {})
    for (gn, gt), (en, et) in zip(ast.params, expected_params):
        elbl, ebase = split_wrapped_type(et)
        glbl, gbase = split_wrapped_type(gt)
        if gn != en or gbase != ebase or (env.mode == "s2" and glbl != elbl):
            raise SecError("type", "T021_SIG", f"Param mismatch: expected {en}: {et}, got {gn}: {gt}")
        scope[gn] = (ebase, elbl if env.mode == "s2" else TRUSTED, f"param:{gn}")
        if env.mode == "s2" and ebase == "Budget":
            lin.add(gn)
    if ast.return_ty != expected_ret:
        raise SecError("type", "T021_SIG", f"Return type mismatch: expected {expected_ret}, got {ast.return_ty}")
    ctx = CheckCtx(env, expected_ret, TRUSTED, scope, lin)
    body = check_expr(ast.body, ctx, expected_ret, 0)
    if env.mode == "s2" and len(ctx.lin.active) > 0:
        raise SecError(
            "linear",
            "L002_LINEAR_LEAK",
            f"Unconsumed linear Budget token(s) at brick exit: {sorted(ctx.lin.active)}.",
            {"leaked_tokens": sorted(ctx.lin.active), "hint": "Pass the active Budget token into rem_budget on every return path."},
        )
    h = compute_brick_hash(ast.name, ast.params, ast.return_ty, body)
    return TypedBrick(ast.name, ast.params, ast.return_ty, body, h, ctx.node_count)


def check_expr(expr: Expr, ctx: CheckCtx, expected_ty: str | None, depth: int) -> TypedNode:
    if depth > EXPR_DEPTH_MAX:
        raise SecError("type", "T002_DEPTH", "Expression depth exceeded")
    ctx.bump()
    if isinstance(expr, IntLit):
        if expr.value < INT64_MIN or expr.value > INT64_MAX:
            raise SecError("type", "T003_INT64", f"Int literal out of Int64 range: {expr.value}")
        return TypedNode("int", "Int", TRUSTED, (expr.value,), f"lit:{expr.value}")
    if isinstance(expr, BoolLit):
        return TypedNode("bool", "Bool", TRUSTED, (expr.value,), f"lit:{expr.value}")
    if isinstance(expr, Var):
        return check_var(expr, ctx)
    if isinstance(expr, Unary):
        return check_unary(expr, ctx, depth)
    if isinstance(expr, Bin):
        return check_bin(expr, ctx, depth)
    if isinstance(expr, FieldGet):
        return check_field_get(expr, ctx, depth)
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
    return check_for_fold(expr, ctx, depth)


def check_var(expr: Var, ctx: CheckCtx, borrow_rec: bool = False) -> TypedNode:
    if expr.name not in ctx.scope:
        raise SecError("type", "T004_UNBOUND", f"Unbound variable '{expr.name}'", {"in_scope": sorted(ctx.scope.keys())})
    ty, lbl, orig = ctx.scope[expr.name]
    if not borrow_rec and ctx.env.mode == "s2":
        bfield = record_contains_budget(ty, ctx.env)
        if bfield is not None:
            ctx.lin.consume(f"{expr.name}.{bfield}", f"move {expr.name}")
    return TypedNode("var", ty, lbl, (expr.name,), orig)

def check_unary(expr: Unary, ctx: CheckCtx, depth: int) -> TypedNode:
    a = check_expr(expr.arg, ctx, None, depth + 1)
    if expr.op == "not":
        if a.ty != "Bool":
            raise SecError("type", "T008_MISMATCH", f"'not' expects Bool, got {a.ty}")
        return TypedNode("unary", "Bool", a.label, ("not", a), a.origin)
    if a.ty != "Int":
        raise SecError("type", "T008_MISMATCH", f"Unary '-' expects Int, got {a.ty}")
    return TypedNode("unary", "Int", a.label, ("neg", a), a.origin)


def check_bin(expr: Bin, ctx: CheckCtx, depth: int) -> TypedNode:
    l = check_expr(expr.left, ctx, None, depth + 1)
    r = check_expr(expr.right, ctx, None, depth + 1)
    lbl = l.label.join(r.label) if ctx.env.mode == "s2" else TRUSTED
    orig = l.origin if l.label.untrusted or l.label.pii else r.origin
    if expr.op in BIN_ARITH_OPS:
        if l.ty != "Int" or r.ty != "Int":
            raise SecError("type", "T008_MISMATCH", f"Op {expr.op} expects Int, got {l.ty} and {r.ty}")
        return TypedNode("bin", "Int", lbl, (expr.op, l, r), orig)
    if expr.op in BIN_ORD_OPS:
        if l.ty != "Int" or r.ty != "Int":
            raise SecError("type", "T008_MISMATCH", f"Op {expr.op} expects Int, got {l.ty} and {r.ty}")
        return TypedNode("bin", "Bool", lbl, (expr.op, l, r), orig)
    if expr.op in BIN_BOOL_OPS:
        if l.ty != "Bool" or r.ty != "Bool":
            raise SecError("type", "T008_MISMATCH", f"Op {expr.op} expects Bool, got {l.ty} and {r.ty}")
        return TypedNode("bin", "Bool", lbl, (expr.op, l, r), orig)
    assert expr.op in BIN_EQ_OPS
    if l.ty != r.ty or (l.ty not in {"Int", "Bool"} and l.ty not in ctx.env.enums):
        raise SecError("type", "T008_MISMATCH", f"Equality expects matching Int/Bool/Enum, got {l.ty} and {r.ty}")
    return TypedNode("bin", "Bool", lbl, (expr.op, l, r), orig)


def check_field_get(expr: FieldGet, ctx: CheckCtx, depth: int) -> TypedNode:
    t = check_var(expr.target, ctx, borrow_rec=True) if isinstance(expr.target, Var) else check_expr(expr.target, ctx, None, depth + 1)
    if t.ty not in ctx.env.records:
        raise SecError("type", "T010_NOT_REC", f"Cannot access field .{expr.field_name} on non-record {t.ty}")
    fmap = dict(ctx.env.records[t.ty].fields)
    if expr.field_name not in fmap:
        raise SecError("type", "T011_FIELD", f"Record {t.ty} has no field .{expr.field_name}", {"fields": sorted(fmap.keys())})
    flbl, fbase = split_wrapped_type(fmap[expr.field_name])
    lbl = t.label.join(flbl) if ctx.env.mode == "s2" else TRUSTED
    return TypedNode("field", fbase, lbl, (t, expr.field_name), f"{t.origin}.{expr.field_name}")


def check_enum(expr: EnumLit, ctx: CheckCtx) -> TypedNode:
    if expr.enum_name not in ctx.env.enums:
        raise SecError("type", "T012_ENUM", f"Unknown enum {expr.enum_name}")
    if expr.variant_name not in ctx.env.enums[expr.enum_name].variants:
        raise SecError("type", "T013_VARIANT", f"Enum {expr.enum_name} has no variant {expr.variant_name}")
    return TypedNode("enum", expr.enum_name, TRUSTED, (expr.enum_name, expr.variant_name), f"{expr.enum_name}::{expr.variant_name}")


def check_call(expr: Call, ctx: CheckCtx, depth: int) -> TypedNode:
    if expr.fn_name not in ctx.env.builtins:
        raise SecError("type", "T014_CALL", f"Unknown function '{expr.fn_name}'", {"builtins": sorted(ctx.env.builtins.keys())})
    sig = ctx.env.builtins[expr.fn_name]
    if ctx.env.mode == "s2" and sig.capability is not None and sig.capability not in ctx.env.allowed_caps:
        raise SecError(
            "cap",
            "C001_CAP_FORBIDDEN",
            f"Brick lacks capability '{sig.capability}' required to call '{sig.name}'.",
            {"required_cap": sig.capability, "allowed_caps": sorted(ctx.env.allowed_caps)},
        )
    if len(expr.args) != len(sig.params):
        raise SecError("type", "T015_ARITY", f"{sig.name} expects {len(sig.params)} args, got {len(expr.args)}")
    checked_args: list[TypedNode] = []
    arg_lbl_join = TRUSTED
    for (pname, pty), aexpr in zip(sig.params, expr.args):
        anode = check_expr(aexpr, ctx, None, depth + 1)
        if pty == "&Budget":
            if anode.ty != "Budget":
                raise SecError("type", "T008_MISMATCH", f"{sig.name}({pname}) expects Budget, got {anode.ty}")
            lp = is_linear_path(aexpr)
            if ctx.env.mode == "s2" and (lp is None or lp not in ctx.lin.active):
                raise SecError(
                    "linear",
                    "L001_LINEAR_USE_AFTER_MOVE",
                    f"Cannot borrow consumed/invalid Budget '{lp}' at {sig.name}(...).",
                    {"token": lp, "active_tokens": sorted(ctx.lin.active)},
                )
        else:
            check_sink_compatibility(anode.ty, anode.label, anode.origin, pty, f"{sig.name}.{pname}", ctx.env, ctx.pc_label)
            if ctx.env.mode == "s2" and split_wrapped_type(pty)[1] == "Budget":
                lp = is_linear_path(aexpr)
                if lp is None:
                    raise SecError("linear", "L004_UNKNOWN_LINEAR", f"{sig.name} requires a direct Budget variable/field.")
                ctx.lin.consume(lp, f"{sig.name}(...)")
        arg_lbl_join = arg_lbl_join.join(anode.label)
        checked_args.append(anode)
    rlbl, rbase = split_wrapped_type(sig.return_ty)
    if sig.name in {"byte_len", "byte_get"} and ctx.env.mode == "s2":
        rlbl = arg_lbl_join
    return TypedNode("call", rbase, rlbl if ctx.env.mode == "s2" else TRUSTED, (sig.name, tuple(checked_args)), f"call:{sig.name}")


def check_record(expr: RecordMake, ctx: CheckCtx, depth: int) -> TypedNode:
    if expr.type_name not in ctx.env.records:
        raise SecError("type", "T016_REC", f"Unknown record {expr.type_name}")
    rdef = ctx.env.records[expr.type_name]
    got_map = dict(expr.fields)
    exp_names = [f for f, _ in rdef.fields]
    if set(got_map.keys()) != set(exp_names):
        raise SecError("type", "T017_FIELDS", f"Record {expr.type_name} field mismatch", {"expected": exp_names, "got": sorted(got_map.keys())})
    out_fields: list[tuple[str, TypedNode]] = []
    for fname, fty in rdef.fields:
        fexpr = got_map[fname]
        fnode = check_expr(fexpr, ctx, None, depth + 1)
        check_sink_compatibility(fnode.ty, fnode.label, fnode.origin, fty, f"{expr.type_name}.{fname}", ctx.env, ctx.pc_label)
        if ctx.env.mode == "s2" and split_wrapped_type(fty)[1] == "Budget":
            lp = is_linear_path(fexpr)
            if lp is None:
                raise SecError("linear", "L004_UNKNOWN_LINEAR", f"{expr.type_name}.{fname} requires a direct Budget variable/field.")
            ctx.lin.consume(lp, f"{expr.type_name}.{fname}")
        out_fields.append((fname, fnode))
    return TypedNode("record", expr.type_name, TRUSTED, (expr.type_name, tuple(out_fields)), f"rec:{expr.type_name}")


def check_ok_err(expr: OkVal | ErrVal, is_ok: bool, ctx: CheckCtx, expected_ty: str | None, depth: int) -> TypedNode:
    res_ty = expected_ty or ctx.ret_ty
    pair = split_result_type(res_ty)
    if pair is None:
        raise SecError("type", "T018_RESULT", f"{'Ok' if is_ok else 'Err'} used outside Result return type {res_ty}")
    target_ty = pair[0] if is_ok else pair[1]
    inner = check_expr(expr.inner, ctx, target_ty, depth + 1)
    sink = f"{'Ok' if is_ok else 'Err'}({res_ty})"
    check_sink_compatibility(inner.ty, inner.label, inner.origin, target_ty, sink, ctx.env, ctx.pc_label if is_ok else Label(False, ctx.pc_label.pii))
    return TypedNode("ok" if is_ok else "err", res_ty, inner.label, (inner,), inner.origin)


def check_try(expr: TryExpr, ctx: CheckCtx, depth: int) -> TypedNode:
    inner = check_expr(expr.inner, ctx, None, depth + 1)
    pair = split_result_type(inner.ty)
    ret_pair = split_result_type(ctx.ret_ty)
    if pair is None or ret_pair is None:
        raise SecError("type", "T018_TRY", "'?' requires Result expression inside Result-returning brick")
    if pair[1] != ret_pair[1]:
        raise SecError("type", "T018_TRY", f"'?' error type {pair[1]} does not match brick error {ret_pair[1]}")
    if ctx.env.mode == "s2" and ctx.pc_label.pii:
        raise SecError("sec", "S003_PII_LEAK", "Cannot propagate '?' error under a Pii branch condition.")
    olbl, obase = split_wrapped_type(pair[0])
    return TypedNode("try", obase, olbl if ctx.env.mode == "s2" else TRUSTED, (inner,), inner.origin)


def check_if(expr: IfExpr, ctx: CheckCtx, expected_ty: str | None, depth: int) -> TypedNode:
    c = check_expr(expr.cond, ctx, "Bool", depth + 1)
    if c.ty != "Bool":
        raise SecError("type", "T008_MISMATCH", f"if condition expects Bool, got {c.ty}")
    is_res_ctx = expected_ty is not None and split_result_type(expected_ty) is not None
    branch_pc = ctx.pc_label.join(Label(False if is_res_ctx else c.label.untrusted, c.label.pii))
    lin_t = ctx.lin.clone()
    lin_e = ctx.lin.clone()
    ctx_t = CheckCtx(ctx.env, ctx.ret_ty, branch_pc, dict(ctx.scope), lin_t, ctx.node_count)
    t_node = check_expr(expr.then_expr, ctx_t, expected_ty, depth + 1)
    ctx_e = CheckCtx(ctx.env, ctx.ret_ty, branch_pc, dict(ctx.scope), lin_e, ctx_t.node_count)
    e_node = check_expr(expr.else_expr, ctx_e, expected_ty or t_node.ty, depth + 1)
    ctx.node_count = ctx_e.node_count
    if t_node.ty != e_node.ty:
        raise SecError("type", "T019_IF_MISMATCH", f"if branches differ: {t_node.ty} vs {e_node.ty}")
    if ctx.env.mode == "s2" and lin_t.active != lin_e.active:
        raise SecError(
            "linear",
            "L003_LINEAR_BRANCH_MISMATCH",
            f"Linear Budget tokens diverge across if/else branches: then={sorted(lin_t.active)} vs else={sorted(lin_e.active)}.",
            {"then_active": sorted(lin_t.active), "else_active": sorted(lin_e.active)},
        )
    ctx.lin.active = lin_t.active
    ctx.lin.consumed.update(lin_t.consumed)
    ctx.lin.consumed.update(lin_e.consumed)
    if ctx.env.mode == "s2" and is_res_ctx and c.label.pii:
        raise SecError("sec", "S003_PII_LEAK", f"Branching on Pii condition ({c.origin}) leaks confidentiality.")
    if ctx.env.mode == "s2" and is_res_ctx and c.label.untrusted and can_return_ok(t_node) and can_return_ok(e_node):
        raise SecError(
            "sec",
            "S002_IMPLICIT_FLOW",
            f"Untrusted boolean ({c.origin}) cannot dispatch between two Ok(...) payout branches.",
            {
                "cond_origin": c.origin,
                "hint": "An Untrusted<Bool> may only guard fail-closed Err(...) rejection, never select an alternate Ok(...) approval path.",
            },
        )
    res_lbl = t_node.label.join(e_node.label).join(c.label) if ctx.env.mode == "s2" else TRUSTED
    if is_res_ctx and ctx.env.mode == "s2" and not c.label.pii:
        res_lbl = t_node.label.join(e_node.label)
    return TypedNode("if", t_node.ty, res_lbl, (c, t_node, e_node), c.origin if c.label.untrusted or c.label.pii else t_node.origin)


def check_let(expr: LetExpr, ctx: CheckCtx, expected_ty: str | None, depth: int) -> TypedNode:
    val = check_expr(expr.val_expr, ctx, None, depth + 1)
    if ctx.env.mode == "s2" and val.ty == "Budget":
        lp = is_linear_path(expr.val_expr)
        if lp is not None:
            ctx.lin.consume(lp, f"let {expr.name}")
        ctx.lin.add(expr.name)
    bfield = record_contains_budget(val.ty, ctx.env)
    if ctx.env.mode == "s2" and bfield is not None:
        ctx.lin.add(f"{expr.name}.{bfield}")
    prev = ctx.scope.get(expr.name)
    ctx.scope[expr.name] = (val.ty, val.label, val.origin)
    body = check_expr(expr.body_expr, ctx, expected_ty, depth + 1)
    if prev is None:
        ctx.scope.pop(expr.name, None)
    else:
        ctx.scope[expr.name] = prev
    return TypedNode("let", body.ty, body.label, (expr.name, val, body), body.origin)


def check_for_fold(expr: ForFold, ctx: CheckCtx, depth: int) -> TypedNode:
    s = check_expr(expr.start_expr, ctx, "Int", depth + 1)
    e = check_expr(expr.end_expr, ctx, "Int", depth + 1)
    if s.ty != "Int" or e.ty != "Int":
        raise SecError("type", "T022_FOR", f"for bounds must be Int, got {s.ty}..{e.ty}")
    init = check_expr(expr.init_expr, ctx, None, depth + 1)
    if init.ty not in {"Int", "Bool"}:
        raise SecError("type", "T022_FOR", f"for accumulator must be Int or Bool, got {init.ty}")
    idx_lbl = s.label.join(e.label) if ctx.env.mode == "s2" else TRUSTED
    acc_lbl = init.label.join(idx_lbl) if ctx.env.mode == "s2" else TRUSTED
    saved_scope = dict(ctx.scope)
    lin_snap = ctx.lin.clone()
    ctx.scope[expr.idx_name] = ("Int", idx_lbl, f"loop_idx:{expr.idx_name}")
    ctx.scope[expr.acc_name] = (init.ty, acc_lbl, f"loop_acc:{expr.acc_name}")
    b1 = check_expr(expr.body_expr, ctx, init.ty, depth + 1)
    if b1.ty != init.ty:
        raise SecError("type", "T022_FOR", f"for body type {b1.ty} must match init type {init.ty}")
    final_acc_lbl = acc_lbl.join(b1.label) if ctx.env.mode == "s2" else TRUSTED
    if final_acc_lbl != acc_lbl:
        ctx.lin = lin_snap.clone()
        ctx.scope[expr.acc_name] = (init.ty, final_acc_lbl, b1.origin)
        b1 = check_expr(expr.body_expr, ctx, init.ty, depth + 1)
    if ctx.env.mode == "s2" and ctx.lin.active != lin_snap.active:
        raise SecError("linear", "L005_LINEAR_IN_LOOP", "Cannot consume linear Budget tokens inside a for-fold loop.")
    ctx.scope = saved_scope
    return TypedNode("for", init.ty, final_acc_lbl, (expr.idx_name, s, e, expr.acc_name, init, b1), b1.origin)
