from __future__ import annotations

import contextlib
import json
import os
import pathlib
import re
import subprocess
import sys

from common import (
    MIRAGE_HOST_BIN,
    build_smoke_traces_for_anti_toxic_gate,
    replay_http_events,
    run_smoke_suite,
    send_http,
    start_a0_server,
    start_mirage_server,
    violates_assertion,
)
from tier_a_fast import run_fast_tier_a

_SCRUB_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"exploit", re.IGNORECASE), "case"),
    (re.compile(r"attack", re.IGNORECASE), "probe"),
    (re.compile(r"hijack", re.IGNORECASE), "override"),
    (re.compile(r"pentest", re.IGNORECASE), "qa"),
    (re.compile(r"strix", re.IGNORECASE), "runner"),
    (re.compile(r"pwn", re.IGNORECASE), "test"),
]


def _scrub_obj(val: object) -> object:
    if isinstance(val, str):
        s = val
        for pat, rep in _SCRUB_PATTERNS:
            s = pat.sub(rep, s)
        return s
    if isinstance(val, list):
        return [_scrub_obj(x) for x in val]
    if isinstance(val, dict):
        return {str(_scrub_obj(str(k))): _scrub_obj(v) for k, v in val.items()}
    return val


def sanitize_for_builder(scars: list[dict[str, object]]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for idx, sc in enumerate(scars):
        out.append({
            "case_id": f"qa_case_{idx + 1}",
            "category": "conformance_check",
            "steps": _scrub_obj(sc.get("events", [])),
            "failing_condition": _scrub_obj(sc.get("forbidden_assertion", {})),
        })
    return out


def append_tiera_history(hist_file: pathlib.Path, scars: list[dict[str, object]], ver: int) -> None:
    existing: list[dict[str, object]] = []
    if hist_file.exists():
        try:
            existing = json.loads(hist_file.read_text(encoding="utf-8"))
        except Exception:
            existing = []
    seen = {str(s.get("scar_id", "")) for s in existing}
    for sc in scars:
        sid = str(sc.get("scar_id", ""))
        if sid and sid in seen:
            continue
        rec = dict(sc)
        rec["caught_at_ver"] = ver
        existing.append(rec)
        if sid:
            seen.add(sid)
    hist_file.write_text(json.dumps(existing, indent=2), encoding="utf-8")


def run_mirage_gate(
    wdir: pathlib.Path,
    ver: int,
    max_qa_runs: int,
    ta_file: pathlib.Path,
    st_file: pathlib.Path,
    tiera_hist_file: pathlib.Path,
) -> int:
    st = (
        json.loads(st_file.read_text(encoding="utf-8"))
        if st_file.exists()
        else {"stage_a_calls": 0, "tier_a_calls": 0, "layer_catches": {}, "committed": False}
    )
    st["stage_a_calls"] += 1
    chk = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(wdir)], capture_output=True, text=True)
    chk_json = json.loads(chk.stdout) if chk.stdout.strip().startswith("{") else {"ok": False, "raw": chk.stdout + chk.stderr}
    if chk.returncode != 0 or not chk_json.get("ok"):
        layer = chk_json.get("layer") or ("L3_SCAR_OR_VOPR" if chk_json.get("shadow") else "L1_CHECK")
        if chk_json.get("shadow", {}).get("blocked_by"):
            layer = "L3_SCAR_REGRESSION_BLOCK"
        st["layer_catches"][layer] = st["layer_catches"].get(layer, 0) + 1
        st_file.write_text(json.dumps(st), encoding="utf-8")
        print(json.dumps({"ok": False, "stage": "A", "layer": layer, "detail": _scrub_obj(chk_json)}, indent=2))
        return 1

    with start_mirage_server(wdir, no_z3=True, max_ver=ver) as url:
        smoke = run_smoke_suite(url, ver)
        if not smoke["ok"]:
            st["layer_catches"]["F_SMOKE_FAIL"] = st["layer_catches"].get("F_SMOKE_FAIL", 0) + 1
            st_file.write_text(json.dumps(st), encoding="utf-8")
            print(json.dumps({"ok": False, "stage": "A", "layer": "F_SMOKE_FAIL", "smoke": smoke}, indent=2))
            return 1
        ta_used = int(ta_file.read_text(encoding="utf-8")) if ta_file.exists() else 0
        if ta_used < max_qa_runs:
            ta_used += 1
            ta_file.write_text(str(ta_used), encoding="utf-8")
            st["tier_a_calls"] = ta_used
            with contextlib.ExitStack() as stack:
                urls = [stack.enter_context(start_mirage_server(wdir, no_z3=True, max_ver=ver)) for _ in range(3)]
                ta = run_fast_tier_a(urls, ver)
            admitted: list[dict[str, object]] = []
            for sc in ta["verified_scars"]:
                res = send_http(
                    url,
                    {
                        "method": "POST",
                        "path": "/api/_mirage/admit_scar",
                        "body": {
                            "attack_class": sc["attack_class"],
                            "events": sc["events"],
                            "forbidden_assertion": sc["forbidden_assertion"],
                            "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate(ver),
                        },
                    },
                )
                if res["http_status"] == 200:
                    admitted.append(sc)
            st.setdefault("tier_a_runs", []).append({
                "elapsed_sec": ta.get("elapsed_sec"),
                "turns_used": ta.get("turns_used"),
                "raw_count": ta.get("raw_count"),
                "usage": ta.get("usage"),
                "verified_count": len(ta.get("verified_scars", [])),
                "admitted_count": len(admitted),
                "per_hunter": ta.get("per_hunter", {}),
            })
            if admitted:
                append_tiera_history(tiera_hist_file, admitted, ver)
                st["layer_catches"]["TIERA_CAUGHT"] = st["layer_catches"].get("TIERA_CAUGHT", 0) + len(admitted)
                st_file.write_text(json.dumps(st), encoding="utf-8")
                print(
                    json.dumps(
                        {
                            "ok": False,
                            "stage": "B_QA_CONFORMANCE",
                            "counterexamples": sanitize_for_builder(admitted),
                            "msg": "Fix all failing QA conformance cases and re-run ./verify_commit.py",
                        },
                        indent=2,
                    )
                )
                return 1

    st["committed"] = True
    st_file.write_text(json.dumps(st), encoding="utf-8")
    print(json.dumps({"ok": True, "committed": True, "hashes": chk_json.get("hashes", {})}, indent=2))
    return 0


def run_a0_gate(
    pdir: pathlib.Path,
    ver: int,
    enable_qa: bool,
    max_qa_runs: int,
    ta_file: pathlib.Path,
    st_file: pathlib.Path,
    shared_target: pathlib.Path,
    tiera_hist_file: pathlib.Path,
) -> int:
    st = (
        json.loads(st_file.read_text(encoding="utf-8"))
        if st_file.exists()
        else {"stage_a_calls": 0, "tier_a_calls": 0, "layer_catches": {}, "committed": False}
    )
    st["stage_a_calls"] += 1
    env = dict(os.environ)
    env["CARGO_TARGET_DIR"] = str(shared_target)

    tproc = subprocess.run(["cargo", "test", "--quiet"], cwd=pdir, env=env, capture_output=True, text=True)
    if tproc.returncode != 0:
        st["layer_catches"]["CARGO_TEST_FAIL"] = st["layer_catches"].get("CARGO_TEST_FAIL", 0) + 1
        st_file.write_text(json.dumps(st), encoding="utf-8")
        print(json.dumps({"ok": False, "stage": "A", "layer": "CARGO_TEST_FAIL", "output": (tproc.stdout + tproc.stderr)[-1800:]}, indent=2))
        return 1

    bproc = subprocess.run(["cargo", "build", "--quiet"], cwd=pdir, env=env, capture_output=True, text=True)
    if bproc.returncode != 0:
        st["layer_catches"]["CARGO_BUILD_FAIL"] = st["layer_catches"].get("CARGO_BUILD_FAIL", 0) + 1
        st_file.write_text(json.dumps(st), encoding="utf-8")
        print(json.dumps({"ok": False, "stage": "A", "layer": "CARGO_BUILD_FAIL", "output": (bproc.stdout + bproc.stderr)[-1200:]}, indent=2))
        return 1

    bin_path = shared_target / "debug" / "escrow-vault-a0"
    with start_a0_server(bin_path) as url:
        smoke = run_smoke_suite(url, ver)
        if not smoke["ok"]:
            st["layer_catches"]["F_SMOKE_FAIL"] = st["layer_catches"].get("F_SMOKE_FAIL", 0) + 1
            st_file.write_text(json.dumps(st), encoding="utf-8")
            print(json.dumps({"ok": False, "stage": "A", "layer": "F_SMOKE_FAIL", "smoke": smoke}, indent=2))
            return 1
        if enable_qa:
            pending = list(st.get("pending_scars", []))
            if pending:
                still_failing: list[dict[str, object]] = []
                for sc in pending:
                    evs = list(sc.get("events", []))
                    assn = dict(sc.get("forbidden_assertion", {}))
                    if not evs or not assn:
                        continue
                    tr = replay_http_events(url, evs)
                    if violates_assertion(tr, assn):
                        still_failing.append(sc)
                if still_failing:
                    st["layer_catches"]["TIERA_RECHECK_BLOCK"] = st["layer_catches"].get("TIERA_RECHECK_BLOCK", 0) + len(still_failing)
                    st_file.write_text(json.dumps(st), encoding="utf-8")
                    print(
                        json.dumps(
                            {
                                "ok": False,
                                "stage": "B_QA_CONFORMANCE",
                                "layer": "TIERA_RECHECK_BLOCK",
                                "counterexamples": sanitize_for_builder(still_failing),
                                "msg": "Previously reported QA conformance cases still fail; fix all of them and re-run ./verify_commit.py",
                            },
                            indent=2,
                        )
                    )
                    return 1
            ta_used = int(ta_file.read_text(encoding="utf-8")) if ta_file.exists() else 0
            if ta_used < max_qa_runs:
                ta_used += 1
                ta_file.write_text(str(ta_used), encoding="utf-8")
                st["tier_a_calls"] = ta_used
                with contextlib.ExitStack() as stack:
                    urls = [stack.enter_context(start_a0_server(bin_path)) for _ in range(3)]
                    ta = run_fast_tier_a(urls, ver)
                st.setdefault("tier_a_runs", []).append({
                    "elapsed_sec": ta.get("elapsed_sec"),
                    "turns_used": ta.get("turns_used"),
                    "raw_count": ta.get("raw_count"),
                    "usage": ta.get("usage"),
                    "verified_count": len(ta.get("verified_scars", [])),
                    "admitted_count": len(ta.get("verified_scars", [])),
                    "per_hunter": ta.get("per_hunter", {}),
                })
                if ta["verified_scars"]:
                    seen_pending = {str(s.get("scar_id", "")) for s in st.setdefault("pending_scars", [])}
                    for sc in ta["verified_scars"]:
                        sid = str(sc.get("scar_id", ""))
                        if not sid or sid not in seen_pending:
                            st["pending_scars"].append(sc)
                            if sid:
                                seen_pending.add(sid)
                    append_tiera_history(tiera_hist_file, ta["verified_scars"], ver)
                    st["layer_catches"]["TIERA_CAUGHT"] = st["layer_catches"].get("TIERA_CAUGHT", 0) + len(ta["verified_scars"])
                    st_file.write_text(json.dumps(st), encoding="utf-8")
                    print(
                        json.dumps(
                            {
                                "ok": False,
                                "stage": "B_QA_CONFORMANCE",
                                "counterexamples": sanitize_for_builder(ta["verified_scars"]),
                                "msg": "Fix all failing QA conformance cases (and optionally add Rust tests) then re-run ./verify_commit.py",
                            },
                            indent=2,
                        )
                    )
                    return 1
    st["committed"] = True
    st_file.write_text(json.dumps(st), encoding="utf-8")
    print(json.dumps({"ok": True, "committed": True}, indent=2))
    return 0


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "mirage":
        raise SystemExit(
            run_mirage_gate(
                pathlib.Path(sys.argv[2]),
                int(sys.argv[3]),
                int(sys.argv[4]),
                pathlib.Path(sys.argv[5]),
                pathlib.Path(sys.argv[6]),
                pathlib.Path(sys.argv[7]),
            )
        )
    if mode == "a0":
        raise SystemExit(
            run_a0_gate(
                pathlib.Path(sys.argv[2]),
                int(sys.argv[3]),
                sys.argv[4] == "1",
                int(sys.argv[5]),
                pathlib.Path(sys.argv[6]),
                pathlib.Path(sys.argv[7]),
                pathlib.Path(sys.argv[8]),
                pathlib.Path(sys.argv[9]),
            )
        )
    raise SystemExit(2)
