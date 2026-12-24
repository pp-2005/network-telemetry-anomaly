import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from ntad.evaluation import evaluate_scores
from ntad.labels import load_events


class LabelTests(unittest.TestCase):
    def test_load_events_filters_site_and_sorts(self):
        tmp_root = Path(__file__).resolve().parents[1] / "artifacts" / "_test_tmp"
        ref = tmp_root / "labels_case"
        if ref.exists():
            import shutil
            shutil.rmtree(ref, ignore_errors=True)
        ref.mkdir(parents=True, exist_ok=True)
        if True:
            rows = [
                {"ground_truth_id": "e2", "start_time": "2026-01-01T02:00:00.000Z", "end_time": "2026-01-01T02:05:00.000Z", "root_cause": {"network_element_id": "chengdu-fw"}, "fault_category": {"major_category": "firewall", "sub_category": "acl_drop"}},
                {"ground_truth_id": "e1", "start_time": "2026-01-01T01:00:00.000Z", "end_time": "2026-01-01T01:10:00.000Z", "root_cause": {"network_element_id": "chengdu-cr-1"}, "fault_category": {"major_category": "routing", "sub_category": "bgp_session_down"}},
                {"ground_truth_id": "other", "start_time": "2026-01-01T01:00:00.000Z", "end_time": "2026-01-01T01:10:00.000Z", "root_cause": {"network_element_id": "wuhan-fw"}, "fault_category": {"major_category": "firewall", "sub_category": "acl_drop"}},
            ]
            (ref / "groundtruth__phase1__ground_truth.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            events = load_events(1, "chengdu", ref_dir=ref)
        self.assertEqual([e.event_id for e in events], ["e1", "e2"])
        self.assertEqual(events[0].major, "routing")
        self.assertEqual(events[0].root_cause, "chengdu-cr-1")
        self.assertAlmostEqual(events[0].duration_minutes, 10.0)
        self.assertNotIn("wuhan-fw", [e.root_cause for e in events])


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.minutes = pd.date_range("2026-01-01 00:00", periods=60, freq="min")
        rows = []
        for dev in ["chengdu-dev-a", "chengdu-dev-b"]:
            for ts in self.minutes:
                rows.append({"archive": "x", "timestamp": ts, "device": dev, "node_type": "x", "device_percentile": 0.5})
        self.scored = pd.DataFrame(rows)
        self.events = load_events(1, "chengdu", ref_dir=Path("does-not-exist")) if False else []
        from ntad.labels import FaultEvent
        self.events = [FaultEvent("evt-1", pd.Timestamp("2026-01-01 00:10"), pd.Timestamp("2026-01-01 00:15"), "chengdu-dev-a", "resource", "cpu_pressure", "chengdu")]

    def _set(self, dev, minute, value):
        mask = (self.scored["device"] == dev) & (self.scored["timestamp"] == pd.Timestamp("2026-01-01") + pd.Timedelta(minutes=minute))
        self.scored.loc[mask, "device_percentile"] = value

    def test_detection_latency_false_alarm_and_rca(self):
        for minute in (11, 12, 13):
            self._set("chengdu-dev-a", minute, 0.9995)
        self._set("chengdu-dev-b", 40, 0.9996)
        result = evaluate_scores(self.scored, self.events, threshold=0.999)
        m = result["metrics"]
        self.assertEqual(m["n_events"], 1)
        self.assertEqual(m["events_detected"], 1)
        self.assertEqual(m["event_recall"], 1.0)
        self.assertAlmostEqual(m["latency_mean_min"], 1.0)
        self.assertAlmostEqual(m["rca_top1_accuracy_detected"], 1.0)
        self.assertTrue(result["events"][0]["root_device_alerted"])
        self.assertEqual(m["fp_episodes"], 1)
        self.assertEqual(m["tp_minutes"], 3)
        self.assertEqual(m["fp_minutes"], 1)
        self.assertGreater(m["false_alarms_per_hour"], 0.0)
        self.assertGreater(m["pr_auc"], 0.3)

    def test_no_alerts(self):
        result = evaluate_scores(self.scored, self.events, threshold=1.1)
        m = result["metrics"]
        self.assertEqual(m["events_detected"], 0)
        self.assertEqual(m["event_recall"], 0.0)
        self.assertEqual(m["fp_episodes"], 0)
        self.assertIsNone(m["latency_mean_min"])


if __name__ == "__main__":
    unittest.main()
