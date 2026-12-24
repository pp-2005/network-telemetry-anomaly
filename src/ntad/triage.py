"""Experimental fault-family triage from event-window telemetry deviations.

This is a small-sample, event-level auxiliary task. It is deliberately reported
separately from the primary detector because 34 training events are too few for
a production classifier. Labels are only the five coarse families present in
the selected training phase.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score

from .config import RANDOM_STATE
from .detectors import RobustDetector, robust_z_scores
from .labels import FaultEvent


def event_deviation_matrix(df: pd.DataFrame, events: list[FaultEvent], robust: RobustDetector) -> pd.DataFrame:
    """Per-event maximum |robust z| for every telemetry signal during the window."""
    cols = robust.features
    z = np.abs(robust_z_scores(df, cols, robust.centers_, robust.scales_))
    zdf = pd.DataFrame(z, columns=cols)
    zdf["timestamp"] = df["timestamp"].to_numpy()
    rows = []
    for e in events:
        window = zdf[(zdf["timestamp"] >= e.start) & (zdf["timestamp"] <= e.end)]
        if window.empty:
            nearest = (zdf["timestamp"] - e.start).abs().nsmallest(9).index
            window = zdf.loc[nearest]
        rows.append(window[cols].max(axis=0).to_numpy())
    return pd.DataFrame(rows, columns=cols)


def _new_classifier() -> ExtraTreesClassifier:
    return ExtraTreesClassifier(
        n_estimators=400,
        max_depth=6,
        min_samples_leaf=1,
        class_weight="balanced",
        random_state=RANDOM_STATE,
        n_jobs=1,
    )


def evaluate_triage(
    train_df: pd.DataFrame, train_events: list[FaultEvent],
    test_df: pd.DataFrame, test_events: list[FaultEvent],
    robust: RobustDetector,
) -> dict:
    """Leave-one-event-out CV on train phase and holdout evaluation on test phase."""
    x_train = event_deviation_matrix(train_df, train_events, robust)
    y_train = np.array([e.major for e in train_events])
    x_test = event_deviation_matrix(test_df, test_events, robust)
    y_test = np.array([e.major for e in test_events])
    labels = sorted(set(y_train) | set(y_test))

    oof_pred: list[str] = []
    for i in range(len(y_train)):
        keep = np.arange(len(y_train)) != i
        clf = _new_classifier().fit(x_train.iloc[keep], y_train[keep])
        oof_pred.append(str(clf.predict(x_train.iloc[[i]])[0]))

    clf = _new_classifier().fit(x_train, y_train)
    test_pred = [str(v) for v in clf.predict(x_test)]
    importances = pd.Series(clf.feature_importances_, index=x_train.columns).sort_values(ascending=False)

    per_event = [
        {
            "event_id": e.event_id, "start": e.start.isoformat(), "true_major": str(t), "pred_major": str(p),
            "subcategory": e.subcategory, "root_cause": e.root_cause, "correct": bool(t == p),
        }
        for e, t, p in zip(test_events, y_test, test_pred)
    ]
    return {
        "method": "ExtraTreesClassifier (class_weight=balanced, 400 trees, max_depth=6)",
        "labels": labels,
        "train_events": len(train_events),
        "test_events": len(test_events),
        "train_major_counts": {k: int(v) for k, v in pd.Series(y_train).value_counts().items()},
        "test_major_counts": {k: int(v) for k, v in pd.Series(y_test).value_counts().items()},
        "oof_accuracy": float(accuracy_score(y_train, oof_pred)),
        "oof_macro_f1": float(f1_score(y_train, oof_pred, labels=labels, average="macro", zero_division=0)),
        "test_accuracy": float(accuracy_score(y_test, test_pred)),
        "test_macro_f1": float(f1_score(y_test, test_pred, labels=labels, average="macro", zero_division=0)),
        "test_per_class_recall": {
            str(lab): float(v) for lab, v in zip(labels, recall_score(y_test, test_pred, labels=labels, average=None, zero_division=0))
        },
        "confusion_matrix_test": confusion_matrix(y_test, test_pred, labels=labels).tolist(),
        "predictions_test": per_event,
        "top_feature_importance": [{"feature": k, "importance": float(v)} for k, v in importances.head(12).items()],
    }
