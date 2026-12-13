import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
MIRAGE_APP = REPO_ROOT / "apps" / "daybreak-coffee"
PLAIN_APP = HERE / "plain_baseline"

sys.path.insert(0, str(HERE))
import oracle


class DaybreakBaselineTests(unittest.TestCase):
    def test_v0_oracle_passes_both_mirage_and_plain_arms(self):
        mirage_res = oracle.evaluate(MIRAGE_APP, "v0")
        self.assertTrue(mirage_res["ok"], mirage_res)
        plain_res = oracle.evaluate(PLAIN_APP, "v0")
        self.assertTrue(plain_res["ok"], plain_res)

    def test_plain_baseline_unit_tests_pass(self):
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(PLAIN_APP), "-v"],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_mirage_impact_passes_on_daybreak_coffee(self):
        binary = oracle.find_mirage_bin()
        proc = subprocess.run(
            [binary, "impact", str(MIRAGE_APP)],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ship_ready"], data)


if __name__ == "__main__":
    unittest.main()
