"""FastAPI scoring service for the trained network telemetry anomaly detector."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import __version__
from .config import ARTIFACTS_DIR

DEFAULT_MODEL_PATH = Path(os.environ.get("NTAD_MODEL_PATH", ARTIFACTS_DIR / "model.joblib"))


class ScoreRequest(BaseModel):
    records: list[dict[str, Any]] = Field(min_length=1, max_length=20000, description="Telemetry rows in device-minute wide format")


class ModelService:
    def __init__(self, path: Path = DEFAULT_MODEL_PATH) -> None:
        self.path = path
        self.bundle: dict | None = None
        self.load_error: str | None = None

    def load(self) -> dict | None:
        if self.bundle is not None:
            return self.bundle
        if not self.path.exists():
            self.load_error = f"model artifact not found at {self.path}; run `python -m ntad.pipeline` first"
            return None
        try:
            self.bundle = joblib.load(self.path)
            self.load_error = None
        except Exception as exc:  # surface a useful health message instead of crashing at import
            self.load_error = f"could not load model artifact: {type(exc).__name__}: {exc}"
        return self.bundle

    def require(self) -> dict:
        bundle = self.load()
        if bundle is None:
            raise HTTPException(status_code=503, detail=self.load_error or "model unavailable")
        return bundle


SERVICE = ModelService()

app = FastAPI(
    title="Network Telemetry Sentinel API",
    version=__version__,
    description="Leakage-aware network telemetry anomaly scoring (AIOps 2026 Benchmark, Chengdu).",
)


@app.get("/health")
def health() -> dict:
    bundle = SERVICE.load()
    return {
        "status": "ok" if bundle is not None else "model_not_loaded",
        "version": __version__,
        "model_loaded": bundle is not None,
        "error": SERVICE.load_error,
    }


@app.get("/api/v1/model")
def model_info() -> dict:
    bundle = SERVICE.require()
    return {
        "name": bundle["primary_name"],
        "version": bundle["version"],
        "created_at": bundle["created_at"],
        "site": bundle["site"],
        "train_phase": bundle["train_phase"],
        "alpha": bundle["alpha"],
        "threshold": bundle["threshold"],
        "features": bundle["features"],
        "ema_span": getattr(bundle["detector"], "ema_span", None),
        "how_it_works": "Per-device Isolation Forest on normal minutes only; trailing EMA smoothing; percentile calibrated on train-normal scores; site alert if max percentile >= threshold.",
    }


def _records_to_frame(records: list[dict], features: list[str]) -> tuple[pd.DataFrame, int]:
    rows = []
    missing_cells = 0
    for i, rec in enumerate(records):
        if "timestamp" not in rec or "device" not in rec:
            raise ValueError(f"record {i} must include timestamp and device")
        try:
            ts = pd.Timestamp(rec["timestamp"])
        except Exception as exc:
            raise ValueError(f"record {i} has invalid timestamp: {rec["timestamp"]!r}") from exc
        if pd.isna(ts):
            raise ValueError(f"record {i} has invalid timestamp")
        row: dict[str, Any] = {
            "archive": "api",
            "timestamp": ts.tz_localize(None) if ts.tzinfo is not None else ts,
            "device": str(rec["device"]),
            "node_type": str(rec.get("node_type", "unknown")),
        }
        for feat in features:
            value = rec.get(feat, None)
            if value is None or value == "":
                missing_cells += 1
                value = 0.0
            try:
                row[feat] = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"record {i} feature {feat!r} is not numeric") from exc
        rows.append(row)
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.floor("min")
    if df.duplicated(["device", "timestamp"]).any():
        raise ValueError("duplicate (device, timestamp) records are not allowed")
    return df.sort_values(["device", "timestamp"]).reset_index(drop=True), missing_cells


@app.post("/api/v1/score")
def score(request: ScoreRequest) -> dict:
    bundle = SERVICE.require()
    try:
        df, missing_cells = _records_to_frame(request.records, bundle["features"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    scored = bundle["detector"].score_frame(df)
    threshold = float(bundle["threshold"])
    work = df[["archive", "timestamp", "device", "node_type", "features"]].copy() if False else df[['archive', 'timestamp', 'device', 'node_type', *bundle["features"]]].copy()
    work["percentile"] = scored["device_percentile"].to_numpy()
    work["alert"] = work["percentile"] >= threshold
    results = []
    for ts, part in work.groupby("timestamp", sort=True):
        best = part.loc[part["percentile"].idxmax()]
        signals = bundle["robust"].explain(best, k=4) if float(best["percentile"]) >= threshold else []
        results.append({
            "timestamp": pd.Timestamp(ts).isoformat(),
            "site_score": round(float(best["percentile"]), 6),
            "alert": bool(best["alert"]),
            "top_device": str(best["device"]),
            "top_signals": signals,
            "devices": {str(r["device"]): round(float(r["percentile"]), 6) for _, r in part.sort_values("percentile", ascending=False).iterrows()},
        })
    return {
        "model": bundle["primary_name"], "version": bundle["version"], "threshold": threshold, "alpha": bundle["alpha"],
        "missing_feature_cells_filled_with_zero": int(missing_cells),
        "results": results,
    }
