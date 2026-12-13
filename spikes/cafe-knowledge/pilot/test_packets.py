import re
import tempfile
import unittest
from pathlib import Path

from packets import ROOT, history, packet, release
from measure import references, walk, measure


class Packets(unittest.TestCase):
    def test_unaltered_baselines_and_common_reveal(self):
        for variant, folder in (("A", "narrative"), ("B", "linked")):
            for stage in (1, 2):
                name = f"{stage:02}.md"
                self.assertEqual(packet(variant, stage), {name: (ROOT / folder / name).read_text()})
        for variant in "ABC":
            self.assertEqual(packet(variant, 3), {"03.md": (ROOT / "evaluator/reveal.md").read_text()})

    def test_c_preserves_every_line_of_b(self):
        for stage in (1, 2):
            original = next(iter(packet("B", stage).values()))
            copy = "\n".join(packet("C", stage).values())
            def lines(s):
                for line in s.splitlines():
                    if not line or line == "## Pickup map" or "→" in line:
                        continue
                    yield re.sub(r"\]\((?:ordinary\.md|01\.md)?#", "](#", line)
            self.assertCountEqual(lines(original), lines(copy))

    def test_navigation_and_fresh_start(self):
        for n in (0, 120, 1200):
            files = {}
            for stage in (1, 2):
                files.update(packet("C", stage, n))
                reached = walk(files, f"{stage:02}.md")
                self.assertEqual(reached, {x for x in files if not x.startswith("equipment")})
                for name, text in files.items():
                    self.assertTrue(references(text) <= files.keys())
                    for target, anchor in re.findall(r"([a-z0-9-]+\.md)?#([a-z0-9]+)", text):
                        self.assertIn("## " + anchor.upper() + "\n", files[target or name])
                joined = "".join(files[x] for x in reached)
                self.assertNotIn("M0001", joined)
                self.assertEqual(set(re.findall(r"## O(\d)\n", joined)),
                                 set("12" if stage == 1 else "123456"))

    def test_missing_links_are_detectable(self):
        files = packet("C", 1) | packet("C", 2)
        broken = files.copy()
        del broken["pair.md"]
        with self.assertRaises(KeyError):
            walk(broken, "02.md")
        # Removing the route alone leaves no broken links but loses two observations.
        files["02.md"] = "\n".join(
            line for line in files["02.md"].splitlines() if "pair.md" not in line)
        reached = walk(files, "02.md")
        self.assertEqual(files.keys() - reached, {"pair.md"})
        self.assertNotRegex("".join(files[x] for x in reached), r"## O[56]")

    def test_equipment_log_is_identical(self):
        for variant in "ABC":
            for stage in (1, 2):
                text = "".join(packet(variant, stage, 120).values())
                self.assertEqual(text.count(history(stage, 120)), 1)
                self.assertEqual(text.count("- M"), 120)
                self.assertNotRegex(text, r"Z020|\[103, 102\]|\[102, 103\]|evaluator")
                if stage == 1:
                    self.assertNotRegex(text, r"\bO[3-6]\b|\b103\b")

    def test_cost_includes_the_details(self):
        size = lambda x: len(x.encode())
        for variant in "ABC":
            small = measure(variant, 120, size)
            large = measure(variant, 1200, size)
            self.assertGreater(large[4], small[4])
            if variant == "C":
                self.assertLess(small[2], small[3])
                self.assertEqual(small[3], large[3])
            else:
                self.assertEqual(large[3], large[4])

    def test_release_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            for variant in "ABC":
                folder = Path(tmp) / variant
                release(folder, variant, 1, 120)
                with self.assertRaises(ValueError):
                    release(folder, variant, 3, 120)
                with self.assertRaises(ValueError):
                    release(folder, variant, 2, 0)
                release(folder, variant, 2, 120)
                self.assertFalse((folder / "03.md").exists())
                release(folder, variant, 3, 120)
                self.assertTrue((folder / "03.md").is_file())


if __name__ == "__main__":
    unittest.main()
