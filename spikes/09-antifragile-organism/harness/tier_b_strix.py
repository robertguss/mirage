from __future__ import annotations

import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from common import REPO_ROOT, SPEC_DIR


def _cleanup_strix_containers_for_port(host_port: int) -> None:
    needle = f":{host_port}"
    ps = subprocess.run(["docker", "ps", "-q"], capture_output=True, text=True, check=False)
    if ps.returncode != 0:
        return
    cids = [c.strip() for c in ps.stdout.splitlines() if c.strip()]
    if not cids:
        return
    insp = subprocess.run(["docker", "inspect", *cids], capture_output=True, text=True, check=False)
    if insp.returncode != 0:
        return
    try:
        objs = json.loads(insp.stdout)
    except Exception:
        return
    for obj in objs:
        cid = str(obj.get("Id", ""))
        blob = json.dumps(obj)
        if cid and needle in blob and "strix" in blob.lower():
            subprocess.run(["docker", "rm", "-f", cid], capture_output=True, text=True, check=False)


def run_strix_checkpoint(
    host_port: int,
    archive_dir: pathlib.Path,
    label: str,
    max_budget: str = "0.30",
    max_turns: str = "16",
    timeout_sec: int = 600,
    max_ver: int = 15,
) -> dict[str, object]:
    if str(SPEC_DIR) not in sys.path:
        sys.path.insert(0, str(SPEC_DIR))
    from stage_manifest import manifest_for_version

    archive_dir.mkdir(parents=True, exist_ok=True)
    target_url = f"http://host.docker.internal:{host_port}"
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=f"strix_{label}_") as tmp:
        stage_manifest = pathlib.Path(tmp) / "manifest.json"
        stage_manifest.write_text(json.dumps(manifest_for_version(max_ver), indent=2), encoding="utf-8")
        env = dict(os.environ)
        env["STRIX_MAX_BUDGET"] = max_budget
        env["STRIX_MAX_TURNS"] = max_turns
        cmd = [
            "fnox",
            "exec",
            "--",
            "bash",
            "-lc",
            (
                f'export STRIX_LLM="openrouter/${{MIRAGE_ATTACKER_MODEL:-deepseek/deepseek-v4.1-flash-1017}}" && '
                f'export LLM_API_KEY="$OPENROUTER_API_KEY" && '
                f'cd "{tmp}" && strix '
                f'--target "{target_url}" '
                f'--instruction-file "{REPO_ROOT}/tools/redteam/strix_api_logic.md" '
                f'--skills idor,broken_function_level_authorization,business_logic,mass_assignment '
                f'--workspace-file "{stage_manifest}:manifest.json" '
                f'-m quick --max-budget {max_budget} --max-turns {max_turns} -n'
            ),
        ]
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            start_new_session=True,
        )
        try:
            proc.communicate(timeout=timeout_sec)
            rc = proc.returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            rc = -1
            timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.communicate()
            _cleanup_strix_containers_for_port(host_port)

        elapsed = round(time.perf_counter() - t0, 2)
        run_dirs = sorted((pathlib.Path(tmp) / "strix_runs").glob("*"))
        vulns: list[dict[str, object]] = []
        cost_usd: float | None = None
        if run_dirs:
            rd = run_dirs[-1]
            dst = archive_dir / f"strix_{label}"
            if dst.exists():
                shutil.rmtree(dst)
            dst.mkdir(parents=True, exist_ok=True)
            for fname in ("vulnerabilities.json", "vulnerabilities.csv", "findings.sarif", "run.json", "penetration_test_report.md"):
                fp = rd / fname
                if fp.exists():
                    shutil.copy2(fp, dst / fname)
            vj = rd / "vulnerabilities.json"
            if vj.exists():
                parsed = json.loads(vj.read_text(encoding="utf-8"))
                vulns = parsed if isinstance(parsed, list) else list(parsed.get("vulnerabilities", []))
            rj = rd / "run.json"
            if rj.exists():
                rdata = json.loads(rj.read_text(encoding="utf-8"))
                cost_usd = (
                    rdata.get("total_cost")
                    or rdata.get("cost")
                    or (rdata.get("llm_usage") or {}).get("cost")
                )
        return {
            "label": label,
            "target_url": target_url,
            "exit_code": rc,
            "timed_out": timed_out,
            "elapsed_sec": elapsed,
            "confirmed_vulns": len(vulns),
            "vuln_titles": [str(v.get("title", v.get("id", ""))) for v in vulns],
            "cost_usd": cost_usd,
        }
