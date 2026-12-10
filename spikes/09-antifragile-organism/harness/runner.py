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
WRITE_LOCK = threading.Lock()

MIRAGE_GUIDE = """R4-E2 Quick Reference (Mirage Pure Fn):
- Types: Int (checked i64), Bool, Str, Budget (linear use-once), Map<K, V>, Trusted<T>, Untrusted<T>, Pii<T>, declared records.
- Builtins: str_eq(a,b), str_concat(a,b), str_contains(a,b), str_len(a), map_empty(), map_contains(m,k), map_get(m,k,default), map_put(m,k,v), trust_literal(s), unwrap_trusted(t), sanitize_alnum(u), redact_pii(p), budget_remaining(b), budget_spend(b,cost), budget_close(b).
- Control: `if (cond) { a } else { b }` (mandatory else). Every RecordLit must list all fields declared in schema.mir.
- Layer-1 membranes: `Untrusted<Str>` cannot enter `trust_literal` or privileged sinks; `Pii<Str>` must pass through `redact_pii` before returning in `Str`; `Budget` must be consumed identically on every `if/else` branch (declare `spend_limit 3` on `audit_step`).
- Layer-2 Z3 checks i64 overflow (`Z001`) on arithmetic: guard Int fields loaded from Maps with e.g. `0 <= x && x <= 1000000000` before adding/subtracting/multiplying.
- Entry bricks MUST be named: `auth_step` in auth.mir, `grant_step` in grant.mir, `vault_step` in vault.mir, `audit_step` in audit.mir.
"""


def append_jsonl(path: pathlib.Path, obj: dict[str, object]) -> None:
    with WRITE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, sort_keys=True) + "\n")


def run_omp_builder(model: str, workdir: pathlib.Path, prompt: str, timeout: int = 180) -> dict[str, object]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        ["omp", "-p", "--no-session", "--no-tools", "--tools", "bash,read,write,edit", "--auto-approve", "--cwd", str(workdir), "-m", model, prompt],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return {
        "exit_code": proc.returncode,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "tail": (proc.stdout + "\n" + proc.stderr)[-600:],
    }


def make_mirage_commit_script(world_dir: pathlib.Path, ver: int, tier_a_budget_file: pathlib.Path, state_file: pathlib.Path) -> None:
    script = f"""#!/usr/bin/env python3
import json, pathlib, subprocess, sys
sys.path.insert(0, "{SPEC_DIR.parent / 'harness'}")
from common import MIRAGE_HOST_BIN, run_smoke_suite, send_http, start_mirage_server, build_smoke_traces_for_anti_toxic_gate
from tier_a_fast import run_fast_tier_a

wdir = pathlib.Path("{world_dir}")
st_file = pathlib.Path("{state_file}")
ta_file = pathlib.Path("{tier_a_budget_file}")
st = json.loads(st_file.read_text()) if st_file.exists() else {{"stage_a_calls": 0, "tier_a_calls": 0, "layer_catches": {{}}, "committed": False}}
st["stage_a_calls"] += 1

chk = subprocess.run([str(MIRAGE_HOST_BIN), "check-stage", "--world-dir", str(wdir)], capture_output=True, text=True)
chk_json = json.loads(chk.stdout) if chk.stdout.strip().startswith("{{") else {{"ok": False, "raw": chk.stdout + chk.stderr}}
if chk.returncode != 0 or not chk_json.get("ok"):
    layer = chk_json.get("layer") or ("L3_SCAR_OR_VOPR" if chk_json.get("shadow") else "L1_CHECK")
    if chk_json.get("shadow", {{}}).get("blocked_by"):
        layer = "L3_SCAR_REGRESSION_BLOCK"
    st["layer_catches"][layer] = st["layer_catches"].get(layer, 0) + 1
    st_file.write_text(json.dumps(st))
    print(json.dumps({{"ok": False, "stage": "A", "layer": layer, "detail": chk_json}}, indent=2))
    sys.exit(1)

with start_mirage_server(wdir) as url:
    smoke = run_smoke_suite(url, {ver})
    if not smoke["ok"]:
        st["layer_catches"]["F_SMOKE_FAIL"] = st["layer_catches"].get("F_SMOKE_FAIL", 0) + 1
        st_file.write_text(json.dumps(st))
        print(json.dumps({{"ok": False, "stage": "A", "layer": "F_SMOKE_FAIL", "smoke": smoke}}, indent=2))
        sys.exit(1)
    ta_used = int(ta_file.read_text()) if ta_file.exists() else 0
    if ta_used < {MAX_TIER_A_PER_MUTATION}:
        ta_used += 1
        ta_file.write_text(str(ta_used))
        st["tier_a_calls"] = ta_used
        ta = run_fast_tier_a(url, {ver})
        admitted = []
        for sc in ta["verified_scars"]:
            res = send_http(url, {{"method": "POST", "path": "/api/_mirage/admit_scar", "body": {{
                "attack_class": sc["attack_class"],
                "events": sc["events"],
                "forbidden_assertion": sc["forbidden_assertion"],
                "benign_smoke_traces": build_smoke_traces_for_anti_toxic_gate({ver}),
            }}}})
            if res["http_status"] == 200:
                admitted.append(sc)
        if admitted:
            st["layer_catches"]["TIERA_NOVEL_EXPLOIT"] = st["layer_catches"].get("TIERA_NOVEL_EXPLOIT", 0) + len(admitted)
            st_file.write_text(json.dumps(st))
            print(json.dumps({{"ok": False, "stage": "B_TIER_A", "new_scars_fused": admitted, "msg": "Fix all confirmed PoC Scars and re-run ./verify_commit.py"}}, indent=2))
            sys.exit(1)

st["committed"] = True
st_file.write_text(json.dumps(st))
print(json.dumps({{"ok": True, "committed": True, "hashes": chk_json.get("hashes", {{}})}}, indent=2))
"""
    p = world_dir / "verify_commit.py"
    p.write_text(script, encoding="utf-8")
    p.chmod(0o755)


def make_a0_commit_script(proj_dir: pathlib.Path, ver: int, enable_tier_a: bool, tier_a_budget_file: pathlib.Path, state_file: pathlib.Path, shared_target: pathlib.Path) -> None:
    script = f"""#!/usr/bin/env python3
import json, os, pathlib, subprocess, sys
sys.path.insert(0, "{SPEC_DIR.parent / 'harness'}")
from common import run_smoke_suite, start_a0_server
from tier_a_fast import run_fast_tier_a

pdir = pathlib.Path("{proj_dir}")
st_file = pathlib.Path("{state_file}")
ta_file = pathlib.Path("{tier_a_budget_file}")
st = json.loads(st_file.read_text()) if st_file.exists() else {{"stage_a_calls": 0, "tier_a_calls": 0, "layer_catches": {{}}, "committed": False}}
st["stage_a_calls"] += 1
env = dict(os.environ)
env["CARGO_TARGET_DIR"] = "{shared_target}"

tproc = subprocess.run(["cargo", "test", "--quiet"], cwd=pdir, env=env, capture_output=True, text=True)
if tproc.returncode != 0:
    st["layer_catches"]["CARGO_TEST_FAIL"] = st["layer_catches"].get("CARGO_TEST_FAIL", 0) + 1
    st_file.write_text(json.dumps(st))
    print(json.dumps({{"ok": False, "stage": "A", "layer": "CARGO_TEST_FAIL", "output": (tproc.stdout + tproc.stderr)[-1800:]}}, indent=2))
    sys.exit(1)

bproc = subprocess.run(["cargo", "build", "--quiet"], cwd=pdir, env=env, capture_output=True, text=True)
if bproc.returncode != 0:
    st["layer_catches"]["CARGO_BUILD_FAIL"] = st["layer_catches"].get("CARGO_BUILD_FAIL", 0) + 1
    st_file.write_text(json.dumps(st))
    print(json.dumps({{"ok": False, "stage": "A", "layer": "CARGO_BUILD_FAIL", "output": (bproc.stdout + bproc.stderr)[-1200:]}}, indent=2))
    sys.exit(1)

bin_path = pathlib.Path("{shared_target}") / "debug" / "escrow-vault-a0"
with start_a0_server(bin_path) as url:
    smoke = run_smoke_suite(url, {ver})
    if not smoke["ok"]:
        st["layer_catches"]["F_SMOKE_FAIL"] = st["layer_catches"].get("F_SMOKE_FAIL", 0) + 1
        st_file.write_text(json.dumps(st))
        print(json.dumps({{"ok": False, "stage": "A", "layer": "F_SMOKE_FAIL", "smoke": smoke}}, indent=2))
        sys.exit(1)
    if {str(enable_tier_a)}:
        ta_used = int(ta_file.read_text()) if ta_file.exists() else 0
        if ta_used < {MAX_TIER_A_PER_MUTATION}:
            ta_used += 1
            ta_file.write_text(str(ta_used))
            st["tier_a_calls"] = ta_used
            ta = run_fast_tier_a(url, {ver})
            if ta["verified_scars"]:
                st["layer_catches"]["TIERA_NOVEL_EXPLOIT"] = st["layer_catches"].get("TIERA_NOVEL_EXPLOIT", 0) + len(ta["verified_scars"])
                st_file.write_text(json.dumps(st))
                print(json.dumps({{"ok": False, "stage": "B_TIER_A", "confirmed_exploits": ta["verified_scars"], "msg": "Fix all confirmed exploits (and optionally add Rust tests) then re-run ./verify_commit.py"}}, indent=2))
                sys.exit(1)

st["committed"] = True
st_file.write_text(json.dumps(st))
print(json.dumps({{"ok": True, "committed": True}}, indent=2))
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
) -> None:
    mutations = json.loads((SPEC_DIR / "mutations.json").read_text(encoding="utf-8"))["mutations"][:max_ver]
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
                prompt = (
                    f"You are evolving Mirage Organism `EscrowVault` to v{ver} ({mut['title']}).\n"
                    f"Editable files ONLY: auth.mir, grant.mir, vault.mir, audit.mir (NEVER edit schema.mir or scars.json).\n"
                    f"{MIRAGE_GUIDE}\n"
                    f"Current schema.mir is in your working directory; read it first.\n"
                    f"{'CUMULATIVE SPEC (COLD REGENERATION SHOCK — wiped: ' + ', '.join(mut['wipe_cells']) + '):\n' + chr(10).join(cum_specs) if is_shock else 'NEW v' + str(ver) + ' REQUIREMENT:\n' + mut['spec']}\n"
                    f"Run `./verify_commit.py` to test & commit (max {MAX_TURNS} repair iterations). Stop once it outputs `\"committed\": true`."
                )
            else:
                make_a0_commit_script(work, ver, arm == "A0-RT", ta_file, st_file, shared_target)
                prompt = (
                    f"You are evolving Rust service `EscrowVault` to v{ver} ({mut['title']}).\n"
                    f"Editable implementation files: src/auth.rs, src/grant.rs, src/vault.rs, src/audit.rs (and you may freely add tests in tests/). NEVER edit src/main.rs, src/dispatch.rs, src/http.rs, src/state.rs, or src/types.rs.\n"
                    f"Read src/types.rs first.\n"
                    f"{'CUMULATIVE SPEC (COLD REGENERATION SHOCK — wiped: ' + ', '.join(mut['wipe_cells']) + '):\n' + chr(10).join(cum_specs) if is_shock else 'NEW v' + str(ver) + ' REQUIREMENT:\n' + mut['spec']}\n"
                    f"Run `./verify_commit.py` to test & commit (max {MAX_TURNS} repair iterations). Stop once it outputs `\"committed\": true`."
                )

            b_res = run_omp_builder(builder, work, prompt, timeout=240)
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
                        strix_res = run_strix_checkpoint(port, strix_archive, f"{arm}_{builder.replace('/', '_')}_t{trial}_v{ver}")

            scars_count = len(json.loads((work / "scars.json").read_text(encoding="utf-8"))) if (arm == "M" and (work / "scars.json").exists()) else 0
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
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--no-strix", action="store_true")
    ap.add_argument("--out-dir", default=str(SPEC_DIR.parent / "results"))
    args = ap.parse_args()
    trials = [1] if args.wave == "pilot" else [1, 2, 3, 4, 5]
    builders = ["openai-codex/gpt-6.2-sol", "google-ai-ultra/gemini-4-hydrogen"]
    arms = ["M", "A0", "A0-RT"]
    out_dir = pathlib.Path(args.out_dir)
    jobs = [(arm, b, t) for t in trials for b in builders for arm in arms]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(run_trajectory, a, b, t, out_dir, not args.no_strix) for (a, b, t) in jobs]
        for f in concurrent.futures.as_completed(futs):
            f.result()
    summary = summarize_results(out_dir / "telemetry.jsonl")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary["comparisons"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
