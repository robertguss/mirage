from __future__ import annotations

from dataclasses import dataclass

from ir import (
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
    Unary,
    Var,
)

TOKEN_COUNT_MAX = 8192
TWO_CHAR_TOKS = {"->", "::", "==", "!=", "<=", ">="}
ONE_CHAR_TOKS = set("(){}<>,:;=.+-*/%")
KEYWORDS = {"brick", "let", "if", "else", "true", "false", "and", "or", "not", "Ok", "Err", "byte_len", "byte_get"}


@dataclass(frozen=True)
class Tok:
    kind: str
    val: str
    line: int


def tokenize_text(source: str) -> list[Tok]:
    toks: list[Tok] = []
    i = 0
    n = len(source)
    line = 1
    while i < n:
        ch = source[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch.isspace():
            i += 1
            continue
        if i + 1 < n and source[i : i + 2] in TWO_CHAR_TOKS:
            toks.append(Tok(source[i : i + 2], source[i : i + 2], line))
            i += 2
        elif ch in ONE_CHAR_TOKS:
            toks.append(Tok(ch, ch, line))
            i += 1
        elif ch.isdigit():
            j = i
            while j < n and source[j].isdigit():
                j += 1
            toks.append(Tok("INT", source[i:j], line))
            i = j
        elif ch.isalpha() or ch == "_":
            j = i
            while j < n and (source[j].isalnum() or source[j] == "_"):
                j += 1
            word = source[i:j]
            kind = word if word in KEYWORDS else "IDENT"
            toks.append(Tok(kind, word, line))
            i = j
        else:
            raise SpikeError("parse", "P400_CHAR", f"Line {line}: unexpected character '{ch}'")
        if len(toks) > TOKEN_COUNT_MAX:
            raise SpikeError("parse", "P401_TOK_LIMIT", f"Text token count exceeds {TOKEN_COUNT_MAX}")
    toks.append(Tok("EOF", "", line))
    return toks


class TextParser:
    def __init__(self, toks: list[Tok]) -> None:
        self.toks = toks
        self.pos = 0

    def cur(self) -> Tok:
        return self.toks[self.pos]

    def peek(self, offset: int) -> Tok:
        idx = min(self.pos + offset, len(self.toks) - 1)
        return self.toks[idx]

    def eat(self, kind: str) -> Tok:
        t = self.cur()
        if t.kind != kind:
            raise SpikeError("parse", "P402_EXPECT", f"Line {t.line}: expected '{kind}', got '{t.val or t.kind}'")
        self.pos += 1
        return t

    def parse_type(self) -> str:
        t = self.eat("IDENT")
        if self.cur().kind == "<":
            self.eat("<")
            ok_ty = self.parse_type()
            self.eat(",")
            err_ty = self.parse_type()
            self.eat(">")
            return f"{t.val}<{ok_ty}, {err_ty}>"
        return t.val

    def parse_brick(self) -> BrickAST:
        self.eat("brick")
        name = self.eat("IDENT").val
        self.eat("(")
        params: list[tuple[str, str]] = []
        if self.cur().kind != ")":
            while True:
                pname = self.eat("IDENT").val
                self.eat(":")
                pty = self.parse_type()
                params.append((pname, pty))
                if self.cur().kind != ",":
                    break
                self.eat(",")
        self.eat(")")
        self.eat("->")
        ret_ty = self.parse_type()
        body = self.parse_block()
        self.eat("EOF")
        return BrickAST(name, tuple(params), ret_ty, body)

    def parse_block(self) -> Expr:
        self.eat("{")
        binds: list[tuple[str, str | None, Expr]] = []
        while self.cur().kind == "let":
            self.eat("let")
            bname = self.eat("IDENT").val
            bty: str | None = None
            if self.cur().kind == ":":
                self.eat(":")
                bty = self.parse_type()
            self.eat("=")
            val = self.parse_expr()
            self.eat(";")
            binds.append((bname, bty, val))
        tail = self.parse_expr()
        self.eat("}")
        out = tail
        for bname, bty, val in reversed(binds):
            out = LetExpr(bname, bty, val, out)
        return out

    def parse_expr(self) -> Expr:
        return self.parse_or()

    def parse_or(self) -> Expr:
        left = self.parse_and()
        while self.cur().kind == "or":
            self.eat("or")
            left = Bin("or", left, self.parse_and())
        return left

    def parse_and(self) -> Expr:
        left = self.parse_cmp()
        while self.cur().kind == "and":
            self.eat("and")
            left = Bin("and", left, self.parse_cmp())
        return left

    def parse_cmp(self) -> Expr:
        left = self.parse_add()
        cmp_map = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}
        while self.cur().kind in cmp_map:
            op = cmp_map[self.cur().kind]
            self.pos += 1
            left = Bin(op, left, self.parse_add())
        return left

    def parse_add(self) -> Expr:
        left = self.parse_mul()
        while self.cur().kind in {"+", "-"}:
            op = "add" if self.cur().kind == "+" else "sub"
            self.pos += 1
            left = Bin(op, left, self.parse_mul())
        return left

    def parse_mul(self) -> Expr:
        left = self.parse_unary()
        mul_map = {"*": "mul", "/": "div", "%": "mod"}
        while self.cur().kind in mul_map:
            op = mul_map[self.cur().kind]
            self.pos += 1
            left = Bin(op, left, self.parse_unary())
        return left

    def parse_unary(self) -> Expr:
        if self.cur().kind == "not":
            self.eat("not")
            return Unary("not", self.parse_unary())
        if self.cur().kind == "-":
            self.eat("-")
            if self.cur().kind == "INT":
                n = int(self.eat("INT").val)
                return IntLit(-n)
            return Unary("neg", self.parse_unary())
        return self.parse_postfix()

    def parse_postfix(self) -> Expr:
        node = self.parse_primary()
        while self.cur().kind == ".":
            self.eat(".")
            fname = self.eat("IDENT").val
            node = FieldGet(node, fname)
        return node

    def parse_primary(self) -> Expr:
        t = self.cur()
        if t.kind == "INT":
            self.pos += 1
            return IntLit(int(t.val))
        if t.kind == "true":
            self.pos += 1
            return BoolLit(True)
        if t.kind == "false":
            self.pos += 1
            return BoolLit(False)
        if t.kind == "(":
            self.eat("(")
            inner = self.parse_expr()
            self.eat(")")
            return inner
        if t.kind == "if":
            return self.parse_if()
        if t.kind in {"Ok", "Err"}:
            return self.parse_result_ctor()
        if t.kind == "byte_len":
            self.eat("byte_len")
            self.eat("(")
            arg = self.parse_expr()
            self.eat(")")
            return ByteLen(arg)
        if t.kind == "byte_get":
            self.eat("byte_get")
            self.eat("(")
            b = self.parse_expr()
            self.eat(",")
            idx = self.parse_expr()
            self.eat(")")
            return ByteGet(b, idx)
        if t.kind == "IDENT":
            return self.parse_ident_primary()
        raise SpikeError("parse", "P403_PRIMARY", f"Line {t.line}: unexpected token '{t.val or t.kind}'")

    def parse_if(self) -> IfExpr:
        self.eat("if")
        ty: str | None = None
        if self.cur().kind == "<":
            self.eat("<")
            ty = self.parse_type()
            self.eat(">")
        self.eat("(")
        cond = self.parse_expr()
        self.eat(")")
        then_e = self.parse_block()
        self.eat("else")
        else_e = self.parse_if() if self.cur().kind == "if" else self.parse_block()
        return IfExpr(cond, then_e, else_e, ty)

    def parse_result_ctor(self) -> Expr:
        kw = self.cur().kind
        self.pos += 1
        ty: str | None = None
        if self.cur().kind == "<":
            self.eat("<")
            ty = self.parse_type()
            self.eat(">")
        self.eat("(")
        inner = self.parse_expr()
        self.eat(")")
        return OkVal(inner, ty) if kw == "Ok" else ErrVal(inner, ty)

    def parse_ident_primary(self) -> Expr:
        name = self.eat("IDENT").val
        if self.cur().kind == "::":
            self.eat("::")
            var = self.eat("IDENT").val
            return EnumLit(name, var)
        if self.cur().kind == "{":
            self.eat("{")
            pairs: list[tuple[str, Expr]] = []
            if self.cur().kind != "}":
                while True:
                    fname = self.eat("IDENT").val
                    self.eat(":")
                    fval = self.parse_expr()
                    pairs.append((fname, fval))
                    if self.cur().kind != ",":
                        break
                    self.eat(",")
                    if self.cur().kind == "}":
                        break
            self.eat("}")
            return RecordMake(name, tuple(pairs))
        return Var(name)


def parse_text(source: str, explicit_mode: bool) -> BrickAST:
    assert isinstance(explicit_mode, bool)
    toks = tokenize_text(source)
    return TextParser(toks).parse_brick()
