import tempfile
import unittest
from pathlib import Path

from rules import step_order
from server import CafeStore


class DaybreakPlainTests(unittest.TestCase):
    def test_standard_lifecycle_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CafeStore(Path(tmp) / "orders.sqlite")
            st, o1 = store.act({"action": "Place", "drink": "Latte"})
            self.assertEqual(st, 200)
            self.assertEqual(o1["phase"], "Waiting")
            st, _ = store.act({"action": "Collect", "number": o1["number"]})
            self.assertEqual(st, 409)
            st, o1_ready = store.act({"action": "Prepare", "number": o1["number"]})
            self.assertEqual(st, 200)
            self.assertEqual(o1_ready["phase"], "Ready")
            self.assertGreater(o1_ready["pickup_key"], 0)
            st, o1_done = store.act({"action": "Collect", "number": o1["number"]})
            self.assertEqual(st, 200)
            self.assertEqual(o1_done["phase"], "Collected")

    def test_queue_ordering_and_restart_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "orders.sqlite"
            store = CafeStore(db)
            store.act({"action": "Place", "drink": "Latte"})
            store.act({"action": "Place", "drink": "Espresso"})
            store.act({"action": "Prepare", "number": 102})
            store.act({"action": "Prepare", "number": 101})
            reopened = CafeStore(db)
            ready = sorted(
                [o for o in reopened.active_orders() if o["phase"] == "Ready"],
                key=lambda o: o["pickup_key"],
            )
            self.assertEqual([o["number"] for o in ready], [102, 101])

    def test_step_order_pure_transitions(self):
        res = step_order({"phase": "Waiting", "pickup_key": 0}, "Prepare", 7)
        self.assertTrue(res["accepted"])
        self.assertEqual(res["state"], {"phase": "Ready", "pickup_key": 7})


if __name__ == "__main__":
    unittest.main()
