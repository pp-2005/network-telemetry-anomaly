#!/usr/bin/env python3
"""Per-site local percentile calibration of frozen detectors on unseen sites.

Forests stay frozen (trained on Chengdu Phase 1 normal minutes only). For each
target site, the distribution used to turn causal-EMA anomaly scores into
percentiles is rebuilt from that site's earlier Phase 1 calibration window and
then applied to its later Phase 2 holdout. Two reference modes are evaluated:

* normal_only: exclude the site's Phase 1 labelled incident windows + cooldown
  from the calibration reference only (Phase 2 labels are never used).
* label_free: use every Phase 1 minute as reference (no target labels at all).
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
from ntad.calibration import fit_local_reference, score_with_local_reference
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import POST_COOLDOWN_MIN, load_or_build_features

MODES = ("normal_only", "label_free")


def _json_default(obj):
    return obj.item() if hasattr(obj, "item") else str(obj)


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT_DIR.resolve()).as_posix()
    except ValueError:
        return str(path)


def _flat_row(model: str, mode: str, site: str, n_features: int, m: dict) -> dict:
    row = {
        "model": model, "calibration": mode, "site": site, "n_features": n_features,
        "n_minutes": int(m["n_minutes"]), "n_events": int(m["n_events"]),
        "events_detected": int(m["events_detected"]), "event_recall": round(float(m["event_recall"]), 4),
        "pr_auc": round(float(m["pr_auc"]), 4) if m.get("pr_auc") is not None else None,
        "roc_auc": round(float(m["roc_auc"]), 4) if m.get("roc_auc") is not None else None,
        "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
        "minute_precision": round(float(m["minute_precision"]), 3),
        "minute_recall": round(float(m["minute_recall"]), 3),
        "latency_mean_min": None if m.get("latency_mean_min") is None else round(float(m["latency_mean_min"]), 2),
        "latency_median_min": None if m.get("latency_median_min") is None else round(float(m["latency_median_min"]), 2),
        "rca_top1": None if m.get("rca_top1_accuracy_detected") is None else round(float(m["rca_top1_accuracy_detected"]), 3),
        "rca_top3": None if m.get("rca_top3_accuracy_detected") is None else round(float(m["rca_top3_accuracy_detected"]), 3),
    }
    for major in ("link", "firewall", "resource", "routing", "service"):
        row[f"{major}_detected"] = int(m["per_major"].get(major, {}).get("detected", 0))
        row[f"{major}_n"] = int(m["per_major"].get(major, {}).get("n", 0))
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sites", default="guangzhou,nanjing,shenyang,xian")
    ap.add_argument("--calibration-phase", type=int, default=1)
    ap.add_argument("--test-phase", type=int, default=2)
    ap.add_argument("--primary-bundle", type=Path, default=ARTIFACTS_DIR / "model.joblib")
    ap.add_argument("--candidate-bundle", type=Path, default=ARTIFACTS_DIR / "model_netflow_candidate.joblib")
    ap.add_argument("--zeroshot-report", type=Path, default=REPORTS_DIR / "multisite_validation.json")
    ap.add_argument("--prefix", default="calibrated_multisite")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    bundles = {"primary": joblib.load(args.primary_bundle), "netflow_candidate": joblib.load(args.candidate_bundle)}
    threshold = float(bundles["primary"]["threshold"])
    if any(float(b["threshold"]) != threshold for b in bundles.values()):
        raise SystemExit("bundle thresholds differ")
    cooldown = POST_COOLDOWN_MIN
    t0 = time.time()
    by_site: dict[str, dict[str, dict[str, dict]]] = {
        key: {mode: {} for mode in MODES} for key in bundles
    }
    details: dict[str, dict[str, dict[str, dict]]] = {key: {mode: {} for mode in MODES} for key in bundles}
    rows: list[dict] = []
    event_rows: list[dict] = []
    calibration_info: dict[str, dict] = {}
    events_by_site: dict[str, list] = {}
    for site in sites:
        print(f"[localcal] loading {site} phase {args.calibration_phase} + phase {args.test_phase}", flush=True)
        cal_raw = load_or_build_features(args.calibration_phase, site)
        test_raw = load_or_build_features(args.test_phase, site)
        cal_df = canonicalize_devices(cal_raw, site, "chengdu")
        test_df = canonicalize_devices(test_raw, site, "chengdu")
        cal_events = canonicalize_events(load_events(args.calibration_phase, site), site, "chengdu")
        test_events = canonicalize_events(load_events(args.test_phase, site), site, "chengdu")
        events_by_site[site] = test_events
        calibration_info[site] = {
            "calibration_rows": int(len(cal_df)), "test_rows": int(len(test_df)),
            "calibration_events": len(cal_events), "test_events": len(test_events),
            "modes": {},
        }
        for key, bundle in bundles.items():
            detector = bundle["detector"]
            for mode in MODES:
                ref = fit_local_reference(
                    detector, cal_df, mode=mode,
                    events=cal_events if mode == "normal_only" else None, cooldown_min=cooldown,
                )
                scored = score_with_local_reference(detector, test_df, ref)
                res = evaluate_scores(scored, test_events, threshold, cooldown_min=cooldown)
                details[key][mode][site] = res
                m = res["metrics"]
                by_site[key][mode][site] = {"metrics": m, "events": res["events"]}
                rows.append(_flat_row(key, mode, site, len(bundle["features"]), m))
                for e in res["events"]:
                    event_rows.append({"model": key, "calibration": mode, "site": site, **e})
                sizes = [len(v) for v in ref.sorted_scores.values()]
                calibration_info[site]["modes"].setdefault(mode, {})[key] = {"min_ref_rows_per_device": min(sizes), "max_ref_rows_per_device": max(sizes)}
                fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
                print(
                    f"[localcal] {key:17s} {mode:11s} {site:10s} PR-AUC={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} "
                    f"FP/day={m['false_alarms_per_day']:.2f} minP={m['minute_precision']:.3f} families={fam}",
                    flush=True,
                )
    pooled = {key: {mode: {} for mode in MODES} for key in bundles}
    pooled_rows = []
    for key, bundle in bundles.items():
        for mode in MODES:
            pm = pooled_evaluation_metrics(details[key][mode], events_by_site, cooldown_min=cooldown)
            pooled[key][mode] = pm
            row = _flat_row(key, mode, "POOLED", len(bundle["features"]), pm)
            row["sites"] = len(sites)
            pooled_rows.append(row)
            fam = {k: f"{v['detected']}/{v['n']}" for k, v in pm["per_major"].items()}
            print(
                f"[localcal] POOLED {key:17s} {mode:11s} PR-AUC={pm['pr_auc']:.4f} events={pm['events_detected']}/{pm['n_events']} "
                f"FP/day={pm['false_alarms_per_day']:.2f} minP={pm['minute_precision']:.3f} minR={pm['minute_recall']:.3f} families={fam}",
                flush=True,
            )
    zero_shot = None
    if args.zeroshot_report.exists():
        z = json.loads(args.zeroshot_report.read_text(encoding="utf-8"))
        zero_shot = {key: z[key]["pooled"] for key in ("primary", "netflow_candidate") if key in z}
    payload = {
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "protocol": (
            "Forests frozen from Chengdu Phase 1 normal-minute fits. Only the per-device percentile reference of each "
            "site/model is rebuilt from the target site's Phase 1 calibration window and applied to its Phase 2 holdout; "
            "EMA span 5, threshold 0.9995/alpha 5e-4 unchanged. normal_only excludes Phase 1 labelled incidents + 3 min cooldown "
            "from the local reference (calibration-period labels only; no Phase 2 labels used); label_free uses every Phase 1 minute. "
            "No forest retraining or feature changes."
        ),
        "calibration_phase": args.calibration_phase, "test_phase": args.test_phase, "sites": sites,
        "models": {
            key: {"name": b["primary_name"], "features": len(b["features"]), "bundle": _display_path(args.primary_bundle if key == "primary" else args.candidate_bundle)}
            for key, b in bundles.items()
        },
        "calibration_info": calibration_info,
        "results": {key: {mode: {"by_site": by_site[key][mode], "pooled": pooled[key][mode]} for mode in MODES} for key in bundles},
        "zero_shot_reference": zero_shot,
    }
    out_json = REPORTS_DIR / f"{args.prefix}_validation.json"
    out_json.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")
    pd.DataFrame(rows + pooled_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    pd.DataFrame(pooled_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation_summary.csv", index=False)
    pd.DataFrame(event_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation_events.csv", index=False)
    print(f"[localcal] wrote reports/{args.prefix}_validation.* in {time.time() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
