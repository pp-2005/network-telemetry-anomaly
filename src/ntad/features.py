"""Device-minute feature engineering from multimodal telemetry tables.

Signals are built only from each device's own current sample plus backward
looking differences (never from future samples). Counters are differenced so
the model does not learn calendar time from monotonic totals.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import EXT_DIR, META_COLUMNS

NODE_NUMERIC = [
    "cpu_usage",
    "load1",
    "load5",
    "memory_available_ratio",
    "swap_used_ratio",
    "disk_read_rate",
    "disk_write_rate",
    "disk_io_util",
    "filesystem_used_ratio",
]
IFACE_RATES = [
    "rx_bytes_rate",
    "tx_bytes_rate",
    "rx_packets_rate",
    "tx_packets_rate",
    "rx_drop_rate",
    "tx_drop_rate",
    "rx_error_rate",
    "tx_error_rate",
]


def _find_one(directory: Path, pattern: str) -> Path:
    matches = sorted(directory.glob(pattern))
    if not matches:
        raise FileNotFoundError(f"no {pattern} in {directory}")
    return matches[0]


def _read_node(directory: Path) -> pd.DataFrame:
    path = _find_one(directory, "node_metrics_*.csv")
    df = pd.read_csv(path, usecols=["timestamp", "node", "node_type", *NODE_NUMERIC], parse_dates=["timestamp"])
    df["timestamp"] = df["timestamp"].dt.floor("min")
    # Documentation warns a minute can hold several rows; average duplicate device-minutes.
    numeric = df.groupby(["timestamp", "node", "node_type"], observed=True, as_index=False)[NODE_NUMERIC].mean()
    return numeric


def _read_interface(directory: Path) -> pd.DataFrame:
    path = _find_one(directory, "interface_metrics_*.csv")
    usecols = ["timestamp", "node", "interface_id", *IFACE_RATES, "carrier_changes"]
    df = pd.read_csv(path, usecols=usecols, parse_dates=["timestamp"])
    df["timestamp"] = df["timestamp"].dt.floor("min")
    df["drop_rate"] = df["rx_drop_rate"] + df["tx_drop_rate"]
    df["error_rate"] = df["rx_error_rate"] + df["tx_error_rate"]
    df["iface_traffic"] = df["rx_bytes_rate"] + df["tx_bytes_rate"]
    keys = ["timestamp", "node"]
    # First collapse duplicate rows per interface-minute, then aggregate interfaces per device.
    iface_minute = df.groupby(["timestamp", "node", "interface_id"], observed=True, as_index=False).agg(
        {**{c: "sum" for c in IFACE_RATES}, "drop_rate": "sum", "error_rate": "sum", "iface_traffic": "sum", "carrier_changes": "sum"}
    )
    out = iface_minute.groupby(keys, observed=True).agg(
        iface_count=("interface_id", "nunique"),
        rx_bytes_rate=("rx_bytes_rate", "sum"),
        tx_bytes_rate=("tx_bytes_rate", "sum"),
        rx_packets_rate=("rx_packets_rate", "sum"),
        tx_packets_rate=("tx_packets_rate", "sum"),
        rx_drop_rate=("rx_drop_rate", "sum"),
        tx_drop_rate=("tx_drop_rate", "sum"),
        rx_error_rate=("rx_error_rate", "sum"),
        tx_error_rate=("tx_error_rate", "sum"),
        carrier_changes_total=("carrier_changes", "sum"),
        max_iface_drop_rate=("drop_rate", "max"),
        max_iface_error_rate=("error_rate", "max"),
        idle_interfaces=("iface_traffic", lambda s: int((s <= 1e-9).sum())),
    ).reset_index()
    out["total_bytes_rate"] = out["rx_bytes_rate"] + out["tx_bytes_rate"]
    out["total_packet_rate"] = out["rx_packets_rate"] + out["tx_packets_rate"]
    out["drop_ratio"] = out["rx_drop_rate"] + out["tx_drop_rate"]
    out["drop_ratio"] = out["drop_ratio"] / (out["total_packet_rate"] + 1.0)
    out["error_ratio"] = (out["rx_error_rate"] + out["tx_error_rate"]) / (out["total_packet_rate"] + 1.0)
    out["traffic_asymmetry"] = (out["tx_bytes_rate"] - out["rx_bytes_rate"]) / (out["total_bytes_rate"] + 1.0)
    return out


def _routing_piece(df: pd.DataFrame, metric: str, specs: dict[str, tuple[str, str]]) -> pd.DataFrame:
    sub = df.loc[df["metric_name"] == metric, ["timestamp", "node", "value"]]
    named = {name: pd.NamedAgg(column=column, aggfunc=func) for name, (column, func) in specs.items()}
    out = sub.groupby(["timestamp", "node"], observed=True).agg(**named).reset_index()
    return out


def _read_routing(directory: Path) -> pd.DataFrame:
    path = _find_one(directory, "routing_metrics_*.csv")
    df = pd.read_csv(
        path,
        usecols=["timestamp", "node", "metric_name", "label", "value"],
        parse_dates=["timestamp"],
        dtype={"node": "category", "metric_name": "category"},
    )
    df["timestamp"] = df["timestamp"].dt.floor("min")
    # Flags are derived while labels are still available, then aggregated with other metrics.
    df["ospf_full_flag"] = (
        (df["metric_name"] == "ospf6_neighbor_state_code") & df["label"].fillna("").str.contains('state="Full"', regex=False)
    ).astype("int8")
    df["bgp_low_uptime_flag"] = (
        (df["metric_name"] == "bgp_peer_uptime_seconds") & (df["value"] < 120)
    ).astype("int8")

    pieces = [
        _routing_piece(df, "bgp_peer_count", {"bgp_peer_count_max": ("value", "max")}),
        _routing_piece(df, "bgp_peer_up", {"bgp_peers_observed": ("value", "count"), "bgp_peers_up": ("value", "sum")}),
        _routing_piece(df, "bgp_peer_prefix_received", {"bgp_prefix_received_sum": ("value", "sum"), "bgp_prefix_received_min": ("value", "min")}),
        _routing_piece(df, "bgp_peer_prefix_sent", {"bgp_prefix_sent_sum": ("value", "sum"), "bgp_prefix_sent_min": ("value", "min")}),
        _routing_piece(df, "ipv6_route_count", {"route_count_sum": ("value", "sum"), "route_count_max": ("value", "max"), "route_count_rows": ("value", "count")}),
        _routing_piece(df, "ipv6_route_exists", {"routes_existing": ("value", "sum")}),
        _routing_piece(df, "ipv6_route_change_total", {"route_changes_total": ("value", "sum")}),
        _routing_piece(df, "ipv6_default_route_changed_total", {"default_route_changes_total": ("value", "sum")}),
        _routing_piece(df, "ipv6_route_nexthop_info", {"route_nexthop_rows": ("value", "count")}),
        _routing_piece(df, "ipv6_default_route_info", {"default_route_entries": ("value", "count")}),
        _routing_piece(df, "ospf6_neighbor_state_code", {"ospf_neighbors": ("value", "count"), "ospf_state_min": ("value", "min"), "ospf_state_mean": ("value", "mean")}),
        _routing_piece(df, "ospf6_interface_cost", {"ospf_cost_mean": ("value", "mean"), "ospf_cost_max": ("value", "max")}),
        _routing_piece(df, "ospf6_interface_enabled", {"ospf_if_enabled_sum": ("value", "sum"), "ospf_if_rows": ("value", "count")}),
    ]
    flags = df.groupby(["timestamp", "node"], observed=True).agg(
        ospf_full_neighbors=("ospf_full_flag", "sum"), bgp_low_uptime_peers=("bgp_low_uptime_flag", "sum")
    ).reset_index()
    pieces.append(flags)
    out = pieces[0]
    for piece in pieces[1:]:
        out = out.merge(piece, on=["timestamp", "node"], how="outer", sort=False)
    out["ospf_nonfull_neighbors"] = out["ospf_neighbors"] - out["ospf_full_neighbors"]
    out["ospf_interfaces_disabled"] = out["ospf_if_rows"] - out["ospf_if_enabled_sum"]
    return out


def build_archive_features(directory: Path, site: str) -> pd.DataFrame:
    """Build one tidy device-minute feature table for one extracted archive."""
    directory = Path(directory)
    node = _read_node(directory)
    iface = _read_interface(directory)
    routing = _read_routing(directory)
    df = node.merge(iface, on=["timestamp", "node"], how="left", validate="one_to_one")
    df = df.merge(routing, on=["timestamp", "node"], how="left", validate="one_to_one")
    df = df.sort_values(["node", "timestamp"]).reset_index(drop=True)
    df["archive"] = directory.name
    df["device"] = site + "-" + df["node"].astype(str)
    df["has_routing_telemetry"] = df["node_type"].isin(["br", "cr"]).astype("int8")

    grouping = df.groupby("node", observed=True, sort=False)
    # Convert monotonic totals into per-minute activity; missing becomes 0 change.
    df["carrier_changes_per_min"] = grouping["carrier_changes_total"].diff().clip(lower=0).fillna(0.0)
    df["route_changes_per_min"] = grouping["route_changes_total"].diff().clip(lower=0).fillna(0.0)
    df["default_route_changes_per_min"] = grouping["default_route_changes_total"].diff().clip(lower=0).fillna(0.0)
    df = df.drop(columns=["carrier_changes_total", "route_changes_total", "default_route_changes_total"])

    # Non-routing nodes have no BGP/OSPF agent; zero is the meaningful "no routing signal" value.
    routing_cols = [c for c in routing.columns if c not in ("timestamp", "node")] + [
        "bgp_low_uptime_peers", "ospf_full_neighbors", "ospf_nonfull_neighbors", "ospf_interfaces_disabled",
    ]
    for col in dict.fromkeys(routing_cols):
        if col in df.columns:
            df[col] = df[col].astype(float).fillna(0.0)
    for col in ["carrier_changes_per_min", "route_changes_per_min", "default_route_changes_per_min"]:
        df[col] = df[col].astype(float)
    return df


def archive_dirs(phase: int, site: str = "chengdu", ext_dir: Path = EXT_DIR) -> list[Path]:
    """Locate extracted archives for a phase/site, in chronological order."""
    dirs = sorted(p for p in ext_dir.glob(f"p{phase}_{site}_*") if p.is_dir())
    if not dirs:
        raise FileNotFoundError(
            f"no extracted data for phase={phase} site={site} under {ext_dir}. Run: python scripts/fetch_data.py --phase {phase} --site {site} --part all"
        )
    return dirs


def feature_columns(df: pd.DataFrame) -> list[str]:
    """Numeric telemetry columns in deterministic order (metadata excluded)."""
    excluded = set(META_COLUMNS)
    return [c for c in df.columns if c not in excluded and pd.api.types.is_numeric_dtype(df[c])]


def build_phase_features(phase: int, site: str = "chengdu") -> pd.DataFrame:
    frames = [build_archive_features(d, site) for d in archive_dirs(phase, site)]
    return pd.concat(frames, ignore_index=True)
