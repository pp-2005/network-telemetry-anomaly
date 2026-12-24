"""Operational evaluation for minute-level alerts and incident-level coverage.

We deliberately report more than accuracy: PR-AUC, event recall, detection
latency, false-alarm episodes per hour, and per-category recall. A short
cooldown after a labelled incident ends is ignored for false-alarm counting
(persistence/recovery tail), but never counted as a true positive.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from .labels import FaultEvent


@dataclass
class EventOutcome:
    event_id: str
    start: pd.Timestamp
    end: pd.Timestamp
    root_cause: str
    major: str
    subcategory: str
    detected: bool
    latency_min: float | None
    alert_devices: list[str] = field(default_factory=list)
    top_device: str | None = None
    rca_top1: bool = False
    rca_top3: bool = False
    root_device_alerted: bool = False

    def as_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "root_cause": self.root_cause,
            "major": self.major,
            "subcategory": self.subcategory,
            "detected": self.detected,
            "latency_min": self.latency_min,
            "alert_devices": self.alert_devices,
            "top_device": self.top_device,
            "rca_top1": self.rca_top1,
            "rca_top3": self.rca_top3,
            "root_device_alerted": self.root_device_alerted,
        }


def _site_alerts(scored: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Collapse device percentiles into a site-minute score and alert flag."""
    idx = scored.groupby("timestamp", observed=True)["device_percentile"].idxmax()
    top = scored.loc[idx, ["timestamp", "device", "device_percentile"]].rename(columns={"device": "top_device"})
    top = top.sort_values("timestamp").reset_index(drop=True)
    top["site_score"] = top["device_percentile"]
    top["alert"] = top["site_score"] >= threshold
    # Device-level alerts are any device above the same percentile threshold.
    flagged = scored.loc[scored["device_percentile"] >= threshold, ["timestamp", "device"]]
    by_timestamp = flagged.groupby("timestamp")["device"].apply(list).to_dict()
    top["alert_devices"] = [by_timestamp.get(t, []) for t in top["timestamp"]]
    return top


def _alert_episodes(df: pd.DataFrame, gap_min: int = 2) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    times = df.loc[df["alert"], "timestamp"].sort_values().reset_index(drop=True)
    if len(times) == 0:
        return []
    episodes: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    start = prev = times.iloc[0]
    for t in times.iloc[1:]:
        if (t - prev) <= pd.Timedelta(minutes=gap_min):
            prev = t
        else:
            episodes.append((start, prev))
            start = prev = t
    episodes.append((start, prev))
    return episodes


def evaluate_scores(
    scored: pd.DataFrame,
    events: Iterable[FaultEvent],
    threshold: float,
    cooldown_min: float = 3.0,
    episode_gap_min: int = 2,
) -> dict:
    """Evaluate device percentile scores against labelled events for one phase."""
    events = list(events)
    site = _site_alerts(scored, threshold)
    ts = site["timestamp"]
    positive = pd.Series(False, index=site.index)
    ignored = pd.Series(False, index=site.index)
    for e in events:
        active = (ts >= e.start) & (ts <= e.end)
        positive |= active
        cooldown = (ts > e.end) & (ts <= e.end + pd.Timedelta(minutes=cooldown_min))
        ignored |= cooldown & ~active
    valid = ~ignored
    y = positive.to_numpy()
    alerts = site["alert"].to_numpy()

    metrics: dict = {}
    metrics["n_minutes"] = int(len(site))
    metrics["n_positive_minutes"] = int(y.sum())
    if y.any() and (~y & valid.to_numpy()).any():
        metrics["pr_auc"] = float(average_precision_score(y[valid.to_numpy()], site["site_score"].to_numpy()[valid.to_numpy()]))
        metrics["roc_auc"] = float(roc_auc_score(y[valid.to_numpy()], site["site_score"].to_numpy()[valid.to_numpy()]))
        metrics["positive_rate"] = float(y[valid.to_numpy()].mean())
    tp = int((alerts & y).sum())
    fp = int((alerts & ~y & valid.to_numpy()).sum())
    metrics["alert_minutes"] = int(alerts.sum())
    metrics["tp_minutes"] = tp
    metrics["fp_minutes"] = fp
    metrics["minute_precision"] = float(tp / (tp + fp)) if (tp + fp) else 0.0
    metrics["minute_recall"] = float(tp / y.sum()) if y.sum() else 0.0

    # Episode-level false alarms and observation time outside incidents (minutes).
    episodes = _alert_episodes(site, gap_min=episode_gap_min)
    fp_episodes = 0
    for es, ee in episodes:
        overlap = ((es <= ts) & (ts <= ee) & positive).any()
        if not overlap:
            fp_episodes += 1
    normal_minutes = int(((~positive) & valid).sum())
    metrics["normal_hours"] = normal_minutes / 60.0
    metrics["fp_episodes"] = int(fp_episodes)
    metrics["false_alarms_per_hour"] = float(fp_episodes / (normal_minutes / 60.0)) if normal_minutes else 0.0
    metrics["false_alarms_per_day"] = metrics["false_alarms_per_hour"] * 24.0
    metrics["threshold"] = float(threshold)

    outcomes: list[EventOutcome] = []
    in_span = [e for e in events if e.end >= ts.min() and e.start <= ts.max()]
    for e in in_span:
        in_window = (ts >= e.start) & (ts <= e.end)
        win = site.loc[in_window]
        hit = win[win["alert"]]
        detected = len(hit) > 0
        latency = None
        top_device = None
        rca1 = rca3 = root_alerted = False
        alert_devices: list[str] = []
        if detected:
            first = hit.iloc[0]
            latency = round((first["timestamp"] - e.start).total_seconds() / 60.0, 2)
            top_device = str(first["top_device"])
            alert_devices = sorted({d for ds in hit["alert_devices"] for d in ds})
            rca1 = top_device == e.root_cause
            # Rank the first alert minute's devices by percentile for top-3.
            at_time = scored[scored["timestamp"] == first["timestamp"]].sort_values("device_percentile", ascending=False)
            rank = list(at_time["device"]).index(e.root_cause) + 1 if e.root_cause in set(at_time["device"]) else 999
            rca3 = rank <= 3
            root_alerted = e.root_cause in set(at_time.loc[at_time["device_percentile"] >= threshold, "device"])
        outcomes.append(
            EventOutcome(
                event_id=e.event_id, start=e.start, end=e.end, root_cause=e.root_cause, major=e.major,
                subcategory=e.subcategory, detected=detected, latency_min=latency, alert_devices=alert_devices,
                top_device=top_device, rca_top1=rca1, rca_top3=rca3, root_device_alerted=root_alerted,
            )
        )
    n_events = len(outcomes)
    detected = [o for o in outcomes if o.detected]
    metrics["n_events"] = n_events
    metrics["events_detected"] = len(detected)
    metrics["event_recall"] = float(len(detected) / n_events) if n_events else 0.0
    latencies = [o.latency_min for o in detected if o.latency_min is not None]
    metrics["latency_mean_min"] = float(np.mean(latencies)) if latencies else None
    metrics["latency_median_min"] = float(np.median(latencies)) if latencies else None
    metrics["rca_top1_accuracy_detected"] = float(sum(o.rca_top1 for o in detected) / len(detected)) if detected else None
    metrics["rca_top3_accuracy_detected"] = float(sum(o.rca_top3 for o in detected) / len(detected)) if detected else None
    metrics["root_device_alert_rate"] = float(sum(o.root_device_alerted for o in outcomes) / n_events) if n_events else 0.0
    per_major: dict[str, dict] = {}
    for major in sorted({o.major for o in outcomes}):
        subset = [o for o in outcomes if o.major == major]
        per_major[major] = {"n": len(subset), "detected": sum(o.detected for o in subset), "recall": sum(o.detected for o in subset) / len(subset)}
    metrics["per_major"] = per_major
    return {"metrics": metrics, "events": [o.as_dict() for o in outcomes], "site": site}
