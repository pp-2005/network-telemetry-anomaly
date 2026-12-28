import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ntad.topology import make_peer_context, site_neighbor_map


class TopologyTests(unittest.TestCase):
    def test_neighbor_map_uses_same_site_shared_networks(self):
        links = pd.DataFrame([
            {"source_node_id": "s-a", "target_node_id": "s-core", "target_kind": "network"},
            {"source_node_id": "s-b", "target_node_id": "s-core", "target_kind": "network"},
            {"source_node_id": "s-c", "target_node_id": "s-core", "target_kind": "network"},
            {"source_node_id": "s-a", "target_node_id": "s-mid", "target_kind": "network"},
            {"source_node_id": "s-d", "target_node_id": "s-mid", "target_kind": "network"},
            {"source_node_id": "s-a", "target_node_id": "transit", "target_kind": "network"},
            {"source_node_id": "s-a", "target_node_id": "other-a", "target_kind": "node"},
        ])
        m = site_neighbor_map("s", links)
        self.assertEqual(set(m["chengdu-a"]), {"chengdu-b", "chengdu-c", "chengdu-d"})
        self.assertEqual(set(m["chengdu-b"]), {"chengdu-a", "chengdu-c"})
        self.assertEqual(set(m["chengdu-d"]), {"chengdu-a"})

    def test_peer_context_is_mean_abs_z_of_neighbors(self):
        rows = []
        for ts in pd.to_datetime(["2026-01-01 00:00", "2026-01-01 00:01"]):
            for dev, val in [("a", 0.0), ("b", 2.0), ("c", 100.0)]:
                rows.append({"timestamp": ts, "device": dev, "total_bytes_rate": val})
        df = pd.DataFrame(rows)
        centers = pd.DataFrame({"total_bytes_rate": 0.0}, index=["a", "b", "c"])
        scales = pd.DataFrame({"total_bytes_rate": 1.0}, index=["a", "b", "c"])
        out = make_peer_context(df, centers, scales, {"a": ["b"], "b": ["a"], "c": []}, ["total_bytes_rate"], clip_abs_z=20.0)
        col = "ctx_peer_absz_mean__total_bytes_rate"
        self.assertAlmostEqual(float(out.loc[df.device == "a", col].iloc[0]), 2.0)
        self.assertAlmostEqual(float(out.loc[df.device == "b", col].iloc[0]), 0.0)
        self.assertAlmostEqual(float(out.loc[df.device == "c", col].iloc[0]), 0.0)


if __name__ == "__main__":
    unittest.main()
