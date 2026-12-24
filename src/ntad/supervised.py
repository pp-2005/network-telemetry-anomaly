"""Supervised site-level detector built on per-device robust deviations."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from .config import RANDOM_STATE
from .detectors import RobustDetector, robust_z_scores
from .labels import FaultEvent

ROLES = ("br", "cr", "firewall", "service", "traffic")


def site_feature_frame(df: pd.DataFrame, robust: RobustDetector) -> pd.DataFrame:
    """Turn device-minute deviations into site-minute features, indexed by timestamp.

    Every feature is an aggregate of |robust z| across devices or roles: maximum
    deviation per signal, mean deviation per signal, worst deviation per device
    role, and the count of extreme (>10 sigma) device-signal deviations.
    """
    cols = robust.features
    z = np.abs(robust_z_scores(df, cols, robust.centers_, robust.scales_))
    zdf = pd.DataFrame(z, columns=cols, index=df.index)
    ts = df["timestamp"].to_numpy()
    max_z = zdf.groupby(ts).max()
    max_z.columns = [f"maxz_{c}" for c in cols]
    mean_z = zdf.groupby(ts).mean()
    mean_z.columns = [f"meanz_{c}" for c in cols]
    parts = [max_z, mean_z]
    for role in ROLES:
        mask = (df["node_type"] == role).to_numpy()
        if mask.any():
            role_max = zdf.loc[mask].groupby(ts[mask]).max().max(axis=1)
        else:
            role_max = pd.Series(0.0, index=max_z.index)
        parts.append(role_max.rename(f"role_{role}_maxz"))
    parts.append(pd.Series((zdf > 10).groupby(ts).sum().sum(axis=1), name="n_extreme_gt10"))
    out = pd.concat(parts, axis=1).sort_index()
    out.index.name = "timestamp"
    return out.astype(float).fillna(0.0)


def site_positive_mask(timestamps: pd.Series | pd.DatetimeIndex, events: list[FaultEvent]) -> np.ndarray:
    ts = pd.Series(pd.DatetimeIndex(timestamps))
    mask = np.zeros(len(ts), dtype=bool)
    for e in events:
        mask |= ((ts >= e.start) & (ts <= e.end)).to_numpy()
    return mask


def ema_smooth(values: np.ndarray, span: int) -> np.ndarray:
    return pd.Series(values).ewm(span=span, adjust=False, min_periods=1).mean().to_numpy()


def _new_hgb() -> HistGradientBoostingClassifier:
    # Same hyperparameters as the validated experiment; deliberately shallow/small.
    return HistGradientBoostingClassifier(
        max_iter=250,
        learning_rate=0.06,
        max_leaf_nodes=31,
        min_samples_leaf=20,
        l2_regularization=1.0,
        random_state=RANDOM_STATE,
    )


@dataclass
class SupervisedSiteDetector:
    """HistGradientBoosting on site-minute deviation features, EMA-smoothed."""

    ema_span: int = 5
    threshold: float = 0.35
    robust_: RobustDetector | None = field(default=None, init=False, repr=False)
    model_: HistGradientBoostingClassifier | None = field(default=None, init=False, repr=False)
    feature_names_: list[str] = field(default_factory=list, init=False)
    history_: dict = field(default_factory=dict, init=False)

    def fit(self, df: pd.DataFrame, events: list[FaultEvent], robust: RobustDetector) -> "SupervisedSiteDetector":
        self.robust_ = robust
        x = site_feature_frame(df, robust)
        y = site_positive_mask(x.index, events).astype(int)
        if y.sum() == 0:
            raise ValueError("no positive minutes in training window")
        self.feature_names_ = list(x.columns)
        self.model_ = _new_hgb().fit(x.to_numpy(), y)
        self.history_ = {"train_minutes": int(len(y)), "train_positive_minutes": int(y.sum()), "train_positive_rate": float(y.mean())}
        return self

    def _raw(self, df: pd.DataFrame) -> pd.DataFrame:
        assert self.robust_ is not None and self.model_ is not None
        x = site_feature_frame(df, self.robust_)
        proba = self.model_.predict_proba(x.to_numpy())[:, 1]
        out = df.groupby("timestamp", observed=True).size().rename("rows").reset_index()[["timestamp"]].sort_values("timestamp")
        out = out.merge(pd.DataFrame({"timestamp": x.index, "raw": proba}), on="timestamp", how="left")
        out["raw"] = out["raw"].interpolate().bfill().fillna(0.0)
        return out

    def score_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        out = self._raw(df)
        out["site_score"] = ema_smooth(out["raw"].to_numpy(), self.ema_span)
        out["device"] = "site"
        out["node_type"] = "site"
        out["device_raw"] = out["site_score"]
        out["device_percentile"] = out["site_score"]
        out["archive"] = df["archive"].iloc[0] if "archive" in df.columns and len(df) else "unknown"
        return out[["archive", "timestamp", "device", "node_type", "device_raw", "device_percentile", "raw", "site_score"]]

    def alert_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        """Score plus thresholded alert flag (site-level detector)."""
        scored = self.score_frame(df).copy()
        scored["alert"] = scored["site_score"] >= self.threshold
        return scored


def time_block_oof_proba(df: pd.DataFrame, events: list[FaultEvent], robust: RobustDetector, n_blocks: int = 4) -> pd.DataFrame:
    """Out-of-time predictions using contiguous time blocks (no random row split)."""
    x = site_feature_frame(df, robust)
    ts = x.index.to_series().reset_index(drop=True)
    y = site_positive_mask(x.index, events).astype(int)
    idx = np.arange(len(x))
    oof = np.full(len(x), np.nan)
    for block in np.array_split(idx, n_blocks):
        train = np.setdiff1d(idx, block, assume_unique=True)
        model = _new_hgb().fit(x.to_numpy()[train], y[train])
        oof[block] = model.predict_proba(x.to_numpy()[block])[:, 1]
    out = pd.DataFrame({"timestamp": ts.to_numpy(), "raw": oof})
    out["site_score"] = ema_smooth(out["raw"].to_numpy(), 5)
    out["device"] = "site"
    out["node_type"] = "site"
    out["device_raw"] = out["site_score"]
    out["device_percentile"] = out["site_score"]
    out["archive"] = "oof"
    return out[["archive", "timestamp", "device", "node_type", "device_raw", "device_percentile", "raw", "site_score"]]
