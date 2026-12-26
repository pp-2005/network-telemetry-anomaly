import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ntad.uncertainty import paired_bootstrap_recall_deltas, wilson_interval


class UncertaintyTests(unittest.TestCase):
    def test_wilson_interval_contains_point_estimate(self):
        lo, hi = wilson_interval(24, 60)
        self.assertLessEqual(lo, 0.4)
        self.assertGreaterEqual(hi, 0.4)
        self.assertGreaterEqual(lo, 0.0)
        self.assertLessEqual(hi, 1.0)
        self.assertEqual(wilson_interval(0, 0), (0.0, 0.0))

    def test_paired_bootstrap_delta_and_special_keys(self):
        primary = {
            "s1": {"events": [
                {"event_id": "a", "major": "firewall", "detected": True},
                {"event_id": "b", "major": "firewall", "detected": False},
            ]},
            "s2": {"events": [
                {"event_id": "c", "major": "link", "detected": True},
                {"event_id": "d", "major": "link", "detected": False},
            ]},
            "_pooled": {"events_detected": 2},
        }
        candidate = {
            "s1": {"events": [
                {"event_id": "a", "major": "firewall", "detected": True},
                {"event_id": "b", "major": "firewall", "detected": True},
            ]},
            "s2": {"events": [
                {"event_id": "c", "major": "link", "detected": True},
                {"event_id": "d", "major": "link", "detected": False},
            ]},
        }
        out = paired_bootstrap_recall_deltas(primary, candidate, n_boot=500, seed=7)
        self.assertEqual(out["all"]["n"], 4)
        self.assertAlmostEqual(out["all"]["delta"], 0.25)
        self.assertAlmostEqual(out["firewall"]["delta"], 0.5)
        self.assertEqual(out["link"]["delta"], 0.0)
        self.assertGreaterEqual(out["all"]["bootstrap_ci95"][0], 0.0)
        self.assertLessEqual(out["all"]["bootstrap_ci95"][1], 1.0)

if __name__ == "__main__":
    unittest.main()