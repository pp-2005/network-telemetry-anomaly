"""Device-minute feature engineering from multimodal telemetry tables.

Signals are built only from each device's own current sample plus backward
looking differences (never from future samples). Counters are differenced so
the model does not learn calendar time from monotonic totals.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import EXT_DIR, META_COLUMNS, REFERENCE_DIR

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

# NetFlow aggregate feature names (volumes + traffic mix). All are additive
# per-minute aggregates except for ratio features derived from those sums.
NETFLOW_PORTS = (80, 1053, 8080, 179, 5201)
NETFLOW_VOLUME_FEATURES = [
    "nf_log_bytes",
    "nf_log_packets",
    "nf_log_rows",
    "nf_log_flow_records",
    "nf_log_bytes_per_packet",
    "nf_log_bytes_per_row",
    "nf_log_packets_per_row",
    "nf_records_per_row",
]
NETFLOW_MIX_FEATURES = [
    "nf_ens4_bytes_share",
    "nf_ens4_rows_share",
    "nf_tcp_bytes_share",
    "nf_udp_bytes_share",
    "nf_tcp_rows_share",
    *[c for port in NETFLOW_PORTS for c in (f"nf_dport{port}_bytes_share", f"nf_log_dport{port}_bytes")],
    "nf_multi_record_share",
]
NETFLOW_DURATION_FEATURES = [
    "nf_log_dur_mean_ms",
    "nf_log_dur_max_ms",
    "nf_gt100ms_share",
    "nf_gt500ms_share",
    "nf_long_flow_1s_share",
    "nf_long_flow_10s_share",
    "nf_log_long_flows_1s",
    "nf_log_long_flows_10s",
]
# The two duration shares that carry most of the link-delay signal in ablation.
NETFLOW_DURATION_SHARE_FEATURES = ["nf_gt100ms_share", "nf_gt500ms_share"]
NETFLOW_FEATURES = [*NETFLOW_VOLUME_FEATURES, *NETFLOW_MIX_FEATURES, *NETFLOW_DURATION_FEATURES]

NETFLOW_USECOLS = [
    "minute_utc",
    "node_key",
    "interface_id",
    "protocol",
    "dst_port",
    "packets",
    "bytes",
    "flow_record_count",
    "first_seen",
    "last_seen",
]
NETFLOW_CHUNK_ROWS = 1_000_000


def _netflow_node_mapping(site: str) -> dict[str, str]:
    """Map short NetFlow node keys (br1) to node-metric names (br-1)."""
    path = REFERENCE_DIR / "metadata__nodes.csv"
    if not path.exists():
        return {}
    try:
        meta = pd.read_csv(path, usecols=["region_code", "netflow_node_key", "device_role"])
    except (ValueError, KeyError, OSError):
        return {}
    part = meta[(meta["region_code"] == site) & meta["netflow_node_key"].notna() & meta["device_role"].notna()]
    return {str(k): str(v) for k, v in zip(part["netflow_node_key"], part["device_role"])}


def _netflow_agg_chunk(chunk: pd.DataFrame, node_map: dict[str, str]) -> pd.DataFrame:
    minute = pd.to_datetime(chunk["minute_utc"].astype(str).str.slice(0, 16), format="%Y-%m-%d %H:%M")
    raw_node = chunk["node_key"].astype(str)
    node = raw_node.map(node_map)
    if node.isna().any():
        node = node.fillna(raw_node.str.replace(r"^(br|cr)(\d+)$", r"\1-\2", regex=True))
    iface = chunk["interface_id"].astype(str).to_numpy()
    proto = chunk["protocol"].to_numpy()
    dport = chunk["dst_port"].to_numpy()
    b = chunk["bytes"].to_numpy(dtype=np.int64)
    p = chunk["packets"].to_numpy(dtype=np.int64)
    rec = chunk["flow_record_count"].to_numpy(dtype=np.int64)
    try:
        first = pd.to_datetime(chunk["first_seen"], format="%Y-%m-%d %H:%M:%S.%f")
        last = pd.to_datetime(chunk["last_seen"], format="%Y-%m-%d %H:%M:%S.%f")
    except ValueError:
        first = pd.to_datetime(chunk["first_seen"], format="mixed")
        last = pd.to_datetime(chunk["last_seen"], format="mixed")
    duration_ms = ((last - first).dt.total_seconds() * 1000.0).clip(lower=0.0).to_numpy(dtype=np.float64)
    ens4 = iface == "ens4"
    tcp = proto == 6
    udp = proto == 17
    cols: dict[str, np.ndarray] = {
        "rows": np.ones(len(chunk), dtype=np.int64),
        "bytes": b,
        "packets": p,
        "records": rec,
        "ens4_rows": ens4.astype(np.int64),
        "ens4_bytes": np.where(ens4, b, 0),
        "tcp_rows": tcp.astype(np.int64),
        "tcp_bytes": np.where(tcp, b, 0),
        "udp_bytes": np.where(udp, b, 0),
        "multi_record_rows": (rec >= 2).astype(np.int64),
        "dur_sum_ms": duration_ms,
        "dur_max_ms": duration_ms,
        "gt100": (duration_ms > 100.0).astype(np.int64),
        "gt500": (duration_ms > 500.0).astype(np.int64),
        "gt1s": (duration_ms > 1000.0).astype(np.int64),
        "gt10s": (duration_ms > 10000.0).astype(np.int64),
    }
    for port in NETFLOW_PORTS:
        cols[f"dport_{port}_bytes"] = np.where(dport == port, b, 0)
    work = pd.concat(
        [pd.DataFrame({"timestamp": minute.to_numpy(), "node": node.to_numpy()}), pd.DataFrame(cols)],
        axis=1,
    )
    sums = work.drop(columns=["dur_max_ms"]).groupby(["timestamp", "node"], observed=True, sort=False).sum(numeric_only=True).reset_index()
    maxes = work.groupby(["timestamp", "node"], observed=True, sort=False)["dur_max_ms"].max().reset_index()
    return sums.merge(maxes, on=["timestamp", "node"], how="left", validate="one_to_one")


def _netflow_derived(raw: pd.DataFrame) -> pd.DataFrame:
    """Turn additive device-minute NetFlow sums into model features."""
    b = raw["bytes"].astype(float)
    p = raw["packets"].astype(float)
    r = raw["rows"].astype(float)
    rec = raw["records"].astype(float)
    out = pd.DataFrame({"timestamp": raw["timestamp"].to_numpy(), "node": raw["node"].to_numpy()})
    out["nf_log_bytes"] = np.log1p(b)
    out["nf_log_packets"] = np.log1p(p)
    out["nf_log_rows"] = np.log1p(r)
    out["nf_log_flow_records"] = np.log1p(rec)
    out["nf_log_bytes_per_packet"] = np.log1p(b / (p + 1.0))
    out["nf_log_bytes_per_row"] = np.log1p(b / (r + 1.0))
    out["nf_log_packets_per_row"] = np.log1p(p / (r + 1.0))
    out["nf_records_per_row"] = rec / (r + 1.0)
    out["nf_ens4_bytes_share"] = raw["ens4_bytes"].astype(float) / (b + 1.0)
    out["nf_ens4_rows_share"] = raw["ens4_rows"].astype(float) / (r + 1.0)
    out["nf_tcp_bytes_share"] = raw["tcp_bytes"].astype(float) / (b + 1.0)
    out["nf_udp_bytes_share"] = raw["udp_bytes"].astype(float) / (b + 1.0)
    out["nf_tcp_rows_share"] = raw["tcp_rows"].astype(float) / (r + 1.0)
    for port in NETFLOW_PORTS:
        port_bytes = raw[f"dport_{port}_bytes"].astype(float)
        out[f"nf_dport{port}_bytes_share"] = port_bytes / (b + 1.0)
        out[f"nf_log_dport{port}_bytes"] = np.log1p(port_bytes)
    out["nf_multi_record_share"] = raw["multi_record_rows"].astype(float) / (r + 1.0)
    out["nf_log_dur_mean_ms"] = np.log1p(raw["dur_sum_ms"].astype(float) / (r + 1.0))
    out["nf_log_dur_max_ms"] = np.log1p(raw["dur_max_ms"].astype(float))
    out["nf_gt100ms_share"] = raw["gt100"].astype(float) / (r + 1.0)
    out["nf_gt500ms_share"] = raw["gt500"].astype(float) / (r + 1.0)
    out["nf_long_flow_1s_share"] = raw["gt1s"].astype(float) / (r + 1.0)
    out["nf_long_flow_10s_share"] = raw["gt10s"].astype(float) / (r + 1.0)
    out["nf_log_long_flows_1s"] = np.log1p(raw["gt1s"].astype(float))
    out["nf_log_long_flows_10s"] = np.log1p(raw["gt10s"].astype(float))
    return out[["timestamp", "node", *NETFLOW_FEATURES]]


def _read_netflow(directory: Path, site: str) -> pd.DataFrame | None:
    """Stream NetFlow 5-tuple-minute CSVs into additive per-device-minute sums."""
    files = sorted(directory.glob("netflow_*.csv"))
    if not files:
        return None
    node_map = _netflow_node_mapping(site)
    partials: list[pd.DataFrame] = []
    for path in files:
        reader = pd.read_csv(
            path,
            usecols=NETFLOW_USECOLS,
            chunksize=NETFLOW_CHUNK_ROWS,
            na_values=["\\N"],
            keep_default_na=False,
        )
        for chunk in reader:
            partials.append(_netflow_agg_chunk(chunk, node_map))
    if not partials:
        return None
    combined = pd.concat(partials, ignore_index=True)
    sums = combined.drop(columns=["dur_max_ms"]).groupby(["timestamp", "node"], as_index=False).sum(numeric_only=True)
    maxes = combined.groupby(["timestamp", "node"], as_index=False)["dur_max_ms"].max()
    raw = sums.merge(maxes, on=["timestamp", "node"], how="left", validate="one_to_one")
    return _netflow_derived(raw)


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
    netflow = _read_netflow(directory, site)
    if netflow is not None:
        df = df.merge(netflow, on=["timestamp", "node"], how="left", validate="one_to_one")
    else:
        for col in NETFLOW_FEATURES:
            df[col] = 0.0
    for col in NETFLOW_FEATURES:
        df[col] = df[col].astype(float).fillna(0.0)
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
