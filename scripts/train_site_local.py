#!/usr/bin/env python3
"""Per-site normal training: fit the same detectors from scratch on each site's Phase 1 normal minutes.

This tests whether the model architecture itself works on a site when the forest
and percentile reference are learned locally (still normal-only; incident
windows + cooldown excluded from fitting) instead of using the frozen Chengdu
bundles. Phase 2 is always the untouched holdout.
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
import pandas as pd

from ntad import __version__
from ntad.config import ARTIFACTS_DIR, RANDOM_STATE, REPORTS_DIR
from ntad.detectors import IsolationForestDetector
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import IF_EMA_SPAN, POST_COOLDOWN_MIN, PRIMARY_ALPHA, clean_normal_mask, load_or_build_features


def _flat_row(model: str, site: str, n_features: int, m: dict, fit_seconds: float | None = None) -> dict:
    row = {
        "model": model, "site": site, "n_features": n_features,
        "n_minutes": int(m["n_minutes"]), "n_events": int(m["n_events"]),
        "events_detected": int(m["events_detected"]), "event_recall": round(float(m["event_recall"]), 4),
        "pr_auc": round(float(m["pr_auc"]), 4) if m.get("pr_auc") is not None else None,
        "roc_auc": round(float(m["roc_auc"]), 4) if m.get("roc_auc") is not None else None,
        "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
        "minute_precision": round(float(m["minute_precision"]), 3),
        "minute_recall": round(float(m["minute_recall"]), 3),
        "latency_mean_min": None if m.get("latency_mean_min") is None else round(float(m["latency_mean_min"]), 2),
        "rca_top1": None if m.get("rca_top1_accuracy_detected") is None else round(float(m["rca_top1_accuracy_detected"]), 3),
        "rca_top3": None if m.get("rca_top3_accuracy_detected") is None else round(float(m["rca_top3_accuracy_detected"]), 3),
    }
    if fit_seconds is not None:
        row["fit_seconds"] = round(float(fit_seconds), 1)
    for major in ("link", "firewall", "resource", "routing", "service"):
        row[f"{major}_detected"] = int(m["per_major"].get(major, {}).get("detected", 0))
        row[f"{major}_n"] = int(m["per_major"].get(major, {}).get("n", 0))
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", default="guangzhou,nanjing,shenyang,xian,wuhan")
    ap.add_argument("--prefix", default="site_local_training")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    bundles = {"primary": joblib.load(ARTIFACTS_DIR / "model.joblib"), "netflow_candidate": joblib.load(ARTIFACTS_DIR / "model_netflow_candidate.joblib")}
    t0 = time.time()
    by_site = {key: {} for key in bundles}
    details = {key: {} for key in bundles}
    events_by_site = {}
    rows = []
    for site in sites:
        tr_raw = load_or_build_features(1, site)
        te_raw = load_or_build_features(2, site)
        tr = canonicalize_devices(tr_raw, site, "chengdu")
        te = canonicalize_devices(te_raw, site, "chengdu")
        tr_events = canonicalize_events(load_events(1, site), site, "chengdu")
        te_events = canonicalize_events(load_events(2, site), site, "chengdu")
        events_by_site[site] = te_events
        mask = clean_normal_mask(tr, tr_events, cooldown_min=POST_COOLDOWN_MIN)
        print(f"[sitefit] {site}: train={len(tr):,} normal={int(mask.sum()):,} events_train={len(tr_events)} test={len(te):,} events_test={len(te_events)}", flush=True)
        for key, bundle in bundles.items():
            features = list(bundle["features"])
            t1 = time.time()
            detector = IsolationForestDetector(features, ema_span=IF_EMA_SPAN, random_state=RANDOM_STATE).fit(tr, mask)
            fit_s = time.time() - t1
            res = evaluate_scores(detector.score_frame(te), te_events, 1.0 - PRIMARY_ALPHA, cooldown_min=POST_COOLDOWN_MIN)
            details[key][site] = res
            by_site[key][site] = {"metrics": res["metrics"], "events": res["events"], "fit_seconds": round(fit_s, 1)}
            rows.append(_flat_row(key, site, len(features), res["metrics"], fit_s))
            m = res["metrics"]
            fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
            print(f"[sitefit] {key:17s} {site:10s} PR={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} FP/day={m['false_alarms_per_day']:.2f} minP={m['minute_precision']:.3f} families={fam} fit={fit_s:.1f}s", flush=True)
    pooled = {}
    pooled_rows = []
    for label, subset in [("all_sites", sites), ("four_original_sites", [s for s in sites if s != "wuhan"])]:
        pooled[label] = {}
        for key in bundles:
            m = pooled_evaluation_metrics({s: details[key][s] for s in subset}, {s: events_by_site[s] for s in subset}, cooldown_min=POST_COOLDOWN_MIN)
            pooled[label][key] = m
            row = _flat_row(key, f"POOLED_{label}", len(bundles[key]["features"]), m)
            row["sites"] = len(subset)
            pooled_rows.append(row)
            fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
            print(f"[sitefit] POOLED {label:20s} {key:17s} PR={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} FP/day={m['false_alarms_per_day']:.2f} minP={m['minute_precision']:.3f} families={fam}", flush=True)
    payload = {
        "version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
        "protocol": "Per-site normal training: same per-device Isolation Forest settings (200 trees, max_samples=4096, random_state=42, EMA span 5, alpha 5e-4), fitted from scratch on each site's own Phase 1 normal minutes (incident windows + 3-min cooldown excluded); evaluated on the same site's untouched Phase 2 holdout. Device IDs mapped by role to Chengdu names for common code only.",
        "sites": sites, "alpha": PRIMARY_ALPHA, "threshold": 1.0 - PRIMARY_ALPHA,
        "models": {key: {"name": b["primary_name"], "features": len(b["features"])} for key, b in bundles.items()},
        "by_site": by_site, "pooled": pooled,
    }
    (REPORTS_DIR / f"{args.prefix}_validation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(rows + pooled_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    ev_rows = []
    for key in bundles:
        for site in sites:
            for e in details[key][site]["events"]:
                ev_rows.append({"model": key, "site": site, **e})
    pd.DataFrame(ev_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation_events.csv", index=False)
    print(f"[sitefit] done in {time.time() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
