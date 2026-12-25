#!/usr/bin/env python3
"""Validate the frozen primary model and NetFlow ablation on an unseen phase.

The primary model is loaded from artifacts/model.joblib; no threshold or model
parameter is tuned on the validation phase. The same curated NetFlow variants
from v0.2 are re-fitted on Phase 1 normal minutes only and scored on the new
holdout phase.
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
from ntad.ablation import ablation_rows, run_netflow_ablation
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR, RANDOM_STATE
from ntad.evaluation import evaluate_scores
from ntad.features import NETFLOW_FEATURES, feature_columns
from ntad.labels import load_events
from ntad.pipeline import IF_EMA_SPAN, POST_COOLDOWN_MIN, load_or_build_features


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train-phase", type=int, default=1)
    ap.add_argument("--test-phase", type=int, required=True)
    ap.add_argument("--site", default="chengdu")
    ap.add_argument("--bundle", type=Path, default=ARTIFACTS_DIR / "model.joblib")
    ap.add_argument("--prefix", default="", help="report filename prefix (default: phase<N>_holdout)")
    ap.add_argument("--rebuild-features", action="store_true")
    ap.add_argument("--skip-ablation", action="store_true", help="only score the frozen primary model")
    args = ap.parse_args()

    t0 = time.time()
    bundle = joblib.load(args.bundle)
    if int(bundle["train_phase"]) != args.train_phase:
        raise SystemExit(f"bundle was trained on phase {bundle['train_phase']}, not {args.train_phase}")
    base_features = list(bundle["features"])
    if any(c.startswith("nf_") for c in base_features):
        raise SystemExit("primary bundle unexpectedly contains NetFlow features")
    train_df = load_or_build_features(args.train_phase, args.site, args.rebuild_features)
    test_df = load_or_build_features(args.test_phase, args.site, args.rebuild_features)
    train_events = load_events(args.train_phase, args.site)
    test_events = load_events(args.test_phase, args.site)
    all_features = feature_columns(train_df)
    nf_present = [c for c in NETFLOW_FEATURES if c in train_df.columns and c in test_df.columns]
    print(f"[validate] train rows={len(train_df):,} events={len(train_events)}; holdout rows={len(test_df):,} events={len(test_events)}; primary_features={len(base_features)} nf_features={len(nf_present)}", flush=True)

    threshold = float(bundle["threshold"])
    alpha = float(bundle["alpha"])
    primary_scored = bundle["detector"].score_frame(test_df)
    primary_res = evaluate_scores(primary_scored, test_events, threshold, cooldown_min=POST_COOLDOWN_MIN)
    pm = primary_res["metrics"]
    print(f"[validate] FROZEN PRIMARY holdout PR-AUC={pm['pr_auc']:.4f} events={pm['events_detected']}/{pm['n_events']} FP/day={pm['false_alarms_per_day']:.2f} families={pm['per_major']}", flush=True)

    test_label = f"phase{args.test_phase}_holdout"
    prefix = args.prefix or test_label
    payload = {
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "source": "AIOps 2026 Benchmark (RyanQT7/AIOps-2026-Benchmark)",
            "site": args.site, "train_phase": args.train_phase, "test_phase": args.test_phase,
            "train_rows": int(len(train_df)), "test_rows": int(len(test_df)),
            "train_period": [str(train_df["timestamp"].min()), str(train_df["timestamp"].max())],
            "test_period": [str(test_df["timestamp"].min()), str(test_df["timestamp"].max())],
            "train_archives": int(train_df["archive"].nunique()), "test_archives": int(test_df["archive"].nunique()),
            "train_events": len(train_events), "test_events": len(test_events),
            "train_majors": {k: int(v) for k, v in pd.Series([e.major for e in train_events]).value_counts().items()},
            "test_majors": {k: int(v) for k, v in pd.Series([e.major for e in test_events]).value_counts().items()},
            "features": len(all_features), "primary_features": len(base_features), "netflow_features": len(nf_present),
        },
        "protocol": "Frozen primary bundle from artifacts/model.joblib, fitted on Phase 1 normal minutes only. Holdout threshold alpha=5e-4 / 0.9995 was fixed in v0.1/v0.2; new phase was never used for fitting, feature or threshold selection. NetFlow ablation re-fits the same curated variants from v0.2 on Phase 1 normal minutes only.",
        "primary": {
            "name": bundle["primary_name"], "version": bundle["version"], "alpha": alpha, "threshold": threshold,
            "metrics": primary_res["metrics"], "events": primary_res["events"],
        },
        "ablation": None,
    }
    if not args.skip_ablation:
        ablation = run_netflow_ablation(
            train_df, test_df, train_events, test_events, base_features,
            alpha=alpha, cooldown_min=POST_COOLDOWN_MIN, ema_span=IF_EMA_SPAN,
            random_state=RANDOM_STATE, test_label=test_label,
        )
        baseline = ablation["variants"]["baseline"][test_label]["metrics"]
        mismatch = {}
        for key in ("pr_auc", "events_detected", "false_alarms_per_day"):
            if abs(float(baseline[key]) - float(pm[key])) > 1e-9:
                mismatch[key] = [float(baseline[key]), float(pm[key])]
        if mismatch:
            raise SystemExit(f"frozen primary and refit baseline disagree: {mismatch}")
        payload["ablation"] = ablation
        table = pd.DataFrame(ablation_rows(ablation, test_label=test_label))
        table.to_csv(REPORTS_DIR / f"{prefix}_ablation.csv", index=False)
    _write_json(REPORTS_DIR / f"{prefix}.json", payload)
    print(f"[validate] wrote reports/{prefix}.json (elapsed {time.time() - t0:.1f}s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
