from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

INT64_MIN = -(1 << 63)
INT64_MAX = (1 << 63) - 1
EXPR_DEPTH_MAX = 128
NODE_COUNT_MAX = 2048

BIN_ARITH_OPS = frozenset({"add", "sub", "mul", "div", "mod"})
BIN_ORD_OPS = frozenset({"lt", "le", "gt", "ge"})
BIN_EQ_OPS = frozenset({"eq", "ne"})
BIN_BOOL_OPS = frozenset({"and", "or"})
BIN_ALL_OPS = BIN_ARITH_OPS | BIN_ORD_OPS | BIN_EQ_OPS | BIN_BOOL_OPS
UNARY_ALL_OPS = frozenset({"not", "neg"})


class SpikeError(Exception):
    def __init__(self, phase: str, code: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        assert phase in {"parse", "type", "eval", "z3"}
        assert len(code) > 0
        self.phase = phase
        self.code = code
        self.message = message
        self.detail = detail or {}


@dataclass(frozen=True)
class RecordDef:
    name: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class EnumDef:
    name: str
    variants: tuple[str, ...]


@dataclass(frozen=True)
class TypeEnv:
    records: dict[str, RecordDef]
    enums: dict[str, EnumDef]


class Expr:
    pass


@dataclass(frozen=True)
class IntLit(Expr):
    value: int
    declared_ty: str | None = None


@dataclass(frozen=True)
class BoolLit(Expr):
    value: bool
    declared_ty: str | None = None


@dataclass(frozen=True)
class Var(Expr):
    name: str
    declared_ty: str | None = None


@dataclass(frozen=True)
class Unary(Expr):
    op: str
    arg: Expr
    declared_ty: str | None = None


@dataclass(frozen=True)
class Bin(Expr):
    op: str
    left: Expr
    right: Expr
    declared_ty: str | None = None


@dataclass(frozen=True)
class ByteLen(Expr):
    buf: Expr
    declared_ty: str | None = None


@dataclass(frozen=True)
class ByteGet(Expr):
    buf: Expr
    idx: Expr
    declared_ty: str | None = None


@dataclass(frozen=True)
class RecordMake(Expr):
    type_name: str
    fields: tuple[tuple[str, Expr], ...]
    declared_ty: str | None = None


@dataclass(frozen=True)
class FieldGet(Expr):
    target: Expr
    field_name: str
    declared_ty: str | None = None


@dataclass(frozen=True)
class EnumLit(Expr):
    enum_name: str
    variant_name: str
    declared_ty: str | None = None


@dataclass(frozen=True)
class OkVal(Expr):
    inner: Expr
    declared_ty: str | None = None


@dataclass(frozen=True)
class ErrVal(Expr):
    inner: Expr
    declared_ty: str | None = None


@dataclass(frozen=True)
class IfExpr(Expr):
    cond: Expr
    then_expr: Expr
    else_expr: Expr
    declared_ty: str | None = None


@dataclass(frozen=True)
class LetExpr(Expr):
    name: str
    binding_ty: str | None
    value: Expr
    body: Expr


@dataclass(frozen=True)
class BrickAST:
    name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    body: Expr


@dataclass(frozen=True)
class TypedNode:
    kind: str
    ty: str
    payload: tuple


@dataclass(frozen=True)
class TypedBrick:
    name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    body: TypedNode
    node_count: int
    merkle_hash: str


def split_result_type(ty: str) -> tuple[str, str] | None:
    assert isinstance(ty, str)
    if not (ty.startswith("Result<") and ty.endswith(">")):
        return None
    inner = ty[7:-1]
    depth = 0
    split_pos = -1
    for i, ch in enumerate(inner):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "," and depth == 0:
            split_pos = i
            break
    if split_pos < 0:
        return None
    ok_ty = inner[:split_pos].strip()
    err_ty = inner[split_pos + 1 :].strip()
    assert len(ok_ty) > 0 and len(err_ty) > 0
    return (ok_ty, err_ty)


def validate_type(ty: str, tenv: TypeEnv) -> str:
    assert isinstance(ty, str)
    clean = ty.strip()
    if clean in {"Int", "Bool", "Bytes"}:
        return clean
    if clean in tenv.records or clean in tenv.enums:
        return clean
    pair = split_result_type(clean)
    if pair is not None:
        ok_ty = validate_type(pair[0], tenv)
        err_ty = validate_type(pair[1], tenv)
        return f"Result<{ok_ty}, {err_ty}>"
    raise SpikeError("type", "T001_UNKNOWN_TYPE", f"Unknown type: {ty}")


def normalize_type(ty: str | None, tenv: TypeEnv) -> str | None:
    if ty is None:
        return None
    return validate_type(ty, tenv)


def require_explicit_ty(explicit_mode: bool, declared: str | None, ctx: str) -> None:
    if explicit_mode and declared is None:
        raise SpikeError("type", "T002_MISSING_EXPLICIT_TYPE", f"E1 requires explicit type on {ctx}")
    if (not explicit_mode) and declared is not None:
        raise SpikeError("type", "T003_UNEXPECTED_TYPE", f"E2 forbids internal type annotation on {ctx}")


def check_brick(ast: BrickAST, tenv: TypeEnv, explicit_mode: bool) -> TypedBrick:
    assert isinstance(ast, BrickAST)
    assert isinstance(explicit_mode, bool)
    scope: dict[str, str] = {}
    norm_params: list[tuple[str, str]] = []
    for pname, pty in ast.params:
        if pname in scope:
            raise SpikeError("type", "T004_DUP_PARAM", f"Duplicate parameter: {pname}")
        clean_ty = validate_type(pty, tenv)
        scope[pname] = clean_ty
        norm_params.append((pname, clean_ty))
    ret_ty = validate_type(ast.return_ty, tenv)
    counter = [0]
    expected_top = None if explicit_mode else ret_ty
    default_res = None if explicit_mode else (ret_ty if split_result_type(ret_ty) is not None else None)
    typed_body = check_expr(ast.body, scope, tenv, explicit_mode, expected_top, default_res, 0, counter)
    if typed_body.ty != ret_ty:
        raise SpikeError(
            "type",
            "T005_RETURN_MISMATCH",
            f"Brick return type mismatch: expected {ret_ty}, got {typed_body.ty}",
            {"expected": ret_ty, "got": typed_body.ty},
        )
    assert counter[0] > 0
    assert counter[0] <= NODE_COUNT_MAX
    mhash = compute_merkle_hash(ast.name, tuple(norm_params), ret_ty, typed_body)
    return TypedBrick(ast.name, tuple(norm_params), ret_ty, typed_body, counter[0], mhash)


def check_expr(
    expr: Expr,
    scope: dict[str, str],
    tenv: TypeEnv,
    explicit_mode: bool,
    expected_ty: str | None,
    default_res: str | None,
    depth: int,
    counter: list[int],
) -> TypedNode:
    if depth > EXPR_DEPTH_MAX:
        raise SpikeError("type", "T006_DEPTH_EXCEEDED", f"Expression depth exceeds {EXPR_DEPTH_MAX}")
    counter[0] += 1
    if counter[0] > NODE_COUNT_MAX:
        raise SpikeError("type", "T007_NODE_LIMIT", f"Node count exceeds {NODE_COUNT_MAX}")
    if isinstance(expr, IntLit):
        if expr.value < INT64_MIN or expr.value > INT64_MAX:
            raise SpikeError("type", "T008_INT_RANGE", f"Integer literal out of Int64 range: {expr.value}")
        return TypedNode("int", "Int", (expr.value,))
    if isinstance(expr, BoolLit):
        return TypedNode("bool", "Bool", (expr.value,))
    if isinstance(expr, Var):
        if expr.name not in scope:
            raise SpikeError("type", "T009_UNBOUND_VAR", f"Unbound variable: {expr.name}", {"in_scope": sorted(scope.keys())})
        return TypedNode("var", scope[expr.name], (expr.name,))
    if isinstance(expr, Unary):
        return check_unary(expr, scope, tenv, explicit_mode, default_res, depth, counter)
    if isinstance(expr, Bin):
        return check_bin(expr, scope, tenv, explicit_mode, default_res, depth, counter)
    if isinstance(expr, ByteLen):
        arg = check_expr(expr.buf, scope, tenv, explicit_mode, "Bytes", default_res, depth + 1, counter)
        if arg.ty != "Bytes":
            raise SpikeError("type", "T010_TYPE_MISMATCH", f"byte_len expects Bytes, got {arg.ty}")
        return TypedNode("byte_len", "Int", (arg,))
    if isinstance(expr, ByteGet):
        return check_byte_get(expr, scope, tenv, explicit_mode, default_res, depth, counter)
    if isinstance(expr, RecordMake):
        return check_record_make(expr, scope, tenv, explicit_mode, default_res, depth, counter)
    if isinstance(expr, FieldGet):
        return check_field_get(expr, scope, tenv, explicit_mode, default_res, depth, counter)
    if isinstance(expr, EnumLit):
        return check_enum_lit(expr, tenv)
    if isinstance(expr, (OkVal, ErrVal)):
        return check_result_ctor(expr, scope, tenv, explicit_mode, expected_ty, default_res, depth, counter)
    if isinstance(expr, IfExpr):
        return check_if(expr, scope, tenv, explicit_mode, expected_ty, default_res, depth, counter)
    if isinstance(expr, LetExpr):
        return check_let(expr, scope, tenv, explicit_mode, expected_ty, default_res, depth, counter)
    raise SpikeError("type", "T099_UNKNOWN_NODE", f"Unsupported expression: {expr}")


def check_unary(
    expr: Unary, scope: dict[str, str], tenv: TypeEnv, explicit_mode: bool, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    assert expr.op in UNARY_ALL_OPS
    want = "Bool" if expr.op == "not" else "Int"
    arg = check_expr(expr.arg, scope, tenv, explicit_mode, None if explicit_mode else want, default_res, depth + 1, counter)
    if arg.ty != want:
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"Unary {expr.op} expects {want}, got {arg.ty}")
    return TypedNode("unary", want, (expr.op, arg))


def check_bin(
    expr: Bin, scope: dict[str, str], tenv: TypeEnv, explicit_mode: bool, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    assert expr.op in BIN_ALL_OPS
    left = check_expr(expr.left, scope, tenv, explicit_mode, None, default_res, depth + 1, counter)
    right = check_expr(expr.right, scope, tenv, explicit_mode, None, default_res, depth + 1, counter)
    if expr.op in BIN_ARITH_OPS:
        if left.ty != "Int" or right.ty != "Int":
            raise SpikeError("type", "T010_TYPE_MISMATCH", f"{expr.op} expects (Int, Int), got ({left.ty}, {right.ty})")
        return TypedNode("bin", "Int", (expr.op, left, right))
    if expr.op in BIN_ORD_OPS:
        if left.ty != "Int" or right.ty != "Int":
            raise SpikeError("type", "T010_TYPE_MISMATCH", f"{expr.op} expects (Int, Int), got ({left.ty}, {right.ty})")
        return TypedNode("bin", "Bool", (expr.op, left, right))
    if expr.op in BIN_BOOL_OPS:
        if left.ty != "Bool" or right.ty != "Bool":
            raise SpikeError("type", "T010_TYPE_MISMATCH", f"{expr.op} expects (Bool, Bool), got ({left.ty}, {right.ty})")
        return TypedNode("bin", "Bool", (expr.op, left, right))
    if left.ty != right.ty or (left.ty not in {"Int", "Bool"} and left.ty not in tenv.enums):
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"{expr.op} requires matching Int/Bool/Enum, got ({left.ty}, {right.ty})")
    return TypedNode("bin", "Bool", (expr.op, left, right))


def check_byte_get(
    expr: ByteGet, scope: dict[str, str], tenv: TypeEnv, explicit_mode: bool, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    buf = check_expr(expr.buf, scope, tenv, explicit_mode, None if explicit_mode else "Bytes", default_res, depth + 1, counter)
    idx = check_expr(expr.idx, scope, tenv, explicit_mode, None if explicit_mode else "Int", default_res, depth + 1, counter)
    if buf.ty != "Bytes" or idx.ty != "Int":
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"byte_get expects (Bytes, Int), got ({buf.ty}, {idx.ty})")
    return TypedNode("byte_get", "Int", (buf, idx))


def check_record_make(
    expr: RecordMake, scope: dict[str, str], tenv: TypeEnv, explicit_mode: bool, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    if expr.type_name not in tenv.records:
        raise SpikeError("type", "T011_UNKNOWN_RECORD", f"Unknown record: {expr.type_name}")
    rdef = tenv.records[expr.type_name]
    provided: dict[str, Expr] = {}
    for fname, fexpr in expr.fields:
        if fname in provided:
            raise SpikeError("type", "T012_DUP_FIELD", f"Duplicate field {fname} in {expr.type_name}")
        provided[fname] = fexpr
    expected_names = [f for f, _ in rdef.fields]
    if set(provided.keys()) != set(expected_names):
        raise SpikeError(
            "type",
            "T013_FIELD_SET",
            f"Record {expr.type_name} field mismatch: expected {expected_names}, got {sorted(provided.keys())}",
        )
    typed_fields: list[tuple[str, TypedNode]] = []
    for fname, fty in rdef.fields:
        fnode = check_expr(provided[fname], scope, tenv, explicit_mode, None if explicit_mode else fty, default_res, depth + 1, counter)
        if fnode.ty != fty:
            raise SpikeError("type", "T010_TYPE_MISMATCH", f"Field {expr.type_name}.{fname} expects {fty}, got {fnode.ty}")
        typed_fields.append((fname, fnode))
    return TypedNode("record", expr.type_name, (expr.type_name, tuple(typed_fields)))


def check_field_get(
    expr: FieldGet, scope: dict[str, str], tenv: TypeEnv, explicit_mode: bool, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    target = check_expr(expr.target, scope, tenv, explicit_mode, None, default_res, depth + 1, counter)
    if target.ty not in tenv.records:
        raise SpikeError("type", "T014_NOT_RECORD", f"Field access .{expr.field_name} on non-record {target.ty}")
    rdef = tenv.records[target.ty]
    for fname, fty in rdef.fields:
        if fname == expr.field_name:
            return TypedNode("field", fty, (target, fname))
    raise SpikeError(
        "type",
        "T015_UNKNOWN_FIELD",
        f"Record {target.ty} has no field {expr.field_name}",
        {"available_fields": [f for f, _ in rdef.fields]},
    )


def check_enum_lit(expr: EnumLit, tenv: TypeEnv) -> TypedNode:
    if expr.enum_name not in tenv.enums:
        raise SpikeError("type", "T016_UNKNOWN_ENUM", f"Unknown enum: {expr.enum_name}")
    edef = tenv.enums[expr.enum_name]
    if expr.variant_name not in edef.variants:
        raise SpikeError(
            "type",
            "T017_UNKNOWN_VARIANT",
            f"Enum {expr.enum_name} has no variant {expr.variant_name}",
            {"variants": list(edef.variants)},
        )
    return TypedNode("enum", expr.enum_name, (expr.enum_name, expr.variant_name))


def check_result_ctor(
    expr: OkVal | ErrVal,
    scope: dict[str, str],
    tenv: TypeEnv,
    explicit_mode: bool,
    expected_ty: str | None,
    default_res: str | None,
    depth: int,
    counter: list[int],
) -> TypedNode:
    is_ok = isinstance(expr, OkVal)
    label = "ok" if is_ok else "err"
    require_explicit_ty(explicit_mode, expr.declared_ty, label)
    res_ty = normalize_type(expr.declared_ty, tenv) if explicit_mode else (expected_ty or default_res)
    if res_ty is None:
        raise SpikeError("type", "T018_UNINFERRED_RESULT", f"Cannot infer Result type for {label}")
    pair = split_result_type(res_ty)
    if pair is None:
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"{label} requires Result type, got {res_ty}")
    inner_want = pair[0] if is_ok else pair[1]
    inner = check_expr(expr.inner, scope, tenv, explicit_mode, None if explicit_mode else inner_want, default_res, depth + 1, counter)
    if inner.ty != inner_want:
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"{label} payload expects {inner_want}, got {inner.ty}")
    return TypedNode(label, res_ty, (inner,))


def check_if(
    expr: IfExpr,
    scope: dict[str, str],
    tenv: TypeEnv,
    explicit_mode: bool,
    expected_ty: str | None,
    default_res: str | None,
    depth: int,
    counter: list[int],
) -> TypedNode:
    require_explicit_ty(explicit_mode, expr.declared_ty, "if")
    want = normalize_type(expr.declared_ty, tenv) if explicit_mode else expected_ty
    cond = check_expr(expr.cond, scope, tenv, explicit_mode, None if explicit_mode else "Bool", default_res, depth + 1, counter)
    if cond.ty != "Bool":
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"if condition expects Bool, got {cond.ty}")
    branch_want = None if explicit_mode else want
    then_n = check_expr(expr.then_expr, scope, tenv, explicit_mode, branch_want, default_res, depth + 1, counter)
    else_want = None if explicit_mode else (want or then_n.ty)
    else_n = check_expr(expr.else_expr, scope, tenv, explicit_mode, else_want, default_res, depth + 1, counter)
    if then_n.ty != else_n.ty:
        raise SpikeError("type", "T019_IF_BRANCH_MISMATCH", f"if branches differ: then={then_n.ty}, else={else_n.ty}")
    if want is not None and then_n.ty != want:
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"if declared/expected {want}, got {then_n.ty}")
    return TypedNode("if", then_n.ty, (cond, then_n, else_n))


def check_let(
    expr: LetExpr,
    scope: dict[str, str],
    tenv: TypeEnv,
    explicit_mode: bool,
    expected_ty: str | None,
    default_res: str | None,
    depth: int,
    counter: list[int],
) -> TypedNode:
    require_explicit_ty(explicit_mode, expr.binding_ty, f"binding '{expr.name}'")
    ann = normalize_type(expr.binding_ty, tenv)
    val_node = check_expr(expr.value, scope, tenv, explicit_mode, None if explicit_mode else ann, default_res, depth + 1, counter)
    if ann is not None and val_node.ty != ann:
        raise SpikeError("type", "T010_TYPE_MISMATCH", f"Binding {expr.name} declared {ann}, got {val_node.ty}")
    inner_scope = dict(scope)
    inner_scope[expr.name] = val_node.ty
    body_node = check_expr(expr.body, inner_scope, tenv, explicit_mode, None if explicit_mode else expected_ty, default_res, depth + 1, counter)
    return TypedNode("let", body_node.ty, (expr.name, val_node.ty, val_node, body_node))


def serialize_typed_node(node: TypedNode) -> dict:
    k = node.kind
    p = node.payload
    if k in {"int", "bool", "var"}:
        return {"k": k, "t": node.ty, "v": p[0]}
    if k == "unary":
        return {"k": k, "t": node.ty, "op": p[0], "a": serialize_typed_node(p[1])}
    if k == "bin":
        return {"k": k, "t": node.ty, "op": p[0], "a": serialize_typed_node(p[1]), "b": serialize_typed_node(p[2])}
    if k == "byte_len":
        return {"k": k, "t": node.ty, "buf": serialize_typed_node(p[0])}
    if k == "byte_get":
        return {"k": k, "t": node.ty, "buf": serialize_typed_node(p[0]), "idx": serialize_typed_node(p[1])}
    if k == "record":
        return {"k": k, "t": node.ty, "fields": [[f, serialize_typed_node(n)] for f, n in p[1]]}
    if k == "field":
        return {"k": k, "t": node.ty, "target": serialize_typed_node(p[0]), "f": p[1]}
    if k == "enum":
        return {"k": k, "t": node.ty, "v": p[1]}
    if k in {"ok", "err"}:
        return {"k": k, "t": node.ty, "v": serialize_typed_node(p[0])}
    if k == "if":
        return {"k": k, "t": node.ty, "c": serialize_typed_node(p[0]), "a": serialize_typed_node(p[1]), "b": serialize_typed_node(p[2])}
    assert k == "let"
    return {"k": k, "t": node.ty, "n": p[0], "bt": p[1], "v": serialize_typed_node(p[2]), "in": serialize_typed_node(p[3])}


def compute_merkle_hash(name: str, params: tuple[tuple[str, str], ...], ret_ty: str, body: TypedNode) -> str:
    obj = {"brick": name, "params": [list(p) for p in params], "returns": ret_ty, "body": serialize_typed_node(body)}
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def checked_int64(val: int, op: str) -> int:
    if val < INT64_MIN or val > INT64_MAX:
        raise SpikeError("eval", "E001_OVERFLOW", f"Int64 overflow in {op}: {val}")
    return val


def eval_brick(brick: TypedBrick, args: dict[str, object]) -> object:
    assert isinstance(brick, TypedBrick)
    env: dict[str, object] = {}
    for pname, _ in brick.params:
        assert pname in args
        env[pname] = args[pname]
    return eval_node(brick.body, env)


def eval_node(node: TypedNode, env: dict[str, object]) -> object:
    k = node.kind
    p = node.payload
    if k in {"int", "bool"}:
        return p[0]
    if k == "var":
        return env[p[0]]
    if k == "unary":
        v = eval_node(p[1], env)
        if p[0] == "not":
            assert isinstance(v, bool)
            return not v
        assert isinstance(v, int) and not isinstance(v, bool)
        return checked_int64(-v, "neg")
    if k == "bin":
        return eval_bin(p[0], p[1], p[2], env)
    if k == "byte_len":
        b = eval_node(p[0], env)
        assert isinstance(b, (bytes, bytearray, list, tuple))
        return len(b)
    if k == "byte_get":
        b = eval_node(p[0], env)
        idx = eval_node(p[1], env)
        assert isinstance(b, (bytes, bytearray, list, tuple))
        assert isinstance(idx, int) and not isinstance(idx, bool)
        if idx < 0 or idx >= len(b):
            raise SpikeError("eval", "E002_OOB", f"byte_get index {idx} out of bounds 0..{len(b)}")
        return int(b[idx])
    if k == "record":
        return {"__record__": p[0], **{f: eval_node(n, env) for f, n in p[1]}}
    if k == "field":
        rec = eval_node(p[0], env)
        assert isinstance(rec, dict) and p[1] in rec
        return rec[p[1]]
    if k == "enum":
        return {"__enum__": p[0], "variant": p[1]}
    if k == "ok":
        return {"__result__": "Ok", "val": eval_node(p[0], env)}
    if k == "err":
        return {"__result__": "Err", "val": eval_node(p[0], env)}
    if k == "if":
        c = eval_node(p[0], env)
        assert isinstance(c, bool)
        return eval_node(p[1], env) if c else eval_node(p[2], env)
    assert k == "let"
    val = eval_node(p[2], env)
    nxt = dict(env)
    nxt[p[0]] = val
    return eval_node(p[3], nxt)


def eval_bin(op: str, left_n: TypedNode, right_n: TypedNode, env: dict[str, object]) -> object:
    if op == "and":
        lv = eval_node(left_n, env)
        assert isinstance(lv, bool)
        return False if not lv else bool(eval_node(right_n, env))
    if op == "or":
        lv = eval_node(left_n, env)
        assert isinstance(lv, bool)
        return True if lv else bool(eval_node(right_n, env))
    lv = eval_node(left_n, env)
    rv = eval_node(right_n, env)
    if op == "add":
        return checked_int64(int(lv) + int(rv), "add")
    if op == "sub":
        return checked_int64(int(lv) - int(rv), "sub")
    if op == "mul":
        return checked_int64(int(lv) * int(rv), "mul")
    if op == "div":
        if int(rv) <= 0:
            raise SpikeError("eval", "E003_DIV_NONPOS", f"div requires divisor > 0, got {rv}")
        return checked_int64(int(lv) // int(rv), "div")
    if op == "mod":
        if int(rv) <= 0:
            raise SpikeError("eval", "E004_MOD_NONPOS", f"mod requires divisor > 0, got {rv}")
        return checked_int64(int(lv) % int(rv), "mod")
    if op == "lt":
        return int(lv) < int(rv)
    if op == "le":
        return int(lv) <= int(rv)
    if op == "gt":
        return int(lv) > int(rv)
    if op == "ge":
        return int(lv) >= int(rv)
    if op == "eq":
        return lv == rv
    assert op == "ne"
    return lv != rv
