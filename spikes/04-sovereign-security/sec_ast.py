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


class SecError(Exception):
    def __init__(self, phase: str, code: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        assert phase in {"parse", "type", "sec", "linear", "fuel", "cap", "z3", "eval"}
        assert len(code) > 0
        self.phase = phase
        self.code = code
        self.message = message
        self.detail = detail or {}


@dataclass(frozen=True)
class Label:
    untrusted: bool = False
    pii: bool = False

    def join(self, other: "Label") -> "Label":
        return Label(self.untrusted or other.untrusted, self.pii or other.pii)

    def tag(self) -> str:
        if self.untrusted and self.pii:
            return "UntrustedPii"
        if self.pii:
            return "Pii"
        if self.untrusted:
            return "Untrusted"
        return "Trusted"


TRUSTED = Label(False, False)
UNTRUSTED = Label(True, False)
PII = Label(False, True)


@dataclass(frozen=True)
class RecordDef:
    name: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class EnumDef:
    name: str
    variants: tuple[str, ...]


@dataclass(frozen=True)
class BuiltinSig:
    name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    capability: str | None = None
    budget_cost: int = 0
    summary: str = ""


@dataclass(frozen=True)
class SecEnv:
    mode: str
    records: dict[str, RecordDef]
    enums: dict[str, EnumDef]
    builtins: dict[str, BuiltinSig]
    allowed_caps: frozenset[str]


class Expr:
    pass


@dataclass(frozen=True)
class IntLit(Expr):
    value: int


@dataclass(frozen=True)
class BoolLit(Expr):
    value: bool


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
    label: Label
    payload: tuple
    origin: str = ""


@dataclass(frozen=True)
class TypedBrick:
    name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    body: TypedNode
    merkle_hash: str
    node_count: int


def split_wrapped_type(ty: str) -> tuple[Label, str]:
    s = ty.strip()
    if s.startswith("Trusted<") and s.endswith(">"):
        return (TRUSTED, s[8:-1].strip())
    if s.startswith("Public<") and s.endswith(">"):
        return (TRUSTED, s[7:-1].strip())
    if s.startswith("Untrusted<") and s.endswith(">"):
        return (UNTRUSTED, s[10:-1].strip())
    if s.startswith("Pii<") and s.endswith(">"):
        return (PII, s[4:-1].strip())
    return (TRUSTED, s)


def format_labeled_type(base_ty: str, label: Label, secure_mode: bool) -> str:
    if not secure_mode or base_ty in {"Budget"}:
        return base_ty
    if base_ty.startswith("Result<"):
        return base_ty
    if label == UNTRUSTED:
        return f"Untrusted<{base_ty}>"
    if label == PII:
        return f"Pii<{base_ty}>"
    if label.untrusted and label.pii:
        return f"UntrustedPii<{base_ty}>"
    return f"Trusted<{base_ty}>"


def split_result_type(ty: str) -> tuple[str, str] | None:
    s = ty.strip()
    if not (s.startswith("Result<") and s.endswith(">")):
        return None
    inner = s[7:-1]
    depth = 0
    for i, ch in enumerate(inner):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "," and depth == 0:
            return (inner[:i].strip(), inner[i + 1 :].strip())
    return None


def tokenize_r4(src: str) -> list[tuple[str, str, int]]:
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
            raise SecError("parse", "P001_COMMENT", f"Comments forbidden at line {line}")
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
            word = src[i:j]
            toks.append(("KW" if word in KEYWORDS else "ID", word, line))
            i = j
            continue
        raise SecError("parse", "P002_CHAR", f"Unexpected char {ch!r} at line {line}")
    if len(toks) > TOKEN_COUNT_MAX:
        raise SecError("parse", "P003_TOO_MANY_TOKS", f"Token count {len(toks)} exceeds limit")
    return toks


class Parser4:
    def __init__(self, toks: list[tuple[str, str, int]]) -> None:
        self.toks = toks
        self.pos = 0

    def peek(self, off: int = 0) -> tuple[str, str, int] | None:
        idx = self.pos + off
        return self.toks[idx] if idx < len(self.toks) else None

    def next_tok(self) -> tuple[str, str, int]:
        t = self.peek()
        if t is None:
            raise SecError("parse", "P004_EOF", "Unexpected end of input")
        self.pos += 1
        return t

    def expect(self, val: str) -> tuple[str, str, int]:
        t = self.next_tok()
        if t[1] != val:
            raise SecError("parse", "P005_EXPECT", f"Expected {val!r}, got {t[1]!r} at line {t[2]}")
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
            raise SecError("parse", "P006_TYPE", f"Expected type name, got {t[1]!r} at line {t[2]}")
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
            raise SecError("parse", "P007_NAME", f"Expected brick name, got {name_tok[1]!r}")
        self.expect("(")
        params: list[tuple[str, str]] = []
        if not self.match(")"):
            while True:
                p = self.next_tok()
                if p[0] != "ID":
                    raise SecError("parse", "P008_PARAM", f"Expected param name, got {p[1]!r}")
                self.expect(":")
                pty = self.parse_type()
                params.append((p[1], pty))
                if not self.match(","):
                    break
            self.expect(")")
        self.expect("->")
        ret_ty = self.parse_type()
        body = self.parse_block(0)
        if self.peek() is not None:
            t = self.peek()
            assert t is not None
            raise SecError("parse", "P009_TRAILING", f"Unexpected trailing token {t[1]!r} at line {t[2]}")
        return BrickAST(name_tok[1], tuple(params), ret_ty, body)

    def parse_block(self, depth: int) -> Expr:
        if depth > EXPR_DEPTH_MAX:
            raise SecError("parse", "P010_DEPTH", "Expression nesting depth exceeded")
        self.expect("{")
        lets: list[tuple[str, Expr]] = []
        while self.peek() is not None and self.peek()[1] == "let":
            self.next_tok()
            v = self.next_tok()
            if v[0] != "ID":
                raise SecError("parse", "P011_LET", f"Expected let binding name, got {v[1]!r}")
            if self.match(":"):
                self.parse_type()
            self.expect("=")
            val_e = self.parse_expr(depth + 1)
            self.expect(";")
            lets.append((v[1], val_e))
        tail = self.parse_expr(depth + 1)
        self.match(";")
        self.expect("}")
        for name, ve in reversed(lets):
            tail = LetExpr(name, ve, tail)
        return tail

    def parse_expr(self, depth: int) -> Expr:
        if depth > EXPR_DEPTH_MAX:
            raise SecError("parse", "P010_DEPTH", "Expression nesting depth exceeded")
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
        if self.peek() is not None and self.peek()[1] == "if":
            else_e = self.parse_if(depth + 1)
        else:
            else_e = self.parse_block(depth + 1)
        return IfExpr(cond, then_e, else_e)

    def parse_for(self, depth: int) -> Expr:
        self.expect("for")
        idx = self.next_tok()
        if idx[0] != "ID":
            raise SecError("parse", "P012_FOR", f"Expected loop index name, got {idx[1]!r}")
        self.expect("in")
        start_e = self.parse_add(depth + 1)
        self.expect("..")
        end_e = self.parse_add(depth + 1)
        self.expect("with")
        acc = self.next_tok()
        if acc[0] != "ID":
            raise SecError("parse", "P012_FOR", f"Expected accumulator name, got {acc[1]!r}")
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
            op = cmap[self.next_tok()[1]]
            left = Bin(op, left, self.parse_add(depth + 1))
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
            op = mmap[self.next_tok()[1]]
            left = Bin(op, left, self.parse_unary(depth + 1))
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
                    raise SecError("parse", "P013_FIELD", f"Expected field name, got {f[1]!r}")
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
            raise SecError("parse", "P014_PRIMARY", f"Unexpected token {t[1]!r} at line {t[2]}")
        return self.parse_ident_expr(t[1], depth + 1)

    def parse_ident_expr(self, name: str, depth: int) -> Expr:
        if self.match("::"):
            var = self.next_tok()
            if var[0] != "ID":
                raise SecError("parse", "P015_ENUM", f"Expected enum variant, got {var[1]!r}")
            return EnumLit(name, var[1])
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
                        raise SecError("parse", "P016_REC", f"Expected record field, got {f[1]!r}")
                    if self.match(":"):
                        fe = self.parse_expr(depth + 1)
                    else:
                        fe = Var(f[1])
                    fields.append((f[1], fe))
                    if not self.match(","):
                        break
                self.expect("}")
            return RecordMake(name, tuple(fields))
        return Var(name)


def parse_brick_s4(src: str) -> BrickAST:
    toks = tokenize_r4(src)
    return Parser4(toks).parse_brick()


def serialize_typed_node(node: TypedNode) -> dict:
    k, p = node.kind, node.payload
    lbl = node.label.tag()
    if k in {"int", "bool", "var"}:
        return {"k": k, "t": node.ty, "l": lbl, "v": p[0]}
    if k == "unary":
        return {"k": k, "t": node.ty, "l": lbl, "op": p[0], "a": serialize_typed_node(p[1])}
    if k == "bin":
        return {"k": k, "t": node.ty, "l": lbl, "op": p[0], "a": serialize_typed_node(p[1]), "b": serialize_typed_node(p[2])}
    if k == "call":
        return {"k": k, "t": node.ty, "l": lbl, "fn": p[0], "args": [serialize_typed_node(a) for a in p[1]]}
    if k == "record":
        return {"k": k, "t": node.ty, "l": lbl, "fields": [[f, serialize_typed_node(n)] for f, n in p[1]]}
    if k == "field":
        return {"k": k, "t": node.ty, "l": lbl, "target": serialize_typed_node(p[0]), "f": p[1]}
    if k == "enum":
        return {"k": k, "t": node.ty, "l": lbl, "v": p[1]}
    if k in {"ok", "err", "try"}:
        return {"k": k, "t": node.ty, "l": lbl, "v": serialize_typed_node(p[0])}
    if k == "if":
        return {"k": k, "t": node.ty, "l": lbl, "c": serialize_typed_node(p[0]), "a": serialize_typed_node(p[1]), "b": serialize_typed_node(p[2])}
    if k == "let":
        return {"k": k, "t": node.ty, "l": lbl, "n": p[0], "v": serialize_typed_node(p[1]), "in": serialize_typed_node(p[2])}
    assert k == "for"
    return {
        "k": k,
        "t": node.ty,
        "l": lbl,
        "i": p[0],
        "s": serialize_typed_node(p[1]),
        "e": serialize_typed_node(p[2]),
        "a": p[3],
        "init": serialize_typed_node(p[4]),
        "body": serialize_typed_node(p[5]),
    }


def compute_brick_hash(name: str, params: tuple[tuple[str, str], ...], ret_ty: str, body: TypedNode) -> str:
    raw = json.dumps(
        {"brick": name, "params": [list(p) for p in params], "returns": ret_ty, "body": serialize_typed_node(body)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]
