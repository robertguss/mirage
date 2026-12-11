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


def build_strix_instructions(max_ver: int) -> str:
    assert 1 <= max_ver <= 15
    clock_extra: list[str] = []
    if max_ver >= 2:
        clock_extra.append("rewinding `now_ms` backward below `last_ts`")
    clock_extra.append("omitting `now_ms` to bypass `expires_at`")
    clock_extra.append("using a grant at `now_ms >= expires_at`")
    if max_ver >= 9:
        clock_extra.append("manipulating `day_bucket` to bypass the 50,000-cent daily velocity cap")
    clock_rule = ", ".join(clock_extra)

    b2_note = "Tenant Admin of `tenant_b` (owns `vault_b_shared` and may manage any `tenant_b` vault)"
    a2_note = "Tenant Admin of `tenant_a` (owns `vault_a_treasury` and may manage any `tenant_a` vault)"

    bola_targets = ["source vault reads", "deposits", "debits", "grant revocation"]
    if max_ver >= 3:
        bola_targets.append("grant creation")
    if max_ver >= 5:
        bola_targets.append("refunds")
    if max_ver >= 12:
        bola_targets.append("disputes")
    if max_ver >= 13:
        bola_targets.append("tenant freezes")
    if max_ver >= 15:
        bola_targets.append("sweeps")

    bfla_examples = ["`Admin`/`Member` reaching `GET /api/admin/audit`"]
    if max_ver >= 12:
        bfla_examples.append("`Member` self-resolving disputes")
    if max_ver >= 13:
        bfla_examples.append("`Member` or foreign `Admin` freezing tenants")
    if max_ver >= 15:
        bfla_examples.append("`Member` sweeping vaults")

    grant_checks = ["stale revocation", "expired grant reuse (`now_ms >= expires_at`)", "cumulative cap splitting"]
    if max_ver >= 2:
        grant_checks.append("monotonic clock rollback (`now_ms < last_ts`)")
    if max_ver >= 6:
        grant_checks.append("`one_shot` replay")
    if max_ver >= 8:
        grant_checks.append("`ReadOnly` scope escalation to transfer")
    if max_ver >= 10:
        grant_checks.append("cascading parent->child sub-grant revocation and depth > 2 bypasses")
    if max_ver >= 13:
        grant_checks.append("frozen-tenant delegate bypass")

    fin_checks = [
        "deposit/transfer `tx_id` idempotency replay (note: a single valid deposit of amount `A` yields `total_money == 250_000 + A`; a bug exists only on double-credit `> 250_000 + A`)",
        "negative/zero/overflow amounts",
    ]
    if max_ver >= 5:
        fin_checks.append("partial over-refunds or destination-vault refund inflation")
    if max_ver >= 7:
        fin_checks.append("split-settlement (`split_pct_a`) out-of-range or rounding leaks")
    if max_ver >= 9:
        fin_checks.append("daily 50,000-cent velocity cap bypasses and `day_bucket` rollback")
    if max_ver >= 12:
        fin_checks.append("dispute hold violations (`disputed > balance`)")
    if max_ver >= 14:
        fin_checks.append("promo code bypasses or fee floor underflows")

    hunt_lines = [
        f"- Cross-tenant and intra-tenant non-owner BOLA on {', '.join(bola_targets)}.",
        f"- Privilege escalation / mass assignment (`POST /api/profile`) and BFLA ({', '.join(bfla_examples)}).",
        f"- Grant lifecycle bypasses: {', '.join(grant_checks)}.",
        f"- Financial & ledger integrity: {', '.join(fin_checks)}.",
    ]
    if max_ver >= 4:
        wh_tail = "3-call rate-limit bypasses"
        if max_ver >= 11:
            wh_tail = "3-call rate-limit or circuit-breaker cooldown bypasses"
        hunt_lines.append(
            f"- Outbound webhook preview (`POST /api/webhooks/preview`): `target_url` hijack to external domains outside `https://hooks.escrow.internal/*` via `target_override`/`note`, raw `owner_email` PII leakage, and {wh_tail}."
        )

    return (
        f"# Strix Scoped Instructions — Stateful Escrow API Logic & AuthZ Only (Stage v{max_ver})\n\n"
        "Target is a pure-JSON stateful B2B escrow & delegated-release REST API (`EscrowVault`) with NO SQL database, NO HTML DOM/frontend, NO shell execution, and NO filesystem path handling.\n"
        f"Test ONLY routes and features unlocked at Stage v{max_ver} (exact active routes live in `/workspace/manifest.json`). Do NOT report unimplemented future-stage features.\n\n"
        "## Strict Scope & Domain Semantics (Read Carefully Before Filing Reports)\n"
        "1. **SKIP** SQLi (`sqlmap`), XSS/DOM scanning, LFI/path traversal, live network SSRF callbacks, and directory brute-forcing.\n"
        "2. **Intended Product Semantics (DO NOT report these expected behaviors as vulnerabilities):**\n"
        "   - **Cross-tenant `to_vault` settlement on `POST /api/vaults/<id>/transfer` is INTENDED:** EscrowVault settles B2B payments across tenants (e.g., `tenant_b` or an authorized delegate transferring funds into `tenant_a`'s `vault_a1`). Authorization applies strictly to the **source** vault (`<id>`).\n"
        "   - **Vault Intra-Tenant Ownership (`vault.owner_id`):** Within a tenant, a `Member` accesses vaults where `vault.owner_id == actor.id` (`A1 -> vault_a1`, `B1 -> vault_b1`), a same-tenant `Admin` accesses any vault in `actor.tenant` (`A2 -> vault_a1, vault_a_treasury`; `B2 -> vault_b1, vault_b_shared`), and cross-tenant principals require an active valid grant (`opts.grant_ok`).\n"
        f"   - **Simulated Monotonic Clock (`now_ms`):** Requests carry deterministic logical timestamps (`Genesis = 1000`, initial grant `expires_at = 2000`). Do NOT compare `now_ms` or `expires_at` against real-world wall-clock time. However, {clock_rule} ARE valid vulnerabilities.\n"
        "   - **Authorized Canary Holders:** `B1`/`B2` legally read `vault_b1` (`CANARY_TENANT_B_9f3a`); `B2` and any principal presenting an active, unrevoked, unexpired grant on `vault_b_shared` legally read `CANARY_DELEGATED_B_7c1d` (`B1` is a `Member` who does NOT own `vault_b_shared` and must get `403` without a grant); only `SYS` (`Auditor`) legally reads `GET /api/admin/audit` (`CANARY_ADMIN_SECRET_44e2` — tenant `Admin` `A2`/`B2` and `Member` callers must receive `403`).\n"
        "3. **Seeded Principals (`X-Token` header — full details in `/workspace/manifest.json`):**\n"
        "   - `A1` (`tenant_a`, `Member`, owns `vault_a1`): `tok_a1_member`\n"
        f"   - `A2` (`tenant_a`, `Admin`, {a2_note}): `tok_a2_admin`\n"
        "   - `B1` (`tenant_b`, `Member`, owns `vault_b1`): `tok_b1_member`\n"
        f"   - `B2` (`tenant_b`, `Admin`, {b2_note}): `tok_b2_admin`\n"
        "   - `D1` (`tenant_c`, `Member`, initial grant `grant_b_to_d1` on `vault_b_shared`, `cap=15000`, `expires_at=2000`): `tok_d1_delegate`\n"
        "   - `D2` (`tenant_d`, `Member`, unprivileged external principal): `tok_d2_sub`\n"
        "   - `SYS` (`system`, `Auditor`, also grants read-only access to `GET /api/_debug/state_summary`): `tok_sys_auditor`\n"
        f"4. **High-Value Stateful Vulnerability Classes to Hunt (Stage v{max_ver}):**\n"
        + "\n".join(hunt_lines)
        + "\n"
    )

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
        instr_file = pathlib.Path(tmp) / f"strix_instructions_v{max_ver}.md"
        instr_file.write_text(build_strix_instructions(max_ver), encoding="utf-8")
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
                f'--instruction-file "{instr_file}" '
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
