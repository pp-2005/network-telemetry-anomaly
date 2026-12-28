"""End-to-end reproducible pipeline: features -> detectors -> evaluation -> artifacts."""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from . import __version__
from .ablation import ablation_rows, run_netflow_ablation
from .config import ARTIFACTS_DIR, RANDOM_STATE, REPORTS_DIR, ROOT
from .detectors import IsolationForestDetector, RobustDetector
from .evaluation import evaluate_scores
from .features import NETFLOW_FEATURES, build_phase_features, feature_columns
from .labels import FaultEvent, load_events
from .supervised import SupervisedSiteDetector, time_block_oof_proba
from .triage import evaluate_triage

PRIMARY_ALPHA = 5e-4  # conservative tail rate per device-minute; never tuned on the external phase
ALPHA_GRID = (5e-4, 1e-3, 2e-3)
RULE_TOP_K = 3
IF_EMA_SPAN = 5
SUP_EMA_SPAN = 5
SUP_THRESHOLD = 0.35
POST_COOLDOWN_MIN = 3.0


def _log(message: str) -> None:
    print(f"[pipeline] {message}", flush=True)


def _native(obj):
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (pd.Timestamp, datetime)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _native(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_native(v) for v in obj]
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_native(payload), indent=2, ensure_ascii=False), encoding="utf-8")


def load_or_build_features(phase: int, site: str, rebuild: bool = False) -> pd.DataFrame:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    cache = ARTIFACTS_DIR / f"features_phase{phase}_{site}.parquet"
    if cache.exists() and not rebuild:
        cached = pd.read_parquet(cache)
        missing = [c for c in NETFLOW_FEATURES if c not in cached.columns]
        if not missing:
            _log(f"loading cached features {cache.name}")
            return cached
        _log(f"cached {cache.name} lacks {len(missing)} NetFlow columns; rebuilding")
    _log(f"building features for phase {phase} / {site}")
    t0 = time.time()
    df = build_phase_features(phase, site)
    df.to_parquet(cache, index=False)
    _log(f"built {len(df):,} device-minutes in {time.time() - t0:.1f}s")
    return df


def clean_normal_mask(df: pd.DataFrame, events: list[FaultEvent], cooldown_min: float = POST_COOLDOWN_MIN) -> pd.Series:
    ts = df["timestamp"]
    bad = pd.Series(False, index=df.index)
    for e in events:
        bad |= (ts >= e.start) & (ts <= e.end + pd.Timedelta(minutes=cooldown_min))
    return ~bad


def _plot_timeline(site: pd.DataFrame, events: list[FaultEvent], threshold: float, title: str, out_path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    out_path.parent.mkdir(parents=True, exist_ok=True)
    t = pd.to_datetime(site["timestamp"])
    y = site["site_score"].to_numpy()
    alerts = site["alert"].to_numpy()
    fig, ax = plt.subplots(figsize=(13, 3.9), dpi=150)
    ax.plot(t, y, color="#2563eb", lw=1.0, alpha=0.85, label="site anomaly percentile (max across devices)")
    ax.axhline(threshold, color="#dc2626", ls="--", lw=1.0, label=f"alert threshold = {threshold:.4f}")
    if alerts.any():
        ax.scatter(t[alerts], y[alerts], color="#dc2626", s=14, zorder=4, label="alert")
    for i, e in enumerate(events):
        ax.axvspan(e.start, e.end, color="#f59e0b", alpha=0.22, label="labelled fault window" if i == 0 else None)
    ax.set_ylim(-0.02, 1.04)
    ax.set_ylabel("percentile")
    ax.set_title(title)
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    ax.grid(alpha=0.25)
    ax.legend(loc="upper left", fontsize=7, ncol=2, frameon=True)
    fig.autofmt_xdate(rotation=20, ha="right")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def _plot_comparison(rows: list[dict], out_path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_path.parent.mkdir(parents=True, exist_ok=True)
    names = [r["label"] for r in rows]
    values = [r["pr_auc"] for r in rows]
    colors = ["#2563eb" if r["split"] == "external" else "#94a3b8" for r in rows]
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=150)
    bars = ax.barh(names, values, color=colors)
    for bar, v in zip(bars, values):
        ax.text(bar.get_width() + 0.01, bar.get_y() + bar.get_height() / 2, f"{v:.3f}", va="center", fontsize=8)
    ax.set_xlim(0, max(values) * 1.2 + 0.05)
    ax.set_xlabel("PR-AUC (higher is better)")
    ax.set_title("Detection on Chengdu: Phase 1 validation / calibration vs Phase 2 external holdout")
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def run(train_phase: int = 1, test_phase: int = 2, site: str = "chengdu", rebuild_features: bool = False) -> dict:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    started = time.time()
    train_df = load_or_build_features(train_phase, site, rebuild_features)
    test_df = load_or_build_features(test_phase, site, rebuild_features)
    all_features = feature_columns(train_df)
    features = [c for c in all_features if c not in NETFLOW_FEATURES]
    netflow_features = [c for c in all_features if c in NETFLOW_FEATURES]
    train_events = load_events(train_phase, site)
    test_events = load_events(test_phase, site)
    _log(
        f"train rows={len(train_df):,} events={len(train_events)} features={len(all_features)} "
        f"(primary={len(features)}, netflow={len(netflow_features)}); test rows={len(test_df):,} events={len(test_events)}"
    )

    normal_mask = clean_normal_mask(train_df, train_events)
    _log(f"normal training rows={int(normal_mask.sum()):,} ({normal_mask.mean():.1%})")

    # --- Unsupervised baselines, fitted on Phase 1 normal minutes only ---
    t0 = time.time()
    robust = RobustDetector(features, top_k=RULE_TOP_K).fit(train_df, normal_mask)
    _log(f"robust baseline fitted in {time.time() - t0:.1f}s")
    t0 = time.time()
    iso = IsolationForestDetector(features, ema_span=IF_EMA_SPAN, random_state=RANDOM_STATE).fit(train_df, normal_mask)
    _log(f"Isolation Forest (per-device, EMA span={IF_EMA_SPAN}) fitted in {time.time() - t0:.1f}s")

    scored = {
        "robust_z_top3": {"train": robust.score_frame(train_df), "test": robust.score_frame(test_df)},
        "isolation_forest_ema5": {"train": iso.score_frame(train_df), "test": iso.score_frame(test_df)},
    }

    benchmark: dict = {"robust_z_top3": {"train": {}, "test": {}}, "isolation_forest_ema5": {"train": {}, "test": {}}}
    for name, by_split in scored.items():
        for split, df_scored in by_split.items():
            events = train_events if split == "train" else test_events
            for alpha in ALPHA_GRID:
                res = evaluate_scores(df_scored, events, 1.0 - alpha, cooldown_min=POST_COOLDOWN_MIN)
                benchmark[name][split][f"{alpha:g}"] = {"metrics": res["metrics"], "events": res["events"]}
    
    # --- Experimental supervised detector ---
    t0 = time.time()
    supervised = SupervisedSiteDetector(ema_span=SUP_EMA_SPAN, threshold=SUP_THRESHOLD).fit(train_df, train_events, robust)
    _log(f"supervised HGB fitted in {time.time() - t0:.1f}s")
    t0 = time.time()
    oof_scores = time_block_oof_proba(train_df, train_events, robust, n_blocks=4)
    _log(f"time-block OOF predictions ready in {time.time() - t0:.1f}s")
    sup_in_scored = supervised.score_frame(train_df)
    sup_test_scored = supervised.score_frame(test_df)
    sup_eval_in = evaluate_scores(sup_in_scored, train_events, SUP_THRESHOLD, cooldown_min=POST_COOLDOWN_MIN)
    sup_eval_oof = evaluate_scores(oof_scores, train_events, SUP_THRESHOLD, cooldown_min=POST_COOLDOWN_MIN)
    sup_eval_test = evaluate_scores(sup_test_scored, test_events, SUP_THRESHOLD, cooldown_min=POST_COOLDOWN_MIN)
    supervised_experiment = {
        "note": "Experimental. In-sample scores memorise event-specific signatures; time-block OOF collapses, so this is not the primary model.",
        "settings": {"model": "HistGradientBoostingClassifier", "ema_span": SUP_EMA_SPAN, "threshold": SUP_THRESHOLD, "cv": "4 contiguous time blocks"},
        "in_sample": {"metrics": sup_eval_in["metrics"], "events": sup_eval_in["events"]},
        "oof": {"metrics": sup_eval_oof["metrics"], "events": sup_eval_oof["events"]},
        "external": {"metrics": sup_eval_test["metrics"], "events": sup_eval_test["events"]},
    }

    # --- Auxiliary fault-family triage (event-level, small sample) ---
    t0 = time.time()
    triage_result = evaluate_triage(train_df, train_events, test_df, test_events, robust)
    _log(f"triage evaluation done in {time.time() - t0:.1f}s")

    # --- NetFlow modality ablation (exploratory: primary model stays frozen) ---
    t0 = time.time()
    ablation = run_netflow_ablation(
        train_df, test_df, train_events, test_events, features,
        alpha=PRIMARY_ALPHA, cooldown_min=POST_COOLDOWN_MIN, ema_span=IF_EMA_SPAN, random_state=RANDOM_STATE,
    )
    _log(f"NetFlow ablation done in {time.time() - t0:.1f}s")

    # --- Primary operating point: Isolation Forest + EMA, conservative tail ---
    primary_name = "isolation_forest_ema5"
    primary_alpha_key = f"{PRIMARY_ALPHA:g}"
    primary_threshold = 1.0 - PRIMARY_ALPHA
    primary_train = benchmark[primary_name]["train"][primary_alpha_key]
    primary_test = benchmark[primary_name]["test"][primary_alpha_key]

    # Enrich primary external event outcomes with human-readable top deviations at first alert.
    feature_lookup = test_df.set_index(["device", "timestamp"], drop=False)
    enriched_events = []
    for outcome in primary_test["events"]:
        item = dict(outcome)
        e = next(ev for ev in test_events if ev.event_id == outcome["event_id"])
        item["duration_min"] = round(e.duration_minutes, 1)
        item["first_alert_at"] = None
        item["top_signals"] = []
        if outcome["detected"] and outcome["top_device"] and outcome["latency_min"] is not None:
            alert_ts = pd.Timestamp(outcome["start"]) + pd.Timedelta(minutes=float(outcome["latency_min"]))
            # latency is rounded to 2 decimals; locate the actual alert minute instead of reconstructing it.
            candidates = scored[primary_name]["test"]
            cand = candidates[(candidates["device"] == outcome["top_device"]) & (candidates["device_percentile"] >= primary_threshold)]
            cand = cand[(cand["timestamp"] >= e.start) & (cand["timestamp"] <= e.end)].sort_values("timestamp")
            if not cand.empty:
                alert_ts = cand.iloc[0]["timestamp"]
                item["first_alert_at"] = pd.Timestamp(alert_ts).isoformat()
                key = (outcome["top_device"], alert_ts)
                if key in feature_lookup.index:
                    row = feature_lookup.loc[key]
                    if isinstance(row, pd.DataFrame):
                        row = row.iloc[0]
                    item["top_signals"] = robust.explain(row, k=4)
        enriched_events.append(item)

    # --- Timeline for dashboard (external test phase) ---
    primary_site_test = evaluate_scores(scored[primary_name]["test"], test_events, primary_threshold, cooldown_min=POST_COOLDOWN_MIN)["site"]
    timeline = {
        "timestamps": [pd.Timestamp(t).isoformat() for t in primary_site_test["timestamp"]],
        "scores": [round(float(v), 5) for v in primary_site_test["site_score"]],
        "alerts": [bool(v) for v in primary_site_test["alert"]],
        "top_devices": [str(v) for v in primary_site_test["top_device"]],
    }

    # --- Comparison rows (thresholds fixed before external evaluation) ---
    def _row(label: str, model: str, split: str, m: dict) -> dict:
        return {
            "label": label, "model": model, "split": split,
            "pr_auc": round(float(m.get("pr_auc", 0.0)), 4),
            "roc_auc": round(float(m.get("roc_auc", 0.0)), 4),
            "event_recall": round(float(m["event_recall"]), 4),
            "events_detected": int(m["events_detected"]), "n_events": int(m["n_events"]),
            "false_alarms_per_day": round(float(m["false_alarms_per_day"]), 2),
            "minute_precision": round(float(m["minute_precision"]), 3),
            "minute_recall": round(float(m["minute_recall"]), 3),
            "latency_mean_min": None if m["latency_mean_min"] is None else round(float(m["latency_mean_min"]), 2),
            "rca_top1": None if m.get("rca_top1_accuracy_detected") is None else round(float(m["rca_top1_accuracy_detected"]), 3),
        }

    comparison = [
        _row(f"Robust z baseline · {primary_alpha_key} · Phase 1 (calibration)", "robust_z_top3", "phase1", benchmark["robust_z_top3"]["train"][primary_alpha_key]["metrics"]),
        _row(f"Robust z baseline · {primary_alpha_key} · Phase 2 external", "robust_z_top3", "external", benchmark["robust_z_top3"]["test"][primary_alpha_key]["metrics"]),
        _row(f"Isolation Forest EMA5 · {primary_alpha_key} · Phase 1 (calibration)", "isolation_forest_ema5", "phase1", primary_train["metrics"]),
        _row(f"Isolation Forest EMA5 · {primary_alpha_key} · Phase 2 external", "isolation_forest_ema5", "external", primary_test["metrics"]),
        _row(f"Supervised HGB · th=0.35 · Phase 1 OOF (experimental)", "supervised_hgb", "phase1_oof", sup_eval_oof["metrics"]),
        _row(f"Supervised HGB · th=0.35 · Phase 2 external (experimental)", "supervised_hgb", "external", sup_eval_test["metrics"]),
    ]

    generated_at = datetime.now(timezone.utc).isoformat()
    metrics_payload = {
        "version": __version__,
        "generated_at": generated_at,
        "dataset": {
            "source": "AIOps 2026 Benchmark (RyanQT7/AIOps-2026-Benchmark), Chengdu",
            "source_url": "https://github.com/RyanQT7/AIOps-2026-Benchmark",
            "train_phase": train_phase, "test_phase": test_phase, "site": site,
            "train_rows": int(len(train_df)), "test_rows": int(len(test_df)),
            "train_device_minutes": int(len(train_df)), "test_device_minutes": int(len(test_df)),
            "train_period": [str(train_df["timestamp"].min()), str(train_df["timestamp"].max())],
            "test_period": [str(test_df["timestamp"].min()), str(test_df["timestamp"].max())],
            "train_archives": int(train_df["archive"].nunique()), "test_archives": int(test_df["archive"].nunique()),
            "train_events": len(train_events), "test_events": len(test_events),
            "train_majors": {k: int(v) for k, v in pd.Series([e.major for e in train_events]).value_counts().items()},
            "test_majors": {k: int(v) for k, v in pd.Series([e.major for e in test_events]).value_counts().items()},
            "features": len(all_features), "primary_features": len(features), "netflow_features": len(netflow_features),
            "modalities": ["node_metrics", "interface_metrics", "routing_metrics", "netflow_aggregates"],
            "excluded_for_now": ["service KPIs", "raw per-flow records (aggregated to device-minute features only)"],
            "split": "strictly temporal: train/calibrate on Phase 1 (Aug 19 - Sep 2), external holdout Phase 2 (Sep 17 - Sep 24)",
        },
        "primary": {
            "name": primary_name, "alpha": PRIMARY_ALPHA, "threshold": primary_threshold,
            "description": "Per-device Isolation Forest trained on normal minutes only; trailing EMA(span=5); site score = max calibrated percentile across devices; alert when >= threshold.",
            "train": primary_train, "external": {"metrics": primary_test["metrics"], "events": enriched_events},
            "ablation_alpha_on_external": {f"{a:g}": benchmark[primary_name]["test"][f"{a:g}"]["metrics"] for a in ALPHA_GRID},
        },
        "benchmark": benchmark,
        "supervised_experiment": supervised_experiment,
        "triage": triage_result,
        "netflow_ablation": ablation,
        "comparison": comparison,
    }
    _write_json(REPORTS_DIR / "metrics.json", metrics_payload)
    _write_json(ARTIFACTS_DIR / "feature_columns.json", all_features)
    ablation_table = pd.DataFrame(ablation_rows(ablation))
    ablation_table.to_csv(REPORTS_DIR / "netflow_ablation.csv", index=False)

    # --- Dashboard payload ---
    dashboard_payload = {
        "generated_at": generated_at,
        "title": "Network Telemetry Sentinel",
        "subtitle": "AIOps 2026 Benchmark · Chengdu site · leakage-aware anomaly detection",
        "dataset": metrics_payload["dataset"],
        "primary": {
            "name": primary_name, "alpha": PRIMARY_ALPHA, "threshold": primary_threshold,
            "description": metrics_payload["primary"]["description"],
            "train_metrics": primary_train["metrics"], "external_metrics": primary_test["metrics"],
        },
        "comparison": comparison,
        "events": enriched_events,
        "timeline": timeline,
        "triage": {
            "oof_accuracy": triage_result["oof_accuracy"], "oof_macro_f1": triage_result["oof_macro_f1"],
            "test_accuracy": triage_result["test_accuracy"], "test_macro_f1": triage_result["test_macro_f1"],
            "labels": triage_result["labels"], "predictions_test": triage_result["predictions_test"],
            "confusion_matrix_test": triage_result["confusion_matrix_test"],
            "method": triage_result["method"],
        },
        "supervised_experiment": {
            "oof_pr_auc": sup_eval_oof["metrics"].get("pr_auc"),
            "external_pr_auc": sup_eval_test["metrics"].get("pr_auc"),
            "in_sample_pr_auc": sup_eval_in["metrics"].get("pr_auc"),
            "in_sample_event_recall": sup_eval_in["metrics"]["event_recall"],
            "oof_event_recall": sup_eval_oof["metrics"]["event_recall"],
            "external_event_recall": sup_eval_test["metrics"]["event_recall"],
            "note": supervised_experiment["note"],
        },
        "caveats": [
            "Two Chengdu holdouts (14 and 43 incidents) plus zero-shot and locally calibrated validation on four additional sites (Guangzhou, Nanjing, Shenyang, Xian; 60 incidents, 362,860 device-minutes); the fifth-site Wuhan stress test fails (near-always-alert zero-shot; only 2/20 after local calibration). Fresh-site pre-registered Beida passed the affine+localcal rule for the candidate (7/17 vs 3/17; PR 0.4396 vs 0.1708; FP 2.38 vs 2.53/day), but Shanghai did not (11/23 vs 6/23; PR 0.4038 vs 0.2740; FP 2.08 vs 0.60/day, +1.48 above the allowed +1.0). Fresh-site evidence is mixed, no untouched benchmark site remains, and nothing is promoted. Budgeting alert-minutes/day from Phase 1 normal does not guarantee the Phase 2 budget (5/day target: candidate affine 52/120 events but 6.06 actual alert-min/day; Shanghai affine 13.55). Rolling recent-normal online calibration also failed (candidate PR 0.3097 static → 0.22-0.24, FP-min 3.65 → 10-13/day); naive mean-neighbour topology features lowered events 35 → 31/120 and PR 0.2859 → 0.2467. Contamination-robust calibration and stronger link/service/routing features are open.",
            "Under per-site normal-only percentile calibration (Phase 1 reference, forests frozen) the 86-feature NetFlow candidate reaches 24/60 events, firewall 6/15, PR-AUC 0.4165 and 2.53 FP/day vs frozen primary 22/60, 5/15, 0.3868 and 2.65; link is 0/13 for both and label-free calibration over-corrects (13/60 recall). Candidate is preferred v0.3 candidate, not auto-promoted; deployed primary remains the frozen 54-feature bundle. See docs/LOCAL_CALIBRATION.md.",
            "Service KPI telemetry is still omitted; link/firewall faults remain underrepresented in host metrics.",
            "Fault-family triage uses only 34 training events and is exploratory, not production-ready.",
            "Upstream benchmark repository has no explicit LICENSE/CITATION file; do not redistribute raw data.",
        ],
    }
    _write_json(ARTIFACTS_DIR / "dashboard_data.json", dashboard_payload)

    # --- CSV reports ---
    def _csv_value(v):
        if isinstance(v, list):
            return json.dumps(v, ensure_ascii=False) if v and isinstance(v[0], dict) else ",".join(map(str, v))
        return v

    pd.DataFrame([{k: _csv_value(v) for k, v in e.items()} for e in enriched_events]).to_csv(
        REPORTS_DIR / "events_external.csv", index=False
    )
    pd.DataFrame(comparison).to_csv(REPORTS_DIR / "model_comparison.csv", index=False)
    triage_df = pd.DataFrame(triage_result["predictions_test"])
    triage_df.to_csv(REPORTS_DIR / "triage_predictions_external.csv", index=False)

    # --- Persist model bundle used by API/dashboard ---
    bundle = {
        "version": __version__, "created_at": generated_at, "site": site, "features": features,
        "primary_name": primary_name, "alpha": PRIMARY_ALPHA, "threshold": primary_threshold,
        "robust": robust, "detector": iso, "supervised": supervised,
        "train_phase": train_phase, "train_rows": int(len(train_df)),
    }
    joblib.dump(bundle, ARTIFACTS_DIR / "model.joblib", compress=3)
    # Keep scored tables for reproducibility / plotting.
    scored[primary_name]["test"].to_parquet(ARTIFACTS_DIR / "scored_primary_external.parquet", index=False)
    scored[primary_name]["train"].to_parquet(ARTIFACTS_DIR / "scored_primary_train.parquet", index=False)
    oof_scores.to_parquet(ARTIFACTS_DIR / "scored_supervised_oof.parquet", index=False)

    # --- Figures ---
    try:
        _plot_timeline(primary_site_test, test_events, primary_threshold, "Isolation Forest + EMA5 — external Phase 2 (Chengdu)", REPORTS_DIR / "figures" / "timeline_external.png")
        _plot_timeline(
            evaluate_scores(scored[primary_name]["train"], train_events, primary_threshold, cooldown_min=POST_COOLDOWN_MIN)["site"],
            train_events, primary_threshold, "Isolation Forest + EMA5 — Phase 1 (fit/calibration, optimistic for normal)", REPORTS_DIR / "figures" / "timeline_train.png",
        )
        _plot_comparison(comparison, REPORTS_DIR / "figures" / "model_comparison.png")
    except Exception as exc:  # pragma: no cover - plotting must not hide metrics
        _log(f"figure generation skipped: {type(exc).__name__}: {exc}")

    _log(f"done in {time.time() - started:.1f}s")
    _log(f"PRIMARY external: PR-AUC={primary_test['metrics'].get('pr_auc', 0):.3f} events={primary_test['metrics']['events_detected']}/{primary_test['metrics']['n_events']} FP/day={primary_test['metrics']['false_alarms_per_day']:.2f}")
    return metrics_payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train-phase", type=int, default=1)
    ap.add_argument("--test-phase", type=int, default=2)
    ap.add_argument("--site", default="chengdu")
    ap.add_argument("--rebuild-features", action="store_true")
    args = ap.parse_args(argv)
    run(train_phase=args.train_phase, test_phase=args.test_phase, site=args.site, rebuild_features=args.rebuild_features)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
