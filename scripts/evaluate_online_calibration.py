#!/usr/bin/env python3
"""Rolling recent-normal (online) percentile calibration for frozen detectors.

For each Phase 2 day, each device's percentile reference is rebuilt from the
previous K days of smoothed scores (all minutes; no labels) rather than from
the old Phase 1 calibration period. Day 0 uses the last K days of Phase 1
normal (initial reference only). Site score = max device percentile; the same
alpha=5e-4 threshold is used. Compare with the static Phase 1 normal_only
reference. All sites are exploratory (no untouched site remains).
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
from ntad.calibration import baseline_normal_mask, fit_local_reference, score_with_local_reference
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import POST_COOLDOWN_MIN, PRIMARY_ALPHA, load_or_build_features


def rolling_scores(det, cal, test, cal_normal, K: int) -> pd.DataFrame:
    _, cal_sm = det.score_parts(cal)
    _, test_sm = det.score_parts(test)
    c = pd.DataFrame({"timestamp": cal["timestamp"].to_numpy(), "device": cal["device"].astype(str).to_numpy(), "score": cal_sm.to_numpy(), "normal": cal_normal.to_numpy()})
    t = pd.DataFrame({"timestamp": test["timestamp"].to_numpy(), "device": test["device"].astype(str).to_numpy(), "score": test_sm.to_numpy()})
    wide = t.pivot_table(index="timestamp", columns="device", values="score", aggfunc="mean").sort_index()
    vals = wide.to_numpy(dtype=float)
    pct = np.zeros_like(vals)
    dates = pd.Series(pd.DatetimeIndex(wide.index).normalize(), index=wide.index)
    cal_end = c["timestamp"].max()
    for d in sorted(dates.unique()):
        mask = (dates == d).to_numpy()
        if d == dates.unique().min():
            ref = c.loc[c["normal"] & (c["timestamp"] >= cal_end - pd.Timedelta(days=K))]
        else:
            ref = t.loc[(t["timestamp"] >= d - pd.Timedelta(days=K)) & (t["timestamp"] < d)]
        for j, dev in enumerate(wide.columns):
            arr = np.sort(ref.loc[ref["device"] == dev, "score"].to_numpy(dtype=float))
            if len(arr) == 0:
                continue
            pct[np.ix_(mask, [j])] = (np.searchsorted(arr, vals[mask, j], side="right") / len(arr)).reshape(-1, 1)
    pw = pd.DataFrame(pct, index=wide.index, columns=wide.columns)
    long = pw.stack().rename("device_percentile").reset_index()
    scored = test[["archive", "timestamp", "device", "node_type"]].merge(long, on=["timestamp", "device"], how="left")
    scored["device_percentile"] = scored["device_percentile"].fillna(0.0)
    return scored


def flat_row(model: str, method, site: str, m: dict) -> dict:
    row = {"model": model, "method": method, "site": site, "n_events": int(m["n_events"]), "events_detected": int(m["events_detected"]),
           "event_recall": round(float(m["event_recall"]), 4), "pr_auc": round(float(m["pr_auc"]), 4), "roc_auc": round(float(m["roc_auc"]), 4),
           "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
           "fp_minutes_per_day": round(float(m["fp_minutes"]) / (float(m["normal_hours"]) / 24.0), 2) if m.get("normal_hours") else None,
           "minute_precision": round(float(m["minute_precision"]), 3), "minute_recall": round(float(m["minute_recall"]), 3), "alert_minutes": int(m["alert_minutes"])}
    for major in ("link", "firewall", "resource", "routing", "service"):
        row[f"{major}_detected"] = int(m["per_major"].get(major, {}).get("detected", 0)); row[f"{major}_n"] = int(m["per_major"].get(major, {}).get("n", 0))
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", default="guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai")
    ap.add_argument("--ks", default="1,3,7")
    ap.add_argument("--prefix", default="online_calibration")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    ks = [int(k) for k in args.ks.split(",") if k.strip()]
    b = joblib.load(ARTIFACTS_DIR / "model.joblib"); c = joblib.load(ARTIFACTS_DIR / "model_netflow_candidate.joblib")
    bundles = {"primary": b, "netflow_candidate": c}
    t0 = time.time(); rows = []; results = {}; events_by_site = {}
    for site in sites:
        cal = canonicalize_devices(load_or_build_features(1, site), site, "chengdu")
        test = canonicalize_devices(load_or_build_features(2, site), site, "chengdu")
        cal_ev = canonicalize_events(load_events(1, site), site, "chengdu")
        test_ev = canonicalize_events(load_events(2, site), site, "chengdu")
        events_by_site[site] = test_ev
        cal_normal = baseline_normal_mask(cal, cal_ev, POST_COOLDOWN_MIN)
        print(f"[online] {site}: test rows={len(test):,} events={len(test_ev)}", flush=True)
        for key, bundle in bundles.items():
            det = bundle["detector"]
            ref = fit_local_reference(det, cal, mode="normal_only", events=cal_ev, cooldown_min=POST_COOLDOWN_MIN)
            static = score_with_local_reference(det, test, ref)
            res0 = evaluate_scores(static, test_ev, 1.0 - PRIMARY_ALPHA, cooldown_min=POST_COOLDOWN_MIN)
            results.setdefault((key, "static_phase1_normal_only"), {})[site] = res0
            rows.append(flat_row(key, "static_phase1_normal_only", site, res0["metrics"]))
            m=res0["metrics"]; print(f"[online] {site:10s} static  {key:17s} events={m['events_detected']}/{m['n_events']} PR={m['pr_auc']:.4f} FPmin/d={m['fp_minutes']/(m['normal_hours']/24):.2f}", flush=True)
            for K in ks:
                scored = rolling_scores(det, cal, test, cal_normal, K)
                res = evaluate_scores(scored, test_ev, 1.0 - PRIMARY_ALPHA, cooldown_min=POST_COOLDOWN_MIN)
                results.setdefault((key, f"rolling_{K}d"), {})[site] = res
                rows.append(flat_row(key, f"rolling_{K}d", site, res["metrics"]))
                m=res["metrics"]; print(f"[online] {site:10s} K={K}d   {key:17s} events={m['events_detected']}/{m['n_events']} PR={m['pr_auc']:.4f} FPmin/d={m['fp_minutes']/(m['normal_hours']/24):.2f}", flush=True)
    pooled = {}
    for (key, meth), per in results.items():
        for scope, subset in [("all_7_sites", sites), ("four_original_sites", [s for s in sites if s in ("guangzhou","nanjing","shenyang","xian")])]:
            m = pooled_evaluation_metrics({s: per[s] for s in subset}, events_by_site, cooldown_min=POST_COOLDOWN_MIN)
            pooled.setdefault(scope, {}).setdefault(key, {})[meth] = m
            row = flat_row(key, meth, f"POOLED_{scope}", m); rows.append(row)
            print(f"[online] POOLED {scope:20s} {meth:24s} {key:17s} events={m['events_detected']}/{m['n_events']} PR={m['pr_auc']:.4f} FPmin/d={m['fp_minutes']/(m['normal_hours']/24):.2f}", flush=True)
    payload = {"version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
               "protocol": "Frozen Chengdu forests/score smoothing; static baseline uses per-device Phase1 normal_only percentile reference and alpha 5e-4. Rolling K-day: for each Phase2 day, per-device percentile reference is rebuilt from smoothed scores of the previous K days (all Phase2 minutes, no labels); day 0 uses the last K days of Phase1 normal_only as initial reference. Site score=max device percentile, same alpha. No Phase2 labels are used in reference construction.",
               "sites": sites, "ks": ks, "pooled": pooled}
    (REPORTS_DIR / f"{args.prefix}_validation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    print(f"[online] done in {time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
