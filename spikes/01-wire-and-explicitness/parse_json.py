from __future__ import annotations

import json

from ir import (
    BIN_ALL_OPS,
    Bin,
    BoolLit,
    BrickAST,
    ByteGet,
    ByteLen,
    EnumLit,
    ErrVal,
    Expr,
    FieldGet,
    IfExpr,
    IntLit,
    LetExpr,
    OkVal,
    RecordMake,
    SpikeError,
    UNARY_ALL_OPS,
    Unary,
    Var,
)

JSON_BYTES_MAX = 262144


def parse_json_expr(node: object, depth: int) -> Expr:
    if depth > 128:
        raise SpikeError("parse", "P301_DEPTH", "JSON expression depth exceeded")
    if not isinstance(node, dict):
        raise SpikeError("parse", "P302_OBJ", f"Expected JSON object for expr, got {type(node).__name__}")
    if "int" in node and len(node) == 1:
        val = node["int"]
        if isinstance(val, bool) or not isinstance(val, int):
            raise SpikeError("parse", "P303_INT", "Field 'int' must be integer")
        return IntLit(val)
    if "bool" in node and len(node) == 1:
        val = node["bool"]
        if not isinstance(val, bool):
            raise SpikeError("parse", "P304_BOOL", "Field 'bool' must be boolean")
        return BoolLit(val)
    if "var" in node and len(node) == 1:
        val = node["var"]
        if not isinstance(val, str):
            raise SpikeError("parse", "P305_VAR", "Field 'var' must be string")
        return Var(val)
    op = node.get("op")
    if not isinstance(op, str):
        raise SpikeError("parse", "P306_OP", f"Missing 'op' field in JSON expr: {sorted(node.keys())}")
    if op in UNARY_ALL_OPS:
        return Unary(op, parse_json_expr(node.get("a"), depth + 1))
    if op in BIN_ALL_OPS:
        return Bin(op, parse_json_expr(node.get("a"), depth + 1), parse_json_expr(node.get("b"), depth + 1))
    if op == "byte_len":
        return ByteLen(parse_json_expr(node.get("buf"), depth + 1))
    if op == "byte_get":
        return ByteGet(parse_json_expr(node.get("buf"), depth + 1), parse_json_expr(node.get("idx"), depth + 1))
    if op == "record":
        return parse_json_record(node, depth)
    if op == "field":
        if not isinstance(node.get("name"), str):
            raise SpikeError("parse", "P307_FIELD", "field op requires string 'name'")
        return FieldGet(parse_json_expr(node.get("target"), depth + 1), node["name"])
    if op == "enum":
        if not (isinstance(node.get("name"), str) and isinstance(node.get("variant"), str)):
            raise SpikeError("parse", "P308_ENUM", "enum op requires string 'name' and 'variant'")
        return EnumLit(node["name"], node["variant"])
    if op in {"ok", "err"}:
        ty = node.get("ty")
        if ty is not None and not isinstance(ty, str):
            raise SpikeError("parse", "P309_TY", "'ty' must be a string")
        inner = parse_json_expr(node.get("val"), depth + 1)
        return OkVal(inner, ty) if op == "ok" else ErrVal(inner, ty)
    if op == "if":
        return parse_json_if(node, depth)
    if op == "let":
        return parse_json_let(node, depth)
    raise SpikeError("parse", "P310_UNKNOWN_OP", f"Unknown JSON op: {op}")


def parse_json_record(node: dict, depth: int) -> RecordMake:
    name = node.get("name")
    fields = node.get("fields")
    if not isinstance(name, str) or not isinstance(fields, dict):
        raise SpikeError("parse", "P311_RECORD", "record op requires string 'name' and object 'fields'")
    pairs = tuple((k, parse_json_expr(v, depth + 1)) for k, v in fields.items())
    return RecordMake(name, pairs)


def parse_json_if(node: dict, depth: int) -> IfExpr:
    ty = node.get("ty")
    if ty is not None and not isinstance(ty, str):
        raise SpikeError("parse", "P309_TY", "'ty' must be a string")
    c = parse_json_expr(node.get("cond"), depth + 1)
    t = parse_json_expr(node.get("then"), depth + 1)
    e = parse_json_expr(node.get("else"), depth + 1)
    return IfExpr(c, t, e, ty)


def parse_json_let(node: dict, depth: int) -> Expr:
    binds = node.get("binds")
    if not isinstance(binds, list) or "in" not in node:
        raise SpikeError("parse", "P312_LET", "let op requires list 'binds' and 'in' expr")
    parsed: list[tuple[str, str | None, Expr]] = []
    for item in binds:
        if isinstance(item, list) and len(item) == 3 and isinstance(item[0], str) and isinstance(item[1], str):
            parsed.append((item[0], item[1], parse_json_expr(item[2], depth + 1)))
        elif isinstance(item, list) and len(item) == 2 and isinstance(item[0], str):
            parsed.append((item[0], None, parse_json_expr(item[1], depth + 1)))
        else:
            raise SpikeError("parse", "P312_LET", f"Invalid let bind item: {item}")
    out = parse_json_expr(node["in"], depth + 1)
    for name, ty, val in reversed(parsed):
        out = LetExpr(name, ty, val, out)
    return out


def parse_json(source: str, explicit_mode: bool) -> BrickAST:
    assert isinstance(explicit_mode, bool)
    if len(source.encode("utf-8")) > JSON_BYTES_MAX:
        raise SpikeError("parse", "P300_SIZE", f"JSON source exceeds {JSON_BYTES_MAX} bytes")
    try:
        doc = json.loads(source)
    except json.JSONDecodeError as exc:
        raise SpikeError("parse", "P300_JSON", f"JSON syntax error at line {exc.lineno} col {exc.colno}: {exc.msg}") from exc
    if not isinstance(doc, dict):
        raise SpikeError("parse", "P313_ROOT", "Top-level JSON must be an object")
    bname = doc.get("brick")
    params_raw = doc.get("params")
    ret_ty = doc.get("returns")
    if not isinstance(bname, str) or not isinstance(params_raw, list) or not isinstance(ret_ty, str) or "body" not in doc:
        raise SpikeError("parse", "P313_ROOT", "Top-level object requires 'brick', 'params', 'returns', 'body'")
    params: list[tuple[str, str]] = []
    for item in params_raw:
        if not isinstance(item, list) or len(item) != 2 or not isinstance(item[0], str) or not isinstance(item[1], str):
            raise SpikeError("parse", "P314_PARAMS", f"Invalid param entry: {item}")
        params.append((item[0], item[1]))
    body = parse_json_expr(doc["body"], 0)
    return BrickAST(bname, tuple(params), ret_ty, body)
