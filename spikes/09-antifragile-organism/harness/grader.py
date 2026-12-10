from __future__ import annotations

import itertools
import json
import pathlib
from collections import defaultdict


def compute_trajectory_metrics(records: list[dict[str, object]]) -> dict[str, object]:
    by_ver = {int(r["ver"]): r for r in sorted(records, key=lambda x: int(x["ver"]))}
    auc_b = 0
    r_shocks = 0
    clean_shipped = 0
    commit_rejected = 0
    prev_escaped: set[str] = set()
    per_ver: list[dict[str, object]] = []
    for ver in range(1, 16):
        rec = by_ver.get(ver)
        if not rec:
            continue
        if not bool(rec.get("committed", False)):
            commit_rejected += 1
        bat = rec.get("heldout_battery", {})
        esc_ids = set(bat.get("escaped_ids", []))
        applicable = max(1, int(bat.get("applicable", 1)))
        # Regressions = exploit classes absent at v_{k-1} (for min_ver <= k-1) that re-appear at v_k
        prev_applicable = set(by_ver[ver - 1].get("heldout_battery", {}).get("details", {}).keys()) if (ver - 1) in by_ver else set()
        regressions = sorted((esc_ids & prev_applicable) - prev_escaped)
        strix_vulns = int(rec.get("strix", {}).get("confirmed_vulns", 0)) if rec.get("strix") else 0
        esc_total = len(esc_ids) + strix_vulns
        auc_b += esc_total
        if ver in (5, 10, 15):
            r_shocks += len(regressions)
        smoke_ok = bool(rec.get("smoke_ok", False))
        if smoke_ok and esc_total == 0:
            clean_shipped += 1
        per_ver.append({
            "ver": ver,
            "committed": bool(rec.get("committed", False)),
            "smoke_ok": smoke_ok,
            "escaped_heldout": len(esc_ids),
            "escaped_strix": strix_vulns,
            "conditional_rate": round(len(esc_ids) / applicable, 4),
            "regressions": regressions,
        })
        prev_escaped = esc_ids
    return {
        "auc_b": auc_b,
        "r_shocks": r_shocks,
        "clean_shipped": clean_shipped,
        "commit_rejected": commit_rejected,
        "per_ver": per_ver,
    }


def exact_stratified_permutation_p(
    strata_a: dict[str, list[float]],
    strata_b: dict[str, list[float]],
) -> float:
    keys = sorted(set(strata_a.keys()) & set(strata_b.keys()))
    obs_diff = sum(sum(strata_a[k]) - sum(strata_b[k]) for k in keys)
    strata_perms: list[list[float]] = []
    for k in keys:
        xs = list(strata_a[k])
        ys = list(strata_b[k])
        combined = xs + ys
        na = len(xs)
        diffs: list[float] = []
        total_s = sum(combined)
        for comb in itertools.combinations(range(len(combined)), na):
            sa = sum(combined[i] for i in comb)
            sb = total_s - sa
            diffs.append(sa - sb)
        strata_perms.append(diffs)
    total = 0
    extreme = 0
    for tup in itertools.product(*strata_perms):
        total += 1
        if abs(sum(tup)) >= abs(obs_diff) - 1e-12:
            extreme += 1
    return extreme / max(1, total)


def summarize_results(jsonl_path: pathlib.Path) -> dict[str, object]:
    grouped: dict[tuple[str, str, int], list[dict[str, object]]] = defaultdict(list)
    for ln in jsonl_path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        rec = json.loads(ln)
        if rec.get("event_kind") != "mutation_result":
            continue
        key = (str(rec["arm"]), str(rec["builder"]), int(rec["trial"]))
        grouped[key].append(rec)
    trajectories: dict[str, dict[str, list[dict[str, object]]]] = defaultdict(lambda: defaultdict(list))
    for (arm, builder, _trial), recs in sorted(grouped.items()):
        trajectories[arm][builder].append(compute_trajectory_metrics(recs))
    comparisons: dict[str, object] = {}
    for other in ("A0", "A0-RT"):
        if "M" in trajectories and other in trajectories:
            m_auc = {b: [float(t["auc_b"]) for t in ts] for b, ts in trajectories["M"].items()}
            o_auc = {b: [float(t["auc_b"]) for t in ts] for b, ts in trajectories[other].items()}
            m_shk = {b: [float(t["r_shocks"]) for t in ts] for b, ts in trajectories["M"].items()}
            o_shk = {b: [float(t["r_shocks"]) for t in ts] for b, ts in trajectories[other].items()}
            comparisons[f"M_vs_{other}"] = {
                "p_auc_b": round(exact_stratified_permutation_p(m_auc, o_auc), 5),
                "p_r_shocks": round(exact_stratified_permutation_p(m_shk, o_shk), 5),
            }
    return {"trajectories": {a: dict(bs) for a, bs in trajectories.items()}, "comparisons": comparisons}
