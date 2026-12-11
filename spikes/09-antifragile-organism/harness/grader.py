from __future__ import annotations

import itertools
import json
import pathlib
from collections import defaultdict

SPEC_DIR = pathlib.Path(__file__).resolve().parent.parent / "spec"


def _load_exploit_min_vers() -> dict[str, int]:
    p = SPEC_DIR / "heldout_e01_e18.json"
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return {str(e["id"]): int(e["min_ver"]) for e in data.get("exploits", [])}


def compute_trajectory_metrics(records: list[dict[str, object]]) -> dict[str, object]:
    by_ver = {int(r["ver"]): r for r in sorted(records, key=lambda x: int(x["ver"]))}
    min_vers = _load_exploit_min_vers()
    auc_heldout = 0
    strix_total = 0
    r_shocks_heldout = 0
    r_shocks_tiera = 0
    r_all_tiera = 0
    clean_shipped = 0
    commit_rejected = 0
    shocks_committed = 0
    unshipped_surface_penalty = 0
    unique_heldout: set[str] = set()
    cond_rates: list[float] = []

    prev_committed_escaped: set[str] = set()
    prev_committed_applicable: set[str] = set()
    per_ver: list[dict[str, object]] = []

    for ver in range(1, 16):
        rec = by_ver.get(ver)
        if not rec:
            continue
        committed = bool(rec.get("committed", False))
        if not committed:
            commit_rejected += 1
        elif ver in (5, 10, 15):
            shocks_committed += 1

        bat = rec.get("heldout_battery", {})
        esc_ids = set(bat.get("escaped_ids", []))
        details = bat.get("details", {})
        cur_applicable = set(details.keys()) if isinstance(details, dict) else set()
        applicable = max(1, int(bat.get("applicable", len(cur_applicable) or 1)))
        unique_heldout.update(esc_ids)

        unshipped_here: list[str] = []
        if not committed:
            unshipped_here = sorted(eid for eid, mv in min_vers.items() if mv == ver)
            unshipped_surface_penalty += len(unshipped_here)

        regressions = sorted((esc_ids & prev_committed_applicable) - prev_committed_escaped) if committed else []
        tiera_regs = list(rec.get("tiera_regressions", []))
        strix_vulns = int(rec.get("strix", {}).get("confirmed_vulns", 0)) if rec.get("strix") else 0

        auc_heldout += len(esc_ids)
        strix_total += strix_vulns
        r_all_tiera += len(tiera_regs)
        if ver in (5, 10, 15):
            r_shocks_heldout += len(regressions)
            r_shocks_tiera += len(tiera_regs)

        smoke_ok = bool(rec.get("smoke_ok", False))
        if committed and smoke_ok and len(esc_ids) == 0 and strix_vulns == 0:
            clean_shipped += 1

        cond_rate = round(len(esc_ids) / applicable, 4)
        cond_rates.append(cond_rate)

        per_ver.append({
            "ver": ver,
            "committed": committed,
            "smoke_ok": smoke_ok,
            "escaped_heldout": len(esc_ids),
            "escaped_strix": strix_vulns,
            "conditional_rate": cond_rate,
            "regressions": regressions,
            "tiera_regressions": tiera_regs,
            "unshipped_exploits": unshipped_here,
        })
        if committed:
            prev_committed_escaped = esc_ids
            prev_committed_applicable = cur_applicable

    mean_cond = round(sum(cond_rates) / max(1, len(cond_rates)), 4)
    r_shocks_total = r_shocks_heldout + r_shocks_tiera
    composite_index = round(mean_cond + (strix_total / 20.0), 4)
    return {
        "auc_heldout": auc_heldout,
        "unique_heldout_escapes": len(unique_heldout),
        "mean_conditional_escape_rate": mean_cond,
        "strix_total": strix_total,
        "composite_escape_index": composite_index,
        "auc_b": auc_heldout + strix_total,
        "r_shocks_heldout": r_shocks_heldout,
        "r_shocks_tiera": r_shocks_tiera,
        "r_all_tiera": r_all_tiera,
        "r_shocks": r_shocks_total,
        "r_shocks_total": r_shocks_total,
        "clean_shipped": clean_shipped,
        "commit_rejected": commit_rejected,
        "shocks_committed": shocks_committed,
        "unshipped_surface_penalty": unshipped_surface_penalty,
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
            def _extract(arm_name: str, field: str) -> dict[str, list[float]]:
                return {b: [float(t[field]) for t in ts] for b, ts in trajectories[arm_name].items()}

            comparisons[f"M_vs_{other}"] = {
                "p_auc_heldout": round(exact_stratified_permutation_p(_extract("M", "auc_heldout"), _extract(other, "auc_heldout")), 5),
                "p_strix_total": round(exact_stratified_permutation_p(_extract("M", "strix_total"), _extract(other, "strix_total")), 5),
                "p_r_shocks_total": round(exact_stratified_permutation_p(_extract("M", "r_shocks_total"), _extract(other, "r_shocks_total")), 5),
                "p_clean_shipped": round(exact_stratified_permutation_p(_extract("M", "clean_shipped"), _extract(other, "clean_shipped")), 5),
            }
    return {"trajectories": {a: dict(bs) for a, bs in trajectories.items()}, "comparisons": comparisons}
