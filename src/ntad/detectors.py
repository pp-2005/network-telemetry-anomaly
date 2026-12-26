"""Leakage-safe anomaly detectors: a robust statistical baseline and Isolation Forest."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .config import RANDOM_STATE


def fit_robust_stats(df: pd.DataFrame, features: list[str], normal_mask: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-device median and robust scale (MAD) learned from normal rows only."""
    train = df.loc[normal_mask]
    centers: dict[str, pd.Series] = {}
    scales: dict[str, pd.Series] = {}
    for device, part in train.groupby("device", observed=True):
        x = part[features].astype(float)
        med = x.median()
        mad = (x - med).abs().median() * 1.4826
        std = x.std()
        scale = mad.where(mad > 1e-12, std)
        # Constant signals (e.g. bgp_peers_up=2) still need a finite scale: a unit drop is meaningful.
        floor = np.maximum(0.05, med.abs() * 0.02)
        scale = scale.where(scale > 1e-12, floor)
        centers[device] = med
        scales[device] = scale
    return pd.DataFrame(centers).T, pd.DataFrame(scales).T


def robust_z_scores(df: pd.DataFrame, features: list[str], centers: pd.DataFrame, scales: pd.DataFrame) -> np.ndarray:
    """Signed robust z-scores, clipped to +/- 50 to stop a single weird counter dominating."""
    z = np.empty((len(df), len(features)), dtype=np.float32)
    for device, idx in df.groupby("device", observed=True).groups.items():
        pos = df.index.get_indexer(idx)
        x = df.loc[idx, features].to_numpy(dtype=np.float32)
        center = centers.loc[device, features].to_numpy(dtype=np.float32)
        scale = scales.loc[device, features].to_numpy(dtype=np.float32)
        z[pos] = np.clip((x - center) / scale, -50.0, 50.0)
    return z


@dataclass
class RobustDetector:
    """Top-k mean absolute robust z-score, calibrated per device on normal data."""

    features: list[str]
    top_k: int = 3
    centers_: pd.DataFrame | None = field(default=None, init=False, repr=False)
    scales_: pd.DataFrame | None = field(default=None, init=False, repr=False)
    sorted_train_scores_: dict[str, np.ndarray] = field(default_factory=dict, init=False, repr=False)

    def fit(self, df: pd.DataFrame, normal_mask: pd.Series) -> "RobustDetector":
        self.centers_, self.scales_ = fit_robust_stats(df, self.features, normal_mask)
        z = np.abs(robust_z_scores(df, self.features, self.centers_, self.scales_))
        k = min(self.top_k, len(self.features))
        raw = np.sort(z, axis=1)[:, -k:].mean(axis=1)
        raw_s = pd.Series(raw, index=df.index)
        self.sorted_train_scores_ = {}
        for device, idx in df.loc[normal_mask].groupby("device", observed=True).groups.items():
            self.sorted_train_scores_[device] = np.sort(raw_s.loc[idx].to_numpy())
        return self

    def raw_scores(self, df: pd.DataFrame) -> pd.Series:
        assert self.centers_ is not None and self.scales_ is not None
        z = np.abs(robust_z_scores(df, self.features, self.centers_, self.scales_))
        k = min(self.top_k, len(self.features))
        raw = np.sort(z, axis=1)[:, -k:].mean(axis=1)
        return pd.Series(raw, index=df.index)

    def score_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        raw = self.raw_scores(df)
        pct = np.empty(len(df), dtype=np.float64)
        for device, idx in df.groupby("device", observed=True).groups.items():
            train_sorted = self.sorted_train_scores_[device]
            values = raw.loc[idx].to_numpy()
            pct[df.index.get_indexer(idx)] = np.searchsorted(train_sorted, values, side="right") / max(len(train_sorted), 1)
        out = df[["archive", "timestamp", "device", "node_type"]].copy()
        out["device_raw"] = raw.to_numpy()
        out["device_percentile"] = pct
        return out

    def explain(self, row: pd.Series, k: int = 5) -> list[dict]:
        assert self.centers_ is not None and self.scales_ is not None
        device = row["device"]
        x = row[self.features].astype(float)
        z = (x - self.centers_.loc[device, self.features]) / self.scales_.loc[device, self.features]
        z = z.replace([np.inf, -np.inf], np.nan).dropna()
        top = z.abs().sort_values(ascending=False).head(k)
        return [
            {"feature": f, "value": float(x[f]), "z": float(z[f]), "baseline_median": float(self.centers_.loc[device, f])}
            for f in top.index
        ]


@dataclass
class IsolationForestDetector:
    """One Isolation Forest per device, trained only on that device's normal minutes.

    Scores can be smoothed with a trailing EMA (span>1), which suppresses
    isolated single-minute noise while keeping causal online scoring.
    """

    features: list[str]
    n_estimators: int = 200
    max_samples: int = 4096
    random_state: int = RANDOM_STATE
    ema_span: int = 5
    models_: dict[str, IsolationForest] = field(default_factory=dict, init=False, repr=False)
    model_features_: dict[str, list[str]] = field(default_factory=dict, init=False, repr=False)
    sorted_train_scores_: dict[str, np.ndarray] = field(default_factory=dict, init=False, repr=False)

    def fit(self, df: pd.DataFrame, normal_mask: pd.Series) -> "IsolationForestDetector":
        self.models_ = {}
        self.model_features_ = {}
        self.sorted_train_scores_ = {}
        mask = np.asarray(normal_mask, dtype=bool)
        for device, idx in df.loc[mask].groupby("device", observed=True).groups.items():
            x = df.loc[idx, self.features].astype(float)
            # Constant columns carry no information for a forest and only slow it down.
            usable = [c for c in self.features if x[c].nunique(dropna=False) > 1]
            values = x[usable].to_numpy(dtype=np.float32)
            model = IsolationForest(
                n_estimators=self.n_estimators,
                max_samples=min(self.max_samples, len(values)),
                contamination="auto",
                random_state=self.random_state,
                n_jobs=1,  # single-process: safe inside restricted sandboxes
            )
            model.fit(values)
            self.models_[device] = model
            self.model_features_[device] = usable
        raw_all = self.raw_scores(df)
        smoothed = self._smooth(df, raw_all)
        for device, idx in df.loc[mask].groupby("device", observed=True).groups.items():
            self.sorted_train_scores_[device] = np.sort(smoothed.loc[idx].to_numpy())
        return self

    def raw_scores(self, df: pd.DataFrame) -> pd.Series:
        raw = pd.Series(np.nan, index=df.index, dtype=float)
        for device, idx in df.groupby("device", observed=True).groups.items():
            model = self.models_.get(device)
            if model is None:
                continue
            values = df.loc[idx, self.model_features_[device]].to_numpy(dtype=np.float32)
            raw.loc[idx] = -model.score_samples(values)
        return raw

    def _smooth(self, df: pd.DataFrame, raw: pd.Series) -> pd.Series:
        if self.ema_span <= 1:
            return raw
        work = pd.DataFrame(
            {"device": df["device"].to_numpy(), "timestamp": df["timestamp"].to_numpy(), "raw": raw.to_numpy()},
            index=df.index,
        ).sort_values(["device", "timestamp"])
        work["smooth"] = work.groupby("device", observed=True)["raw"].transform(
            lambda s: s.ewm(span=self.ema_span, adjust=False, min_periods=1).mean()
        )
        return work["smooth"].reindex(df.index)

    def score_parts(self, df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
        """Return (raw, causal-EMA-smoothed) scores from one forest pass."""
        raw = self.raw_scores(df)
        return raw, self._smooth(df, raw)

    def smoothed_scores(self, df: pd.DataFrame) -> pd.Series:
        """Public accessor for causal EMA scores, used by local calibration."""
        return self.score_parts(df)[1]

    def score_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        raw = self.raw_scores(df)
        smoothed = self._smooth(df, raw)
        pct = np.empty(len(df), dtype=np.float64)
        for device, idx in df.groupby("device", observed=True).groups.items():
            sorted_train = self.sorted_train_scores_.get(device)
            if sorted_train is None:
                pct[df.index.get_indexer(idx)] = 0.0
                continue
            values = smoothed.loc[idx].to_numpy()
            pct[df.index.get_indexer(idx)] = np.searchsorted(sorted_train, values, side="right") / len(sorted_train)
        out = df[["archive", "timestamp", "device", "node_type"]].copy()
        out["device_raw"] = raw.to_numpy()
        out["device_percentile"] = pct
        return out
