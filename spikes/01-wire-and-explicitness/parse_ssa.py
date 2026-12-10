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

LINE_COUNT_MAX = 2048
HEADER_RE = re.compile(r"^brick\s+([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)\s*->\s*(.+)$")
PARAM_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.+)$")
INT_RE = re.compile(r"^-?[0-9]+$")
IDENT_RE = re.compile(r"^%?[A-Za-z_][A-Za-z0-9_]*$")
BIND_E1_RE = re.compile(r"^%([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([^=]+?)\s*=\s*(.+)$")
BIND_E2_RE = re.compile(r"^%([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$")
RESULT_OP_RE = re.compile(r"^(ok|err)(?:<(.+)>)?\s+(.+)$")
RECORD_RE = re.compile(r"^record\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{(.*)\}$")
ENUM_RE = re.compile(r"^enum\s+([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)$")


def split_top_level(text: str, sep: str) -> list[str]:
    assert len(sep) == 1
    out: list[str] = []
    cur: list[str] = []
    depth = 0
    for ch in text:
        if ch in "<({":
            depth += 1
        elif ch in ">)}":
            depth -= 1
        if ch == sep and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if len(tail) > 0:
        out.append(tail)
    return out


def parse_atom(tok: str, lineno: int) -> Expr:
    clean = tok.strip()
    if clean == "true":
        return BoolLit(True)
    if clean == "false":
        return BoolLit(False)
    if INT_RE.match(clean):
        return IntLit(int(clean))
    if IDENT_RE.match(clean):
        name = clean[1:] if clean.startswith("%") else clean
        return Var(name)
    raise SpikeError("parse", "P101_SSA_ATOM", f"Line {lineno}: invalid SSA atom '{clean}'")


def parse_if_head(rhs: str, explicit_mode: bool, lineno: int) -> tuple[str | None, Expr]:
    rest = rhs[2:].strip()
    if explicit_mode:
        if not rest.startswith("<"):
            raise SpikeError("parse", "P102_SSA_IF_TY", f"Line {lineno}: E1 requires 'if<Type> <cond>'")
        depth = 0
        end_pos = -1
        for i, ch in enumerate(rest):
            if ch == "<":
                depth += 1
            elif ch == ">":
                depth -= 1
                if depth == 0:
                    end_pos = i
                    break
        if end_pos < 0:
            raise SpikeError("parse", "P102_SSA_IF_TY", f"Line {lineno}: unclosed '<Type>' in if")
        ty = rest[1:end_pos].strip()
        cond_tok = rest[end_pos + 1 :].strip()
        return (ty, parse_atom(cond_tok, lineno))
    if rest.startswith("<"):
        raise SpikeError("parse", "P103_SSA_UNEXPECTED_TY", f"Line {lineno}: E2 forbids '<Type>' on if")
    return (None, parse_atom(rest, lineno))


def parse_flat_op(rhs: str, lineno: int) -> Expr:
    clean = rhs.strip()
    m_rec = RECORD_RE.match(clean)
    if m_rec:
        fields_raw = split_top_level(m_rec.group(2).strip(), ",")
        pairs: list[tuple[str, Expr]] = []
        for item in fields_raw:
            if ":" not in item:
                raise SpikeError("parse", "P104_SSA_REC", f"Line {lineno}: expected 'field: atom'")
            fname, fval = item.split(":", 1)
            pairs.append((fname.strip(), parse_atom(fval.strip(), lineno)))
        return RecordMake(m_rec.group(1), tuple(pairs))
    m_enum = ENUM_RE.match(clean)
    if m_enum:
        return EnumLit(m_enum.group(1), m_enum.group(2))
    m_res = RESULT_OP_RE.match(clean)
    if m_res:
        kind = m_res.group(1)
        ty = m_res.group(2).strip() if m_res.group(2) else None
        arg = parse_atom(m_res.group(3), lineno)
        return OkVal(arg, ty) if kind == "ok" else ErrVal(arg, ty)
    parts = clean.split()
    if len(parts) == 1:
        return parse_atom(parts[0], lineno)
    op = parts[0]
    if op in UNARY_ALL_OPS and len(parts) == 2:
        return Unary(op, parse_atom(parts[1], lineno))
    if op == "byte_len" and len(parts) == 2:
        return ByteLen(parse_atom(parts[1], lineno))
    if op == "byte_get" and len(parts) == 3:
        return ByteGet(parse_atom(parts[1], lineno), parse_atom(parts[2], lineno))
    if op == "field" and len(parts) == 3:
        return FieldGet(parse_atom(parts[1], lineno), parts[2])
    if op in BIN_ALL_OPS and len(parts) == 3:
        return Bin(op, parse_atom(parts[1], lineno), parse_atom(parts[2], lineno))
    raise SpikeError("parse", "P105_SSA_OP", f"Line {lineno}: unrecognized SSA op '{clean}'")


def parse_block(lines: list[tuple[int, str]], pos: int, explicit_mode: bool, stop_words: set[str]) -> tuple[Expr, int]:
    bindings: list[tuple[str, str | None, Expr]] = []
    while pos < len(lines):
        lineno, raw = lines[pos]
        if raw in stop_words:
            raise SpikeError("parse", "P106_SSA_NO_YIELD", f"Line {lineno}: block ended without yield or tail if")
        if raw.startswith("yield "):
            tail_expr = parse_atom(raw[6:].strip(), lineno)
            pos += 1
            return (wrap_lets(bindings, tail_expr), pos)
        if raw.startswith("if ") or raw.startswith("if<"):
            if_expr, pos = parse_if_block(lines, pos, raw, explicit_mode, lineno)
            return (wrap_lets(bindings, if_expr), pos)
        m1 = BIND_E1_RE.match(raw)
        m2 = BIND_E2_RE.match(raw)
        if m1:
            bname, bty, rhs = m1.group(1), m1.group(2).strip(), m1.group(3).strip()
        elif m2:
            bname, bty, rhs = m2.group(1), None, m2.group(2).strip()
        else:
            raise SpikeError("parse", "P107_SSA_STMT", f"Line {lineno}: invalid SSA statement '{raw}'")
        if rhs.startswith("if ") or rhs.startswith("if<"):
            val_expr, pos = parse_if_block(lines, pos, rhs, explicit_mode, lineno)
        else:
            val_expr = parse_flat_op(rhs, lineno)
            pos += 1
        bindings.append((bname, bty, val_expr))
    raise SpikeError("parse", "P106_SSA_NO_YIELD", "Unexpected end of SSA block without yield")


def parse_if_block(
    lines: list[tuple[int, str]], pos: int, rhs: str, explicit_mode: bool, lineno: int
) -> tuple[IfExpr, int]:
    if_ty, cond = parse_if_head(rhs, explicit_mode, lineno)
    then_expr, pos = parse_block(lines, pos + 1, explicit_mode, {"else", "end"})
    if pos >= len(lines) or lines[pos][1] != "else":
        raise SpikeError("parse", "P108_SSA_ELSE", f"Line {lineno}: expected 'else' branch for if")
    else_expr, pos = parse_block(lines, pos + 1, explicit_mode, {"end"})
    if pos >= len(lines) or lines[pos][1] != "end":
        raise SpikeError("parse", "P109_SSA_END", f"Line {lineno}: expected 'end' for if")
    return (IfExpr(cond, then_expr, else_expr, if_ty), pos + 1)


def wrap_lets(bindings: list[tuple[str, str | None, Expr]], tail: Expr) -> Expr:
    out = tail
    for bname, bty, val in reversed(bindings):
        out = LetExpr(bname, bty, val, out)
    return out


def parse_ssa(source: str, explicit_mode: bool) -> BrickAST:
    raw_lines = [(i + 1, ln.strip()) for i, ln in enumerate(source.splitlines()) if ln.strip()]
    if len(raw_lines) == 0:
        raise SpikeError("parse", "P100_EMPTY", "Empty SSA source")
    if len(raw_lines) > LINE_COUNT_MAX:
        raise SpikeError("parse", "P110_TOO_LONG", f"SSA source exceeds {LINE_COUNT_MAX} lines")
    hdr_line, hdr_txt = raw_lines[0]
    m = HEADER_RE.match(hdr_txt)
    if not m:
        raise SpikeError("parse", "P111_SSA_HEADER", f"Line {hdr_line}: invalid brick header '{hdr_txt}'")
    brick_name = m.group(1)
    params_raw = split_top_level(m.group(2).strip(), ",")
    params: list[tuple[str, str]] = []
    for p in params_raw:
        pm = PARAM_RE.match(p)
        if not pm:
            raise SpikeError("parse", "P112_SSA_PARAM", f"Line {hdr_line}: invalid param '{p}'")
        params.append((pm.group(1), pm.group(2).strip()))
    ret_ty = m.group(3).strip()
    body, end_pos = parse_block(raw_lines, 1, explicit_mode, set())
    if end_pos != len(raw_lines):
        raise SpikeError("parse", "P113_TRAILING", f"Line {raw_lines[end_pos][0]}: trailing SSA statement after block")
    return BrickAST(brick_name, tuple(params), ret_ty, body)
