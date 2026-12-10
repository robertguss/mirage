from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

from ir import INT64_MAX, INT64_MIN, SpikeError, TypeEnv, TypedBrick, TypedNode, split_result_type
from tasks import TaskSpec

Z3_BIN_DEFAULT = "/home/exedev/.verus/verus-x86-linux/z3"
Z3_TIMEOUT_MS_MAX = 5000


@dataclass
class SmtBuilder:
    tenv: TypeEnv
    decls: list[str]
    obligations: list[tuple[str, str]]
    fresh_idx: int = 0

    def fresh(self, prefix: str) -> str:
        self.fresh_idx += 1
        return f"_{prefix}_{self.fresh_idx}"


def smt_sort(ty: str, tenv: TypeEnv) -> str:
    if ty == "Int":
        return "Int"
    if ty == "Bool":
        return "Bool"
    if ty == "Bytes":
        return "(Array Int Int)"
    if ty in tenv.records or ty in tenv.enums:
        return ty
    pair = split_result_type(ty)
    assert pair is not None
    return "ResTy"


def emit_datatype_decls(tenv: TypeEnv, return_ty: str) -> list[str]:
    lines: list[str] = ["(declare-fun byte_len ((Array Int Int)) Int)"]
    for edef in tenv.enums.values():
        ctors = " ".join(f"({edef.name}_{v})" for v in edef.variants)
        lines.append(f"(declare-datatype {edef.name} ({ctors}))")
    ordered_records = order_records(tenv)
    for rdef in ordered_records:
        fields = " ".join(f"({rdef.name}_{f} {smt_sort(ft, tenv)})" for f, ft in rdef.fields)
        lines.append(f"(declare-datatype {rdef.name} ((mk_{rdef.name} {fields})))")
    pair = split_result_type(return_ty)
    assert pair is not None
    ok_sort = smt_sort(pair[0], tenv)
    err_sort = smt_sort(pair[1], tenv)
    lines.append(f"(declare-datatype ResTy ((Res_Ok (res_ok_val {ok_sort})) (Res_Err (res_err_val {err_sort}))))")
    return lines


def order_records(tenv: TypeEnv) -> list:
    out: list = []
    seen: set[str] = set()
    for _ in range(len(tenv.records) + 1):
        for name, rdef in tenv.records.items():
            if name in seen:
                continue
            deps = [ft for _, ft in rdef.fields if ft in tenv.records]
            if all(d in seen for d in deps):
                out.append(rdef)
                seen.add(name)
    assert len(out) == len(tenv.records)
    return out


def smt_int(n: int) -> str:
    if n < 0:
        return f"(- {-n})"
    return str(n)


def smt_and(conds: tuple[str, ...]) -> str:
    if len(conds) == 0:
        return "true"
    if len(conds) == 1:
        return conds[0]
    return f"(and {' '.join(conds)})"


def add_int64_check(builder: SmtBuilder, path: tuple[str, ...], expr_smt: str, tag: str) -> None:
    guard = smt_and(path)
    in_range = f"(and (>= {expr_smt} {smt_int(INT64_MIN)}) (<= {expr_smt} {smt_int(INT64_MAX)}))"
    builder.obligations.append((f"safety_overflow_{tag}", f"(=> {guard} {in_range})"))


def lower_node(node: TypedNode, env: dict[str, str], path: tuple[str, ...], builder: SmtBuilder) -> str:
    k = node.kind
    p = node.payload
    if k == "int":
        return smt_int(p[0])
    if k == "bool":
        return "true" if p[0] else "false"
    if k == "var":
        return env[p[0]]
    if k == "unary":
        a = lower_node(p[1], env, path, builder)
        if p[0] == "not":
            return f"(not {a})"
        res = f"(- {a})"
        add_int64_check(builder, path, res, "neg")
        return res
    if k == "bin":
        return lower_bin(p[0], p[1], p[2], env, path, builder)
    if k == "byte_len":
        b = lower_node(p[0], env, path, builder)
        return f"(byte_len {b})"
    if k == "byte_get":
        b = lower_node(p[0], env, path, builder)
        idx = lower_node(p[1], env, path, builder)
        guard = smt_and(path)
        bounds = f"(and (>= {idx} 0) (< {idx} (byte_len {b})))"
        builder.obligations.append(("safety_byte_get_bounds", f"(=> {guard} {bounds})"))
        elem = f"(select {b} {idx})"
        v = builder.fresh("byte")
        builder.decls.append(f"(declare-const {v} Int)")
        builder.decls.append(f"(assert (= {v} {elem}))")
        builder.decls.append(f"(assert (and (>= {v} 0) (<= {v} 255)))")
        return v
    if k == "record":
        vals = [lower_node(n, env, path, builder) for _, n in p[1]]
        return f"(mk_{p[0]} {' '.join(vals)})"
    if k == "field":
        t = lower_node(p[0], env, path, builder)
        return f"({p[0].ty}_{p[1]} {t})"
    if k == "enum":
        return f"{p[0]}_{p[1]}"
    if k == "ok":
        return f"(Res_Ok {lower_node(p[0], env, path, builder)})"
    if k == "err":
        return f"(Res_Err {lower_node(p[0], env, path, builder)})"
    if k == "if":
        c = lower_node(p[0], env, path, builder)
        c_var = builder.fresh("cond")
        builder.decls.append(f"(declare-const {c_var} Bool)")
        builder.decls.append(f"(assert (= {c_var} {c}))")
        t_val = lower_node(p[1], env, path + (c_var,), builder)
        e_val = lower_node(p[2], env, path + (f"(not {c_var})",), builder)
        out = builder.fresh("ifv")
        builder.decls.append(f"(declare-const {out} {smt_sort(node.ty, builder.tenv)})")
        builder.decls.append(f"(assert (= {out} (ite {c_var} {t_val} {e_val})))")
        return out
    assert k == "let"
    val_smt = lower_node(p[2], env, path, builder)
    v = builder.fresh(f"let_{p[0]}")
    builder.decls.append(f"(declare-const {v} {smt_sort(p[1], builder.tenv)})")
    builder.decls.append(f"(assert (= {v} {val_smt}))")
    nxt = dict(env)
    nxt[p[0]] = v
    return lower_node(p[3], nxt, path, builder)


def lower_bin(
    op: str, left_n: TypedNode, right_n: TypedNode, env: dict[str, str], path: tuple[str, ...], builder: SmtBuilder
) -> str:
    if op == "and":
        ls = lower_node(left_n, env, path, builder)
        lv = builder.fresh("andl")
        builder.decls.append(f"(declare-const {lv} Bool)")
        builder.decls.append(f"(assert (= {lv} {ls}))")
        rs = lower_node(right_n, env, path + (lv,), builder)
        return f"(and {lv} {rs})"
    if op == "or":
        ls = lower_node(left_n, env, path, builder)
        lv = builder.fresh("orl")
        builder.decls.append(f"(declare-const {lv} Bool)")
        builder.decls.append(f"(assert (= {lv} {ls}))")
        rs = lower_node(right_n, env, path + (f"(not {lv})",), builder)
        return f"(or {lv} {rs})"
    ls = lower_node(left_n, env, path, builder)
    rs = lower_node(right_n, env, path, builder)
    if op in {"add", "sub", "mul"}:
        sym = {"add": "+", "sub": "-", "mul": "*"}[op]
        expr_smt = f"({sym} {ls} {rs})"
        add_int64_check(builder, path, expr_smt, op)
        return expr_smt
    if op in {"div", "mod"}:
        guard = smt_and(path)
        builder.obligations.append((f"safety_{op}_pos_divisor", f"(=> {guard} (> {rs} 0))"))
        expr_smt = f"({op} {ls} {rs})"
        add_int64_check(builder, path, expr_smt, op)
        return expr_smt
    if op == "ne":
        return f"(not (= {ls} {rs}))"
    sym_map = {"eq": "=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
    return f"({sym_map[op]} {ls} {rs})"


def run_z3_query(smt_script: str) -> tuple[str, str]:
    z3_bin = os.environ.get("MIRAGE_Z3", Z3_BIN_DEFAULT)
    assert os.path.isfile(z3_bin)
    proc = subprocess.run(
        [z3_bin, f"-T:{Z3_TIMEOUT_MS_MAX // 1000}", "-in"],
        input=smt_script,
        text=True,
        capture_output=True,
        check=False,
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if len(lines) == 0:
        raise SpikeError("z3", "Z001_SOLVER_CRASH", f"Z3 produced empty output: {proc.stderr.strip()}")
    verdict = lines[0]
    rest = "\n".join(lines[1:])
    return (verdict, rest)


def verify_brick_z3(brick: TypedBrick, task: TaskSpec) -> dict[str, object]:
    assert brick.name == task.brick_name
    builder = SmtBuilder(task.tenv, [], [])
    prelude = ["(set-logic ALL)"] + emit_datatype_decls(task.tenv, task.return_ty)
    env: dict[str, str] = {}
    for pname, pty in brick.params:
        prelude.append(f"(declare-const {pname} {smt_sort(pty, task.tenv)})")
        env[pname] = pname
        if pty == "Int":
            prelude.append(f"(assert (and (>= {pname} {smt_int(INT64_MIN)}) (<= {pname} {smt_int(INT64_MAX)})))")
    for pre in task.preconditions_smt:
        prelude.append(f"(assert {pre})")
    result_smt = lower_node(brick.body, env, (), builder)
    prelude.extend(builder.decls)
    prelude.append(f"(declare-const res ResTy)")
    prelude.append(f"(assert (= res {result_smt}))")
    prelude.append("(declare-const res_is_ok Bool)")
    prelude.append("(assert (= res_is_ok ((_ is Res_Ok) res)))")
    pair = split_result_type(task.return_ty)
    assert pair is not None
    prelude.append(f"(declare-const res_ok {smt_sort(pair[0], task.tenv)})")
    prelude.append("(assert (=> res_is_ok (= res_ok (res_ok_val res))))")
    all_obs = list(builder.obligations) + [(f"contract_{k}", f) for k, f in task.postconditions_smt]
    base_script = "\n".join(prelude)
    conj = smt_and(tuple(f for _, f in all_obs))
    batch_verdict, _ = run_z3_query(f"{base_script}\n(assert (not {conj}))\n(check-sat)\n")
    if batch_verdict == "unsat":
        return {"proved": True, "obligations_checked": len(all_obs)}
    for ob_name, formula in all_obs:
        query = f"{base_script}\n(assert (not {formula}))\n(check-sat)\n(get-model)\n"
        verdict, model_txt = run_z3_query(query)
        if verdict == "unsat":
            continue
        code = "Z002_SAFETY_FAIL" if ob_name.startswith("safety_") else "Z003_CONTRACT_FAIL"
        raise SpikeError(
            "z3",
            code,
            f"Z3 proof obligation failed: {ob_name} ({verdict})",
            {"obligation": ob_name, "verdict": verdict, "counterexample": model_txt[:800]},
        )
    raise SpikeError("z3", "Z004_UNKNOWN", f"Z3 batch verdict was {batch_verdict} without concrete failure")
