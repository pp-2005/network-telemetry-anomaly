#!/usr/bin/env python3
"""Evaluate target-site feature alignment for frozen detectors across sites."""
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


def flat_row(model: str, method: str, site: str, n_features: int, m: dict) -> dict:
    row = {"model": model, "method": method, "site": site, "n_features": n_features,
           "n_events": int(m["n_events"]), "events_detected": int(m["events_detected"]),
           "event_recall": round(float(m["event_recall"]), 4),
           "pr_auc": None if m.get("pr_auc") is None else round(float(m["pr_auc"]), 4),
           "roc_auc": None if m.get("roc_auc") is None else round(float(m["roc_auc"]), 4),
           "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
           "minute_precision": round(float(m["minute_precision"]), 3),
           "minute_recall": round(float(m["minute_recall"]), 3)}
    for major in ("link", "firewall", "resource", "routing", "service"):
        row[f"{major}_detected"] = int(m["per_major"].get(major, {}).get("detected", 0))
        row[f"{major}_n"] = int(m["per_major"].get(major, {}).get("n", 0))
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", default="guangzhou,nanjing,shenyang,xian,wuhan")
    ap.add_argument("--methods", default="affine,quantile")
    ap.add_argument("--prefix", default="feature_adaptation")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    methods = [s.strip() for s in args.methods.split(",") if s.strip()]
    b = joblib.load(ARTIFACTS_DIR / "model.joblib")
    c = joblib.load(ARTIFACTS_DIR / "model_netflow_candidate.joblib")
    bundles = {"primary": b, "netflow_candidate": c}
    allfeats = list(c["features"])
    t0 = time.time()
    print('[adapt] loading Chengdu Phase 1 normal reference', flush=True)
    ref = canonicalize_devices(load_or_build_features(1, 'chengdu'), 'chengdu', 'chengdu')
    ref_ev = canonicalize_events(load_events(1, 'chengdu'), 'chengdu', 'chengdu')
    ref_normal = baseline_normal_mask(ref, ref_ev, POST_COOLDOWN_MIN)
    all_methods = list(methods) + [f"{m}_localcal" for m in methods]
    results = {m: {meth: {} for meth in all_methods} for m in bundles}
    rows = []
    for site in sites:
        cal = canonicalize_devices(load_or_build_features(1, site), site, "chengdu")
        test = canonicalize_devices(load_or_build_features(2, site), site, "chengdu")
        cal_ev = canonicalize_events(load_events(1, site), site, "chengdu")
        test_ev = canonicalize_events(load_events(2, site), site, "chengdu")
        cal_normal = baseline_normal_mask(cal, cal_ev, POST_COOLDOWN_MIN)
        print(f"[adapt] {site}: fitting alignment from {int(cal_normal.sum()):,} Phase 1 normal rows", flush=True)
        adapted = {}
        adapted_cal = {}
        if "affine" in methods:
            aa = AffineAlignment(allfeats).fit(ref, ref_normal, cal, cal_normal)
            adapted["affine"] = aa.transform(test)
            adapted_cal["affine"] = aa.transform(cal)
        if "quantile" in methods:
            qa = QuantileAlignment(allfeats).fit(ref, ref_normal, cal, cal_normal)
            adapted["quantile"] = qa.transform(test)
            adapted_cal["quantile"] = qa.transform(cal)
        for meth, frame in adapted.items():
            for key, bundle in bundles.items():
                det = bundle["detector"]
                feats = list(bundle["features"])
                # detector needs the same columns; adapted frame has all 86
                res = evaluate_scores(det.score_frame(frame), test_ev, 1.0 - PRIMARY_ALPHA, cooldown_min=POST_COOLDOWN_MIN)
                results[key][meth][site] = res
                m = res["metrics"]
                rows.append(flat_row(key, meth, site, len(feats), m))
                fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
                print(f"[adapt] {site:10s} {meth:8s} {key:17s} PR={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} FP/day={m['false_alarms_per_day']:.2f} precision={m['minute_precision']:.3f} {fam}", flush=True)
                # Same aligned feature space, but rebuild the target-normal score
                # percentile reference (Phase 1 normal_only) before thresholding.
                ref_local = fit_local_reference(det, adapted_cal[meth], mode="normal_only", events=cal_ev, cooldown_min=POST_COOLDOWN_MIN)
                scored_local = score_with_local_reference(det, frame, ref_local)
                meth2 = f"{meth}_localcal"
                res2 = evaluate_scores(scored_local, test_ev, 1.0 - PRIMARY_ALPHA, cooldown_min=POST_COOLDOWN_MIN)
                results[key][meth2][site] = res2
                m2 = res2["metrics"]
                rows.append(flat_row(key, meth2, site, len(feats), m2))
                fam2 = {k: f"{v['detected']}/{v['n']}" for k, v in m2["per_major"].items()}
                print(f"[adapt] {site:10s} {meth2:16s} {key:17s} PR={m2['pr_auc']:.4f} events={m2['events_detected']}/{m2['n_events']} FP/day={m2['false_alarms_per_day']:.2f} precision={m2['minute_precision']:.3f} {fam2}", flush=True)
    pooled = {}
    for scope, subset in [("all_sites", sites), ("four_original_sites", [s for s in sites if s != "wuhan"])]:
        pooled[scope] = {}
        for key in bundles:
            pooled[scope][key] = {}
            for meth in all_methods:
                m = pooled_evaluation_metrics({s: results[key][meth][s] for s in subset}, {s: canonicalize_events(load_events(2, s), s, "chengdu") for s in subset}, cooldown_min=POST_COOLDOWN_MIN)
                pooled[scope][key][meth] = m
                row = flat_row(key, meth, f"POOLED_{scope}", len(bundles[key]["features"]), m)
                row["sites"] = len(subset)
                rows.append(row)
                fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
                print(f"[adapt] POOLED {scope:20s} {meth:8s} {key:17s} PR={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} FP/day={m['false_alarms_per_day']:.2f} {fam}", flush=True)
    payload = {"version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
               "protocol": "Frozen forests from Chengdu Phase 1 normal; target-site feature alignment fitted from each site's Phase 1 normal minutes only (incident windows + cooldown excluded), applied to Phase 2 before frozen scoring; alpha 5e-4. affine = per device/feature median/MAD alignment to Chengdu reference with clipping +/-50 target robust units; quantile = empirical marginal rank map to Chengdu normal quantile (saturates at reference min/max). *_localcal keeps the aligned feature space and rebuilds the per-device score percentile reference from that site's aligned Phase 1 normal_only scores before thresholding. Neither variant fits forests on target data; Phase 2 labels are never used.",
               "sites": sites, "methods": all_methods, "pooled": pooled}
    (REPORTS_DIR / f"{args.prefix}_validation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    print(f"[adapt] done in {time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
