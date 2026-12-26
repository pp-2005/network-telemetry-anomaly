"""Bootstrap and interval helpers for calibrated multi-site comparisons."""
from __future__ import annotations

import numpy as np


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * np.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return (float(max(0.0, center - half)), float(min(1.0, center + half)))


def paired_bootstrap_recall_deltas(
    primary_by_site: dict[str, dict],
    candidate_by_site: dict[str, dict],
    n_boot: int = 5000,
    seed: int = 42,
) -> dict:
    """Paired event-level bootstrap of candidate recall minus primary recall.

    Each input maps site -> {"events": [event outcomes]} from evaluate_scores.
    Events are paired by (site, event_id); resampling is over events with
    replacement (unstratified pooled-event bootstrap).
    """
    rows = []
    for site, block in primary_by_site.items():
        if site.startswith("_"):
            continue
        pe = {e["event_id"]: e for e in block["events"]}
        ce = {e["event_id"]: e for e in candidate_by_site[site]["events"]}
        if set(pe) != set(ce):
            raise ValueError(f"event sets differ for site {site}")
        for eid, p in pe.items():
            rows.append((site, eid, p["major"], bool(p["detected"]), bool(ce[eid]["detected"])))
    rng = np.random.default_rng(seed)
    out = {}
    groups = {"all": rows}
    for major in sorted({r[2] for r in rows}):
        groups[major] = [r for r in rows if r[2] == major]
    for label, subset in groups.items():
        y = np.array([r[3] for r in subset], dtype=float)
        x = np.array([r[4] for r in subset], dtype=float)
        diff = x - y
        point = float(diff.mean()) if len(diff) else 0.0
        if len(diff) == 0:
            out[label] = {"n": 0}
            continue
        idx = rng.integers(0, len(diff), size=(n_boot, len(diff)))
        boot = diff[idx].mean(axis=1)
        lo, hi = np.percentile(boot, [2.5, 97.5])
        out[label] = {
            "n": int(len(diff)),
            "primary_detected": int(y.sum()),
            "candidate_detected": int(x.sum()),
            "primary_recall": float(y.mean()),
            "candidate_recall": float(x.mean()),
            "delta": point,
            "bootstrap_ci95": [float(lo), float(hi)],
            "bootstrap_p_delta_le_zero": float((boot <= 0.0).mean()),
            "n_boot": int(n_boot),
            "seed": int(seed),
        }
    return out
