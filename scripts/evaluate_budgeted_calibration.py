#!/usr/bin/env python3
"""Evaluate false-alarm-budget threshold selection for calibrated/adapted scores.

For each site, model and method, choose the alert threshold from that site's
Phase 1 normal site-score distribution so that the expected Phase 1 normal
false-alarm episode rate is <= a target budget (episodes/day). Then evaluate
that fixed threshold on Phase 2. No Phase 2 labels are used for threshold
selection. Exploratory (all sites already used in model/method selection).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

import joblib
import numpy as np
import pandas as pd

from ntad import __version__
from ntad.adaptation import AffineAlignment, QuantileAlignment
from ntad.calibration import baseline_normal_mask, fit_local_reference, score_with_local_reference
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import POST_COOLDOWN_MIN, PRIMARY_ALPHA, load_or_build_features


def _site_scores(scored: pd.DataFrame) -> pd.Series:
    return scored.groupby("timestamp", observed=True)["device_percentile"].max().sort_index()


def _episode_count(times: pd.DatetimeIndex, gap_min: float = 2.0) -> int:
    if len(times) == 0:
        return 0
    diffs = np.diff(times.asi8) / 60e9
    return int(1 + (diffs > gap_min).sum())


def select_budget_threshold(cal_scored: pd.DataFrame, cal_normal_mask: pd.Series, target_fp_min_per_day: float) -> dict:
    """Smallest threshold whose Phase 1 normal site-level alert minutes/day <= target.

    Budget unit is alert MINUTES per day (not episodes): a continuous always-alert
    stream would otherwise collapse to one episode and look cheap.
    """
    mask = np.asarray(cal_normal_mask, dtype=bool)
    cols = cal_scored.loc[mask, ["timestamp", "device_percentile"]]
    sc = cols.groupby("timestamp", observed=True)["device_percentile"].max().sort_index()
    vals = sc.to_numpy(dtype=float)
    normal_days = max(len(sc) / 1440.0, 1e-9)
    uniq = np.unique(vals)
    if len(uniq) == 0:
        return {"threshold": 1.0, "expected_fp_min_per_day": 0.0, "normal_days": normal_days, "below_budget_at_top": False}

    def rate(i: int) -> float:
        return float((vals >= uniq[i]).sum() / normal_days)

    lo, hi = 0, len(uniq) - 1
    if rate(hi) > target_fp_min_per_day:
        return {"threshold": float(uniq[-1]), "expected_fp_min_per_day": float(rate(hi)), "normal_days": float(normal_days), "below_budget_at_top": False}
    if rate(0) <= target_fp_min_per_day:
        return {"threshold": float(uniq[0]), "expected_fp_min_per_day": float(rate(0)), "normal_days": float(normal_days), "below_budget_at_top": True}
    while lo < hi:
        mid = (lo + hi) // 2
        if rate(mid) <= target_fp_min_per_day:
            hi = mid
        else:
            lo = mid + 1
    return {"threshold": float(uniq[lo]), "expected_fp_min_per_day": float(rate(lo)), "normal_days": float(normal_days), "below_budget_at_top": True}

def flat_row(model: str, method: str, site: str, budget: float, sel: dict, m: dict) -> dict:
    row = {"model": model, "method": method, "site": site, "budget": budget,
           "threshold": round(float(sel["threshold"]), 8), "cal_expected_fp_min_per_day": round(float(sel["expected_fp_min_per_day"]), 3), "cal_alert_below_budget_at_top": bool(sel.get("below_budget_at_top", True)),
           "fp_minutes_per_day": round(float(m["fp_minutes"]) / (float(m["normal_hours"]) / 24.0), 2) if m.get("normal_hours") else None,
           "n_events": int(m["n_events"]), "events_detected": int(m["events_detected"]),
           "event_recall": round(float(m["event_recall"]), 4),
           "pr_auc": round(float(m["pr_auc"]), 4) if m.get("pr_auc") is not None else None,
           "roc_auc": round(float(m["roc_auc"]), 4) if m.get("roc_auc") is not None else None,
           "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
           "minute_precision": round(float(m["minute_precision"]), 3),
           "minute_recall": round(float(m["minute_recall"]), 3)}
    for major in ("link", "firewall", "resource", "routing", "service"):
        row[f"{major}_detected"] = int(m["per_major"].get(major, {}).get("detected", 0))
        row[f"{major}_n"] = int(m["per_major"].get(major, {}).get("n", 0))
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", default="guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai")
    ap.add_argument("--budgets", default="1.0,2.0")
    ap.add_argument("--prefix", default="budgeted_calibration")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    budgets = [float(b) for b in args.budgets.split(",") if b.strip()]
    b = joblib.load(ARTIFACTS_DIR / "model.joblib")
    c = joblib.load(ARTIFACTS_DIR / "model_netflow_candidate.joblib")
    bundles = {"primary": b, "netflow_candidate": c}
    allfeats = list(c["features"])
    methods = ["baseline_normal_only", "affine_localcal", "quantile_localcal"]
    t0 = time.time()
    ref = canonicalize_devices(load_or_build_features(1, "chengdu"), "chengdu", "chengdu")
    ref_ev = canonicalize_events(load_events(1, "chengdu"), "chengdu", "chengdu")
    ref_normal = baseline_normal_mask(ref, ref_ev, POST_COOLDOWN_MIN)
    rows = []
    results = {}  # (model, method, budget) -> site -> evaluate_scores result
    for site in sites:
        cal = canonicalize_devices(load_or_build_features(1, site), site, "chengdu")
        test = canonicalize_devices(load_or_build_features(2, site), site, "chengdu")
        cal_ev = canonicalize_events(load_events(1, site), site, "chengdu")
        test_ev = canonicalize_events(load_events(2, site), site, "chengdu")
        cal_normal = baseline_normal_mask(cal, cal_ev, POST_COOLDOWN_MIN)
        print(f"[budget] {site}: cal rows={len(cal):,} normal={int(cal_normal.sum()):,} test={len(test):,} events={len(test_ev)}", flush=True)
        transformed = {}
        # baseline raw feature space
        transformed["baseline_normal_only"] = (cal, test)
        aa = AffineAlignment(allfeats).fit(ref, ref_normal, cal, cal_normal)
        transformed["affine_localcal"] = (aa.transform(cal), aa.transform(test))
        qa = QuantileAlignment(allfeats).fit(ref, ref_normal, cal, cal_normal)
        transformed["quantile_localcal"] = (qa.transform(cal), qa.transform(test))
        for key, bundle in bundles.items():
            det = bundle["detector"]
            for meth in methods:
                cal_x, test_x = transformed[meth]
                local_ref = fit_local_reference(det, cal_x, mode="normal_only", events=cal_ev, cooldown_min=POST_COOLDOWN_MIN)
                cal_scored = score_with_local_reference(det, cal_x, local_ref)
                test_scored = score_with_local_reference(det, test_x, local_ref)
                for budget in budgets:
                    sel = select_budget_threshold(cal_scored, cal_normal, budget)
                    res = evaluate_scores(test_scored, test_ev, sel["threshold"], cooldown_min=POST_COOLDOWN_MIN)
                    rows.append(flat_row(key, meth, site, budget, sel, res["metrics"]))
                    results.setdefault((key, meth, budget), {})[site] = res
                    m = res["metrics"]
                    print(f"[budget] {site:10s} {budget:.1f}min/d {meth:20s} {key:17s} th={sel['threshold']:.5f} calMin={sel['expected_fp_min_per_day']:.2f} testMin={m['fp_minutes']/(m['normal_hours']/24.0) if m.get('normal_hours') else -1:.2f} events={m['events_detected']}/{m['n_events']} PR={m['pr_auc']:.3f} minP={m['minute_precision']:.3f}", flush=True)
    pooled = {}
    events_by_site = {s: canonicalize_events(load_events(2, s), s, "chengdu") for s in sites}
    for budget in budgets:
        for key in bundles:
            for meth in methods:
                res = pooled_evaluation_metrics({s: results[(key, meth, budget)][s] for s in sites}, events_by_site, cooldown_min=POST_COOLDOWN_MIN)
                pooled.setdefault(str(budget), {}).setdefault(key, {})[meth] = res
                row = {"model": key, "method": meth, "site": f"POOLED_budget_{budget}", "budget": budget,
                       "threshold": None, "cal_expected_fp_min_per_day": None, "fp_minutes_per_day": round(float(res["fp_minutes"]) / (float(res["normal_hours"]) / 24.0), 2), "n_events": int(res["n_events"]),
                       "events_detected": int(res["events_detected"]), "event_recall": round(float(res["event_recall"]), 4),
                       "pr_auc": round(float(res["pr_auc"]), 4), "roc_auc": round(float(res["roc_auc"]), 4),
                       "false_alarms_per_day": round(float(res["false_alarms_per_day"]), 2),
                       "minute_precision": round(float(res["minute_precision"]), 3), "minute_recall": round(float(res["minute_recall"]), 3)}
                for major in ("link", "firewall", "resource", "routing", "service"):
                    row[f"{major}_detected"] = int(res["per_major"].get(major, {}).get("detected", 0)); row[f"{major}_n"] = int(res["per_major"].get(major, {}).get("n", 0))
                rows.append(row)
                print(f"[budget] POOLED {budget:.1f}min/d {meth:20s} {key:17s} events={res['events_detected']}/{res['n_events']} PR={res['pr_auc']:.4f} FPday={res['false_alarms_per_day']:.2f} FPmin/day={res['fp_minutes']/(res['normal_hours']/24.0):.2f} minP={res['minute_precision']:.3f}", flush=True)
    payload = {"version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
               "protocol": "Frozen forests from Chengdu Phase 1 normal; per-device local percentile reference from each site's Phase 1 normal (normal_only); baseline uses raw features, affine_localcal uses median/MAD alignment to Chengdu then local percentile recalibration, quantile_localcal uses empirical marginal rank alignment then local percentile recalibration. Alert threshold is chosen per site/method/model from Phase 1 normal site-score distribution to target a fixed site-level normal alert-minutes/day budget (NOT episode count; continuous alerting would trivially be one episode), then applied unchanged to Phase 2. Budget targets are exploratory and all sites were already used in method selection.",
               "sites": sites, "budgets": budgets, "methods": methods, "pooled": pooled}
    (REPORTS_DIR / f"{args.prefix}_validation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    print(f"[budget] done in {time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
