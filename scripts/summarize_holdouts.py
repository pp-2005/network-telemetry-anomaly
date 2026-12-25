#!/usr/bin/env python3
"""Pool the two Chengdu holdout summaries (Phase 2 + Phase 3) into one table.

Inputs are the already-generated evaluation reports; no model is refit.
Writes pooled_holdout_summary.csv and pooled_holdout_summary.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

MAJORS = ("link", "firewall", "resource", "routing")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--phase2-metrics", type=Path, default=Path("reports/metrics.json"))
    ap.add_argument("--phase3-report", type=Path, default=Path("reports/phase3_holdout.json"))
    ap.add_argument("--out", type=Path, default=Path("reports/pooled_holdout_summary"))
    args = ap.parse_args()
    phase2 = json.loads(args.phase2_metrics.read_text(encoding="utf-8"))
    phase3 = json.loads(args.phase3_report.read_text(encoding="utf-8"))
    variants2 = phase2["netflow_ablation"]["variants"]
    variants3 = phase3["ablation"]["variants"]
    rows = []
    for name in variants3:
        if name not in variants2:
            continue
        a = variants2[name]["external"]["metrics"]
        b = variants3[name]["phase3_holdout"]["metrics"]
        normal_hours = float(a["normal_hours"]) + float(b["normal_hours"])
        fp_episodes = int(a["fp_episodes"]) + int(b["fp_episodes"])
        tp = int(a["tp_minutes"]) + int(b["tp_minutes"])
        fp = int(a["fp_minutes"]) + int(b["fp_minutes"])
        positives = int(a["n_positive_minutes"]) + int(b["n_positive_minutes"])
        row = {
            "model": name,
            "n_features": int(variants3[name]["features"]),
            "phase2_events": int(a["events_detected"]),
            "phase3_events": int(b["events_detected"]),
            "events_detected": int(a["events_detected"]) + int(b["events_detected"]),
            "n_events": int(a["n_events"]) + int(b["n_events"]),
            "event_recall": round((int(a["events_detected"]) + int(b["events_detected"])) / (int(a["n_events"]) + int(b["n_events"])), 4),
            "false_alarms_per_day": round(fp_episodes / (normal_hours / 24.0), 2),
            "minute_precision": round(tp / (tp + fp), 3) if (tp + fp) else 0.0,
            "minute_recall": round(tp / positives, 3) if positives else 0.0,
        }
        for major in MAJORS:
            da = int(a["per_major"].get(major, {}).get("detected", 0))
            db = int(b["per_major"].get(major, {}).get("detected", 0))
            na = int(a["per_major"].get(major, {}).get("n", 0))
            nb = int(b["per_major"].get(major, {}).get("n", 0))
            row[f"{major}_detected"] = da + db
            row[f"{major}_n"] = na + nb
        rows.append(row)
    table = pd.DataFrame(rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out.with_suffix(".csv"), index=False)
    args.out.with_suffix(".json").write_text(
        json.dumps({"protocol": "pooled Phase 2 + Phase 3 Chengdu holdouts; FP/day weighted by normal hours; counts are simple sums over disjoint windows", "rows": rows}, indent=2),
        encoding="utf-8",
    )
    print(table[["model", "n_features", "events_detected", "n_events", "link_detected", "firewall_detected", "false_alarms_per_day", "minute_precision"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
