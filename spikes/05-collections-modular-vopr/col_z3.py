from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass

from col_ast import (
    INT64_MAX,
    INT64_MIN,
    LOOP_FUEL_MAX,
    ColEnv,
    ColError,
    TypedBrick,
    TypedNode,
    split_result_type,
)

Z3_TIMEOUT_MS_MAX = 4000
INLINE_DEPTH_MAX = 12


def resolve_z3_bin() -> str:
    env_bin = os.environ.get("MIRAGE_Z3")
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    found = shutil.which("z3")
    if found:
        return found
    fallback = "/home/exedev/.verus/verus-x86-linux/z3"
    assert os.path.isfile(fallback), "z3 binary not found"
    return fallback


@dataclass
class SmtState5:
    env: ColEnv
    modular: bool
    decls: list[str]
    obligations: list[tuple[str, str, str]]
    declared_ufs: set[str]
    idx: int = 0

    def fresh(self, prefix: str) -> str:
        self.idx += 1
        return f"_{prefix}_{self.idx}"


def smt_int(n: int) -> str:
    return f"(- {-n})" if n < 0 else str(n)


def smt_and(conds: tuple[str, ...]) -> str:
    if len(conds) == 0:
        return "true"
    if len(conds) == 1:
        return conds[0]
    return f"(and {' '.join(conds)})"


def smt_str(s: str) -> str:
    esc = s.replace('"', '""')
    return f'"{esc}"'


def smt_sort(ty: str, env: ColEnv) -> str:
    if ty == "Int":
        return "Int"
    if ty == "Bool":
        return "Bool"
    if ty == "Str":
        return "String"
    if ty in env.enums or ty in env.records:
        return ty
    pair = split_result_type(ty)
    assert pair is not None, f"Unsupported scalar SMT sort: {ty}"
    return f"Res_{pair[0]}_{pair[1]}"


def emit_scalar_decls(env: ColEnv, brick: TypedBrick) -> list[str]:
    lines = ["(set-logic ALL)"]
    for edef in env.enums.values():
        ctors = " ".join(f"({edef.name}_{v})" for v in edef.variants)
        lines.append(f"(declare-datatype {edef.name} ({ctors}))")
    pair = split_result_type(brick.return_ty)
    if pair is not None:
        rn = f"Res_{pair[0]}_{pair[1]}"
        lines.append(
            f"(declare-datatype {rn} (({rn}_Ok ({rn}_ok_val {smt_sort(pair[0], env)})) ({rn}_Err ({rn}_err_val {smt_sort(pair[1], env)}))))"
        )
    return lines


def add_i64_ob(st: SmtState5, path: tuple[str, ...], expr_smt: str, tag: str) -> None:
    g = smt_and(path)
    ok = f"(and (>= {expr_smt} {smt_int(INT64_MIN)}) (<= {expr_smt} {smt_int(INT64_MAX)}))"
    st.obligations.append((f"safety_overflow_{tag}", f"(=> {g} {ok})", f"Int64 overflow check on {tag}"))


def lower_scalar(node: TypedNode, vmap: dict[str, str], path: tuple[str, ...], depth: int, st: SmtState5) -> str:
    k, p = node.kind, node.payload
    if k == "int":
        return smt_int(p[0])
    if k == "bool":
        return "true" if p[0] else "false"
    if k == "str":
        return smt_str(p[0])
    if k == "var":
        return vmap[p[0]]
    if k == "enum":
        return f"{p[0]}_{p[1]}"
    if k == "unary":
        a = lower_scalar(p[1], vmap, path, depth, st)
        if p[0] == "not":
            return f"(not {a})"
        res = f"(- {a})"
        add_i64_ob(st, path, res, "neg")
        return res
    if k == "bin":
        return lower_bin(p[0], p[1], p[2], vmap, path, depth, st)
    if k == "call":
        return lower_call(p[0], p[1], vmap, path, depth, st)
    if k == "if":
        return lower_if(p[0], p[1], p[2], node.ty, vmap, path, depth, st)
    if k == "let":
        vv = lower_scalar(p[1], vmap, path, depth, st)
        lv = st.fresh(f"let_{p[0]}")
        st.decls.append(f"(declare-const {lv} {smt_sort(p[1].ty, st.env)})")
        st.decls.append(f"(assert (= {lv} {vv}))")
        nv = dict(vmap)
        nv[p[0]] = lv
        return lower_scalar(p[2], nv, path, depth, st)
    assert k == "for"
    return lower_for_scalar(p, node.ty, vmap, path, depth, st)


def lower_bin(op: str, ln: TypedNode, rn: TypedNode, vmap: dict[str, str], path: tuple[str, ...], depth: int, st: SmtState5) -> str:
    if op == "and":
        ls = lower_scalar(ln, vmap, path, depth, st)
        lv = st.fresh("andl")
        st.decls.append(f"(declare-const {lv} Bool)")
        st.decls.append(f"(assert (= {lv} {ls}))")
        rs = lower_scalar(rn, vmap, path + (lv,), depth, st)
        return f"(and {lv} {rs})"
    if op == "or":
        ls = lower_scalar(ln, vmap, path, depth, st)
        lv = st.fresh("orl")
        st.decls.append(f"(declare-const {lv} Bool)")
        st.decls.append(f"(assert (= {lv} {ls}))")
        rs = lower_scalar(rn, vmap, path + (f"(not {lv})",), depth, st)
        return f"(or {lv} {rs})"
    ls = lower_scalar(ln, vmap, path, depth, st)
    rs = lower_scalar(rn, vmap, path, depth, st)
    if op in {"add", "sub", "mul"}:
        sym = {"add": "+", "sub": "-", "mul": "*"}[op]
        ex = f"({sym} {ls} {rs})"
        add_i64_ob(st, path, ex, op)
        return ex
    if op in {"div", "mod"}:
        g = smt_and(path)
        st.obligations.append((f"safety_{op}_pos", f"(=> {g} (> {rs} 0))", f"{op} divisor must be > 0"))
        ex = f"({op} {ls} {rs})"
        add_i64_ob(st, path, ex, op)
        return ex
    if op == "ne":
        return f"(not (= {ls} {rs}))"
    smap = {"eq": "=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
    return f"({smap[op]} {ls} {rs})"


def lower_call(fn: str, args: tuple[TypedNode, ...], vmap: dict[str, str], path: tuple[str, ...], depth: int, st: SmtState5) -> str:
    avals = [lower_scalar(a, vmap, path, depth, st) for a in args]
    if fn == "str_len":
        return f"(str.len {avals[0]})"
    if fn == "str_starts_with":
        return f"(str.prefixof {avals[1]} {avals[0]})"
    if fn == "str_contains":
        return f"(str.contains {avals[0]} {avals[1]})"
    if fn == "str_concat":
        return f"(str.++ {avals[0]} {avals[1]})"
    assert fn in st.env.helper_sigs, f"Unsupported call in scalar Z3: {fn}"
    sig = st.env.helper_sigs[fn]
    if st.modular:
        if fn not in st.declared_ufs:
            psorts = " ".join(smt_sort(pt, st.env) for _, pt in sig.params)
            st.decls.append(f"(declare-fun uf_{fn} ({psorts}) {smt_sort(sig.return_ty, st.env)})")
            st.declared_ufs.add(fn)
        rv = st.fresh(f"mod_{fn}")
        st.decls.append(f"(declare-const {rv} {smt_sort(sig.return_ty, st.env)})")
        st.decls.append(f"(assert (= {rv} (uf_{fn} {' '.join(avals)})))")
        g = smt_and(path)
        for tmpl in sig.summary_smt:
            inst = tmpl.replace("$ret", rv)
            for idx, (pn, _) in enumerate(sig.params):
                inst = inst.replace(f"${pn}", avals[idx])
            st.decls.append(f"(assert (=> {g} {inst}))")
        return rv
    if depth >= INLINE_DEPTH_MAX:
        raise ColError("z3", "Z005_DEPTH", f"Inlining depth exceeded at {fn}")
    callee = st.env.helpers[fn]
    cmap: dict[str, str] = {}
    for (pn, pt), av in zip(callee.params, avals):
        cv = st.fresh(f"in_{fn}_{pn}")
        st.decls.append(f"(declare-const {cv} {smt_sort(pt, st.env)})")
        st.decls.append(f"(assert (= {cv} {av}))")
        cmap[pn] = cv
    return lower_scalar(callee.body, cmap, path, depth + 1, st)


def lower_if(
    cn: TypedNode, tn: TypedNode, en: TypedNode, ty: str, vmap: dict[str, str], path: tuple[str, ...], depth: int, st: SmtState5
) -> str:
    c = lower_scalar(cn, vmap, path, depth, st)
    cv = st.fresh("cond")
    st.decls.append(f"(declare-const {cv} Bool)")
    st.decls.append(f"(assert (= {cv} {c}))")
    tv = lower_scalar(tn, vmap, path + (cv,), depth, st)
    ev = lower_scalar(en, vmap, path + (f"(not {cv})",), depth, st)
    out = st.fresh("ifv")
    st.decls.append(f"(declare-const {out} {smt_sort(ty, st.env)})")
    st.decls.append(f"(assert (= {out} (ite {cv} {tv} {ev})))")
    return out


def lower_for_scalar(p: tuple, ty: str, vmap: dict[str, str], path: tuple[str, ...], depth: int, st: SmtState5) -> str:
    idx_name, sn, en, acc_name, init_n, body_n = p
    sv = lower_scalar(sn, vmap, path, depth, st)
    ev = lower_scalar(en, vmap, path, depth, st)
    iv = lower_scalar(init_n, vmap, path, depth, st)
    g = smt_and(path)
    st.obligations.append(("F001_FUEL", f"(=> {g} (and (>= {sv} 0) (<= {sv} {ev}) (<= (- {ev} {sv}) {LOOP_FUEL_MAX})))", f"Loop fuel <= {LOOP_FUEL_MAX}"))
    i_var = st.fresh(f"i_{idx_name}")
    a_var = st.fresh(f"a_{acc_name}")
    st.decls.append(f"(declare-const {i_var} Int)")
    st.decls.append(f"(declare-const {a_var} {smt_sort(ty, st.env)})")
    lpath = path + (f"(>= {i_var} {sv})", f"(< {i_var} {ev})")
    nv = dict(vmap)
    nv[idx_name] = i_var
    nv[acc_name] = a_var
    lower_scalar(body_n, nv, lpath, depth, st)
    rv = st.fresh("fres")
    st.decls.append(f"(declare-const {rv} {smt_sort(ty, st.env)})")
    return rv


def run_z3_cmd(script: str, timeout_ms: int = Z3_TIMEOUT_MS_MAX) -> tuple[str, str]:
    z3_bin = resolve_z3_bin()
    t_sec = max(1, timeout_ms // 1000)
    proc = subprocess.run([z3_bin, f"-T:{t_sec}", "-in"], input=script, text=True, capture_output=True, check=False)
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if len(lines) == 0:
        return ("timeout", proc.stderr.strip())
    return (lines[0], "\n".join(lines[1:]))


def verify_z3_s5(
    brick: TypedBrick,
    env: ColEnv,
    preconds: tuple[str, ...],
    postconds: tuple[tuple[str, str, str], ...],
    modular: bool = True,
    timeout_ms: int = Z3_TIMEOUT_MS_MAX,
) -> dict[str, object]:
    t0 = time.perf_counter()
    st = SmtState5(env, modular, emit_scalar_decls(env, brick), [], set())
    vmap: dict[str, str] = {}
    for pn, pt in brick.params:
        st.decls.append(f"(declare-const {pn} {smt_sort(pt, env)})")
        vmap[pn] = pn
    for pre in preconds:
        st.decls.append(f"(assert {pre})")
    res_smt = lower_scalar(brick.body, vmap, (), 0, st)
    st.decls.append(f"(declare-const _result {smt_sort(brick.return_ty, env)})")
    st.decls.append(f"(assert (= _result {res_smt}))")
    for ob_name, ob_expr, ob_hint in postconds:
        st.obligations.append((ob_name, ob_expr, ob_hint))
    base = "\n".join(st.decls)
    for ob_name, ob_formula, ob_hint in st.obligations:
        q = f"{base}\n(assert (not {ob_formula}))\n(check-sat)\n(get-model)\n"
        verdict, raw = run_z3_cmd(q, timeout_ms)
        ms = int((time.perf_counter() - t0) * 1000)
        if verdict in {"unknown", "timeout"}:
            return {"proved": False, "code": "Z009_SOLVER_TIMEOUT", "obligation": ob_name, "hint": f"Z3 timeout on {ob_name}; AST preserved.", "elapsed_ms": ms}
        if verdict != "unsat":
            return {"proved": False, "code": "Z003_CONTRACT_FAIL", "obligation": ob_name, "hint": ob_hint, "counterexample": "\n".join(raw.splitlines()[:12]), "elapsed_ms": ms}
    return {"proved": True, "modular": modular, "obligations": len(st.obligations), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
