import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from ntad.evaluation import evaluate_scores
from ntad.labels import FaultEvent
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics


class MultiSiteHelperTests(unittest.TestCase):
    def test_canonicalize_devices_and_events_by_role(self):
        df = pd.DataFrame({"device": ["guangzhou-br-1", "guangzhou-fw", "guangzhou-traffic-vm"], "x": [1, 2, 3]})
        out = canonicalize_devices(df, "guangzhou")
        self.assertEqual(out["device"].tolist(), ["chengdu-br-1", "chengdu-fw", "chengdu-traffic-vm"])
        self.assertEqual(out["x"].tolist(), [1, 2, 3])
        self.assertEqual(df["device"].tolist()[0], "guangzhou-br-1")
        ev = FaultEvent("e1", pd.Timestamp("2026-01-01 00:10"), pd.Timestamp("2026-01-01 00:15"), "guangzhou-fw", "firewall", "acl_drop", "guangzhou")
        mapped = canonicalize_events([ev], "guangzhou")
        self.assertEqual(mapped[0].root_cause, "chengdu-fw")
        self.assertEqual(mapped[0].event_id, "e1")
        self.assertEqual(mapped[0].major, "firewall")
        with self.assertRaises(ValueError):
            canonicalize_devices(pd.DataFrame({"device": ["chengdu-br-1"]}), "guangzhou")
        with self.assertRaises(ValueError):
            canonicalize_events([ev], "nanjing")

    def test_pooled_metrics_sum_events_and_false_alarm_time(self):
        results = {}
        events_by_site = {}
        for site, target_dev, alert_devs, major in (
            ("s1", "chengdu-a", {"chengdu-a"}, "link"),
            ("s2", "chengdu-b", {"chengdu-b", "chengdu-c"}, "firewall"),
        ):
            minutes = pd.date_range("2026-01-01 00:00", periods=30, freq="min")
            rows = []
            for dev in sorted(set(["chengdu-a", "chengdu-b", "chengdu-c"])):
                for ts in minutes:
                    rows.append({"archive": "x", "timestamp": ts, "device": dev, "node_type": "x", "device_percentile": 0.1})
            scored = pd.DataFrame(rows)
            for ts in minutes[10:13]:
                scored.loc[(scored["device"] == target_dev) & (scored["timestamp"] == ts), "device_percentile"] = 0.9999
            ev = FaultEvent(f"{site}-e", pd.Timestamp("2026-01-01 00:10"), pd.Timestamp("2026-01-01 00:15"), target_dev, major, "x", site)
            results[site] = evaluate_scores(scored, [ev], threshold=0.999, cooldown_min=3.0)
            events_by_site[site] = [ev]
        pooled = pooled_evaluation_metrics(results, events_by_site, cooldown_min=3.0)
        self.assertEqual(pooled["n_events"], 2)
        self.assertEqual(pooled["events_detected"], 2)
        self.assertEqual(pooled["event_recall"], 1.0)
        self.assertEqual(pooled["per_major"]["link"]["detected"], 1)
        self.assertEqual(pooled["per_major"]["firewall"]["detected"], 1)
        self.assertEqual(pooled["n_minutes"], 60)
        self.assertEqual(pooled["tp_minutes"], 6)
        self.assertEqual(pooled["fp_episodes"], 0)
        self.assertIsNotNone(pooled["pr_auc"])


if __name__ == "__main__":
    unittest.main()
