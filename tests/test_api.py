import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np
import pandas as pd

from ntad import api
from ntad.detectors import IsolationForestDetector, RobustDetector


def _mini_bundle():
    rng = np.random.default_rng(1)
    times = pd.date_range("2026-01-01", periods=60, freq="min")
    rows = []
    for dev, base in [("chengdu-a", 1.0), ("chengdu-b", 2.0)]:
        for ts in times:
            rows.append({"archive": "x", "timestamp": ts, "device": dev, "node_type": "br", "f1": base + rng.normal(0, 0.01), "f2": rng.normal(0, 0.01)})
    df = pd.DataFrame(rows)
    normal = pd.Series(True, index=df.index)
    robust = RobustDetector(["f1", "f2"], top_k=1).fit(df, normal)
    iso = IsolationForestDetector(["f1", "f2"], n_estimators=50, ema_span=2, random_state=42).fit(df, normal)
    return {"version": "test", "created_at": "2026-01-01T00:00:00Z", "site": "chengdu", "train_phase": 1, "primary_name": "mini_if", "alpha": 0.1, "threshold": 0.9, "features": ["f1", "f2"], "robust": robust, "detector": iso}


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        cls.old_bundle = api.SERVICE.bundle
        cls.old_error = api.SERVICE.load_error
        cls.bundle = _mini_bundle()
        api.SERVICE.bundle = cls.bundle
        api.SERVICE.load_error = None
        cls.client = TestClient(api.app)

    @classmethod
    def tearDownClass(cls):
        api.SERVICE.bundle = cls.old_bundle
        api.SERVICE.load_error = cls.old_error

    def test_health_and_model_info(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["model_loaded"])
        r = self.client.get("/api/v1/model")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["features"], ["f1", "f2"])
        self.assertEqual(r.json()["train_phase"], 1)

    def test_score_normal_and_anomalous_records(self):
        records = []
        for i in range(4):
            records.append({"timestamp": f"2026-01-01T00:0{i}:00Z", "device": "chengdu-a", "f1": 1.0, "f2": 0.0})
        payload = {"records": records}
        r = self.client.post("/api/v1/score", json=payload)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(len(body["results"]), 4)
        self.assertFalse(body["results"][-1]["alert"])
        records.append({"timestamp": "2026-01-01T00:05:00Z", "device": "chengdu-a", "f1": 50.0, "f2": 0.0})
        records.append({"timestamp": "2026-01-01T00:06:00Z", "device": "chengdu-a", "f1": 50.0, "f2": 0.0})
        r = self.client.post("/api/v1/score", json={"records": records})
        self.assertEqual(r.status_code, 200, r.text)
        last = r.json()["results"][-1]
        self.assertTrue(last["alert"])
        self.assertEqual(last["top_device"], "chengdu-a")
        self.assertGreaterEqual(last["site_score"], 0.9)
        self.assertEqual(last["top_signals"][0]["feature"], "f1")

    def test_missing_feature_is_zero_filled_and_counted(self):
        r = self.client.post("/api/v1/score", json={"records": [{"timestamp": "2026-01-01T00:00:00Z", "device": "chengdu-a", "f1": 1.0}]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["missing_feature_cells_filled_with_zero"], 1)

    def test_invalid_and_duplicate_records_rejected(self):
        r = self.client.post("/api/v1/score", json={"records": [{"device": "chengdu-a"}]})
        self.assertEqual(r.status_code, 422)
        rec = {"timestamp": "2026-01-01T00:00:00Z", "device": "chengdu-a", "f1": 1.0, "f2": 0.0}
        r = self.client.post("/api/v1/score", json={"records": [rec, rec]})
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
