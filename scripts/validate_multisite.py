#!/usr/bin/env python3
"""Zero-shot multi-site validation: frozen primary v0.1 vs frozen full-NetFlow candidate.

Both models were fitted only on Chengdu Phase 1 normal minutes. They are scored
unchanged on Phase 2 of other sites after mapping device IDs by role to the
common Chengdu topology. No target-site labels are used for fitting, threshold
selection, or calibration.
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
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import POST_COOLDOWN_MIN, load_or_build_features


def _json_default(obj):
    return obj.item() if hasattr(obj, "item") else str(obj)


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT_DIR.resolve()).as_posix()
    except ValueError:
        return str(path)


def _flat_row(model: str, site: str, n_features: int, m: dict) -> dict:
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
    ap.add_argument("--test-phase", type=int, default=2)
    ap.add_argument("--primary-bundle", type=Path, default=ARTIFACTS_DIR / "model.joblib")
    ap.add_argument("--candidate-bundle", type=Path, default=ARTIFACTS_DIR / "model_netflow_candidate.joblib")
    ap.add_argument("--prefix", default="multisite")
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    primary = joblib.load(args.primary_bundle)
    candidate = joblib.load(args.candidate_bundle)
    if int(primary["train_phase"]) != 1 or int(candidate["train_phase"]) != 1:
        raise SystemExit("both bundles must be trained on Chengdu Phase 1")
    if float(primary["threshold"]) != float(candidate["threshold"]):
        raise SystemExit("primary and candidate thresholds differ")
    threshold = float(primary["threshold"])
    t0 = time.time()
    details: dict[str, dict[str, dict]] = {"primary": {}, "netflow_candidate": {}}
    by_site: dict[str, dict[str, dict]] = {"primary": {}, "netflow_candidate": {}}
    rows: list[dict] = []
    event_rows: list[dict] = []
    events_by_site: dict[str, list] = {}
    for site in sites:
        print(f"[multisite] loading features_phase{args.test_phase}_{site}", flush=True)
        df = load_or_build_features(args.test_phase, site)
        missing = [c for c in candidate["features"] if c not in df.columns]
        if missing:
            raise SystemExit(f"{site} feature cache missing {missing[:3]}...; rebuild features first")
        df = canonicalize_devices(df, site, "chengdu")
        events = canonicalize_events(load_events(args.test_phase, site), site, "chengdu")
        events_by_site[site] = events
        print(f"[multisite] {site}: rows={len(df):,} devices={df['device'].nunique()} events={len(events)}", flush=True)
        for key, bundle in (("primary", primary), ("netflow_candidate", candidate)):
            scored = bundle["detector"].score_frame(df)
            res = evaluate_scores(scored, events, threshold, cooldown_min=POST_COOLDOWN_MIN)
            details[key][site] = res
            m = res["metrics"]
            by_site[key][site] = {"metrics": m, "events": res["events"]}
            rows.append(_flat_row(key, site, len(bundle["features"]), m))
            for e in res["events"]:
                event_rows.append({"model": key, "site": site, **e})
            fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
            print(
                f"[multisite] {key:17s} {site:10s} PR-AUC={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} "
                f"FP/day={m['false_alarms_per_day']:.2f} minP={m['minute_precision']:.3f} families="
                + str(fam),
                flush=True,
            )
    pooled = {}
    pooled_rows = []
    for key, bundle in (("primary", primary), ("netflow_candidate", candidate)):
        pooled[key] = pooled_evaluation_metrics(details[key], events_by_site, cooldown_min=POST_COOLDOWN_MIN)
        m = pooled[key]
        row = _flat_row(key, "POOLED", len(bundle["features"]), m)
        row["sites"] = len(sites)
        pooled_rows.append(row)
        fam = {k: f"{v['detected']}/{v['n']}" for k, v in m["per_major"].items()}
        print(
            f"[multisite] POOLED {key:17s} ({len(sites)} sites) PR-AUC={m['pr_auc']:.4f} events={m['events_detected']}/{m['n_events']} "
            f"FP/day={m['false_alarms_per_day']:.2f} minP={m['minute_precision']:.3f} minR={m['minute_recall']:.3f} families="
            + str(fam),
            flush=True,
        )
    payload = {
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "protocol": (
            "Zero-shot prospective multi-site validation. Both models fitted only on Chengdu Phase 1 normal minutes; "
            "no target-site labels/features used for fitting, threshold selection, or calibration. Other-site device "
            "IDs mapped by role to canonical Chengdu device IDs (e.g. guangzhou-br-1 -> chengdu-br-1); feature values unchanged. "
            "Fixed operating point threshold=0.9995, alpha=5e-4, EMA span 5, cooldown 3 min."
        ),
        "test_phase": args.test_phase,
        "sites": sites,
        "models": {
            "primary": {
                "name": primary["primary_name"], "features": len(primary["features"]),
                "alpha": float(primary["alpha"]), "threshold": threshold,
                "bundle": _display_path(args.primary_bundle),
            },
            "netflow_candidate": {
                "name": candidate["primary_name"], "features": len(candidate["features"]),
                "alpha": float(candidate["alpha"]), "threshold": float(candidate["threshold"]),
                "bundle": _display_path(args.candidate_bundle),
            },
        },
        "primary": {"by_site": by_site["primary"], "pooled": pooled["primary"]},
        "netflow_candidate": {"by_site": by_site["netflow_candidate"], "pooled": pooled["netflow_candidate"]},
    }
    report_path = REPORTS_DIR / f"{args.prefix}_validation.json"
    report_path.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")
    pd.DataFrame(rows + pooled_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation.csv", index=False)
    pd.DataFrame(pooled_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation_summary.csv", index=False)
    pd.DataFrame(event_rows).to_csv(REPORTS_DIR / f"{args.prefix}_validation_events.csv", index=False)
    print(f"[multisite] wrote reports/{args.prefix}_validation.json, .csv, _summary.csv, _events.csv in {time.time() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
