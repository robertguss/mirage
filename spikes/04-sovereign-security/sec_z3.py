from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass

from sec_ast import (
    INT64_MAX,
    INT64_MIN,
    LOOP_FUEL_MAX,
    SecEnv,
    SecError,
    TypedBrick,
    TypedNode,
    split_result_type,
    split_wrapped_type,
)

Z3_TIMEOUT_MS_MAX = 5000


def resolve_z3_bin() -> str:
    env_bin = os.environ.get("MIRAGE_Z3")
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    found = shutil.which("z3")
    if found:
        return found
    fallback = "/home/exedev/.verus/verus-x86-linux/z3"
    assert os.path.isfile(fallback), "z3 binary not found in PATH or MIRAGE_Z3"
    return fallback


@dataclass
class SmtState:
    env: SecEnv
    decls: list[str]
    obligations: list[tuple[str, str, str]]
    ret_err_sort: str | None = None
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


def smt_sort(raw_ty: str, env: SecEnv) -> str:
    _, ty = split_wrapped_type(raw_ty)
    if ty in {"Int", "Budget"}:
        return "Int"
    if ty == "Bool":
        return "Bool"
    if ty == "Bytes":
        return "(Array Int Int)"
    if ty in env.records or ty in env.enums:
        return ty
    pair = split_result_type(ty)
    assert pair is not None, f"Unsupported SMT type: {raw_ty}"
    return f"Res_{smt_name(pair[0])}_{smt_name(pair[1])}"


def smt_name(raw_ty: str) -> str:
    _, ty = split_wrapped_type(raw_ty)
    return ty.replace("<", "_").replace(">", "").replace(",", "_").replace(" ", "")


def collect_result_types(env: SecEnv, brick: TypedBrick) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add_ty(ty: str) -> None:
        p = split_result_type(ty)
        if p is not None:
            key = f"{smt_name(p[0])}_{smt_name(p[1])}"
            if key not in seen:
                seen.add(key)
                pairs.append(p)

    add_ty(brick.return_ty)
    for b in env.builtins.values():
        add_ty(b.return_ty)
    return pairs


def emit_decls(env: SecEnv, brick: TypedBrick) -> list[str]:
    lines = ["(set-logic ALL)", "(declare-fun byte_len ((Array Int Int)) Int)"]
    for edef in env.enums.values():
        ctors = " ".join(f"({edef.name}_{v})" for v in edef.variants)
        lines.append(f"(declare-datatype {edef.name} ({ctors}))")
    for rdef in env.records.values():
        fields = " ".join(f"({rdef.name}_{f} {smt_sort(ft, env)})" for f, ft in rdef.fields)
        lines.append(f"(declare-datatype {rdef.name} ((mk_{rdef.name} {fields})))")
    for ok_t, err_t in collect_result_types(env, brick):
        rname = f"Res_{smt_name(ok_t)}_{smt_name(err_t)}"
        lines.append(
            f"(declare-datatype {rname} (({rname}_Ok ({rname}_ok_val {smt_sort(ok_t, env)})) "
            f"({rname}_Err ({rname}_err_val {smt_sort(err_t, env)}))))"
        )
    return lines


def add_i64_check(st: SmtState, path: tuple[str, ...], expr_smt: str, tag: str) -> None:
    g = smt_and(path)
    ok = f"(and (>= {expr_smt} {smt_int(INT64_MIN)}) (<= {expr_smt} {smt_int(INT64_MAX)}))"
    st.obligations.append((f"safety_overflow_{tag}", f"(=> {g} {ok})", f"Int64 overflow check on {tag}"))


def lower_node(node: TypedNode, vmap: dict[str, str], path: tuple[str, ...], st: SmtState) -> tuple[str, tuple[str, ...]]:
    k, p = node.kind, node.payload
    if k == "int":
        return (smt_int(p[0]), path)
    if k == "bool":
        return ("true" if p[0] else "false", path)
    if k == "var":
        return (vmap[p[0]], path)
    if k == "enum":
        return (f"{p[0]}_{p[1]}", path)
    if k == "unary":
        a, path = lower_node(p[1], vmap, path, st)
        if p[0] == "not":
            return (f"(not {a})", path)
        res = f"(- {a})"
        add_i64_check(st, path, res, "neg")
        return (res, path)
    if k == "bin":
        return lower_bin(p[0], p[1], p[2], vmap, path, st)
    if k == "field":
        t, path = lower_node(p[0], vmap, path, st)
        return (f"({p[0].ty}_{p[1]} {t})", path)
    if k == "record":
        vals: list[str] = []
        for _, fn in p[1]:
            fv, path = lower_node(fn, vmap, path, st)
            vals.append(fv)
        return (f"(mk_{p[0]} {' '.join(vals)})", path)
    if k in {"ok", "err"}:
        iv, path = lower_node(p[0], vmap, path, st)
        rname = smt_sort(node.ty, st.env)
        ctor = f"{rname}_Ok" if k == "ok" else f"{rname}_Err"
        return (f"({ctor} {iv})", path)
    if k == "try":
        iv, path = lower_node(p[0], vmap, path, st)
        rname = smt_sort(p[0].ty, st.env)
        is_ok = f"((_ is {rname}_Ok) {iv})"
        return (f"({rname}_ok_val {iv})", path + (is_ok,))
    if k == "call":
        return lower_call(p[0], p[1], vmap, path, st)
    if k == "if":
        return lower_if(p[0], p[1], p[2], node.ty, vmap, path, st)
    if k == "let":
        vv, path = lower_node(p[1], vmap, path, st)
        lv = st.fresh(f"let_{p[0]}")
        st.decls.append(f"(declare-const {lv} {smt_sort(p[1].ty, st.env)})")
        st.decls.append(f"(assert (= {lv} {vv}))")
        nv = dict(vmap)
        nv[p[0]] = lv
        return lower_node(p[2], nv, path, st)
    assert k == "for"
    return lower_for(p, node.ty, vmap, path, st)


def lower_bin(
    op: str, ln: TypedNode, rn: TypedNode, vmap: dict[str, str], path: tuple[str, ...], st: SmtState
) -> tuple[str, tuple[str, ...]]:
    if op == "and":
        ls, path = lower_node(ln, vmap, path, st)
        lv = st.fresh("andl")
        st.decls.append(f"(declare-const {lv} Bool)")
        st.decls.append(f"(assert (= {lv} {ls}))")
        rs, _ = lower_node(rn, vmap, path + (lv,), st)
        return (f"(and {lv} {rs})", path)
    if op == "or":
        ls, path = lower_node(ln, vmap, path, st)
        lv = st.fresh("orl")
        st.decls.append(f"(declare-const {lv} Bool)")
        st.decls.append(f"(assert (= {lv} {ls}))")
        rs, _ = lower_node(rn, vmap, path + (f"(not {lv})",), st)
        return (f"(or {lv} {rs})", path)
    ls, path = lower_node(ln, vmap, path, st)
    rs, path = lower_node(rn, vmap, path, st)
    if op in {"add", "sub", "mul"}:
        sym = {"add": "+", "sub": "-", "mul": "*"}[op]
        ex = f"({sym} {ls} {rs})"
        add_i64_check(st, path, ex, op)
        return (ex, path)
    if op in {"div", "mod"}:
        g = smt_and(path)
        st.obligations.append((f"safety_{op}_pos", f"(=> {g} (> {rs} 0))", f"Divisor in {op} must be > 0"))
        ex = f"({op} {ls} {rs})"
        add_i64_check(st, path, ex, op)
        return (ex, path)
    if op == "ne":
        return (f"(not (= {ls} {rs}))", path)
    smap = {"eq": "=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
    return (f"({smap[op]} {ls} {rs})", path)


def lower_call(
    fn_name: str, args: tuple[TypedNode, ...], vmap: dict[str, str], path: tuple[str, ...], st: SmtState
) -> tuple[str, tuple[str, ...]]:
    avals: list[str] = []
    for a in args:
        av, path = lower_node(a, vmap, path, st)
        avals.append(av)
    g = smt_and(path)
    if fn_name == "byte_len":
        return (f"(byte_len {avals[0]})", path)
    if fn_name == "byte_get":
        st.obligations.append(
            ("safety_byte_bounds", f"(=> {g} (and (>= {avals[1]} 0) (< {avals[1]} (byte_len {avals[0]}))))", "byte_get index must satisfy 0 <= idx < byte_len(raw)")
        )
        bv = st.fresh("byte")
        st.decls.append(f"(declare-const {bv} Int)")
        st.decls.append(f"(assert (= {bv} (select {avals[0]} {avals[1]})))")
        st.decls.append(f"(assert (and (>= {bv} 0) (<= {bv} 255)))")
        return (bv, path)
    if fn_name == "budget_left":
        return (avals[0], path)
    if fn_name in {"llm_fast", "llm_frontier"}:
        cost = st.env.builtins[fn_name].budget_cost
        st.obligations.append(
            (f"Z010_BUDGET_GUARD_{fn_name}", f"(=> {g} (>= {avals[0]} {cost}))", f"Must guard budget_left(b) >= {cost} before calling {fn_name}")
        )
        sv = st.fresh(fn_name)
        st.decls.append(f"(declare-const {sv} LlmStep)")
        st.decls.append(f"(assert (= (LlmStep_rem_budget {sv}) (- {avals[0]} {cost})))")
        return (sv, path)
    if fn_name == "endorse_allowlist2":
        rname = smt_sort(st.env.builtins[fn_name].return_ty, st.env)
        cond = f"(or (= {avals[0]} {avals[1]}) (= {avals[0]} {avals[2]}))"
        return (f"(ite {cond} ({rname}_Ok {avals[0]}) ({rname}_Err PolicyErr_VendorNotApproved))", path)
    if fn_name == "endorse_range":
        rname = smt_sort(st.env.builtins[fn_name].return_ty, st.env)
        cond = f"(and (>= {avals[0]} {avals[1]}) (<= {avals[0]} {avals[2]}))"
        return (f"(ite {cond} ({rname}_Ok {avals[0]}) ({rname}_Err PolicyErr_AmountOutOfBounds))", path)
    assert fn_name == "redact_pii"
    return ("0", path)


def lower_if(
    cn: TypedNode, tn: TypedNode, en: TypedNode, ty: str, vmap: dict[str, str], path: tuple[str, ...], st: SmtState
) -> tuple[str, tuple[str, ...]]:
    c, path = lower_node(cn, vmap, path, st)
    cv = st.fresh("cond")
    st.decls.append(f"(declare-const {cv} Bool)")
    st.decls.append(f"(assert (= {cv} {c}))")
    tv, _ = lower_node(tn, vmap, path + (cv,), st)
    ev, _ = lower_node(en, vmap, path + (f"(not {cv})",), st)
    out = st.fresh("ifv")
    st.decls.append(f"(declare-const {out} {smt_sort(ty, st.env)})")
    st.decls.append(f"(assert (= {out} (ite {cv} {tv} {ev})))")
    return (out, path)


def lower_for(p: tuple, ty: str, vmap: dict[str, str], path: tuple[str, ...], st: SmtState) -> tuple[str, tuple[str, ...]]:
    idx_name, s_node, e_node, acc_name, init_node, body_node = p
    sv, path = lower_node(s_node, vmap, path, st)
    ev, path = lower_node(e_node, vmap, path, st)
    iv, path = lower_node(init_node, vmap, path, st)
    g = smt_and(path)
    st.obligations.append(
        ("F001_FUEL_BOUND", f"(=> {g} (and (>= {sv} 0) (<= {sv} {ev}) (<= (- {ev} {sv}) {LOOP_FUEL_MAX})))", f"for-loop must satisfy 0 <= start <= end and end - start <= {LOOP_FUEL_MAX}")
    )
    i_var = st.fresh(f"idx_{idx_name}")
    a_var = st.fresh(f"acc_{acc_name}")
    st.decls.append(f"(declare-const {i_var} Int)")
    st.decls.append(f"(declare-const {a_var} {smt_sort(ty, st.env)})")
    loop_path = path + (f"(>= {i_var} {sv})", f"(< {i_var} {ev})", f"(>= {sv} 0)", f"(<= (- {ev} {sv}) {LOOP_FUEL_MAX})")
    if ty == "Int":
        hi_i = f"(+ 1000000000 (* (- {i_var} {sv}) 1000000))"
        hi_next = f"(+ 1000000000 (* (- (+ {i_var} 1) {sv}) 1000000))"
        st.obligations.append(("safety_loop_init_range", f"(=> {g} (and (>= {iv} 0) (<= {iv} 1000000000)))", "Loop Int accumulator init must be in [0, 1e9]"))
        loop_path = loop_path + (f"(>= {a_var} 0)", f"(<= {a_var} {hi_i})")
    nv = dict(vmap)
    nv[idx_name] = i_var
    nv[acc_name] = a_var
    bv, bpath = lower_node(body_node, nv, loop_path, st)
    if ty == "Int":
        st.obligations.append(
            ("safety_loop_step_range", f"(=> {smt_and(bpath)} (and (>= {bv} 0) (<= {bv} {hi_next})))", "Loop Int accumulator step must stay bounded within linear growth")
        )
    res_var = st.fresh("for_res")
    st.decls.append(f"(declare-const {res_var} {smt_sort(ty, st.env)})")
    if ty == "Int":
        st.decls.append(f"(assert (and (>= {res_var} 0) (<= {res_var} 1300000000)))")
    return (res_var, path)


def run_z3_script(script: str) -> tuple[str, str]:
    z3_bin = resolve_z3_bin()
    proc = subprocess.run(
        [z3_bin, f"-T:{Z3_TIMEOUT_MS_MAX // 1000}", "-in"],
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if len(lines) == 0:
        raise SecError("z3", "Z001_SOLVER_CRASH", f"Z3 empty output: {proc.stderr.strip()}")
    return (lines[0], "\n".join(lines[1:]))


def verify_brick_z3(
    brick: TypedBrick,
    env: SecEnv,
    preconds: tuple[str, ...],
    postconds: tuple[tuple[str, str, str], ...],
) -> dict[str, object]:
    t0 = time.perf_counter()
    st = SmtState(env, emit_decls(env, brick), [])
    vmap: dict[str, str] = {}
    for pname, pty in brick.params:
        st.decls.append(f"(declare-const {pname} {smt_sort(pty, env)})")
        vmap[pname] = pname
    for pre in preconds:
        st.decls.append(f"(assert {pre})")
    res_smt, final_path = lower_node(brick.body, vmap, (), st)
    res_var = "_result"
    st.decls.append(f"(declare-const {res_var} {smt_sort(brick.return_ty, env)})")
    st.decls.append(f"(assert (= {res_var} {res_smt}))")
    for ob_name, ob_expr, ob_hint in postconds:
        st.obligations.append((ob_name, f"(=> {smt_and(final_path)} {ob_expr})", ob_hint))
    base_script = "\n".join(st.decls)
    for ob_name, ob_formula, ob_hint in st.obligations:
        q = f"{base_script}\n(assert (not {ob_formula}))\n(check-sat)\n(get-model)\n"
        verdict, raw = run_z3_script(q)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if verdict == "unknown" or verdict == "timeout":
            return {
                "proved": False,
                "code": "Z009_SOLVER_TIMEOUT",
                "obligation": ob_name,
                "hint": f"Z3 timed out on {ob_name}; AST preserved (never shrunk).",
                "elapsed_ms": elapsed_ms,
            }
        if verdict != "unsat":
            code = "Z010_BUDGET_OVERRUN" if ob_name.startswith("Z010_") else ("F001_FUEL_EXCEEDED" if ob_name.startswith("F001_") else "Z003_SAFETY_FAIL")
            model_snip = "\n".join(raw.splitlines()[:14])
            return {
                "proved": False,
                "code": code,
                "obligation": ob_name,
                "hint": ob_hint,
                "counterexample": model_snip,
                "elapsed_ms": elapsed_ms,
            }
    return {"proved": True, "obligations": len(st.obligations), "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
