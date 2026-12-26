#!/usr/bin/env python3
"""Fit the frozen full-NetFlow candidate (86 features) on Chengdu Phase 1 normal minutes only."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

import joblib
import pandas as pd

from ntad import __version__
from ntad.config import ARTIFACTS_DIR, RANDOM_STATE, REPORTS_DIR
from ntad.detectors import IsolationForestDetector
from ntad.features import NETFLOW_DURATION_FEATURES, NETFLOW_MIX_FEATURES, NETFLOW_VOLUME_FEATURES, feature_columns
from ntad.labels import load_events
from ntad.pipeline import IF_EMA_SPAN, POST_COOLDOWN_MIN, PRIMARY_ALPHA, clean_normal_mask, load_or_build_features


def main() -> int:
    train_phase, site = 1, "chengdu"
    primary = joblib.load(ARTIFACTS_DIR / "model.joblib")
    base_features = list(primary["features"])
    train_df = load_or_build_features(train_phase, site)
    all_features = feature_columns(train_df)
    netflow_features = [c for c in all_features if c.startswith("nf_")]
    expected_nf = [*NETFLOW_VOLUME_FEATURES, *NETFLOW_MIX_FEATURES, *NETFLOW_DURATION_FEATURES]
    if netflow_features != expected_nf:
        raise SystemExit("NetFlow feature list mismatch; rebuild feature cache first")
    candidate_features = [*base_features, *netflow_features]
    events = load_events(train_phase, site)
    normal_mask = clean_normal_mask(train_df, events, cooldown_min=POST_COOLDOWN_MIN)
    print(f"[candidate] train rows={len(train_df):,} normal={int(normal_mask.sum()):,} features={len(candidate_features)}", flush=True)
    detector = IsolationForestDetector(candidate_features, ema_span=IF_EMA_SPAN, random_state=RANDOM_STATE).fit(train_df, normal_mask)
    created = datetime.now(timezone.utc).isoformat()
    bundle = {
        "version": __version__, "created_at": created, "site": site, "train_phase": train_phase,
        "primary_name": "isolation_forest_ema5_netflow32", "alpha": PRIMARY_ALPHA, "threshold": 1.0 - PRIMARY_ALPHA,
        "features": candidate_features, "detector": detector, "train_rows": int(len(train_df)),
        "normal_rows": int(normal_mask.sum()),
    }
    out_bundle = ARTIFACTS_DIR / "model_netflow_candidate.joblib"
    joblib.dump(bundle, out_bundle, compress=3)
    metadata = {
        "version": __version__, "created_at": created, "site": site, "train_phase": train_phase,
        "train_rows": int(len(train_df)), "normal_rows": int(normal_mask.sum()),
        "alpha": PRIMARY_ALPHA, "threshold": 1.0 - PRIMARY_ALPHA, "ema_span": IF_EMA_SPAN,
        "n_features": len(candidate_features), "primary_features": len(base_features),
        "netflow_features": len(netflow_features), "features": candidate_features,
        "artifact": "artifacts/model_netflow_candidate.joblib",
        "training": "same per-device Isolation Forest config as v0.1, fitted only on Chengdu Phase 1 normal minutes; no tuning on Phase 2/3 or other sites",
    }
    (REPORTS_DIR / "netflow_candidate_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"[candidate] saved {out_bundle}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
