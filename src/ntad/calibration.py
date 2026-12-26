"""Per-site local percentile calibration for frozen Isolation Forest detectors.

The forests are not refitted: only each device's empirical percentile reference
is rebuilt from a target site's earlier calibration period (e.g. Phase 1) and
then applied to the later test phase (e.g. Phase 2). Two reference modes are
supported: normal-only minutes (incident windows + cooldown excluded on the
calibration period) and a label-free baseline using every calibration minute.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .labels import FaultEvent


@dataclass(frozen=True)
class LocalPercentileReference:
    """Sorted per-device smoothed scores for one site/model calibration mode."""

    sorted_scores: dict[str, np.ndarray]
    mode: str

    def percentile(self, device: str, value: float) -> float:
        arr = self.sorted_scores.get(device)
        if arr is None or len(arr) == 0 or not np.isfinite(value):
            return 0.0
        return float(np.searchsorted(arr, value, side="right") / len(arr))


def baseline_normal_mask(df: pd.DataFrame, events: list[FaultEvent], cooldown_min: float = 3.0) -> pd.Series:
    """Rows outside calibration-period incident windows and their cooldown tail."""
    ts = df["timestamp"]
    mask = pd.Series(True, index=df.index)
    for e in events:
        mask &= ~((ts >= e.start) & (ts <= e.end + pd.Timedelta(minutes=cooldown_min)))
    return mask


def fit_local_reference(
    detector,
    calibration_df: pd.DataFrame,
    mode: str = "normal_only",
    events: list[FaultEvent] | None = None,
    cooldown_min: float = 3.0,
) -> LocalPercentileReference:
    """Build per-device empirical score distributions from a local calibration phase."""
    if mode not in ("normal_only", "label_free"):
        raise ValueError(f"unknown calibration mode: {mode!r}")
    events = events or []
    if mode == "normal_only":
        mask = baseline_normal_mask(calibration_df, events, cooldown_min=cooldown_min)
    else:
        mask = pd.Series(True, index=calibration_df.index)
    _, smoothed = detector.score_parts(calibration_df)
    refs: dict[str, np.ndarray] = {}
    for device, idx in calibration_df.groupby("device", observed=True).groups.items():
        values = smoothed.loc[idx].to_numpy(dtype=float)
        valid = mask.loc[idx].to_numpy(dtype=bool)
        values = values[valid & np.isfinite(values)]
        if len(values):
            refs[str(device)] = np.sort(values)
    if not refs:
        raise ValueError("local calibration reference has no usable scores")
    return LocalPercentileReference(sorted_scores=refs, mode=mode)


def score_with_local_reference(detector, df: pd.DataFrame, reference: LocalPercentileReference) -> pd.DataFrame:
    """Score a frame using a site-local reference, keeping the EMA smoothing causal."""
    raw, smoothed = detector.score_parts(df)
    pct = np.zeros(len(df), dtype=float)
    for device, idx in df.groupby("device", observed=True).groups.items():
        pos = df.index.get_indexer(idx)
        arr = reference.sorted_scores.get(str(device))
        if arr is None or len(arr) == 0:
            pct[pos] = 0.0
            continue
        values = smoothed.loc[idx].to_numpy(dtype=float)
        pct[pos] = np.searchsorted(arr, values, side="right") / len(arr)
    out = df[["archive", "timestamp", "device", "node_type"]].copy()
    out["device_raw"] = raw.to_numpy()
    out["device_smoothed"] = smoothed.to_numpy()
    out["device_percentile"] = pct
    return out
