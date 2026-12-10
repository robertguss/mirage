from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

INT64_MIN = -(1 << 63)
INT64_MAX = (1 << 63) - 1
EXPR_DEPTH_MAX = 128
NODE_COUNT_MAX = 4096
TOKEN_COUNT_MAX = 16384

TWO_CHAR_TOKS = {"->", "::", "==", "!=", "<=", ">="}
ONE_CHAR_TOKS = set("(){}<>,:;=.+-*/%")
KEYWORDS = {"brick", "let", "if", "else", "true", "false", "and", "or", "not", "Ok", "Err"}
BIN_ARITH_OPS = frozenset({"add", "sub", "mul", "div", "mod"})
BIN_ORD_OPS = frozenset({"lt", "le", "gt", "ge"})
BIN_EQ_OPS = frozenset({"eq", "ne"})
BIN_BOOL_OPS = frozenset({"and", "or"})


class KernelError(Exception):
    def __init__(self, phase: str, code: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        assert phase in {"parse", "type", "eval", "z3", "hole"}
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
class FnSig:
    name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    summary: str
    merkle_hash: str = ""


@dataclass(frozen=True)
class LibraryEnv:
    records: dict[str, RecordDef]
    enums: dict[str, EnumDef]
    bricks: dict[str, "TypedBrick"]
    sigs: dict[str, FnSig]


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
class Hole(Expr):
    hole_id: str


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
class IfExpr(Expr):
    cond: Expr
    then_expr: Expr
    else_expr: Expr


@dataclass(frozen=True)
class LetExpr(Expr):
    name: str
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


@dataclass(frozen=True)
class Tok:
    kind: str
    val: str
    line: int


def split_result_type(ty: str) -> tuple[str, str] | None:
    if not (ty.startswith("Result<") and ty.endswith(">")):
        return None
    inner = ty[7:-1]
    depth = 0
    for i, ch in enumerate(inner):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "," and depth == 0:
            return (inner[:i].strip(), inner[i + 1 :].strip())
    return None


def validate_type(ty: str, env: LibraryEnv) -> str:
    clean = ty.strip()
    if clean in {"Int", "Bool"} or clean in env.records or clean in env.enums:
        return clean
    pair = split_result_type(clean)
    if pair is not None:
        return f"Result<{validate_type(pair[0], env)}, {validate_type(pair[1], env)}>"
    raise KernelError("type", "T001_UNKNOWN_TYPE", f"Unknown type: {ty}")


def tokenize_r4(source: str) -> list[Tok]:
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
        elif ch == "?":
            j = i + 1
            while j < n and (source[j].isalnum() or source[j] == "_"):
                j += 1
            if j == i + 1:
                raise KernelError("parse", "P001_HOLE", f"Line {line}: bare '?' without hole name")
            toks.append(Tok("HOLE", source[i:j], line))
            i = j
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
            toks.append(Tok(word if word in KEYWORDS else "IDENT", word, line))
            i = j
        else:
            raise KernelError("parse", "P002_CHAR", f"Line {line}: unexpected char '{ch}'")
        if len(toks) > TOKEN_COUNT_MAX:
            raise KernelError("parse", "P003_LIMIT", f"Token count exceeds {TOKEN_COUNT_MAX}")
    toks.append(Tok("EOF", "", line))
    return toks


class R4Parser:
    def __init__(self, toks: list[Tok], allow_holes: bool) -> None:
        self.toks = toks
        self.pos = 0
        self.allow_holes = allow_holes

    def cur(self) -> Tok:
        return self.toks[self.pos]

    def eat(self, kind: str) -> Tok:
        t = self.cur()
        if t.kind != kind:
            raise KernelError("parse", "P004_EXPECT", f"Line {t.line}: expected '{kind}', got '{t.val or t.kind}'")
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

    def parse_fragment(self) -> Expr:
        if self.cur().kind == "{":
            expr = self.parse_block()
        else:
            expr = self.parse_stmt_seq("EOF")
        self.eat("EOF")
        return expr

    def parse_block(self) -> Expr:
        self.eat("{")
        expr = self.parse_stmt_seq("}")
        self.eat("}")
        return expr

    def parse_stmt_seq(self, end_kind: str) -> Expr:
        binds: list[tuple[str, Expr]] = []
        while self.cur().kind == "let":
            self.eat("let")
            bname = self.eat("IDENT").val
            if self.cur().kind == ":":
                self.eat(":")
                self.parse_type()
            self.eat("=")
            val = self.parse_expr()
            self.eat(";")
            binds.append((bname, val))
        if self.cur().kind == end_kind:
            raise KernelError("parse", "P005_NO_TAIL", f"Line {self.cur().line}: block missing final expression")
        tail = self.parse_expr()
        out = tail
        for bname, val in reversed(binds):
            out = LetExpr(bname, val, out)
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
        cmap = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}
        while self.cur().kind in cmap:
            op = cmap[self.cur().kind]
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
        mmap = {"*": "mul", "/": "div", "%": "mod"}
        while self.cur().kind in mmap:
            op = mmap[self.cur().kind]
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
                return IntLit(-int(self.eat("INT").val))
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
        if t.kind == "HOLE":
            if not self.allow_holes:
                raise KernelError("parse", "P006_HOLE_FORBIDDEN", f"Line {t.line}: hole {t.val} not allowed in file mode")
            self.pos += 1
            return Hole(t.val)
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
        if t.kind == "{":
            return self.parse_block()
        if t.kind == "if":
            return self.parse_if()
        if t.kind in {"Ok", "Err"}:
            kw = t.kind
            self.pos += 1
            self.eat("(")
            inner = self.parse_expr()
            self.eat(")")
            return OkVal(inner) if kw == "Ok" else ErrVal(inner)
        if t.kind == "IDENT":
            return self.parse_ident_primary()
        raise KernelError("parse", "P007_PRIMARY", f"Line {t.line}: unexpected token '{t.val or t.kind}'")

    def parse_if(self) -> IfExpr:
        self.eat("if")
        self.eat("(")
        cond = self.parse_expr()
        self.eat(")")
        then_e = self.parse_block()
        self.eat("else")
        else_e = self.parse_if() if self.cur().kind == "if" else self.parse_block()
        return IfExpr(cond, then_e, else_e)

    def parse_ident_primary(self) -> Expr:
        name = self.eat("IDENT").val
        if self.cur().kind == "::":
            self.eat("::")
            return EnumLit(name, self.eat("IDENT").val)
        if self.cur().kind == "(":
            self.eat("(")
            args: list[Expr] = []
            if self.cur().kind != ")":
                while True:
                    args.append(self.parse_expr())
                    if self.cur().kind != ",":
                        break
                    self.eat(",")
            self.eat(")")
            return Call(name, tuple(args))
        if self.cur().kind == "{":
            self.eat("{")
            pairs: list[tuple[str, Expr]] = []
            if self.cur().kind != "}":
                while True:
                    fname = self.eat("IDENT").val
                    self.eat(":")
                    pairs.append((fname, self.parse_expr()))
                    if self.cur().kind != ",":
                        break
                    self.eat(",")
                    if self.cur().kind == "}":
                        break
            self.eat("}")
            return RecordMake(name, tuple(pairs))
        return Var(name)


def parse_brick_r4(source: str, allow_holes: bool = False) -> BrickAST:
    return R4Parser(tokenize_r4(source), allow_holes).parse_brick()


def parse_expr_r4(source: str, allow_holes: bool = True) -> Expr:
    return R4Parser(tokenize_r4(source), allow_holes).parse_fragment()


def format_sub_r4(expr: Expr, indent: int) -> str:
    txt = format_expr_r4(expr, indent)
    if isinstance(expr, LetExpr):
        pad = "  " * indent
        inner = format_expr_r4(expr, indent + 1)
        return f"{{\n{pad}  {inner}\n{pad}}}"
    return txt


def format_expr_r4(expr: Expr, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(expr, IntLit):
        return str(expr.value)
    if isinstance(expr, BoolLit):
        return "true" if expr.value else "false"
    if isinstance(expr, Var):
        return expr.name
    if isinstance(expr, Hole):
        return expr.hole_id
    if isinstance(expr, Unary):
        sym = "not " if expr.op == "not" else "-"
        return f"({sym}{format_sub_r4(expr.arg, indent)})"
    if isinstance(expr, Bin):
        smap = {"add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "%", "eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">=", "and": "and", "or": "or"}
        return f"({format_sub_r4(expr.left, indent)} {smap[expr.op]} {format_sub_r4(expr.right, indent)})"
    if isinstance(expr, Call):
        args = ", ".join(format_sub_r4(a, indent) for a in expr.args)
        return f"{expr.fn_name}({args})"
    if isinstance(expr, RecordMake):
        fs = ", ".join(f"{k}: {format_sub_r4(v, indent)}" for k, v in expr.fields)
        return f"{expr.type_name} {{ {fs} }}"
    if isinstance(expr, FieldGet):
        return f"{format_sub_r4(expr.target, indent)}.{expr.field_name}"
    if isinstance(expr, EnumLit):
        return f"{expr.enum_name}::{expr.variant_name}"
    if isinstance(expr, OkVal):
        return f"Ok({format_sub_r4(expr.inner, indent)})"
    if isinstance(expr, ErrVal):
        return f"Err({format_sub_r4(expr.inner, indent)})"
    if isinstance(expr, IfExpr):
        c = format_sub_r4(expr.cond, indent)
        t = format_expr_r4(expr.then_expr, indent + 1)
        e = format_expr_r4(expr.else_expr, indent + 1)
        return f"if ({c}) {{\n{pad}  {t}\n{pad}}} else {{\n{pad}  {e}\n{pad}}}"
    assert isinstance(expr, LetExpr)
    v = format_sub_r4(expr.value, indent)
    b = format_expr_r4(expr.body, indent)
    return f"let {expr.name} = {v};\n{pad}{b}"


def check_brick_strict(ast: BrickAST, env: LibraryEnv) -> TypedBrick:
    scope: dict[str, str] = {}
    params: list[tuple[str, str]] = []
    for pname, pty in ast.params:
        if pname in scope:
            raise KernelError("type", "T002_DUP_PARAM", f"Duplicate param: {pname}")
        clean = validate_type(pty, env)
        scope[pname] = clean
        params.append((pname, clean))
    ret_ty = validate_type(ast.return_ty, env)
    default_res = ret_ty if split_result_type(ret_ty) is not None else None
    counter = [0]
    body = check_expr_strict(ast.body, scope, env, ret_ty, default_res, 0, counter)
    if body.ty != ret_ty:
        raise KernelError("type", "T003_RETURN_MISMATCH", f"Return mismatch: expected {ret_ty}, got {body.ty}")
    mhash = compute_hash(ast.name, tuple(params), ret_ty, body)
    return TypedBrick(ast.name, tuple(params), ret_ty, body, counter[0], mhash)


def check_expr_strict(
    expr: Expr,
    scope: dict[str, str],
    env: LibraryEnv,
    expected_ty: str | None,
    default_res: str | None,
    depth: int,
    counter: list[int],
) -> TypedNode:
    if depth > EXPR_DEPTH_MAX:
        raise KernelError("type", "T004_DEPTH", f"Depth exceeds {EXPR_DEPTH_MAX}")
    counter[0] += 1
    if counter[0] > NODE_COUNT_MAX:
        raise KernelError("type", "T005_NODES", f"Node count exceeds {NODE_COUNT_MAX}")
    if isinstance(expr, Hole):
        raise KernelError("hole", "H001_OPEN_HOLE", f"Unfilled hole {expr.hole_id}")
    if isinstance(expr, IntLit):
        if expr.value < INT64_MIN or expr.value > INT64_MAX:
            raise KernelError("type", "T006_INT_RANGE", f"Int64 overflow literal: {expr.value}")
        return TypedNode("int", "Int", (expr.value,))
    if isinstance(expr, BoolLit):
        return TypedNode("bool", "Bool", (expr.value,))
    if isinstance(expr, Var):
        if expr.name not in scope:
            raise KernelError("type", "T007_UNBOUND", f"Unbound identifier: {expr.name}")
        return TypedNode("var", scope[expr.name], (expr.name,))
    if isinstance(expr, Unary):
        want = "Bool" if expr.op == "not" else "Int"
        a = check_expr_strict(expr.arg, scope, env, want, default_res, depth + 1, counter)
        if a.ty != want:
            raise KernelError("type", "T008_MISMATCH", f"Unary {expr.op} expects {want}, got {a.ty}")
        return TypedNode("unary", want, (expr.op, a))
    if isinstance(expr, Bin):
        return check_bin_strict(expr, scope, env, default_res, depth, counter)
    if isinstance(expr, Call):
        return check_call_strict(expr, scope, env, default_res, depth, counter)
    if isinstance(expr, RecordMake):
        return check_record_strict(expr, scope, env, default_res, depth, counter)
    if isinstance(expr, FieldGet):
        return check_field_strict(expr, scope, env, default_res, depth, counter)
    if isinstance(expr, EnumLit):
        return check_enum_strict(expr, env)
    if isinstance(expr, (OkVal, ErrVal)):
        return check_res_strict(expr, scope, env, expected_ty, default_res, depth, counter)
    if isinstance(expr, IfExpr):
        return check_if_strict(expr, scope, env, expected_ty, default_res, depth, counter)
    assert isinstance(expr, LetExpr)
    v = check_expr_strict(expr.value, scope, env, None, default_res, depth + 1, counter)
    nxt = dict(scope)
    nxt[expr.name] = v.ty
    b = check_expr_strict(expr.body, nxt, env, expected_ty, default_res, depth + 1, counter)
    return TypedNode("let", b.ty, (expr.name, v.ty, v, b))


def check_bin_strict(
    expr: Bin, scope: dict[str, str], env: LibraryEnv, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    l = check_expr_strict(expr.left, scope, env, None, default_res, depth + 1, counter)
    r = check_expr_strict(expr.right, scope, env, None, default_res, depth + 1, counter)
    if expr.op in BIN_ARITH_OPS:
        if l.ty != "Int" or r.ty != "Int":
            raise KernelError("type", "T008_MISMATCH", f"{expr.op} expects (Int, Int), got ({l.ty}, {r.ty})")
        return TypedNode("bin", "Int", (expr.op, l, r))
    if expr.op in BIN_ORD_OPS:
        if l.ty != "Int" or r.ty != "Int":
            raise KernelError("type", "T008_MISMATCH", f"{expr.op} expects (Int, Int), got ({l.ty}, {r.ty})")
        return TypedNode("bin", "Bool", (expr.op, l, r))
    if expr.op in BIN_BOOL_OPS:
        if l.ty != "Bool" or r.ty != "Bool":
            raise KernelError("type", "T008_MISMATCH", f"{expr.op} expects (Bool, Bool), got ({l.ty}, {r.ty})")
        return TypedNode("bin", "Bool", (expr.op, l, r))
    if l.ty != r.ty or (l.ty not in {"Int", "Bool"} and l.ty not in env.enums):
        raise KernelError("type", "T008_MISMATCH", f"{expr.op} requires equal Int/Bool/Enum, got ({l.ty}, {r.ty})")
    return TypedNode("bin", "Bool", (expr.op, l, r))


def check_call_strict(
    expr: Call, scope: dict[str, str], env: LibraryEnv, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    if expr.fn_name not in env.sigs:
        raise KernelError("type", "T009_UNKNOWN_FN", f"Unknown brick call: {expr.fn_name}")
    sig = env.sigs[expr.fn_name]
    if len(expr.args) != len(sig.params):
        raise KernelError("type", "T010_ARITY", f"{expr.fn_name} expects {len(sig.params)} args, got {len(expr.args)}")
    typed_args: list[TypedNode] = []
    for (pname, pty), aexpr in zip(sig.params, expr.args):
        an = check_expr_strict(aexpr, scope, env, pty, default_res, depth + 1, counter)
        if an.ty != pty:
            raise KernelError("type", "T008_MISMATCH", f"{expr.fn_name} arg '{pname}' expects {pty}, got {an.ty}")
        typed_args.append(an)
    return TypedNode("call", sig.return_ty, (expr.fn_name, tuple(typed_args)))


def check_record_strict(
    expr: RecordMake, scope: dict[str, str], env: LibraryEnv, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    if expr.type_name not in env.records:
        raise KernelError("type", "T011_UNKNOWN_REC", f"Unknown record: {expr.type_name}")
    rdef = env.records[expr.type_name]
    provided: dict[str, Expr] = {}
    for fname, fval in expr.fields:
        if fname in provided:
            raise KernelError("type", "T012_DUP_FIELD", f"Duplicate field {fname}")
        provided[fname] = fval
    want_names = [f for f, _ in rdef.fields]
    if set(provided.keys()) != set(want_names):
        raise KernelError("type", "T013_FIELDS", f"Record {expr.type_name} field mismatch")
    typed_fields: list[tuple[str, TypedNode]] = []
    for fname, fty in rdef.fields:
        fn = check_expr_strict(provided[fname], scope, env, fty, default_res, depth + 1, counter)
        if fn.ty != fty:
            raise KernelError("type", "T008_MISMATCH", f"{expr.type_name}.{fname} expects {fty}, got {fn.ty}")
        typed_fields.append((fname, fn))
    return TypedNode("record", expr.type_name, (expr.type_name, tuple(typed_fields)))


def check_field_strict(
    expr: FieldGet, scope: dict[str, str], env: LibraryEnv, default_res: str | None, depth: int, counter: list[int]
) -> TypedNode:
    target = check_expr_strict(expr.target, scope, env, None, default_res, depth + 1, counter)
    if target.ty not in env.records:
        raise KernelError("type", "T014_NOT_REC", f"Field .{expr.field_name} on non-record {target.ty}")
    rdef = env.records[target.ty]
    for fname, fty in rdef.fields:
        if fname == expr.field_name:
            return TypedNode("field", fty, (target, fname))
    raise KernelError("type", "T015_NO_FIELD", f"Record {target.ty} has no field '{expr.field_name}'")


def check_enum_strict(expr: EnumLit, env: LibraryEnv) -> TypedNode:
    if expr.enum_name not in env.enums:
        raise KernelError("type", "T016_UNKNOWN_ENUM", f"Unknown enum: {expr.enum_name}")
    edef = env.enums[expr.enum_name]
    if expr.variant_name not in edef.variants:
        raise KernelError("type", "T017_NO_VARIANT", f"Enum {expr.enum_name} has no variant '{expr.variant_name}'")
    return TypedNode("enum", expr.enum_name, (expr.enum_name, expr.variant_name))


def check_res_strict(
    expr: OkVal | ErrVal,
    scope: dict[str, str],
    env: LibraryEnv,
    expected_ty: str | None,
    default_res: str | None,
    depth: int,
    counter: list[int],
) -> TypedNode:
    is_ok = isinstance(expr, OkVal)
    label = "ok" if is_ok else "err"
    rty = expected_ty or default_res
    if rty is None:
        raise KernelError("type", "T018_NO_RES", f"Cannot infer Result type for {label}")
    pair = split_result_type(rty)
    if pair is None:
        raise KernelError("type", "T008_MISMATCH", f"{label} expects Result type, got {rty}")
    want = pair[0] if is_ok else pair[1]
    inner = check_expr_strict(expr.inner, scope, env, want, default_res, depth + 1, counter)
    if inner.ty != want:
        raise KernelError("type", "T008_MISMATCH", f"{label} payload expects {want}, got {inner.ty}")
    return TypedNode(label, rty, (inner,))


def check_if_strict(
    expr: IfExpr,
    scope: dict[str, str],
    env: LibraryEnv,
    expected_ty: str | None,
    default_res: str | None,
    depth: int,
    counter: list[int],
) -> TypedNode:
    c = check_expr_strict(expr.cond, scope, env, "Bool", default_res, depth + 1, counter)
    if c.ty != "Bool":
        raise KernelError("type", "T008_MISMATCH", f"if cond expects Bool, got {c.ty}")
    t = check_expr_strict(expr.then_expr, scope, env, expected_ty, default_res, depth + 1, counter)
    e = check_expr_strict(expr.else_expr, scope, env, expected_ty or t.ty, default_res, depth + 1, counter)
    if t.ty != e.ty:
        raise KernelError("type", "T019_IF_MISMATCH", f"if branches differ: {t.ty} vs {e.ty}")
    return TypedNode("if", t.ty, (c, t, e))


def serialize_node(node: TypedNode) -> dict:
    k, p = node.kind, node.payload
    if k in {"int", "bool", "var"}:
        return {"k": k, "t": node.ty, "v": p[0]}
    if k == "unary":
        return {"k": k, "t": node.ty, "op": p[0], "a": serialize_node(p[1])}
    if k == "bin":
        return {"k": k, "t": node.ty, "op": p[0], "a": serialize_node(p[1]), "b": serialize_node(p[2])}
    if k == "call":
        return {"k": k, "t": node.ty, "fn": p[0], "args": [serialize_node(a) for a in p[1]]}
    if k == "record":
        return {"k": k, "t": node.ty, "fields": [[f, serialize_node(n)] for f, n in p[1]]}
    if k == "field":
        return {"k": k, "t": node.ty, "target": serialize_node(p[0]), "f": p[1]}
    if k == "enum":
        return {"k": k, "t": node.ty, "v": p[1]}
    if k in {"ok", "err"}:
        return {"k": k, "t": node.ty, "v": serialize_node(p[0])}
    if k == "if":
        return {"k": k, "t": node.ty, "c": serialize_node(p[0]), "a": serialize_node(p[1]), "b": serialize_node(p[2])}
    assert k == "let"
    return {"k": k, "t": node.ty, "n": p[0], "bt": p[1], "v": serialize_node(p[2]), "in": serialize_node(p[3])}


def compute_hash(name: str, params: tuple[tuple[str, str], ...], ret_ty: str, body: TypedNode) -> str:
    raw = json.dumps({"brick": name, "params": [list(p) for p in params], "returns": ret_ty, "body": serialize_node(body)}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def checked_i64(val: int, op: str) -> int:
    if val < INT64_MIN or val > INT64_MAX:
        raise KernelError("eval", "E001_OVERFLOW", f"Int64 overflow in {op}: {val}")
    return val


def eval_brick(brick: TypedBrick, args: dict[str, object], env: LibraryEnv) -> object:
    local: dict[str, object] = {}
    for pname, _ in brick.params:
        assert pname in args
        local[pname] = args[pname]
    return eval_node(brick.body, local, env)


def eval_node(node: TypedNode, local: dict[str, object], env: LibraryEnv) -> object:
    k, p = node.kind, node.payload
    if k in {"int", "bool"}:
        return p[0]
    if k == "var":
        return local[p[0]]
    if k == "unary":
        v = eval_node(p[1], local, env)
        return (not bool(v)) if p[0] == "not" else checked_i64(-int(v), "neg")
    if k == "bin":
        return eval_bin(p[0], p[1], p[2], local, env)
    if k == "call":
        callee = env.bricks[p[0]]
        cargs = {pn: eval_node(an, local, env) for (pn, _), an in zip(callee.params, p[1])}
        return eval_brick(callee, cargs, env)
    if k == "record":
        return {"__record__": p[0], **{f: eval_node(n, local, env) for f, n in p[1]}}
    if k == "field":
        rec = eval_node(p[0], local, env)
        assert isinstance(rec, dict)
        return rec[p[1]]
    if k == "enum":
        return {"__enum__": p[0], "variant": p[1]}
    if k == "ok":
        return {"__result__": "Ok", "val": eval_node(p[0], local, env)}
    if k == "err":
        return {"__result__": "Err", "val": eval_node(p[0], local, env)}
    if k == "if":
        return eval_node(p[1], local, env) if eval_node(p[0], local, env) else eval_node(p[2], local, env)
    assert k == "let"
    val = eval_node(p[2], local, env)
    nxt = dict(local)
    nxt[p[0]] = val
    return eval_node(p[3], nxt, env)


def eval_bin(op: str, ln: TypedNode, rn: TypedNode, local: dict[str, object], env: LibraryEnv) -> object:
    if op == "and":
        return False if not eval_node(ln, local, env) else bool(eval_node(rn, local, env))
    if op == "or":
        return True if eval_node(ln, local, env) else bool(eval_node(rn, local, env))
    lv = eval_node(ln, local, env)
    rv = eval_node(rn, local, env)
    if op == "add":
        return checked_i64(int(lv) + int(rv), "add")
    if op == "sub":
        return checked_i64(int(lv) - int(rv), "sub")
    if op == "mul":
        return checked_i64(int(lv) * int(rv), "mul")
    if op == "div":
        if int(rv) <= 0:
            raise KernelError("eval", "E002_DIV", f"div divisor must be > 0, got {rv}")
        return checked_i64(int(lv) // int(rv), "div")
    if op == "mod":
        if int(rv) <= 0:
            raise KernelError("eval", "E003_MOD", f"mod divisor must be > 0, got {rv}")
        return checked_i64(int(lv) % int(rv), "mod")
    if op == "lt":
        return int(lv) < int(rv)
    if op == "le":
        return int(lv) <= int(rv)
    if op == "gt":
        return int(lv) > int(rv)
    if op == "ge":
        return int(lv) >= int(rv)
    return (lv == rv) if op == "eq" else (lv != rv)
