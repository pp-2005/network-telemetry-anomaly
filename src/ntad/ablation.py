"""Leakage-safe ablation of NetFlow aggregate features.

Every variant uses the same detector, EMA smoothing, calibration split and
decision threshold (alpha = 5e-4), so differences are attributable to the
feature block rather than to tuning on the external phase. Baselines are fitted
only on Phase 1 normal minutes; Phase 2 is scored unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .detectors import IsolationForestDetector
from .evaluation import evaluate_scores
from .features import (
    NETFLOW_DURATION_FEATURES,
    NETFLOW_DURATION_SHARE_FEATURES,
    NETFLOW_FEATURES,
    NETFLOW_MIX_FEATURES,
    NETFLOW_VOLUME_FEATURES,
)
from .labels import FaultEvent


@dataclass(frozen=True)
class AblationVariant:
    name: str
    features: list[str]
    routers_only: bool = False


def netflow_variants(base_features: list[str]) -> list[AblationVariant]:
    """Curated NetFlow feature blocks compared against the 54-feature baseline."""
    base = list(base_features)
    return [
        AblationVariant("baseline", base),
        AblationVariant("+netflow_volume", base + NETFLOW_VOLUME_FEATURES),
        AblationVariant("+netflow_mix", base + NETFLOW_MIX_FEATURES),
        AblationVariant("+netflow_duration_shares", base + NETFLOW_DURATION_SHARE_FEATURES),
        AblationVariant("+netflow_duration", base + NETFLOW_DURATION_FEATURES),
        AblationVariant("+netflow_volume_mix", base + NETFLOW_VOLUME_FEATURES + NETFLOW_MIX_FEATURES),
        AblationVariant("+all_netflow", base + NETFLOW_FEATURES),
        AblationVariant("netflow_only", list(NETFLOW_FEATURES), routers_only=True),
    ]


def _clean_normal_mask(df: pd.DataFrame, events: list[FaultEvent], cooldown_min: float) -> pd.Series:
    mask = pd.Series(True, index=df.index)
    for e in events:
        mask &= ~((df["timestamp"] >= e.start) & (df["timestamp"] <= e.end + pd.Timedelta(minutes=cooldown_min)))
    return mask


def run_netflow_ablation(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    train_events: list[FaultEvent],
    test_events: list[FaultEvent],
    base_features: list[str],
    alpha: float = 5e-4,
    cooldown_min: float = 3.0,
    ema_span: int = 5,
    random_state: int = 42,
    test_label: str = "external",
) -> dict:
    """Fit one Isolation Forest per variant and return Phase 1 + external metrics."""
    missing = [c for c in NETFLOW_FEATURES if c not in train_df.columns or c not in test_df.columns]
    if missing:
        raise RuntimeError(f"NetFlow feature columns missing from cached features: {missing[:3]}...; rerun with --rebuild-features")
    threshold = 1.0 - alpha
    train_mask = _clean_normal_mask(train_df, train_events, cooldown_min)
    router_train = train_df["node_type"].isin(["br", "cr"])
    train_r = train_df.loc[router_train].reset_index(drop=True)
    train_rmask = train_mask.loc[router_train].reset_index(drop=True)
    test_r = test_df.loc[test_df["node_type"].isin(["br", "cr"])].reset_index(drop=True)
    results: dict[str, dict] = {}
    for variant in netflow_variants(base_features):
        tr = train_r if variant.routers_only else train_df
        mask = train_rmask if variant.routers_only else train_mask
        te = test_r if variant.routers_only else test_df
        t0 = pd.Timestamp.now()
        detector = IsolationForestDetector(variant.features, ema_span=ema_span, random_state=random_state).fit(tr, mask)
        train_scored = detector.score_frame(tr)
        test_scored = detector.score_frame(te)
        phase1 = evaluate_scores(train_scored, train_events, threshold, cooldown_min=cooldown_min)
        holdout = evaluate_scores(test_scored, test_events, threshold, cooldown_min=cooldown_min)
        elapsed = (pd.Timestamp.now() - t0).total_seconds()
        results[variant.name] = {
            "features": len(variant.features),
            "routers_only": variant.routers_only,
            "fit_seconds": round(float(elapsed), 1),
            "phase1": {"metrics": phase1["metrics"], "events": phase1["events"]},
            test_label: {"metrics": holdout["metrics"], "events": holdout["events"]},
        }
        m1 = phase1["metrics"]
        m2 = holdout["metrics"]
        fam = {k: f"{v['detected']}/{v['n']}" for k, v in m2["per_major"].items()}
        print(
            f"[ablation] {variant.name:24s} n={len(variant.features):2d} | "
            f"Phase1 PR={m1['pr_auc']:.4f} events={m1['events_detected']}/{m1['n_events']} FP/day={m1['false_alarms_per_day']:.2f} | "
            f"{test_label} PR={m2['pr_auc']:.4f} events={m2['events_detected']}/{m2['n_events']} FP/day={m2['false_alarms_per_day']:.2f} "
            f"family={fam}",
            flush=True,
        )
    return {
        "protocol": f"same per-device Isolation Forest (200 trees, max_samples=4096, random_state=42), EMA span 5, alpha 5e-4; fitted on Phase 1 normal minutes only; {test_label} holdout scored unchanged",
        "threshold": threshold,
        "alpha": alpha,
        "variants": results,
    }


def ablation_rows(ablation: dict, test_label: str = "external") -> list[dict]:
    """Flatten ablation metrics into CSV-friendly rows (one per model/split)."""
    rows: list[dict] = []
    for name, item in ablation["variants"].items():
        for split, key in (("phase1", "phase1"), (test_label, test_label)):
            m = item[key]["metrics"]
            rows.append(
                {
                    "model": name,
                    "split": split,
                    "n_features": item["features"],
                    "routers_only": item["routers_only"],
                    "pr_auc": round(float(m["pr_auc"]), 4),
                    "roc_auc": round(float(m["roc_auc"]), 4),
                    "events_detected": int(m["events_detected"]),
                    "n_events": int(m["n_events"]),
                    "event_recall": round(float(m["event_recall"]), 4),
                    "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
                    "minute_precision": round(float(m["minute_precision"]), 3),
                    "minute_recall": round(float(m["minute_recall"]), 3),
                    "latency_mean_min": None if m["latency_mean_min"] is None else round(float(m["latency_mean_min"]), 2),
                    **{
                        f"{major}_detected": int(m["per_major"].get(major, {}).get("detected", 0))
                        for major in ("link", "firewall", "resource", "routing")
                    },
                    **{
                        f"{major}_n": int(m["per_major"].get(major, {}).get("n", 0))
                        for major in ("link", "firewall", "resource", "routing")
                    },
                }
            )
    return rows
