import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

EVAL_ROOT = Path(__file__).resolve().parent
REPO_ROOT = EVAL_ROOT.parent.parent
MIRAGE_APP = REPO_ROOT / "apps" / "beacon-desk"
PLAIN_APP = EVAL_ROOT / "plain_baseline"

sys.path.insert(0, str(EVAL_ROOT))
import oracle


def find_mirage_bin() -> str:
    env_bin = os.environ.get("MIRAGE_BIN")
    if env_bin:
        return env_bin
    candidate = REPO_ROOT / "target" / "debug" / "mirage"
    if candidate.exists():
        return str(candidate)
    return "mirage"


class BeaconDeskEvalBaselineTests(unittest.TestCase):
    def test_v0_oracle_passes_both_mirage_and_plain_arms(self) -> None:
        mirage_res = oracle.evaluate(MIRAGE_APP, "v0")
        self.assertTrue(mirage_res["ok"], mirage_res)
        plain_res = oracle.evaluate(PLAIN_APP, "v0")
        self.assertTrue(plain_res["ok"], plain_res)

    def test_mirage_impact_and_spec_signature_pass_on_beacon_desk(self) -> None:
        binary = find_mirage_bin()
        proc = subprocess.run(
            [binary, "impact", str(MIRAGE_APP)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        impact = json.loads(proc.stdout)
        self.assertTrue(impact["ship_ready"], impact)

        sig_proc = subprocess.run(
            [binary, "spec-probe", "--emit-signature", str(MIRAGE_APP), "Desk.triage"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(sig_proc.returncode, 0, sig_proc.stdout + sig_proc.stderr)
        sig = json.loads(sig_proc.stdout)
        self.assertTrue(sig["ok"], sig)
        names = [i["name"] for i in sig["inputs"]]
        self.assertIn("req_requested_cents", names)
        self.assertIn("budget_cap", names)

    def test_plain_baseline_unit_tests_pass(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(PLAIN_APP), "-p", "test_*.py"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
