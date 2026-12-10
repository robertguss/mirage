from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

INT64_MIN = -(1 << 63)
INT64_MAX = (1 << 63) - 1
EXPR_DEPTH_MAX = 128
NODE_COUNT_MAX = 4096
TOKEN_COUNT_MAX = 16384
LOOP_FUEL_MAX = 256

TWO_CHAR_TOKS = {"->", "::", "==", "!=", "<=", ">=", ".."}
ONE_CHAR_TOKS = set("(){}<>,:;=.+-*/%?")
KEYWORDS = {
    "brick",
    "let",
    "if",
    "else",
    "for",
    "in",
    "with",
    "true",
    "false",
    "and",
    "or",
    "not",
    "Ok",
    "Err",
}
BIN_ARITH_OPS = frozenset({"add", "sub", "mul", "div", "mod"})
BIN_ORD_OPS = frozenset({"lt", "le", "gt", "ge"})
BIN_EQ_OPS = frozenset({"eq", "ne"})
BIN_BOOL_OPS = frozenset({"and", "or"})


class ColError(Exception):
    def __init__(self, phase: str, code: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        assert phase in {"parse", "type", "z3", "eval", "world"}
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
class HelperSig:
    name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    merkle_hash: str
    summary_smt: tuple[str, ...] = ()
    summary_doc: str = ""


@dataclass(frozen=True)
class ColEnv:
    records: dict[str, RecordDef]
    enums: dict[str, EnumDef]
    helpers: dict[str, "TypedBrick"]
    helper_sigs: dict[str, HelperSig]


class Expr:
    pass


@dataclass(frozen=True)
class IntLit(Expr):
    value: int


@dataclass(frozen=True)
class BoolLit(Expr):
    value: bool


@dataclass(frozen=True)
class StrLit(Expr):
    value: str


@dataclass(frozen=True)
class Var(Expr):
    name: str


@dataclass(frozen=True)
class Unary(Expr):
    op: str
    arg: Expr


@dataclass(frozen=True)
class Bin(Expr):
    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Call(Expr):
    fn_name: str
    args: tuple[Expr, ...]


@dataclass(frozen=True)
class RecordMake(Expr):
    type_name: str
    fields: tuple[tuple[str, Expr], ...]


@dataclass(frozen=True)
class FieldGet(Expr):
    target: Expr
    field_name: str


@dataclass(frozen=True)
class EnumLit(Expr):
    enum_name: str
    variant_name: str


@dataclass(frozen=True)
class OkVal(Expr):
    inner: Expr


@dataclass(frozen=True)
class ErrVal(Expr):
    inner: Expr


@dataclass(frozen=True)
class TryExpr(Expr):
    inner: Expr


@dataclass(frozen=True)
class IfExpr(Expr):
    cond: Expr
    then_expr: Expr
    else_expr: Expr


@dataclass(frozen=True)
class LetExpr(Expr):
    name: str
    val_expr: Expr
    body_expr: Expr


@dataclass(frozen=True)
class ForFold(Expr):
    idx_name: str
    start_expr: Expr
    end_expr: Expr
    acc_name: str
    init_expr: Expr
    body_expr: Expr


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
    merkle_hash: str
    node_count: int


def split_generic(ty: str, prefix: str) -> tuple[str, ...] | None:
    s = ty.strip()
    head = f"{prefix}<"
    if not (s.startswith(head) and s.endswith(">")):
        return None
    inner = s[len(head) : -1]
    parts: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(inner):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(inner[start:i].strip())
            start = i + 1
    parts.append(inner[start:].strip())
    return tuple(parts)


def split_result_type(ty: str) -> tuple[str, str] | None:
    parts = split_generic(ty, "Result")
    if parts is None or len(parts) != 2:
        return None
    return (parts[0], parts[1])


def split_list_type(ty: str) -> str | None:
    parts = split_generic(ty, "List")
    if parts is None or len(parts) != 1:
        return None
    return parts[0]


def split_map_type(ty: str) -> tuple[str, str] | None:
    parts = split_generic(ty, "Map")
    if parts is None or len(parts) != 2:
        return None
    return (parts[0], parts[1])


def tokenize_col(src: str) -> list[tuple[str, str, int]]:
    toks: list[tuple[str, str, int]] = []
    i = 0
    n = len(src)
    line = 1
    while i < n:
        ch = src[i]
        if ch in " \t\r":
            i += 1
            continue
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            raise ColError("parse", "P001_COMMENT", f"Comments forbidden at line {line}")
        if ch == '"':
            j = i + 1
            buf: list[str] = []
            while j < n and src[j] != '"':
                if src[j] == "\\" and j + 1 < n:
                    j += 1
                buf.append(src[j])
                j += 1
            if j >= n:
                raise ColError("parse", "P002_STR", f"Unterminated string literal at line {line}")
            toks.append(("STR", "".join(buf), line))
            i = j + 1
            continue
        if i + 1 < n and src[i : i + 2] in TWO_CHAR_TOKS:
            toks.append(("SYM", src[i : i + 2], line))
            i += 2
            continue
        if ch in ONE_CHAR_TOKS:
            toks.append(("SYM", ch, line))
            i += 1
            continue
        if ch.isdigit():
            j = i
            while j < n and src[j].isdigit():
                j += 1
            toks.append(("INT", src[i:j], line))
            i = j
            continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            w = src[i:j]
            toks.append(("KW" if w in KEYWORDS else "ID", w, line))
            i = j
            continue
        raise ColError("parse", "P003_CHAR", f"Unexpected char {ch!r} at line {line}")
    if len(toks) > TOKEN_COUNT_MAX:
        raise ColError("parse", "P004_TOKS", f"Token count {len(toks)} exceeds limit")
    return toks


class Parser5:
    def __init__(self, toks: list[tuple[str, str, int]]) -> None:
        self.toks = toks
        self.pos = 0

    def peek(self, off: int = 0) -> tuple[str, str, int] | None:
        idx = self.pos + off
        return self.toks[idx] if idx < len(self.toks) else None

    def next_tok(self) -> tuple[str, str, int]:
        t = self.peek()
        if t is None:
            raise ColError("parse", "P005_EOF", "Unexpected end of input")
        self.pos += 1
        return t

    def expect(self, val: str) -> tuple[str, str, int]:
        t = self.next_tok()
        if t[1] != val:
            raise ColError("parse", "P006_EXPECT", f"Expected {val!r}, got {t[1]!r} at line {t[2]}")
        return t

    def match(self, val: str) -> bool:
        t = self.peek()
        if t is not None and t[1] == val:
            self.pos += 1
            return True
        return False

    def parse_type(self) -> str:
        t = self.next_tok()
        if t[0] != "ID":
            raise ColError("parse", "P007_TYPE", f"Expected type name, got {t[1]!r} at line {t[2]}")
        name = t[1]
        if self.match("<"):
            args = [self.parse_type()]
            while self.match(","):
                args.append(self.parse_type())
            self.expect(">")
            return f"{name}<{', '.join(args)}>"
        return name

    def parse_brick(self) -> BrickAST:
        self.expect("brick")
        name_tok = self.next_tok()
        if name_tok[0] != "ID":
            raise ColError("parse", "P008_NAME", f"Expected brick name, got {name_tok[1]!r}")
        self.expect("(")
        params: list[tuple[str, str]] = []
        if not self.match(")"):
            while True:
                p = self.next_tok()
                if p[0] != "ID":
                    raise ColError("parse", "P009_PARAM", f"Expected param name, got {p[1]!r}")
                self.expect(":")
                params.append((p[1], self.parse_type()))
                if not self.match(","):
                    break
            self.expect(")")
        self.expect("->")
        ret_ty = self.parse_type()
        body = self.parse_block(0)
        if self.peek() is not None:
            t = self.peek()
            assert t is not None
            raise ColError("parse", "P010_TRAILING", f"Trailing token {t[1]!r} at line {t[2]}")
        return BrickAST(name_tok[1], tuple(params), ret_ty, body)

    def parse_block(self, depth: int) -> Expr:
        if depth > EXPR_DEPTH_MAX:
            raise ColError("parse", "P011_DEPTH", "Nesting depth exceeded")
        self.expect("{")
        lets: list[tuple[str, Expr]] = []
        while self.peek() is not None and self.peek()[1] == "let":
            self.next_tok()
            v = self.next_tok()
            if v[0] != "ID":
                raise ColError("parse", "P012_LET", f"Expected binding name, got {v[1]!r}")
            if self.match(":"):
                self.parse_type()
            self.expect("=")
            ve = self.parse_expr(depth + 1)
            self.expect(";")
            lets.append((v[1], ve))
        tail = self.parse_expr(depth + 1)
        self.match(";")
        self.expect("}")
        for name, ve in reversed(lets):
            tail = LetExpr(name, ve, tail)
        return tail

    def parse_expr(self, depth: int) -> Expr:
        if depth > EXPR_DEPTH_MAX:
            raise ColError("parse", "P011_DEPTH", "Nesting depth exceeded")
        t = self.peek()
        if t is not None and t[1] == "if":
            return self.parse_if(depth + 1)
        if t is not None and t[1] == "for":
            return self.parse_for(depth + 1)
        return self.parse_or(depth + 1)

    def parse_if(self, depth: int) -> Expr:
        self.expect("if")
        if self.match("("):
            cond = self.parse_expr(depth + 1)
            self.expect(")")
        else:
            cond = self.parse_expr(depth + 1)
        then_e = self.parse_block(depth + 1)
        self.expect("else")
        else_e = self.parse_if(depth + 1) if (self.peek() is not None and self.peek()[1] == "if") else self.parse_block(depth + 1)
        return IfExpr(cond, then_e, else_e)

    def parse_for(self, depth: int) -> Expr:
        self.expect("for")
        idx = self.next_tok()
        if idx[0] != "ID":
            raise ColError("parse", "P013_FOR", f"Expected loop index name, got {idx[1]!r}")
        self.expect("in")
        start_e = self.parse_add(depth + 1)
        self.expect("..")
        end_e = self.parse_add(depth + 1)
        self.expect("with")
        acc = self.next_tok()
        if acc[0] != "ID":
            raise ColError("parse", "P013_FOR", f"Expected accumulator name, got {acc[1]!r}")
        self.expect("=")
        init_e = self.parse_or(depth + 1)
        body_e = self.parse_block(depth + 1)
        return ForFold(idx[1], start_e, end_e, acc[1], init_e, body_e)

    def parse_or(self, depth: int) -> Expr:
        left = self.parse_and(depth + 1)
        while self.match("or"):
            left = Bin("or", left, self.parse_and(depth + 1))
        return left

    def parse_and(self, depth: int) -> Expr:
        left = self.parse_eq(depth + 1)
        while self.match("and"):
            left = Bin("and", left, self.parse_eq(depth + 1))
        return left

    def parse_eq(self, depth: int) -> Expr:
        left = self.parse_cmp(depth + 1)
        while self.peek() is not None and self.peek()[1] in {"==", "!="}:
            op = "eq" if self.next_tok()[1] == "==" else "ne"
            left = Bin(op, left, self.parse_cmp(depth + 1))
        return left

    def parse_cmp(self, depth: int) -> Expr:
        left = self.parse_add(depth + 1)
        cmap = {"<": "lt", "<=": "le", ">": "gt", ">=": "ge"}
        while self.peek() is not None and self.peek()[1] in cmap:
            left = Bin(cmap[self.next_tok()[1]], left, self.parse_add(depth + 1))
        return left

    def parse_add(self, depth: int) -> Expr:
        left = self.parse_mul(depth + 1)
        while self.peek() is not None and self.peek()[1] in {"+", "-"}:
            op = "add" if self.next_tok()[1] == "+" else "sub"
            left = Bin(op, left, self.parse_mul(depth + 1))
        return left

    def parse_mul(self, depth: int) -> Expr:
        left = self.parse_unary(depth + 1)
        mmap = {"*": "mul", "/": "div", "%": "mod"}
        while self.peek() is not None and self.peek()[1] in mmap:
            left = Bin(mmap[self.next_tok()[1]], left, self.parse_unary(depth + 1))
        return left

    def parse_unary(self, depth: int) -> Expr:
        if self.match("not"):
            return Unary("not", self.parse_unary(depth + 1))
        if self.match("-"):
            return Unary("neg", self.parse_unary(depth + 1))
        return self.parse_postfix(depth + 1)

    def parse_postfix(self, depth: int) -> Expr:
        expr = self.parse_primary(depth + 1)
        while True:
            if self.match("."):
                f = self.next_tok()
                if f[0] != "ID":
                    raise ColError("parse", "P014_FIELD", f"Expected field name, got {f[1]!r}")
                expr = FieldGet(expr, f[1])
            elif self.match("?"):
                expr = TryExpr(expr)
            else:
                break
        return expr

    def parse_primary(self, depth: int) -> Expr:
        t = self.next_tok()
        if t[0] == "INT":
            return IntLit(int(t[1]))
        if t[0] == "STR":
            return StrLit(t[1])
        if t[1] == "true":
            return BoolLit(True)
        if t[1] == "false":
            return BoolLit(False)
        if t[1] in {"Ok", "Err"}:
            self.expect("(")
            inner = self.parse_expr(depth + 1)
            self.expect(")")
            return OkVal(inner) if t[1] == "Ok" else ErrVal(inner)
        if t[1] == "(":
            inner = self.parse_expr(depth + 1)
            self.expect(")")
            return inner
        if t[1] == "{":
            self.pos -= 1
            return self.parse_block(depth + 1)
        if t[0] != "ID":
            raise ColError("parse", "P015_PRIMARY", f"Unexpected token {t[1]!r} at line {t[2]}")
        return self.parse_ident(t[1], depth + 1)

    def parse_ident(self, name: str, depth: int) -> Expr:
        if self.match("::"):
            v = self.next_tok()
            if v[0] != "ID":
                raise ColError("parse", "P016_ENUM", f"Expected enum variant, got {v[1]!r}")
            return EnumLit(name, v[1])
        if self.match("("):
            args: list[Expr] = []
            if not self.match(")"):
                while True:
                    args.append(self.parse_expr(depth + 1))
                    if not self.match(","):
                        break
                self.expect(")")
            return Call(name, tuple(args))
        if self.peek() is not None and self.peek()[1] == "{" and name[0].isupper():
            self.expect("{")
            fields: list[tuple[str, Expr]] = []
            if not self.match("}"):
                while True:
                    f = self.next_tok()
                    if f[0] != "ID":
                        raise ColError("parse", "P017_REC", f"Expected field name, got {f[1]!r}")
                    fe = self.parse_expr(depth + 1) if self.match(":") else Var(f[1])
                    fields.append((f[1], fe))
                    if not self.match(","):
                        break
                self.expect("}")
            return RecordMake(name, tuple(fields))
        return Var(name)


def parse_brick_s5(src: str) -> BrickAST:
    return Parser5(tokenize_col(src)).parse_brick()


def serialize_alpha_node(node: TypedNode, db_env: list[str], callee_hashes: dict[str, str]) -> dict:
    k, p = node.kind, node.payload
    if k in {"int", "bool", "str"}:
        return {"k": k, "t": node.ty, "v": p[0]}
    if k == "var":
        idx = len(db_env) - 1 - list(reversed(db_env)).index(p[0])
        return {"k": "db", "t": node.ty, "i": len(db_env) - 1 - idx}
    if k == "unary":
        return {"k": k, "t": node.ty, "op": p[0], "a": serialize_alpha_node(p[1], db_env, callee_hashes)}
    if k == "bin":
        return {"k": k, "t": node.ty, "op": p[0], "a": serialize_alpha_node(p[1], db_env, callee_hashes), "b": serialize_alpha_node(p[2], db_env, callee_hashes)}
    if k == "call":
        target = f"#{callee_hashes[p[0]]}" if p[0] in callee_hashes else p[0]
        return {"k": k, "t": node.ty, "fn": target, "args": [serialize_alpha_node(a, db_env, callee_hashes) for a in p[1]]}
    if k == "record":
        return {"k": k, "t": node.ty, "fields": [[f, serialize_alpha_node(n, db_env, callee_hashes)] for f, n in p[1]]}
    if k == "field":
        return {"k": k, "t": node.ty, "target": serialize_alpha_node(p[0], db_env, callee_hashes), "f": p[1]}
    if k == "enum":
        return {"k": k, "t": node.ty, "v": p[1]}
    if k in {"ok", "err", "try"}:
        return {"k": k, "t": node.ty, "v": serialize_alpha_node(p[0], db_env, callee_hashes)}
    if k == "if":
        return {"k": k, "t": node.ty, "c": serialize_alpha_node(p[0], db_env, callee_hashes), "a": serialize_alpha_node(p[1], db_env, callee_hashes), "b": serialize_alpha_node(p[2], db_env, callee_hashes)}
    if k == "let":
        v_ser = serialize_alpha_node(p[1], db_env, callee_hashes)
        b_ser = serialize_alpha_node(p[2], db_env + [p[0]], callee_hashes)
        return {"k": k, "t": node.ty, "v": v_ser, "in": b_ser}
    assert k == "for"
    s_ser = serialize_alpha_node(p[1], db_env, callee_hashes)
    e_ser = serialize_alpha_node(p[2], db_env, callee_hashes)
    i_ser = serialize_alpha_node(p[4], db_env, callee_hashes)
    b_ser = serialize_alpha_node(p[5], db_env + [p[0], p[3]], callee_hashes)
    return {"k": k, "t": node.ty, "s": s_ser, "e": e_ser, "init": i_ser, "body": b_ser}


def compute_alpha_merkle_hash(
    params: tuple[tuple[str, str], ...],
    ret_ty: str,
    body: TypedNode,
    callee_hashes: dict[str, str],
) -> str:
    db_env = [pn for pn, _ in params]
    param_tys = [pt for _, pt in params]
    canonical = {"params": param_tys, "returns": ret_ty, "body": serialize_alpha_node(body, db_env, callee_hashes)}
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]
