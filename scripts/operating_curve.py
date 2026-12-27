#!/usr/bin/env python3
"""Operating curve + paired bootstrap for locally calibrated multi-site results."""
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
import pandas as pd

from ntad import __version__
from ntad.calibration import fit_local_reference, score_with_local_reference
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import POST_COOLDOWN_MIN, load_or_build_features
from ntad.uncertainty import paired_bootstrap_recall_deltas, wilson_interval


def _pooled_row(model: str, alpha: float, m: dict) -> dict:
    row = {
        "model": model, "alpha": alpha, "threshold": 1.0 - alpha,
        "pr_auc": round(float(m["pr_auc"]), 4), "roc_auc": round(float(m["roc_auc"]), 4),
        "events_detected": int(m["events_detected"]), "n_events": int(m["n_events"]),
        "event_recall": round(float(m["event_recall"]), 4),
        "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
        "minute_precision": round(float(m["minute_precision"]), 3),
        "minute_recall": round(float(m["minute_recall"]), 3),
    }
    for major in ("link", "firewall", "resource", "routing", "service"):
        row[f"{major}_detected"] = int(m["per_major"].get(major, {}).get("detected", 0))
        row[f"{major}_n"] = int(m["per_major"].get(major, {}).get("n", 0))
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", default="guangzhou,nanjing,shenyang,xian")
    ap.add_argument("--alphas", default="0.0005,0.001,0.002,0.005,0.01,0.02")
    ap.add_argument("--prefix", default="operating_curve_multisite")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    alphas = sorted(float(a) for a in args.alphas.split(",") if a.strip())
    if 0.0005 not in alphas:
        alphas = sorted(set(alphas) | {0.0005})
    bundles = {"primary": joblib.load(ARTIFACTS_DIR / "model.joblib"), "netflow_candidate": joblib.load(ARTIFACTS_DIR / "model_netflow_candidate.joblib")}
    t0 = time.time()
    scored_frames = {}
    events_by_site = {}
    for site in sites:
        cal = canonicalize_devices(load_or_build_features(1, site), site, "chengdu")
        test = canonicalize_devices(load_or_build_features(2, site), site, "chengdu")
        cal_events = canonicalize_events(load_events(1, site), site, "chengdu")
        events_by_site[site] = canonicalize_events(load_events(2, site), site, "chengdu")
        for key, bundle in bundles.items():
            det = bundle["detector"]
            ref = fit_local_reference(det, cal, mode="normal_only", events=cal_events, cooldown_min=POST_COOLDOWN_MIN)
            scored_frames[(key, site)] = score_with_local_reference(det, test, ref)
            print(f"[curve] {key:17s} {site:10s} scored {len(test):,} rows", flush=True)
    curve_rows = []
    saved = {"primary": {}, "netflow_candidate": {}}
    for key in bundles:
        for alpha in alphas:
            results = {site: evaluate_scores(scored_frames[(key, site)], events_by_site[site], 1.0 - alpha, cooldown_min=POST_COOLDOWN_MIN) for site in sites}
            pm = pooled_evaluation_metrics(results, events_by_site, cooldown_min=POST_COOLDOWN_MIN)
            curve_rows.append(_pooled_row(key, alpha, pm))
            if abs(alpha - 0.0005) < 1e-12:
                saved[key] = results
                saved[key]["_pooled"] = pm
    sig = paired_bootstrap_recall_deltas(saved["primary"], saved["netflow_candidate"], n_boot=5000, seed=42)
    pooled_res = {}
    for key in bundles:
        m = saved[key]["_pooled"]
        pooled_res[key] = {
            "events_detected": int(m["events_detected"]), "n_events": int(m["n_events"]),
            "event_recall": float(m["event_recall"]),
            "event_recall_wilson95": list(wilson_interval(int(m["events_detected"]), int(m["n_events"]))),
            "pr_auc": float(m["pr_auc"]), "false_alarms_per_day": float(m["false_alarms_per_day"]),
            "minute_precision": float(m["minute_precision"]), "minute_recall": float(m["minute_recall"]),
            "per_major": m["per_major"],
        }
    payload = {
        "version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
        "protocol": "local normal_only per-site calibration (Phase 1 reference, forests frozen); alpha grid applied to the deterministic site score, no refit. Alpha=5e-4 is the primary operating point; higher alpha = lower threshold. Bootstrap: paired event-level over 60 events, 5000 resamples, seed 42.",
        "sites": sites, "alphas": alphas,
        "curve": curve_rows,
        "significance_alpha_0005": {"pooled": pooled_res, "paired_bootstrap": sig},
    }
    (REPORTS_DIR / f"{args.prefix}_validation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(curve_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    print("\n=== OPERATING CURVE (pooled 4 sites) ===")
    print(pd.DataFrame(curve_rows)[["model", "alpha", "events_detected", "n_events", "firewall_detected", "link_detected", "routing_detected", "false_alarms_per_day", "minute_precision"]].to_string(index=False))
    print("\n=== BOOTSTRAP delta recall (candidate - primary) at alpha=5e-4 ===")
    print(json.dumps(sig, indent=2))
    print(f"[curve] done in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
