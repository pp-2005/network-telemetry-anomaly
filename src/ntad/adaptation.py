"""Target-site feature alignment for frozen detectors (normal-only calibration data).

Two target-site feature adaptations are provided; both are fitted from the
target site's Phase 1 normal minutes and the Chengdu Phase 1 normal reference,
then applied to later data before frozen scoring:
- AffineAlignment: map each target device/feature median and robust scale to
  the Chengdu-normal median and scale;
- QuantileAlignment: map target marginal rank to the matched Chengdu-normal
  quantile.
Phase 2 labels are never used.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .detectors import fit_robust_stats


@dataclass
class AffineAlignment:
    features: list[str]
    clip: float = 50.0
    ref_centers_: pd.DataFrame | None = field(default=None, init=False, repr=False)
    ref_scales_: pd.DataFrame | None = field(default=None, init=False, repr=False)
    target_centers_: pd.DataFrame | None = field(default=None, init=False, repr=False)
    target_scales_: pd.DataFrame | None = field(default=None, init=False, repr=False)

    def fit(
        self,
        reference: pd.DataFrame,
        reference_normal_mask: pd.Series,
        target_calibration: pd.DataFrame,
        target_normal_mask: pd.Series,
    ) -> "AffineAlignment":
        self.ref_centers_, self.ref_scales_ = fit_robust_stats(reference, self.features, reference_normal_mask)
        self.target_centers_, self.target_scales_ = fit_robust_stats(target_calibration, self.features, target_normal_mask)
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        assert self.ref_centers_ is not None and self.target_centers_ is not None
        out = df.copy()
        for dev, idx in df.groupby("device", observed=True).groups.items():
            if dev not in self.ref_centers_.index or dev not in self.target_centers_.index:
                continue
            x = df.loc[idx, self.features].to_numpy(dtype=np.float64, copy=True)
            tc = self.target_centers_.loc[dev, self.features].to_numpy(dtype=np.float64)
            ts = self.target_scales_.loc[dev, self.features].to_numpy(dtype=np.float64)
            rc = self.ref_centers_.loc[dev, self.features].to_numpy(dtype=np.float64)
            rs = self.ref_scales_.loc[dev, self.features].to_numpy(dtype=np.float64)
            z = np.clip((x - tc) / ts, -self.clip, self.clip)
            y = rc + z * rs
            y[~np.isfinite(x)] = x[~np.isfinite(x)]
            out.loc[idx, self.features] = y
        return out


@dataclass
class QuantileAlignment:
    features: list[str]
    maps_: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = field(default_factory=dict, init=False, repr=False)

    def fit(
        self,
        reference: pd.DataFrame,
        reference_normal_mask: pd.Series,
        target_calibration: pd.DataFrame,
        target_normal_mask: pd.Series,
    ) -> "QuantileAlignment":
        self.maps_ = {}
        rm = np.asarray(reference_normal_mask, dtype=bool)
        tm = np.asarray(target_normal_mask, dtype=bool)
        ref_devices = set(reference.loc[rm, "device"].unique())
        for dev in sorted(target_calibration.loc[tm, "device"].unique()):
            if dev not in ref_devices:
                continue
            rpart = reference.loc[rm & (reference["device"] == dev).to_numpy()]
            tpart = target_calibration.loc[tm & (target_calibration["device"] == dev).to_numpy()]
            for feat in self.features:
                rv = rpart[feat].dropna().to_numpy(dtype=np.float64)
                tv = tpart[feat].dropna().to_numpy(dtype=np.float64)
                if len(rv) < 10 or len(tv) < 10:
                    continue
                self.maps_[(dev, feat)] = (np.sort(tv), np.sort(rv))
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        for dev, idx in df.groupby("device", observed=True).groups.items():
            pos = df.index.get_indexer(idx)
            for feat in self.features:
                pair = self.maps_.get((dev, feat))
                if pair is None:
                    continue
                ts, rs = pair
                x = out.loc[idx, feat].to_numpy(dtype=np.float64)
                finite = np.isfinite(x)
                p = np.searchsorted(ts, x, side="right") / len(ts)
                grid = np.linspace(0.0, 1.0, len(rs))
                mapped = np.interp(p, grid, rs)
                col = out[feat].to_numpy(dtype=np.float64, copy=True)
                values = col[pos]
                values[finite] = mapped[finite]
                col[pos] = values
                out[feat] = col
        return out
