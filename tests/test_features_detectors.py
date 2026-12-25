import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np
import pandas as pd

from ntad.detectors import IsolationForestDetector, RobustDetector
from ntad.features import NODE_NUMERIC, NETFLOW_FEATURES, build_archive_features, feature_columns
from ntad.supervised import site_feature_frame


def _write_synthetic_archive(d: Path) -> None:
    times = pd.to_datetime(["2026-01-01 00:00", "2026-01-01 00:01", "2026-01-01 00:02"])
    nodes = ["br-1", "fw"]
    node_rows = []
    iface_rows = []
    for n in nodes:
        for i, ts in enumerate(times):
            vals = {c: float((i + 1) * (10 if n == "br-1" else 5)) for c in NODE_NUMERIC}
            node_rows.append({"timestamp": ts, "node": n, "node_type": "br" if n == "br-1" else "firewall", **vals})
            carrier = [0, 2, 5][i] if n == "br-1" else 0
            iface_rows.append({"timestamp": ts, "node": n, "interface_id": "ens4", "rx_bytes_rate": 100.0, "tx_bytes_rate": 200.0, "rx_packets_rate": 5.0, "tx_packets_rate": 6.0, "rx_drop_rate": 0.0, "tx_drop_rate": 0.0, "rx_error_rate": 0.0, "tx_error_rate": 0.0, "carrier_changes": carrier})
    pd.DataFrame(node_rows).to_csv(d / "node_metrics_202601010000_202601010100.csv", index=False)
    pd.DataFrame(iface_rows).to_csv(d / "interface_metrics_202601010000_202601010100.csv", index=False)
    r_rows = []
    route_total = [0, 0, 3]
    for i, ts in enumerate(times):
        base = {"timestamp": ts, "node": "br-1"}
        r_rows += [
            {**base, "metric_name": "bgp_peer_count", "label": "", "value": 2},
            {**base, "metric_name": "bgp_peer_up", "label": 'peer="p1",state="Established"', "value": [2, 2, 1][i]},
            {**base, "metric_name": "bgp_peer_prefix_received", "label": 'peer="p1"', "value": 14},
            {**base, "metric_name": "bgp_peer_prefix_sent", "label": 'peer="p1"', "value": 16},
            {**base, "metric_name": "bgp_peer_uptime_seconds", "label": 'peer="p1"', "value": [500, 501, 10][i]},
            {**base, "metric_name": "ipv6_route_count", "label": 'protocol="all"', "value": 9},
            {**base, "metric_name": "ipv6_route_exists", "label": 'prefix="fd00::/64"', "value": 9},
            {**base, "metric_name": "ipv6_route_change_total", "label": 'prefix="fd00::/64"', "value": route_total[i]},
            {**base, "metric_name": "ipv6_default_route_changed_total", "label": "", "value": 0},
            {**base, "metric_name": "ipv6_route_nexthop_info", "label": 'prefix="fd00::/64"', "value": 1},
            {**base, "metric_name": "ipv6_default_route_info", "label": 'next_hop="x"', "value": 1},
            {**base, "metric_name": "ospf6_neighbor_state_code", "label": 'state="Full",interface="ens4"', "value": 6},
            {**base, "metric_name": "ospf6_interface_cost", "label": 'interface="ens4"', "value": 10},
            {**base, "metric_name": "ospf6_interface_enabled", "label": 'interface="ens4"', "value": 1},
        ]
    pd.DataFrame(r_rows).to_csv(d / "routing_metrics_202601010000_202601010100.csv", index=False)


class FeatureBuilderTests(unittest.TestCase):
    def test_feature_schema_counter_diffs_and_zero_routing_for_non_routers(self):
        tmp = Path(__file__).resolve().parents[1] / "artifacts" / "_test_tmp" / "features_case"
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        _write_synthetic_archive(tmp)
        df = build_archive_features(tmp, "chengdu")
        self.assertEqual(len(df), 6)
        cols = feature_columns(df)
        self.assertIn("bgp_peers_up", cols)
        self.assertIn("carrier_changes_per_min", cols)
        br = df[df["device"] == "chengdu-br-1"].sort_values("timestamp")
        fw = df[df["device"] == "chengdu-fw"].sort_values("timestamp")
        self.assertEqual(br["bgp_peers_up"].tolist(), [2.0, 2.0, 1.0])
        self.assertEqual(br["bgp_low_uptime_peers"].tolist(), [0.0, 0.0, 1.0])
        self.assertEqual(br["ospf_full_neighbors"].tolist(), [1.0, 1.0, 1.0])
        self.assertEqual(br["carrier_changes_per_min"].tolist(), [0.0, 2.0, 3.0])
        self.assertEqual(br["route_changes_per_min"].tolist(), [0.0, 0.0, 3.0])
        self.assertEqual(fw["bgp_peers_up"].tolist(), [0.0, 0.0, 0.0])
        self.assertTrue((fw["has_routing_telemetry"] == 0).all())
        self.assertEqual(int(df[cols].isna().sum().sum()), 0)

    def test_netflow_aggregates_per_device_minute_including_flow_duration(self):
        tmp = Path(__file__).resolve().parents[1] / "artifacts" / "_test_tmp" / "netflow_case"
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        _write_synthetic_archive(tmp)
        rows = [
            {"minute_utc": "2026-01-01 00:00:00", "node_key": "br1", "interface_id": "ens4", "protocol": 6, "dst_port": 80,
             "packets": 10, "bytes": 1000, "flow_record_count": 1, "first_seen": "2026-01-01 00:00:00.000", "last_seen": "2026-01-01 00:00:00.050"},
            {"minute_utc": "2026-01-01 00:00:00", "node_key": "br1", "interface_id": "ens5", "protocol": 17, "dst_port": 1053,
             "packets": 20, "bytes": 2000, "flow_record_count": 2, "first_seen": "2026-01-01 00:00:00.000", "last_seen": "2026-01-01 00:00:01.500"},
        ]
        pd.DataFrame(rows).to_csv(tmp / "netflow_5tuple_minute_readable.csv", index=False)
        df = build_archive_features(tmp, "chengdu")
        br = df[df["device"] == "chengdu-br-1"].sort_values("timestamp").reset_index(drop=True)
        first = br.iloc[0]
        self.assertEqual(len(NETFLOW_FEATURES), 32)
        self.assertAlmostEqual(float(first["nf_log_bytes"]), float(np.log1p(3000)))
        self.assertAlmostEqual(float(first["nf_log_rows"]), float(np.log1p(2)))
        self.assertAlmostEqual(float(first["nf_log_flow_records"]), float(np.log1p(3)))
        self.assertAlmostEqual(float(first["nf_records_per_row"]), 1.0)
        self.assertAlmostEqual(float(first["nf_ens4_bytes_share"]), 1000.0 / 3001.0)
        self.assertAlmostEqual(float(first["nf_tcp_bytes_share"]), 1000.0 / 3001.0)
        self.assertAlmostEqual(float(first["nf_dport1053_bytes_share"]), 2000.0 / 3001.0)
        self.assertAlmostEqual(float(first["nf_multi_record_share"]), 1.0 / 3.0)
        self.assertAlmostEqual(float(first["nf_log_dur_mean_ms"]), float(np.log1p(1550.0 / 3.0)))
        self.assertAlmostEqual(float(first["nf_log_dur_max_ms"]), float(np.log1p(1500.0)))
        self.assertAlmostEqual(float(first["nf_gt100ms_share"]), 1.0 / 3.0)
        self.assertAlmostEqual(float(first["nf_gt500ms_share"]), 1.0 / 3.0)
        self.assertAlmostEqual(float(first["nf_long_flow_1s_share"]), 1.0 / 3.0)
        self.assertEqual(float(first["nf_long_flow_10s_share"]), 0.0)
        self.assertAlmostEqual(float(first["nf_log_long_flows_1s"]), float(np.log1p(1.0)))
        # Minutes with no NetFlow records and devices that are not collectors are zero-filled.
        self.assertTrue((br.iloc[1:][NETFLOW_FEATURES] == 0.0).all().all())
        fw = df[df["device"] == "chengdu-fw"]
        self.assertTrue((fw[NETFLOW_FEATURES] == 0.0).all().all())

    def test_archive_without_netflow_file_still_builds_zero_columns(self):
        tmp = Path(__file__).resolve().parents[1] / "artifacts" / "_test_tmp" / "no_netflow_case"
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        _write_synthetic_archive(tmp)
        df = build_archive_features(tmp, "chengdu")
        self.assertTrue((df[NETFLOW_FEATURES] == 0.0).all().all())


def _synthetic_normal(n: int = 90) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    rows = []
    times = pd.date_range("2026-01-01", periods=n, freq="min")
    for dev, base in [("chengdu-a", 1.0), ("chengdu-b", 2.0)]:
        for i, ts in enumerate(times):
            rows.append({"archive": "x", "timestamp": ts, "device": dev, "node_type": "br" if dev.endswith("a") else "service", "f1": base + rng.normal(0, 0.02), "f2": 0.0 + rng.normal(0, 0.02), "f3": 5.0 + rng.normal(0, 0.02)})
    return pd.DataFrame(rows)


class DetectorTests(unittest.TestCase):
    def test_robust_detector_flags_outlier_and_explains_feature(self):
        df = _synthetic_normal()
        normal = pd.Series(True, index=df.index)
        det = RobustDetector(["f1", "f2", "f3"], top_k=1).fit(df, normal)
        df2 = df.copy()
        idx = df2.index[(df2["device"] == "chengdu-a")][-1]
        df2.loc[idx, "f1"] = 50.0
        scored = det.score_frame(df2)
        self.assertAlmostEqual(float(scored.loc[idx, "device_percentile"]), 1.0)
        self.assertLess(float(scored.loc[df.index[0], "device_percentile"]), 0.99)
        self.assertEqual(det.explain(df2.loc[idx], k=1)[0]["feature"], "f1")

    def test_isolation_forest_with_ema_flags_sustained_anomaly(self):
        df = _synthetic_normal()
        normal = pd.Series(True, index=df.index)
        det = IsolationForestDetector(["f1", "f2"], n_estimators=60, ema_span=2, random_state=42).fit(df, normal)
        df2 = df.copy()
        a_rows = df2.index[df2["device"] == "chengdu-a"][-3:]
        df2.loc[a_rows, ["f1", "f2"]] = 20.0
        scored = det.score_frame(df2)
        self.assertTrue(scored["device_percentile"].between(0, 1).all())
        self.assertTrue(np.isfinite(scored["device_raw"]).all())
        self.assertGreater(float(scored.loc[a_rows[-1], "device_percentile"]), 0.99)
        normal_scores = scored.loc[scored["device"].eq("chengdu-b"), "device_percentile"]
        self.assertLess(float(normal_scores.median()), 0.9)

    def test_site_feature_frame_aggregates_deviations(self):
        df = _synthetic_normal()
        det = RobustDetector(["f1", "f2", "f3"], top_k=1).fit(df, pd.Series(True, index=df.index))
        df2 = df.copy()
        idx = df2.index[df2["device"] == "chengdu-a"][-1]
        df2.loc[idx, "f1"] = 99.0
        site = site_feature_frame(df2, det)
        self.assertEqual(len(site), df["timestamp"].nunique())
        for col in ["maxz_f1", "meanz_f1", "role_br_maxz", "n_extreme_gt10"]:
            self.assertIn(col, site.columns)
        ts = df2.loc[idx, "timestamp"]
        self.assertGreaterEqual(site.loc[ts, "maxz_f1"], 50.0)
        self.assertGreater(site.loc[ts, "n_extreme_gt10"], 0)


if __name__ == "__main__":
    unittest.main()
