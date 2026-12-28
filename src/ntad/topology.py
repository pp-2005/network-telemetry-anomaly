"""Topology-aware neighbor-context features built from benchmark link metadata.

Edges used: devices attached to the same intra-site shared network
(core/mid/access). Cross-region transit and eBGP adjacencies are excluded for
this first experiment because they connect devices across sites.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .detectors import fit_robust_stats, robust_z_scores

# Signals whose neighbour-anomaly propagation is summed as context.
TOPOLOGY_SIGNAL_FEATURES = [
    "total_bytes_rate", "traffic_asymmetry", "total_packet_rate", "drop_ratio",
    "max_iface_drop_rate", "max_iface_error_rate", "rx_error_rate", "tx_error_rate",
    "bgp_peers_up", "bgp_prefix_received_sum", "bgp_prefix_sent_sum", "route_count_sum",
    "default_route_entries", "ospf_full_neighbors", "ospf_nonfull_neighbors",
    "route_changes_per_min", "default_route_changes_per_min", "carrier_changes_per_min",
    "cpu_usage", "memory_available_ratio", "disk_io_util", "load1", "load5",
]


def site_neighbor_map(site: str, links: pd.DataFrame) -> dict[str, list[str]]:
    """Role->neighbour roles sharing an intra-site core/mid/access network."""
    pref = site + "-"
    src = links[links["source_node_id"].astype(str).str.startswith(pref)]
    net = src[(src["target_kind"] == "network") & src["target_node_id"].astype(str).str.startswith(pref)]
    nbrs: dict[str, set[str]] = {}
    for _, grp in net.groupby("target_node_id"):
        devs = sorted({d.replace(pref, "chengdu-", 1) for d in grp["source_node_id"].astype(str).unique()})
        for d in devs:
            nbrs.setdefault(d, set()).update(x for x in devs if x != d)
    return {k: sorted(v) for k, v in nbrs.items()}


def make_peer_context(
    df: pd.DataFrame,
    centers: pd.DataFrame,
    scales: pd.DataFrame,
    neighbor_map: dict[str, list[str]],
    features: list[str] = TOPOLOGY_SIGNAL_FEATURES,
    clip_abs_z: float = 20.0,
) -> pd.DataFrame:
    """For each selected feature add mean |robust z| across each device's neighbours."""
    z = np.abs(robust_z_scores(df, features, centers, scales))
    z = np.clip(z, 0.0, clip_abs_z)
    devices = sorted(df["device"].unique())
    idx = {d: i for i, d in enumerate(devices)}
    A = np.zeros((len(devices), len(devices)), dtype=np.float32)
    for d in devices:
        for n in neighbor_map.get(d, []):
            if n in idx:
                A[idx[d], idx[n]] = 1.0
    rs = A.sum(axis=1, keepdims=True)
    A = np.divide(A, rs, out=np.zeros_like(A), where=rs > 0)
    ts = sorted(df["timestamp"].unique())
    base = pd.MultiIndex.from_arrays([df["timestamp"].to_numpy(), df["device"].to_numpy()])
    out = {}
    for j, feat in enumerate(features):
        tmp = pd.DataFrame({"timestamp": df["timestamp"].to_numpy(), "device": df["device"].to_numpy(), "z": z[:, j]})
        wide = tmp.pivot(index="timestamp", columns="device", values="z").reindex(index=ts, columns=devices)
        peer = wide.to_numpy(dtype=np.float32) @ A.T
        peer_df = pd.DataFrame(peer, index=wide.index, columns=devices)
        series = peer_df.stack()
        out[f"ctx_peer_absz_mean__{feat}"] = series.reindex(base).to_numpy(dtype=np.float32)
    return pd.DataFrame(out, index=df.index)


def default_links_path(root: Path) -> Path:
    return root / "data" / "reference" / "metadata__links.csv"


def make_delta_context(
    df: pd.DataFrame,
    centers: pd.DataFrame,
    scales: pd.DataFrame,
    features: list[str] = TOPOLOGY_SIGNAL_FEATURES,
    clip_abs_z: float = 20.0,
) -> pd.DataFrame:
    """Per-device absolute one-minute change of clipped robust z (change signal)."""
    z = np.clip(np.abs(robust_z_scores(df, features, centers, scales)), 0.0, clip_abs_z)
    ts = sorted(df["timestamp"].unique())
    devices = sorted(df["device"].unique())
    base = pd.MultiIndex.from_arrays([df["timestamp"].to_numpy(), df["device"].to_numpy()])
    out = {}
    for j, feat in enumerate(features):
        tmp = pd.DataFrame({"timestamp": df["timestamp"].to_numpy(), "device": df["device"].to_numpy(), "z": z[:, j]})
        wide = tmp.pivot(index="timestamp", columns="device", values="z").reindex(index=ts, columns=devices)
        delta = wide.diff().abs().fillna(0.0)
        series = delta.stack()
        out[f"ctx_delta_absz__{feat}"] = series.reindex(base).to_numpy(dtype=np.float32)
    return pd.DataFrame(out, index=df.index)


def make_peer_relative_context(
    df: pd.DataFrame,
    centers: pd.DataFrame,
    scales: pd.DataFrame,
    neighbor_map: dict[str, list[str]],
    features: list[str] = TOPOLOGY_SIGNAL_FEATURES,
    clip_abs_z: float = 20.0,
) -> pd.DataFrame:
    """Per-device z minus the mean z of its same-network neighbours (signed contrast)."""
    z = np.clip(robust_z_scores(df, features, centers, scales), -clip_abs_z, clip_abs_z)
    devices = sorted(df["device"].unique()); idx = {d: i for i, d in enumerate(devices)}
    A = np.zeros((len(devices), len(devices)), dtype=np.float32)
    for d in devices:
        for n in neighbor_map.get(d, []):
            if n in idx: A[idx[d], idx[n]] = 1.0
    rs = A.sum(axis=1, keepdims=True); A = np.divide(A, rs, out=np.zeros_like(A), where=rs > 0)
    ts = sorted(df["timestamp"].unique())
    base = pd.MultiIndex.from_arrays([df["timestamp"].to_numpy(), df["device"].to_numpy()])
    out = {}
    for j, feat in enumerate(features):
        tmp = pd.DataFrame({"timestamp": df["timestamp"].to_numpy(), "device": df["device"].to_numpy(), "z": z[:, j]})
        wide = tmp.pivot(index="timestamp", columns="device", values="z").reindex(index=ts, columns=devices)
        peer = wide.to_numpy(dtype=np.float32) @ A.T
        rel = wide.to_numpy(dtype=np.float32) - peer
        rel_df = pd.DataFrame(rel, index=wide.index, columns=devices)
        series = rel_df.stack()
        out[f"ctx_peer_rel_z__{feat}"] = np.clip(series.reindex(base).to_numpy(dtype=np.float32), -clip_abs_z, clip_abs_z)
    return pd.DataFrame(out, index=df.index)


def make_lagged_peer_absz(
    df: pd.DataFrame,
    centers: pd.DataFrame,
    scales: pd.DataFrame,
    neighbor_map: dict[str, list[str]],
    lag: int = 1,
    features: list[str] = TOPOLOGY_SIGNAL_FEATURES,
    clip_abs_z: float = 20.0,
) -> pd.DataFrame:
    """Mean clipped |z| of same-network neighbours at t-lag (past propagation context)."""
    z = np.clip(np.abs(robust_z_scores(df, features, centers, scales)), 0.0, clip_abs_z)
    devices = sorted(df["device"].unique()); idx = {d: i for i, d in enumerate(devices)}
    A = np.zeros((len(devices), len(devices)), dtype=np.float32)
    for d in devices:
        for n in neighbor_map.get(d, []):
            if n in idx: A[idx[d], idx[n]] = 1.0
    rs = A.sum(axis=1, keepdims=True); A = np.divide(A, rs, out=np.zeros_like(A), where=rs > 0)
    ts = sorted(df["timestamp"].unique())
    base = pd.MultiIndex.from_arrays([df["timestamp"].to_numpy(), df["device"].to_numpy()])
    out = {}
    for j, feat in enumerate(features):
        tmp = pd.DataFrame({"timestamp": df["timestamp"].to_numpy(), "device": df["device"].to_numpy(), "z": z[:, j]})
        wide = tmp.pivot(index="timestamp", columns="device", values="z").reindex(index=ts, columns=devices)
        peer_now = wide.to_numpy(dtype=np.float32) @ A.T
        lagged = np.vstack([np.zeros((lag, len(devices)), dtype=np.float32), peer_now[:-lag]] if lag > 0 else peer_now)
        s = pd.DataFrame(lagged, index=wide.index, columns=devices).stack()
        out[f"ctx_peer_absz_lag{lag}__{feat}"] = s.reindex(base).to_numpy(dtype=np.float32)
    return pd.DataFrame(out, index=df.index)


def make_lagged_peer_relative(df: pd.DataFrame, centers: pd.DataFrame, scales: pd.DataFrame, neighbor_map: dict[str, list[str]], lag: int = 1, features: list[str] = TOPOLOGY_SIGNAL_FEATURES, clip_abs_z: float = 20.0) -> pd.DataFrame:
    """own clipped robust z minus the mean neighbour z at t-lag."""
    z = np.clip(robust_z_scores(df, features, centers, scales), -clip_abs_z, clip_abs_z)
    devices = sorted(df["device"].unique()); idx = {d: i for i, d in enumerate(devices)}
    A = np.zeros((len(devices), len(devices)), dtype=np.float32)
    for d in devices:
        for n in neighbor_map.get(d, []):
            if n in idx: A[idx[d], idx[n]] = 1.0
    rs = A.sum(axis=1, keepdims=True); A = np.divide(A, rs, out=np.zeros_like(A), where=rs > 0)
    ts = sorted(df["timestamp"].unique())
    base = pd.MultiIndex.from_arrays([df["timestamp"].to_numpy(), df["device"].to_numpy()])
    out = {}
    for j, feat in enumerate(features):
        tmp = pd.DataFrame({"timestamp": df["timestamp"].to_numpy(), "device": df["device"].to_numpy(), "z": z[:, j]})
        wide = tmp.pivot(index="timestamp", columns="device", values="z").reindex(index=ts, columns=devices)
        peer_lag = wide.shift(lag).fillna(0.0).to_numpy(dtype=np.float32) @ A.T
        rel = wide.to_numpy(dtype=np.float32) - peer_lag
        s = pd.DataFrame(np.clip(rel, -clip_abs_z, clip_abs_z), index=wide.index, columns=devices).stack()
        out[f"ctx_peer_relz_lag{lag}__{feat}"] = s.reindex(base).to_numpy(dtype=np.float32)
    return pd.DataFrame(out, index=df.index)
