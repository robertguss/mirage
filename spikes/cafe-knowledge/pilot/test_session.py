"""Check that a reader cannot get tomorrow's evidence through today's interface."""
import json
from pathlib import Path
import tempfile
import unittest

from session import initialize, interact


class Reader(unittest.TestCase):
    def test_release_after_answer(self):
        with tempfile.TemporaryDirectory() as t:
            for variant in "ABC":
                d = Path(t) / variant
                initialize(d, variant, 120)
                self.assertIn("O1", interact(d, "start", []))
                self.assertNotIn("02.md", interact(d, "list", []))
                self.assertEqual(interact(d, "read", ["03.md"]).splitlines()[-1], "Unavailable.")
                with self.assertRaises(ValueError):
                    interact(d, "answer", [], " ")
                self.assertIn("103", interact(d, "answer", [], "first"))
                self.assertEqual((d / "1.md").read_text(), "first")
                self.assertNotIn("03.md", interact(d, "list", []))
                self.assertIn("Z020", interact(d, "answer", [], "forecast"))
                self.assertEqual((d / "2.md").read_text(), "forecast")
                self.assertEqual(interact(d, "answer", [], "final"), "Complete.")
                with self.assertRaises(ValueError):
                    interact(d, "start", [])
                events = [json.loads(line) for line in (d / "events.jsonl").read_text().splitlines()]
                self.assertEqual([e["stage"] for e in events if e["action"] == "answer"], [1, 2, 3])

    def test_focus_changes_only_recommendations(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "trial"
            initialize(d, "C", 120, focused=True)
            for i, action in enumerate(["start", "answer"], 1):
                entry = interact(d, action, [], "first")
                name = f"equipment-{i}.md"
                self.assertNotIn(name, entry)
                self.assertIn(name, interact(d, "list", []))
                self.assertIn("Equipment log", interact(d, "read", [name]))

    def test_cold_start_and_omission(self):
        with tempfile.TemporaryDirectory() as t:
            for v in "ABC":
                d = Path(t) / v
                initialize(d, v, 120, cold=True, omit_route=(v == "C"))
                start = interact(d, "start", [])
                self.assertIn("02.md", start)
                self.assertEqual("--- 01.md ---" in start, v != "C")
                if v == "C":
                    self.assertNotIn("pair.md", start)
                    self.assertIn("pair.md", interact(d, "list", []))
                    self.assertIn("O6", interact(d, "read", ["pair.md"]))
                self.assertIn("Z020", interact(d, "answer", [], "forecast"))
                self.assertFalse((d / "1.md").exists())


if __name__ == "__main__":
    unittest.main()
