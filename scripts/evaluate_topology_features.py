#!/usr/bin/env python3
"""Evaluate topology-aware neighbour-context features with per-site normal training."""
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
from ntad.calibration import baseline_normal_mask
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.detectors import IsolationForestDetector, fit_robust_stats
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import IF_EMA_SPAN, POST_COOLDOWN_MIN, PRIMARY_ALPHA, load_or_build_features
from ntad.topology import TOPOLOGY_SIGNAL_FEATURES, default_links_path, make_peer_context, site_neighbor_map


def flat_row(model: str, site: str, m: dict) -> dict:
    row = {"model": model, "site": site, "n_events": int(m["n_events"]), "events_detected": int(m["events_detected"]),
           "event_recall": round(float(m["event_recall"]), 4), "pr_auc": round(float(m["pr_auc"]), 4),
           "roc_auc": round(float(m["roc_auc"]), 4), "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
           "fp_minutes_per_day": round(float(m["fp_minutes"]) / (float(m["normal_hours"]) / 24.0), 2),
           "minute_precision": round(float(m["minute_precision"]), 3), "minute_recall": round(float(m["minute_recall"]), 3)}
    for major in ("link", "firewall", "resource", "routing", "service"):
        row[f"{major}_detected"] = int(m["per_major"].get(major, {}).get("detected", 0)); row[f"{major}_n"] = int(m["per_major"].get(major, {}).get("n", 0))
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", default="guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai")
    ap.add_argument("--prefix", default="topology_features")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    b = joblib.load(ARTIFACTS_DIR / "model.joblib")
    base_features = list(b["features"])
    ctx_features = [f"ctx_peer_absz_mean__{f}" for f in TOPOLOGY_SIGNAL_FEATURES]
    topo_features = base_features + ctx_features
    links = pd.read_csv(default_links_path(ROOT_DIR))
    t0 = time.time(); rows = []; results = {}; events_by_site = {}
    for site in sites:
        cal = canonicalize_devices(load_or_build_features(1, site), site, "chengdu")
        test = canonicalize_devices(load_or_build_features(2, site), site, "chengdu")
        cal_ev = canonicalize_events(load_events(1, site), site, "chengdu")
        test_ev = canonicalize_events(load_events(2, site), site, "chengdu")
        events_by_site[site] = test_ev
        cal_normal = baseline_normal_mask(cal, cal_ev, POST_COOLDOWN_MIN)
        neighbors = site_neighbor_map(site, links)
        print(f"[topo] {site}: neighbor map { {k.replace('chengdu-',''): [x.replace('chengdu-','') for x in v] for k,v in neighbors.items()} }", flush=True)
        centers, scales = fit_robust_stats(cal, TOPOLOGY_SIGNAL_FEATURES, cal_normal)
        ctx_cal = make_peer_context(cal, centers, scales, neighbors)
        ctx_test = make_peer_context(test, centers, scales, neighbors)
        cal_topo = cal.copy(); cal_topo[ctx_features] = ctx_cal
        test_topo = test.copy(); test_topo[ctx_features] = ctx_test
        for tag, Xtr, Xte, feats in [("site_local_primary", cal, test, base_features), ("topology_primary", cal_topo, test_topo, topo_features)]:
            t1 = time.time()
            det = IsolationForestDetector(feats, ema_span=IF_EMA_SPAN, random_state=42).fit(Xtr, cal_normal)
            res = evaluate_scores(det.score_frame(Xte), test_ev, 1.0 - PRIMARY_ALPHA, cooldown_min=POST_COOLDOWN_MIN)
            results.setdefault(tag, {})[site] = res
            rows.append(flat_row(tag, site, res["metrics"])); m = res["metrics"]
            fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
            print(f"[topo] {site:10s} {tag:20s} PR={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} FPmin/d={m['fp_minutes']/(m['normal_hours']/24):.2f} fam={fam} fit={time.time()-t1:.1f}s", flush=True)
    for tag in results:
        m = pooled_evaluation_metrics({s: results[tag][s] for s in sites}, events_by_site, cooldown_min=POST_COOLDOWN_MIN)
        row = flat_row(tag, "POOLED_all_7_sites", m); rows.append(row)
        fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
        print(f"[topo] POOLED {tag:20s} PR={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} FPmin/d={m['fp_minutes']/(m['normal_hours']/24):.2f} fam={fam}", flush=True)
    payload = {"version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
               "protocol": "Per-site normal training from scratch (frozen model NOT used) for both rows: same 200-tree IF/EMA5/alpha5e-4 settings/features base; topology_primary adds 23 peer-context features ctx_peer_absz_mean__f = mean across intra-site shared-network neighbours of clipped |robust z| for that feature, with robust centres/scales fitted on the site's Phase1 normal minutes. Edges from metadata__links: devices sharing intra-site core/mid/access network; transit and cross-site eBGP edges excluded. Phase2 untouched for fitting.",
               "sites": sites, "base_features": len(base_features), "topology_features": len(topo_features),
               "pooled": {tag: pooled_evaluation_metrics({s: results[tag][s] for s in sites}, events_by_site, cooldown_min=POST_COOLDOWN_MIN) for tag in results}}
    (REPORTS_DIR / f"{args.prefix}_validation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    print(f"[topo] done in {time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
