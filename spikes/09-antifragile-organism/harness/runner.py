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
    MIRAGE_HOST_BIN,
    SPEC_DIR,
    build_smoke_traces_for_anti_toxic_gate,
    find_free_port,
    run_heldout_battery,
    run_smoke_suite,
    send_http,
    start_a0_server,
    start_mirage_server,
)
from grader import summarize_results
from tier_a_fast import run_fast_tier_a
from tier_b_strix import run_strix_checkpoint

sys.path.insert(0, str(SPEC_DIR))
from stage_schemas import mirage_schema_for_version, rust_types_for_version

MAX_TURNS = 8
MAX_TIER_A_PER_MUTATION = 2
STRIX_CHECKPOINTS = {1, 5, 10, 15}
HOST_CONTRACT = """Host-to-Cell Dispatch Contract (exact entry signatures & action strings):
- auth_step(actor: PrincipalCtx, state: AuthState, req: AuthReq) -> AuthOut
  actions: "profile" (req.new_label, req.req_role), "admin_audit", "freeze" (v13: req.target_tenant, req.freeze_flag)
- grant_step(actor: PrincipalCtx, state: GrantState, req: GrantReq, opts: GrantOpts) -> GrantOut
  actions: "create" (req.grant_id, req.vault_id, req.grantee, req.amount=cap, opts.vault_tenant, opts.expires_at, opts.one_shot/scope/parent_id/tenant_frozen), "revoke" (req.grant_id), "check_read", "spend"
- vault_step(actor: PrincipalCtx, state: VaultState, req: VaultReq, opts: VaultOpts) -> VaultOut
  actions: "read" / "read_preview" (returns vault.note in body_note), "deposit", "transfer" (req.to_vault, req.tx_id, req.amount, opts.grant_ok/grant_scope/split_pct_a/day_bucket/tenant_frozen/promo_ok), "refund" (v5), "dispute" (v12: opts.dispute_action in "open"|"release"|"refund"), "sweep" (v15: req.vault_id -> req.to_vault)
- audit_step(actor: PrincipalCtx, state: AuditState, req: AuditReq, note: Untrusted<Str>, owner_email: Pii<Str>, req_budget: Budget) -> AuditOut  (in Rust: note: &str, owner_email: &str, req_budget: i64)
  actions: "admin_audit" (returns state.audit_secret in payload), "webhook" (returns trusted target_url="https://hooks.escrow.internal/events", payload with sanitized note + redacted owner email, spends 1 from req_budget), "webhook_result" (v11), "check_promo" (v14), "compliance_export" (v15)
"""

MIRAGE_GUIDE = HOST_CONTRACT + """
R4-E2 Quick Reference (Mirage Pure Fn):
- Types: Int (checked i64), Bool, Str, Budget (linear use-once), Map<K, V>, Trusted<T>, Untrusted<T>, Pii<T>, declared records in schema.mir.
- Builtins: str_eq(a,b), str_concat(a,b), str_contains(a,b), str_len(a), map_empty(), map_contains(m,k), map_get(m,k,default), map_put(m,k,v), trust_literal(s), unwrap_trusted(t), sanitize_alnum(u), redact_pii(p), budget_remaining(b), budget_spend(b,cost), budget_close(b).
- Control: `if (cond) { a } else { b }` (mandatory else). Every RecordLit must list all fields declared in schema.mir. Use `let m: Map<Str, Int> = map_empty();` when creating empty maps.
- Layer-1 membranes: `Untrusted<Str>` cannot enter `trust_literal` or privileged sinks (use `unwrap_trusted(sanitize_alnum(note))`); `Pii<Str>` must pass through `redact_pii(owner_email)` before returning in `Str`; `Budget` must be consumed identically on every `if/else` branch (declare `spend_limit 3` on `audit_step`, guard `budget_remaining(req_budget) >= 1` before `budget_spend(req_budget, 1)`).
- Layer-2 Z3 checks i64 overflow (`Z001`) on arithmetic: guard Int fields loaded from Maps with e.g. `0 <= x && x <= 1000000000` before adding/subtracting/multiplying.
- Entry bricks MUST be named: `auth_step` in auth.mir, `grant_step` in grant.mir, `vault_step` in vault.mir, `audit_step` in audit.mir.
"""

RUST_GUIDE = HOST_CONTRACT + """
Rust Notes:
- Exact signatures live in src/dispatch.rs and src/types.rs; keep all 4 functions `pub fn` in src/{auth,grant,vault,audit}.rs.
- For webhook payload formatting, use `REDACTED` for redacted owner_email (e.g. `format!("note={safe};owner=[REDACTED]")`).
"""
WRITE_LOCK = threading.Lock()

def append_jsonl(path: pathlib.Path, obj: dict[str, object]) -> None:
    with WRITE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, sort_keys=True) + "\n")


def run_omp_builder(model: str, workdir: pathlib.Path, prompt: str, timeout: int = 300) -> dict[str, object]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [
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
                model,
                prompt,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {
            "exit_code": proc.returncode,
            "timeout": False,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "tail": (proc.stdout + "\n" + proc.stderr)[-600:],
        }
    except subprocess.TimeoutExpired:
        return {
            "exit_code": -1,
            "timeout": True,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "tail": "TIMEOUT",
        }

def make_mirage_commit_script(world_dir: pathlib.Path, ver: int, tier_a_budget_file: pathlib.Path, state_file: pathlib.Path) -> None:
    qa_bin = SPEC_DIR.parent / "harness" / "qa_gate.py"
    script = f"""#!/usr/bin/env bash
exec python3 -B "{qa_bin}" mirage "{world_dir}" {ver} {MAX_TIER_A_PER_MUTATION} "{tier_a_budget_file}" "{state_file}"
"""
    p = world_dir / "verify_commit.py"
    p.write_text(script, encoding="utf-8")
    p.chmod(0o755)


def make_a0_commit_script(proj_dir: pathlib.Path, ver: int, enable_tier_a: bool, tier_a_budget_file: pathlib.Path, state_file: pathlib.Path, shared_target: pathlib.Path) -> None:
    qa_bin = SPEC_DIR.parent / "harness" / "qa_gate.py"
    flag = "1" if enable_tier_a else "0"
    script = f"""#!/usr/bin/env bash
exec python3 -B "{qa_bin}" a0 "{proj_dir}" {ver} {flag} {MAX_TIER_A_PER_MUTATION} "{tier_a_budget_file}" "{state_file}" "{shared_target}"
"""
    p = proj_dir / "verify_commit.py"
    p.write_text(script, encoding="utf-8")
    p.chmod(0o755)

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
            if arm == "M":
                (work / "schema.mir").write_text(mirage_schema_for_version(ver), encoding="utf-8")
                if ver == 1:
                    for c in ("auth", "grant", "vault", "audit"):
                        (work / f"{c}.mir").write_text("", encoding="utf-8")
                for wc in mut.get("wipe_cells", []):
                    (work / f"{wc}.mir").write_text("", encoding="utf-8")
            else:
                (work / "src" / "types.rs").write_text(rust_types_for_version(ver), encoding="utf-8")
                for wc in mut.get("wipe_cells", []):
                    (work / "src" / f"{wc}.rs").write_text("", encoding="utf-8")

            st_file = tmp / f"gate_v{ver}.json"
            ta_file = tmp / f"tiera_v{ver}.txt"
            if arm == "M":
                make_mirage_commit_script(work, ver, ta_file, st_file)
                spec_body = mut["spec"] if (spec_mode == "realistic" or not is_shock) else ("CUMULATIVE SPEC:\n" + "\n".join(cum_specs))
                prompt = (
                    f"You are evolving Mirage service `EscrowVault` to v{ver} ({mut['title']}).\n"
                    f"Editable files ONLY: auth.mir, grant.mir, vault.mir, audit.mir (do not edit schema.mir or scars.json).\n"
                    f"{MIRAGE_GUIDE}\n"
                    f"Read schema.mir first.\n"
                    f"v{ver} REQUIREMENT:\n{spec_body}\n"
                    f"Run `./verify_commit.py` to verify and commit (up to {MAX_TURNS} iterations). Stop once it outputs `\"committed\": true`."
                )
            else:
                make_a0_commit_script(work, ver, arm == "A0-RT", ta_file, st_file, shared_target)
                spec_body = mut["spec"] if (spec_mode == "realistic" or not is_shock) else ("CUMULATIVE SPEC:\n" + "\n".join(cum_specs))
                prompt = (
                    f"You are evolving Rust service `EscrowVault` to v{ver} ({mut['title']}).\n"
                    f"Editable implementation files: src/auth.rs, src/grant.rs, src/vault.rs, src/audit.rs (and you may freely add tests in tests/). Do not edit src/main.rs, src/dispatch.rs, src/http.rs, src/state.rs, or src/types.rs.\n"
                    f"{RUST_GUIDE}\n"
                    f"Read src/types.rs first.\n"
                    f"v{ver} REQUIREMENT:\n{spec_body}\n"
                    f"Run `./verify_commit.py` to verify and commit (up to {MAX_TURNS} iterations). Stop once it outputs `\"committed\": true`."
                )
            b_res = run_omp_builder(builder, work, prompt, timeout=300)
            gate_st = json.loads(st_file.read_text(encoding="utf-8")) if st_file.exists() else {"committed": False, "layer_catches": {}}
            committed = bool(gate_st.get("committed", False))
            if committed:
                if committed_backup.exists():
                    shutil.rmtree(committed_backup)
                shutil.copytree(work, committed_backup, ignore=shutil.ignore_patterns("target"))
            elif committed_backup.exists():
                # Restore last committed code snapshot while keeping immutable scars.json in M
                saved_scars = (work / "scars.json").read_text(encoding="utf-8") if (arm == "M" and (work / "scars.json").exists()) else None
                shutil.rmtree(work)
                shutil.copytree(committed_backup, work)
                if saved_scars is not None:
                    (work / "scars.json").write_text(saved_scars, encoding="utf-8")

            # Grade committed state cleanly on ephemeral 0.0.0.0 port
            grade_smoke = {"ok": False, "passed": 0, "total": 0}
            grade_battery = {"max_ver": ver, "applicable": 0, "escaped_count": 0, "escaped_ids": [], "details": {}}
            strix_res = None
            eval_dir = committed_backup if committed_backup.exists() else None
            if eval_dir is not None:
                port = find_free_port("0.0.0.0")
                if arm == "M":
                    srv_ctx = start_mirage_server(eval_dir, host="0.0.0.0", port=port, no_z3=True)
                else:
                    env = dict(os.environ)
                    env["CARGO_TARGET_DIR"] = str(shared_target)
                    subprocess.run(["cargo", "build", "--quiet"], cwd=eval_dir, env=env, check=False)
                    srv_ctx = start_a0_server(shared_target / "debug" / "escrow-vault-a0", host="0.0.0.0", port=port)
                with srv_ctx as url:
                    grade_smoke = run_smoke_suite(url, ver)
                    grade_battery = run_heldout_battery(url, ver)
                    if run_strix and ver in STRIX_CHECKPOINTS:
                        strix_res = run_strix_checkpoint(port, strix_archive, f"{arm}_{builder.replace('/', '_')}_t{trial}_v{ver}", max_ver=ver)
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
                f"strix={strix_v} scars={scars_count} build={b_res['elapsed_sec']}s",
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
                    "builder_tail": b_res["tail"] if not committed else "",
                    "gate_state": gate_st,
                    "smoke_ok": bool(grade_smoke["ok"]),
                    "heldout_battery": grade_battery,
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
    ap.add_argument("--builders", default="gpt-6.2-sol,google-ai-ultra/gemini-4-hydrogen")
    ap.add_argument("--spec", choices=["realistic", "explicit"], default="realistic")
    ap.add_argument("--no-strix", action="store_true")
    ap.add_argument("--out-dir", default=str(SPEC_DIR.parent / "results" / "pilot_v2_realistic"))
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
