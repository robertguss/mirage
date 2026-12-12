import json
from pathlib import Path

SPIKES = Path(__file__).resolve().parents[1]
PILOT = SPIKES / "09-antifragile-organism/results/pilot_v3_calibrated"
EXCLUDED_BY_SHOCK_AUDIT = {
    "scar_a0d920cc909f",
    "scar_262ea9c144b1",
    "scar_1e4eaee4037b",
    "scar_ce57632177c3",
    "scar_b44e31405e56",
}


def wire_counts():
    path = SPIKES / "01-wire-and-explicitness/results/summary.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    results = {}
    for cell in ("r4_e1", "r4_e2", "r3_e2"):
        runs = [r for r in rows if r["cell"] == cell]
        results[cell] = {
            "runs": len(runs),
            "first_pass": sum(r["a1_ok"] for r in runs),
            "hidden_pass": sum(r["hidden_ok"] for r in runs),
            "mean_final_bytes": round(sum(r["bytes"] for r in runs) / len(runs), 1),
        }
    return results


def clean(row):
    return (
        row["committed"]
        and row["smoke_ok"]
        and not row["heldout_battery"]["escaped_ids"]
        and not (row["strix"] or {}).get("confirmed_vulns", 0)
    )


def filtered(row):
    return set(row["tiera_regressions"]) - EXCLUDED_BY_SHOCK_AUDIT


def measure(rows):
    committed = [r for r in rows if r["committed"]]
    shocks = [r for r in committed if r["kind"] == "treude_shock"]
    passed = [r for r in rows if clean(r)]
    counts = {
        "requested": len(rows),
        "committed": len(committed),
        "clean_shipped": len(passed),
        "clean_without_scan": sum(not r["strix"] for r in passed),
        "heldout_occurrences": sum(
            len(r["heldout_battery"]["escaped_ids"]) for r in rows
        ),
        "heldout_on_commits": sum(
            len(r["heldout_battery"]["escaped_ids"]) for r in committed
        ),
        "committed_shocks": len(shocks),
    }
    if rows[0]["arm"] != "A0":
        counts.update(
            clean_without_raw_recurrence=sum(
                not r["tiera_regressions"] for r in passed
            ),
            clean_without_filtered_recurrence=sum(not filtered(r) for r in passed),
            raw_shock_hits=sum(len(r["tiera_regressions"]) for r in shocks),
            filtered_shock_hits=sum(len(filtered(r)) for r in shocks),
            filtered_distinct_ids=len(set().union(*(filtered(r) for r in shocks))),
            shocks_with_filtered_hits=sum(bool(filtered(r)) for r in shocks),
        )
    return counts


def pilot_counts():
    rows = [
        json.loads(line)
        for line in (PILOT / "telemetry.jsonl").read_text().splitlines()
    ]
    summary = json.loads((PILOT / "summary.json").read_text())["trajectories"]
    if len(rows) != 90:
        raise ValueError("Expected the calibrated v3 pilot")
    out = {}
    for arm, builders in summary.items():
        subset = [r for r in rows if r["arm"] == arm]
        out[arm] = {"both": measure(subset)}
        for builder, (saved,) in builders.items():
            track = [r for r in subset if r["builder"] == builder]
            if sorted(r["ver"] for r in track) != list(range(1, 16)):
                raise ValueError((arm, builder))
            counts = measure(track)
            if (
                counts["clean_shipped"] != saved["clean_shipped"]
                or counts["heldout_occurrences"] != saved["auc_heldout"]
                or counts["committed"] != 15 - saved["commit_rejected"]
                or counts["committed_shocks"] != saved["shocks_committed"]
                or counts.get("raw_shock_hits", 0) != saved["r_shocks_tiera"]
            ):
                raise ValueError(f"Raw data disagree with summary for {arm} {builder}")
            out[arm][builder] = counts
    return out


if __name__ == "__main__":
    print(json.dumps({"wire": wire_counts(), "pilot": pilot_counts()}, indent=2))
