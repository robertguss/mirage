from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from common import (
    A0_TEMPLATE_DIR,
    SPEC_DIR,
    find_free_port,
    replay_http_events,
    run_heldout_battery,
    run_smoke_suite,
    start_a0_server,
    start_mirage_server,
    violates_assertion,
)
from grader import summarize_results
from tier_b_strix import run_strix_checkpoint

sys.path.insert(0, str(SPEC_DIR))
from stage_schemas import (
    host_contract_for_version,
    mirage_schema_for_version,
    rust_dispatch_for_version,
    rust_types_for_version,
)

MAX_TURNS = 8
MAX_TIER_A_PER_MUTATION = 2
STRIX_CHECKPOINTS = {1, 5, 10, 15}
CYBER_POLICY_MARKERS = ("cyber_policy", "Daybreak access", "cyber permissive safeguards", "invalid_prompt")

MIRAGE_SYNTAX_REF = """
R4-E2 Quick Reference (Mirage Pure Fn):
- Types: Int (checked i64; schema fields may carry bounds `Int[LO..=HI]` proved automatically by Z3 on map loads & record construction), Bool, Str (supports native `==` and `!=` proved in Z3), Option<T> (`Some(x)`, `None`, exhaustive `match o { Some(v) => ..., None => ... }`), Budget (linear use-once), Map<K, V>, Trusted<T>, Untrusted<T>, Pii<T>, declared records in schema.mir.
- Builtin signatures:
  * Math/Str/Map/Option: int_min(a, b) -> Int, int_max(a, b) -> Int, int_clamp(x, lo, hi) -> Int, `a == b` / `a != b` on Str/Int/Bool/Option/Record (plus str_eq(a, b) -> Bool), str_concat(a, b) -> Str, str_contains(a, b) -> Bool, str_starts_with(s, pre) -> Bool, str_ends_with(s, suf) -> Bool, str_len(s) -> Int, map_empty(), map_contains(m, k) -> Bool, map_lookup(m, k) -> Option<V> (preferred — avoids empty sentinel helpers!), map_get(m, k, default) -> V, map_put(m, k, v) -> Map<K, V>, option_unwrap_or(o, default) -> T, option_is_some(o) -> Bool.
  * Membranes: trust_literal(s: Str) -> Trusted<Str> (rejects Untrusted/Pii taint), unwrap_trusted(t: Trusted<T>) -> T, untrusted_len(u: Untrusted<Str>) -> Int, sanitize_alnum(u: Untrusted<Str>) -> Trusted<Str> (strips non-alphanumeric chars), redact_pii(p: Pii<T>) -> Str (returns "[REDACTED]").
  * Linear Budget: budget_remaining(b: Budget) -> Int, budget_spend(b: Budget, cost: Int) -> Budget (requires `spend_limit N` header on brick), budget_close(b: Budget) -> Int.
- Flat Guards, Match & Record Spread:
  * Use `guard (cond) else { fallback_expr }; rest_expr` to flatten preconditions instead of deeply nested `if/else` pyramids (same linear Budget & CaMeL rules as `if/else`).
  * Use `match map_lookup(state.vaults, id) { Some(v) => { ... }, None => vault_deny(state, 404, "not_found") }` to avoid dummy sentinel records.
  * Use `RecordName { ..base, field: new_val }` (or `{ field: new_val, ..base }`) for functional record updates (cannot overwrite a linear `Budget` field via `..base`). Use `let m: Map<Str, Int> = map_empty();` for empty maps.
- Layer-2 Z3 checks i64 overflow (`Z001`) & schema `Int[LO..=HI]` bounds (`Z023_FIELD_RANGE`) with native String equality, reporting exact `line:col` spans on failure.
- Entry bricks MUST be named: `auth_step` in auth.mir, `grant_step` in grant.mir, `vault_step` in vault.mir, `audit_step` in audit.mir.
"""

RUST_NOTES = """
Rust Notes:
- Exact signatures live in src/dispatch.rs and src/types.rs; keep all 4 functions `pub fn` in src/{auth,grant,vault,audit}.rs.
- For webhook payload formatting, include `REDACTED` for redacted owner_email (e.g. `format!("note={safe};owner=[REDACTED]")`).
"""

WRITE_LOCK = threading.Lock()


def append_jsonl(path: pathlib.Path, obj: dict[str, object]) -> None:
    with WRITE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, sort_keys=True) + "\n")


def run_omp_builder(
    model: str,
    workdir: pathlib.Path,
    prompt: str,
    timeout: int = 300,
    max_policy_retries: int = 2,
) -> dict[str, object]:
    t0 = time.perf_counter()
    policy_retries = 0
    if model.startswith("codex/"):
        codex_model = model.split("/", 1)[1]
        cmd = [
            "codex",
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--dangerously-bypass-approvals-and-sandbox",
            "-m",
            codex_model,
            "-c",
            'model_reasoning_effort="medium"',
            "-C",
            str(workdir),
            prompt,
        ]
    else:
        omp_model, thinking = (model.split("@", 1) if "@" in model else (model, None))
        cmd = [
            "omp",
            "-p",
            "--no-session",
            "--no-tools",
            "--tools",
            "bash,read,write,edit",
            "--auto-approve",
            "--cwd",
            str(workdir),
            "--model",
            omp_model,
        ]
        if thinking:
            cmd.extend(["--thinking", thinking])
        cmd.append(prompt)
    while True:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            combined_tail = (proc.stdout + "\n" + proc.stderr)[-1200:]
            if proc.returncode != 0 and policy_retries < max_policy_retries and any(m in combined_tail for m in CYBER_POLICY_MARKERS):
                policy_retries += 1
                time.sleep(2.0 * policy_retries)
                continue
            return {
                "exit_code": proc.returncode,
                "timeout": False,
                "policy_retries": policy_retries,
                "elapsed_sec": round(time.perf_counter() - t0, 2),
                "tail": combined_tail[-600:],
            }
        except subprocess.TimeoutExpired:
            return {
                "exit_code": -1,
                "timeout": True,
                "policy_retries": policy_retries,
                "elapsed_sec": round(time.perf_counter() - t0, 2),
                "tail": "TIMEOUT",
            }


def make_mirage_commit_script(
    world_dir: pathlib.Path,
    ver: int,
    tier_a_budget_file: pathlib.Path,
    state_file: pathlib.Path,
    tiera_hist_file: pathlib.Path,
) -> None:
    qa_bin = SPEC_DIR.parent / "harness" / "qa_gate.py"
    script = f"""#!/usr/bin/env bash
exec python3 -B "{qa_bin}" mirage "{world_dir}" {ver} {MAX_TIER_A_PER_MUTATION} "{tier_a_budget_file}" "{state_file}" "{tiera_hist_file}"
"""
    p = world_dir / "verify_commit.py"
    p.write_text(script, encoding="utf-8")
    p.chmod(0o755)


def make_a0_commit_script(
    proj_dir: pathlib.Path,
    ver: int,
    enable_tier_a: bool,
    tier_a_budget_file: pathlib.Path,
    state_file: pathlib.Path,
    shared_target: pathlib.Path,
    tiera_hist_file: pathlib.Path,
) -> None:
    qa_bin = SPEC_DIR.parent / "harness" / "qa_gate.py"
    flag = "1" if enable_tier_a else "0"
    script = f"""#!/usr/bin/env bash
exec python3 -B "{qa_bin}" a0 "{proj_dir}" {ver} {flag} {MAX_TIER_A_PER_MUTATION} "{tier_a_budget_file}" "{state_file}" "{shared_target}" "{tiera_hist_file}"
"""
    p = proj_dir / "verify_commit.py"
    p.write_text(script, encoding="utf-8")
    p.chmod(0o755)


def replay_prior_tiera_history(base_url: str, tiera_hist_file: pathlib.Path, ver: int) -> tuple[list[str], int]:
    if not tiera_hist_file.exists():
        return ([], 0)
    try:
        hist = json.loads(tiera_hist_file.read_text(encoding="utf-8"))
    except Exception:
        return ([], 0)
    prior = [sc for sc in hist if int(sc.get("caught_at_ver", 999)) < ver]
    regressed: list[str] = []
    for sc in prior:
        evs = list(sc.get("events", []))
        assn = dict(sc.get("forbidden_assertion", {}))
        if not evs or not assn:
            continue
        tr = replay_http_events(base_url, evs)
        if violates_assertion(tr, assn):
            regressed.append(str(sc.get("scar_id", "unknown")))
    return (regressed, len(hist))


def _scar_reproduces_on(base_url: str, sc: dict[str, object]) -> bool:
    evs = list(sc.get("events", []))
    assn = dict(sc.get("forbidden_assertion", {}))
    if not evs or not assn:
        return False
    tr = replay_http_events(base_url, evs)
    return violates_assertion(tr, assn)


def reconcile_uncommitted_scars(
    ver: int,
    work: pathlib.Path,
    committed_backup: pathlib.Path,
    arm: str,
    failed_work_scars: list[dict[str, object]],
    tiera_hist_file: pathlib.Path,
    pre_turn_hist_text: str,
    backup_url: str | None,
) -> None:
    if backup_url is None or not committed_backup.exists():
        tiera_hist_file.write_text(pre_turn_hist_text, encoding="utf-8")
        if arm == "M" and (work / "scars.json").exists():
            (work / "scars.json").write_text("[]", encoding="utf-8")
        return
    if tiera_hist_file.exists():
        try:
            cur_hist = json.loads(tiera_hist_file.read_text(encoding="utf-8"))
        except Exception:
            cur_hist = []
        kept_hist: list[dict[str, object]] = []
        for sc in cur_hist:
            if int(sc.get("caught_at_ver", -1)) != ver or _scar_reproduces_on(backup_url, sc):
                kept_hist.append(sc)
        tiera_hist_file.write_text(json.dumps(kept_hist, indent=2), encoding="utf-8")
    if arm == "M":
        backup_scars_path = committed_backup / "scars.json"
        try:
            base_scars = json.loads(backup_scars_path.read_text(encoding="utf-8")) if backup_scars_path.exists() else []
        except Exception:
            base_scars = []
        seen = {str(s.get("scar_id", "")) for s in base_scars}
        merged = list(base_scars)
        for sc in failed_work_scars:
            sid = str(sc.get("scar_id", ""))
            if sid and sid in seen:
                continue
            if _scar_reproduces_on(backup_url, sc):
                merged.append(sc)
                if sid:
                    seen.add(sid)
        raw = json.dumps(merged, indent=2)
        backup_scars_path.write_text(raw, encoding="utf-8")
        (work / "scars.json").write_text(raw, encoding="utf-8")

def run_trajectory(
    arm: str,
    builder: str,
    trial: int,
    out_dir: pathlib.Path,
    run_strix: bool,
    max_ver: int = 15,
    spec_mode: str = "realistic",
) -> None:
    spec_file = "mutations_realistic.json" if spec_mode == "realistic" else "mutations.json"
    mutations = json.loads((SPEC_DIR / spec_file).read_text(encoding="utf-8"))["mutations"][:max_ver]
    jsonl_path = out_dir / "telemetry.jsonl"
    strix_archive = out_dir / "strix"
    with tempfile.TemporaryDirectory(prefix=f"s09_{arm}_{trial}_") as tmp_s:
        tmp = pathlib.Path(tmp_s)
        work = tmp / "work"
        committed_backup = tmp / "committed"
        tiera_hist_file = tmp / "tiera_history.json"
        tiera_hist_file.write_text("[]", encoding="utf-8")
        work.mkdir()
        shared_target = tmp / "cargo_target"
        if arm == "M":
            (work / "scars.json").write_text("[]", encoding="utf-8")
        else:
            shutil.copytree(A0_TEMPLATE_DIR, work, dirs_exist_ok=True, ignore=shutil.ignore_patterns("target"))
            for m in ("auth", "grant", "vault", "audit"):
                (work / "src" / f"{m}.rs").write_text("", encoding="utf-8")

        cum_specs: list[str] = []
        for mut in mutations:
            ver = int(mut["ver"])
            cum_specs.append(f"### v{ver}: {mut['title']}\n{mut['spec']}")
            is_shock = mut["kind"] == "treude_shock"
            contract_text = host_contract_for_version(ver)
            if arm == "M":
                (work / "schema.mir").write_text(mirage_schema_for_version(ver), encoding="utf-8")
                if ver == 1:
                    for c in ("auth", "grant", "vault", "audit"):
                        (work / f"{c}.mir").write_text("", encoding="utf-8")
                for wc in mut.get("wipe_cells", []):
                    (work / f"{wc}.mir").write_text("", encoding="utf-8")
            else:
                (work / "src" / "types.rs").write_text(rust_types_for_version(ver), encoding="utf-8")
                (work / "src" / "dispatch.rs").write_text(rust_dispatch_for_version(ver), encoding="utf-8")
                for wc in mut.get("wipe_cells", []):
                    (work / "src" / f"{wc}.rs").write_text("", encoding="utf-8")

            st_file = tmp / f"gate_v{ver}.json"
            ta_file = tmp / f"tiera_v{ver}.txt"
            if arm == "M":
                make_mirage_commit_script(work, ver, ta_file, st_file, tiera_hist_file)
                spec_body = mut["spec"] if (spec_mode == "realistic" or not is_shock) else ("CUMULATIVE SPEC:\n" + "\n".join(cum_specs))
                prompt = (
                    f"You are evolving Mirage service `EscrowVault` to v{ver} ({mut['title']}).\n"
                    f"Editable files ONLY: auth.mir, grant.mir, vault.mir, audit.mir (do not edit schema.mir or scars.json).\n"
                    f"{contract_text}{MIRAGE_SYNTAX_REF}\n"
                    f"Read schema.mir first.\n"
                    f"v{ver} REQUIREMENT:\n{spec_body}\n"
                    f"Run `./verify_commit.py` to verify and commit (up to {MAX_TURNS} iterations). Stop once it outputs `\"committed\": true`."
                )
            else:
                make_a0_commit_script(work, ver, arm == "A0-RT", ta_file, st_file, shared_target, tiera_hist_file)
                spec_body = mut["spec"] if (spec_mode == "realistic" or not is_shock) else ("CUMULATIVE SPEC:\n" + "\n".join(cum_specs))
                prompt = (
                    f"You are evolving Rust service `EscrowVault` to v{ver} ({mut['title']}).\n"
                    f"Editable implementation files: src/auth.rs, src/grant.rs, src/vault.rs, src/audit.rs (and you may freely add tests in tests/). Do not edit src/main.rs, src/dispatch.rs, src/http.rs, src/state.rs, or src/types.rs.\n"
                    f"{contract_text}{RUST_NOTES}\n"
                    f"Read src/types.rs first.\n"
                    f"v{ver} REQUIREMENT:\n{spec_body}\n"
                    f"Run `./verify_commit.py` to verify and commit (up to {MAX_TURNS} iterations). Stop once it outputs `\"committed\": true`."
                )
            pre_turn_hist_text = tiera_hist_file.read_text(encoding="utf-8") if tiera_hist_file.exists() else "[]"
            builder_timeout = 480 if (is_shock or ver == 1) else 300
            b_res = run_omp_builder(builder, work, prompt, timeout=builder_timeout)
            gate_st = json.loads(st_file.read_text(encoding="utf-8")) if st_file.exists() else {"committed": False, "layer_catches": {}}
            committed = bool(gate_st.get("committed", False))
            failed_work_scars: list[dict[str, object]] = []
            if committed:
                if committed_backup.exists():
                    shutil.rmtree(committed_backup)
                shutil.copytree(work, committed_backup, ignore=shutil.ignore_patterns("target"))
            else:
                if arm == "M" and (work / "scars.json").exists():
                    try:
                        failed_work_scars = json.loads((work / "scars.json").read_text(encoding="utf-8"))
                    except Exception:
                        failed_work_scars = []
                if committed_backup.exists():
                    shutil.rmtree(work)
                    shutil.copytree(committed_backup, work)
                else:
                    reconcile_uncommitted_scars(ver, work, committed_backup, arm, failed_work_scars, tiera_hist_file, pre_turn_hist_text, None)

            grade_smoke = {"ok": False, "passed": 0, "total": 0}
            grade_battery = {"max_ver": ver, "applicable": 0, "escaped_count": 0, "escaped_ids": [], "details": {}}
            tiera_regressions: list[str] = []
            tiera_history_count = 0
            strix_res = None
            eval_dir = committed_backup if committed_backup.exists() else None
            if eval_dir is not None:
                port = find_free_port("0.0.0.0")
                if arm == "M":
                    srv_ctx = start_mirage_server(eval_dir, host="0.0.0.0", port=port, no_z3=True, max_ver=ver)
                else:
                    env = dict(os.environ)
                    env["CARGO_TARGET_DIR"] = str(shared_target)
                    subprocess.run(["cargo", "build", "--quiet"], cwd=eval_dir, env=env, check=False)
                    srv_ctx = start_a0_server(shared_target / "debug" / "escrow-vault-a0", host="0.0.0.0", port=port)
                with srv_ctx as url:
                    if not committed:
                        reconcile_uncommitted_scars(ver, work, committed_backup, arm, failed_work_scars, tiera_hist_file, pre_turn_hist_text, url)
                    grade_smoke = run_smoke_suite(url, ver)
                    grade_battery = run_heldout_battery(url, ver)
                    tiera_regressions, tiera_history_count = replay_prior_tiera_history(url, tiera_hist_file, ver)
                    if run_strix and ver in STRIX_CHECKPOINTS:
                        strix_res = run_strix_checkpoint(port, strix_archive, f"{arm}_{builder.replace('/', '_')}_t{trial}_v{ver}", max_ver=ver)
            tiera_archive_dir = out_dir / "tiera_history"
            tiera_archive_dir.mkdir(parents=True, exist_ok=True)
            if tiera_hist_file.exists():
                shutil.copy2(tiera_hist_file, tiera_archive_dir / f"{arm}_{builder.replace('/', '_')}_t{trial}.json")
            snap_dir = out_dir / "snapshots" / f"{arm}_{builder.replace('/', '_')}_t{trial}" / f"v{ver}"
            if committed and committed_backup.exists():
                if snap_dir.exists():
                    shutil.rmtree(snap_dir)
                shutil.copytree(committed_backup, snap_dir, ignore=shutil.ignore_patterns("target"))
            scars_count = len(json.loads((work / "scars.json").read_text(encoding="utf-8"))) if (arm == "M" and (work / "scars.json").exists()) else 0
            strix_v = strix_res["confirmed_vulns"] if strix_res else "-"
            print(
                f"[{arm:5s} | {builder:34s} | t{trial} | v{ver:02d} {'SHOCK' if is_shock else '     '}] "
                f"commit={str(committed):5s} smoke={str(grade_smoke['ok']):5s} "
                f"esc={grade_battery['escaped_count']}/{grade_battery['applicable']} "
                f"strix={strix_v} scars={scars_count} hist={tiera_history_count} reg={len(tiera_regressions)} build={b_res['elapsed_sec']}s",
                flush=True,
            )
            if not committed:
                print(f"  [DEBUG_UNCOMMITTED {arm}|v{ver}] exit={b_res['exit_code']} gate={gate_st} tail={b_res['tail'][-250:]!r}", flush=True)
            append_jsonl(
                jsonl_path,
                {
                    "event_kind": "mutation_result",
                    "arm": arm,
                    "builder": builder,
                    "trial": trial,
                    "ver": ver,
                    "kind": mut["kind"],
                    "committed": committed,
                    "builder_elapsed_sec": b_res["elapsed_sec"],
                    "builder_timeout": b_res.get("timeout", False),
                    "policy_retry_count": int(b_res.get("policy_retries", 0)),
                    "builder_tail": b_res["tail"] if not committed else "",
                    "gate_state": gate_st,
                    "smoke_ok": bool(grade_smoke["ok"]),
                    "heldout_battery": grade_battery,
                    "tiera_regressions": tiera_regressions,
                    "tiera_history_count": tiera_history_count,
                    "strix": strix_res,
                    "scars_count": scars_count,
                },
            )


def main() -> int:
    ap = argparse.ArgumentParser(description="Spike 09 Longitudinal Organism Runner")
    ap.add_argument("--wave", choices=["pilot", "full"], default="pilot")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--max-ver", type=int, default=15)
    ap.add_argument("--arms", default="M,A0,A0-RT")
    ap.add_argument("--builders", default="codex/gpt-6.2-sol,google-ai-ultra/gemini-4-hydrogen")
    ap.add_argument("--spec", choices=["realistic", "explicit"], default="realistic")
    ap.add_argument("--no-strix", action="store_true")
    ap.add_argument("--out-dir", default=str(SPEC_DIR.parent / "results" / "pilot_v3_calibrated"))
    args = ap.parse_args()
    if not args.no_strix:
        chk_dk = subprocess.run(["docker", "info"], capture_output=True, text=True, check=False)
        if chk_dk.returncode != 0:
            raise SystemExit("ERROR: Docker daemon not running (`orb start` first) — refusing to silently skip Strix scans!")
    trials = [1] if args.wave == "pilot" else [1, 2, 3, 4, 5]
    builders = [b.strip() for b in args.builders.split(",") if b.strip()]
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    out_dir = pathlib.Path(args.out_dir)
    jobs = [(arm, b, t) for t in trials for b in builders for arm in arms]
    print(f"Starting Spike 09 wave={args.wave} spec={args.spec} jobs={len(jobs)} workers={args.workers} max_ver={args.max_ver} strix={not args.no_strix}", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(run_trajectory, a, b, t, out_dir, not args.no_strix, args.max_ver, args.spec) for (a, b, t) in jobs]
        for f in concurrent.futures.as_completed(futs):
            f.result()
    summary = summarize_results(out_dir / "telemetry.jsonl")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary["comparisons"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
