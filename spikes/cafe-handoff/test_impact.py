"""Fast controls on the saved D1.1 observations. No daemon or browser required."""

import hashlib
import json
import unittest

from impact import RESULTS, infer, query


class ImpactTest(unittest.TestCase):
    def setUp(self):
        self.raw = (RESULTS / "impact.json").read_bytes()
        self.record = json.loads(self.raw)

    def test_current_record_and_independent_run_agree(self):
        result = json.loads((RESULTS / "impact-verification.json").read_text())
        self.assertEqual(
            result["evidence_sha256"], hashlib.sha256(self.raw).hexdigest()
        )
        self.assertEqual(result["prediction_errors"], [])
        answer = query(self.record, "pickup_key")
        self.assertEqual(set(answer["review"]), set(result["proposal_conflicts"]))
        self.assertEqual(set(answer["review"]), {"mirage", "plain"})
        for view, facts in self.record["predictions"].items():
            self.assertEqual(facts["ordinary_candidates"], ["phase", "pickup_key"])
            self.assertEqual(
                facts["expected_visible"], 103 in result["paused"]["views"][view]
            )

    def test_stale_board(self):
        self.record["sources"]["boards/plain.html"] = "earlier version"
        with self.assertRaisesRegex(ValueError, "Stale evidence"):
            query(self.record, "phase")

    def test_disconnected_observer(self):
        for sample in self.record["samples"].values():
            sample["views"]["original"] = []
        prediction = infer(self.record["samples"])["original"]
        self.assertIsNone(prediction["expected_visible"])
        self.assertTrue(prediction["needs_review"])


if __name__ == "__main__":
    unittest.main()
