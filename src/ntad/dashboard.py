"""Read-only FastAPI dashboard for the external-phase replay."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from . import __version__
from .config import ARTIFACTS_DIR

STATIC_DIR = Path(__file__).resolve().parent / "static"
DATA_PATH = ARTIFACTS_DIR / "dashboard_data.json"

app = FastAPI(title="Network Telemetry Sentinel Dashboard", version=__version__)


@app.get("/health")
def health() -> dict:
    return {"status": "ok" if DATA_PATH.exists() else "data_not_generated", "version": __version__}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/api/dashboard")
def dashboard_data() -> dict:
    if not DATA_PATH.exists():
        raise HTTPException(status_code=503, detail=f"dashboard data not found at {DATA_PATH}; run `python -m ntad.pipeline` first")
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))
