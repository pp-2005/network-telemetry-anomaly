#!/usr/bin/env python3
"""Feature-level domain-shift diagnostics: Chengdu Phase 1 normal vs target-site Phase 1 normal.

For every device x feature we compare medians in robust MAD units, empirical KS
distance and robust scale ratio. Labels are used only to exclude calibration
incident windows from the normal reference (same normal-only protocol).
Reports:
  reports/domain_shift_<site>_features.csv
  reports/domain_shift_<site>_summary.csv
  reports/domain_shift_site_comparison.csv
  reports/domain_shift_<site>.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

import joblib
import numpy as np
import pandas as pd
from scipy import stats

from ntad import __version__
from ntad.calibration import baseline_normal_mask
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events
from ntad.pipeline import POST_COOLDOWN_MIN, load_or_build_features


def _scale(x: np.ndarray) -> float:
    med = float(np.median(x))
    mad = float(1.4826 * np.median(np.abs(x - med)))
    if mad > 1e-12:
        return mad
    sd = float(x.std())
    if sd > 1e-12:
        return sd
    return float(max(0.05, abs(med) * 0.02))


def normal_frame(phase: int, site: str) -> pd.DataFrame:
    df = canonicalize_devices(load_or_build_features(phase, site), site, "chengdu")
    events = canonicalize_events(load_events(phase, site), site, "chengdu")
    df = df.copy()
    df["_normal"] = baseline_normal_mask(df, events, POST_COOLDOWN_MIN).to_numpy()
    return df


def diagnose(site: str, features: list[str], reference: pd.DataFrame, target: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    devices = sorted(set(reference["device"].unique()) & set(target["device"].unique()))
    rows = []
    for feat in features:
        for dev in devices:
            c = reference.loc[(reference.device == dev) & reference._normal, feat].astype(float).to_numpy()
            w = target.loc[(target.device == dev) & target._normal, feat].astype(float).to_numpy()
            if len(c) < 10 or len(w) < 10:
                continue
            cm = float(np.median(c)); wm = float(np.median(w))
            cs = _scale(c); ws = _scale(w)
            shift = (wm - cm) / cs
            ks = float(stats.ks_2samp(c, w).statistic)
            # fraction of target normal values beyond the Chengdu normal 0.1%-99.9% range
            lo, hi = np.quantile(c, [0.001, 0.999])
            outside = float(((w < lo) | (w > hi)).mean())
            rows.append(dict(feature=feat, device=dev.replace("chengdu-", ""), c_median=cm, w_median=wm,
                             c_scale=cs, w_scale=ws, median_shift_mad=shift, abs_shift_mad=abs(shift),
                             ks=ks, mad_ratio=ws / cs if cs > 0 else np.nan, outside_0p1_99p9=outside,
                             c_std=float(c.std()), w_std=float(w.std())))
    detail = pd.DataFrame(rows)
    agg = detail.groupby("feature").agg(med_abs_shift=("abs_shift_mad", "median"), max_abs_shift=("abs_shift_mad", "max"),
                                         median_shift=("median_shift_mad", "median"), median_ks=("ks", "median"),
                                         max_ks=("ks", "max"), median_mad_ratio=("mad_ratio", "median"),
                                         median_outside=("outside_0p1_99p9", "median"),
                                         n_devices=("device", "nunique"), n_shift_gt1=("abs_shift_mad", lambda s: int((s > 1).sum())),
                                         n_shift_gt3=("abs_shift_mad", lambda s: int((s > 3).sum()))).reset_index()
    agg = agg.sort_values("med_abs_shift", ascending=False)
    return detail, agg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--site", default="wuhan")
    ap.add_argument("--compare-sites", default="guangzhou,nanjing,shenyang,xian,wuhan")
    args = ap.parse_args()
    b = joblib.load(ARTIFACTS_DIR / "model.joblib")
    c = joblib.load(ARTIFACTS_DIR / "model_netflow_candidate.joblib")
    primary = list(b["features"]); allfeats = list(c["features"])
    print("[shift] loading Chengdu Phase 1", flush=True)
    ref = normal_frame(1, "chengdu")
    comp_rows = []
    top = {}
    for site in [s.strip() for s in args.compare_sites.split(",") if s.strip()]:
        print("[shift] target", site, flush=True)
        tgt = normal_frame(1, site)
        detail, agg = diagnose(site, allfeats, ref, tgt)
        agg["feature_set"] = np.where(agg.feature.isin(primary), "primary", "netflow_extra")
        if site == args.site:
            detail.to_csv(REPORTS_DIR / f"domain_shift_{site}_features.csv", index=False)
            agg.to_csv(REPORTS_DIR / f"domain_shift_{site}_summary.csv", index=False)
            top[site] = agg.head(30).to_dict("records")
        for _, r in agg.iterrows():
            comp_rows.append({"site": site, "feature": r.feature, "feature_set": "primary" if r.feature in primary else "netflow_extra",
                              "med_abs_shift": r.med_abs_shift, "median_ks": r.median_ks, "max_abs_shift": r.max_abs_shift,
                              "n_shift_gt1": r.n_shift_gt1})
        if site == args.site:
            for subset, name in [(agg[agg.feature_set == "primary"], "primary"), (agg[agg.feature_set == "netflow_extra"], "netflow_extra")]:
                print(f"\n[shift] {site} top 20 {name} features:", flush=True)
                print(subset.head(20)[["feature", "med_abs_shift", "median_shift", "median_ks", "max_abs_shift", "n_shift_gt1"]].to_string(index=False, float_format=lambda v: f"{v:.2f}"), flush=True)
    comp = pd.DataFrame(comp_rows)
    comp.to_csv(REPORTS_DIR / "domain_shift_site_comparison.csv", index=False)
    payload = {"version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
               "protocol": "Chengdu Phase 1 normal (34 incident windows excluded + 3-min cooldown) vs target Phase 1 normal. Shift = (target median - chengdu median)/chengdu robust scale; KS = scipy.stats.ks_2samp; MAD ratio = target robust scale / chengdu robust scale. Device IDs mapped by role to Chengdu names.",
               "site": args.site, "top30": top[args.site]}
    (REPORTS_DIR / f"domain_shift_{args.site}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("[shift] wrote reports/domain_shift_*", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
