"""Helpers for zero-shot cross-site holdout validation.

The frozen models are keyed by Chengdu device names. For another site with the
same nine-device role layout, devices and ground-truth root causes are mapped
by role to the canonical Chengdu names before scoring; feature values are not
otherwise transformed.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from .labels import FaultEvent


def canonicalize_devices(df: pd.DataFrame, site: str, reference_site: str = "chengdu") -> pd.DataFrame:
    """Map site-prefixed device names to the canonical training-site names."""
    prefix = f"{site}-"
    devices = df["device"].astype(str)
    if not devices.str.startswith(prefix).all():
        bad = sorted(set(devices[~devices.str.startswith(prefix)]))
        raise ValueError(f"unexpected device names for site {site}: {bad}")
    out = df.copy()
    out["device"] = reference_site + devices.str.slice(len(site))
    return out


def canonicalize_events(events: Iterable[FaultEvent], site: str, reference_site: str = "chengdu") -> list[FaultEvent]:
    """Map site-prefixed root-cause device IDs to canonical names (keep event IDs/times)."""
    prefix = f"{site}-"
    out: list[FaultEvent] = []
    for e in events:
        if not e.root_cause.startswith(prefix):
            raise ValueError(f"event {e.event_id} root cause {e.root_cause!r} does not start with {prefix!r}")
        out.append(replace(e, root_cause=reference_site + e.root_cause[len(site):], site=reference_site))
    return out


def pooled_evaluation_metrics(
    results_by_site: dict[str, dict],
    events_by_site: dict[str, list[FaultEvent]],
    cooldown_min: float = 3.0,
) -> dict:
    """Pool multiple site evaluations into one summary without pooling timestamps.

    PR-AUC / ROC-AUC are computed over stacked per-site-minute rows; event,
    false-alarm and latency stats are sums over sites with FP/day weighted by
    normal hours (the same definitions as evaluation.evaluate_scores).
    """
    y_parts: list[np.ndarray] = []
    score_parts: list[np.ndarray] = []
    outcomes: list[dict] = []
    tp = fp = positive_minutes = alert_minutes = fp_episodes = normal_minutes = 0
    total_minutes = 0
    for site, res in results_by_site.items():
        site_df = res["site"]
        events = list(events_by_site[site])
        ts = site_df["timestamp"]
        positive = pd.Series(False, index=site_df.index)
        ignored = pd.Series(False, index=site_df.index)
        for e in events:
            active = (ts >= e.start) & (ts <= e.end)
            positive |= active
            ignored |= (ts > e.end) & (ts <= e.end + pd.Timedelta(minutes=cooldown_min)) & ~active
        valid = (~ignored).to_numpy()
        total_minutes += len(site_df)
        scores = site_df["site_score"].to_numpy()
        y_parts.append(positive.to_numpy()[valid])
        score_parts.append(scores[valid])
        for o in res["events"]:
            outcomes.append({**o, "site": site})
        m = res["metrics"]
        tp += int(m["tp_minutes"])
        fp += int(m["fp_minutes"])
        positive_minutes += int(m["n_positive_minutes"])
        alert_minutes += int(m["alert_minutes"])
        fp_episodes += int(m["fp_episodes"])
        normal_minutes += int(round(float(m["normal_hours"]) * 60.0))
    y_all = np.concatenate(y_parts) if y_parts else np.array([], dtype=bool)
    scores_all = np.concatenate(score_parts) if score_parts else np.array([], dtype=float)
    detected = [o for o in outcomes if o["detected"]]
    latencies = [float(o["latency_min"]) for o in detected if o["latency_min"] is not None]
    per_major: dict[str, dict] = {}
    for major in sorted({o["major"] for o in outcomes}):
        subset = [o for o in outcomes if o["major"] == major]
        hit = sum(bool(o["detected"]) for o in subset)
        per_major[major] = {"n": len(subset), "detected": hit, "recall": hit / len(subset)}
    normal_hours = normal_minutes / 60.0
    out = {
        "n_minutes": int(total_minutes),
        "n_valid_minutes": int(len(y_all)),
        "n_positive_minutes": int(y_all.sum()),
        "pr_auc": float(average_precision_score(y_all, scores_all)) if y_all.any() else None,
        "roc_auc": float(roc_auc_score(y_all, scores_all)) if y_all.any() and (~y_all).any() else None,
        "positive_rate": float(y_all.mean()) if len(y_all) else 0.0,
        "alert_minutes": int(alert_minutes),
        "tp_minutes": int(tp),
        "fp_minutes": int(fp),
        "minute_precision": float(tp / (tp + fp)) if (tp + fp) else 0.0,
        "minute_recall": float(tp / positive_minutes) if positive_minutes else 0.0,
        "normal_hours": float(normal_hours),
        "fp_episodes": int(fp_episodes),
        "false_alarms_per_hour": float(fp_episodes / normal_hours) if normal_hours else 0.0,
        "false_alarms_per_day": float(fp_episodes / normal_hours * 24.0) if normal_hours else 0.0,
        "n_events": len(outcomes),
        "events_detected": len(detected),
        "event_recall": float(len(detected) / len(outcomes)) if outcomes else 0.0,
        "latency_mean_min": float(np.mean(latencies)) if latencies else None,
        "latency_median_min": float(np.median(latencies)) if latencies else None,
        "rca_top1_accuracy_detected": float(sum(bool(o["rca_top1"]) for o in detected) / len(detected)) if detected else None,
        "rca_top3_accuracy_detected": float(sum(bool(o["rca_top3"]) for o in detected) / len(detected)) if detected else None,
        "root_device_alert_rate": float(sum(bool(o["root_device_alerted"]) for o in outcomes) / len(outcomes)) if outcomes else 0.0,
        "per_major": per_major,
    }
    return out
