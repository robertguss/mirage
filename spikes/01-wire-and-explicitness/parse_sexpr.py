from __future__ import annotations

import re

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

TOKEN_COUNT_MAX = 8192
INT_RE = re.compile(r"^-?[0-9]+$")


def tokenize_sexpr(source: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        if ch.isspace():
            i += 1
            continue
        if ch in "()":
            tokens.append(ch)
            i += 1
        else:
            j = i
            while j < n and (not source[j].isspace()) and source[j] not in "()":
                j += 1
            tokens.append(source[i:j])
            i = j
        if len(tokens) > TOKEN_COUNT_MAX:
            raise SpikeError("parse", "P200_TOK_LIMIT", f"S-expr token count exceeds {TOKEN_COUNT_MAX}")
    return tokens


def read_form(tokens: list[str], pos: int, depth: int) -> tuple[object, int]:
    if depth > 128:
        raise SpikeError("parse", "P201_DEPTH", "S-expr nesting depth exceeded")
    if pos >= len(tokens):
        raise SpikeError("parse", "P202_EOF", "Unexpected end of S-expr")
    tok = tokens[pos]
    if tok == ")":
        raise SpikeError("parse", "P203_UNEXPECTED_RPAREN", "Unexpected ')'")
    if tok != "(":
        return (tok, pos + 1)
    pos += 1
    items: list[object] = []
    while pos < len(tokens) and tokens[pos] != ")":
        item, pos = read_form(tokens, pos, depth + 1)
        items.append(item)
    if pos >= len(tokens) or tokens[pos] != ")":
        raise SpikeError("parse", "P204_UNCLOSED", "Unclosed '(' in S-expr")
    return (items, pos + 1)


def parse_sexpr_type(form: object) -> str:
    if isinstance(form, str):
        return form
    if isinstance(form, list) and len(form) == 3 and form[0] == "Result":
        ok_ty = parse_sexpr_type(form[1])
        err_ty = parse_sexpr_type(form[2])
        return f"Result<{ok_ty}, {err_ty}>"
    raise SpikeError("parse", "P205_TYPE", f"Invalid S-expr type form: {form}")


def parse_sexpr_expr(form: object, explicit_mode: bool) -> Expr:
    if isinstance(form, str):
        if form == "true":
            return BoolLit(True)
        if form == "false":
            return BoolLit(False)
        if INT_RE.match(form):
            return IntLit(int(form))
        return Var(form)
    if not isinstance(form, list) or len(form) == 0 or not isinstance(form[0], str):
        raise SpikeError("parse", "P206_FORM", f"Invalid S-expr form: {form}")
    head = form[0]
    if head in UNARY_ALL_OPS and len(form) == 2:
        return Unary(head, parse_sexpr_expr(form[1], explicit_mode))
    if head in BIN_ALL_OPS and len(form) == 3:
        return Bin(head, parse_sexpr_expr(form[1], explicit_mode), parse_sexpr_expr(form[2], explicit_mode))
    if head == "byte_len" and len(form) == 2:
        return ByteLen(parse_sexpr_expr(form[1], explicit_mode))
    if head == "byte_get" and len(form) == 3:
        return ByteGet(parse_sexpr_expr(form[1], explicit_mode), parse_sexpr_expr(form[2], explicit_mode))
    if head == "field" and len(form) == 3 and isinstance(form[2], str):
        return FieldGet(parse_sexpr_expr(form[1], explicit_mode), form[2])
    if head == "enum" and len(form) == 3 and isinstance(form[1], str) and isinstance(form[2], str):
        return EnumLit(form[1], form[2])
    if head == "record" and len(form) >= 2 and isinstance(form[1], str):
        return parse_sexpr_record(form, explicit_mode)
    if head in {"ok", "err"}:
        return parse_sexpr_result(head, form, explicit_mode)
    if head == "if":
        return parse_sexpr_if(form, explicit_mode)
    if head == "let":
        return parse_sexpr_let(form, explicit_mode)
    raise SpikeError("parse", "P207_OP", f"Invalid S-expr operation or arity: {head} (arity {len(form) - 1})")


def parse_sexpr_record(form: list[object], explicit_mode: bool) -> RecordMake:
    rname = form[1]
    assert isinstance(rname, str)
    pairs: list[tuple[str, Expr]] = []
    for entry in form[2:]:
        if not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str):
            raise SpikeError("parse", "P208_REC_FIELD", f"Expected (field expr) in record {rname}")
        pairs.append((entry[0], parse_sexpr_expr(entry[1], explicit_mode)))
    return RecordMake(rname, tuple(pairs))


def parse_sexpr_result(head: str, form: list[object], explicit_mode: bool) -> Expr:
    if len(form) == 3:
        ty = parse_sexpr_type(form[1])
        inner = parse_sexpr_expr(form[2], explicit_mode)
        return OkVal(inner, ty) if head == "ok" else ErrVal(inner, ty)
    if len(form) == 2:
        inner = parse_sexpr_expr(form[1], explicit_mode)
        return OkVal(inner, None) if head == "ok" else ErrVal(inner, None)
    raise SpikeError("parse", "P209_RES_ARITY", f"Invalid arity for {head}: {len(form) - 1}")


def parse_sexpr_if(form: list[object], explicit_mode: bool) -> IfExpr:
    if len(form) == 5:
        ty = parse_sexpr_type(form[1])
        c = parse_sexpr_expr(form[2], explicit_mode)
        t = parse_sexpr_expr(form[3], explicit_mode)
        e = parse_sexpr_expr(form[4], explicit_mode)
        return IfExpr(c, t, e, ty)
    if len(form) == 4:
        c = parse_sexpr_expr(form[1], explicit_mode)
        t = parse_sexpr_expr(form[2], explicit_mode)
        e = parse_sexpr_expr(form[3], explicit_mode)
        return IfExpr(c, t, e, None)
    raise SpikeError("parse", "P210_IF_ARITY", f"Invalid arity for if: {len(form) - 1}")


def parse_sexpr_let(form: list[object], explicit_mode: bool) -> Expr:
    if len(form) != 3 or not isinstance(form[1], list):
        raise SpikeError("parse", "P211_LET", "Expected (let ((name [Type] expr) ...) body)")
    binds: list[tuple[str, str | None, Expr]] = []
    for b in form[1]:
        if isinstance(b, list) and len(b) == 3 and isinstance(b[0], str):
            binds.append((b[0], parse_sexpr_type(b[1]), parse_sexpr_expr(b[2], explicit_mode)))
        elif isinstance(b, list) and len(b) == 2 and isinstance(b[0], str):
            binds.append((b[0], None, parse_sexpr_expr(b[1], explicit_mode)))
        else:
            raise SpikeError("parse", "P211_LET", f"Invalid let binding: {b}")
    body = parse_sexpr_expr(form[2], explicit_mode)
    out = body
    for name, ty, val in reversed(binds):
        out = LetExpr(name, ty, val, out)
    return out


def parse_sexpr(source: str, explicit_mode: bool) -> BrickAST:
    tokens = tokenize_sexpr(source)
    if len(tokens) == 0:
        raise SpikeError("parse", "P200_EMPTY", "Empty S-expr source")
    form, end_pos = read_form(tokens, 0, 0)
    if end_pos != len(tokens):
        raise SpikeError("parse", "P212_TRAILING", "Trailing tokens after S-expr brick")
    if not isinstance(form, list) or len(form) != 5 or form[0] != "brick" or not isinstance(form[1], str):
        raise SpikeError("parse", "P213_HEADER", "Expected (brick name ((p T) ...) RetType body)")
    if not isinstance(form[2], list):
        raise SpikeError("parse", "P214_PARAMS", "Expected parameter list in S-expr brick")
    params: list[tuple[str, str]] = []
    for p in form[2]:
        if not isinstance(p, list) or len(p) != 2 or not isinstance(p[0], str):
            raise SpikeError("parse", "P214_PARAMS", f"Invalid param pair: {p}")
        params.append((p[0], parse_sexpr_type(p[1])))
    ret_ty = parse_sexpr_type(form[3])
    body = parse_sexpr_expr(form[4], explicit_mode)
    return BrickAST(form[1], tuple(params), ret_ty, body)
