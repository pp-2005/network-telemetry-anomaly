"""Shared paths and project constants."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("NTAD_ROOT", Path(__file__).resolve().parents[2]))
DATA_DIR = ROOT / "data"
REFERENCE_DIR = DATA_DIR / "reference"
EXT_DIR = DATA_DIR / "ext"
ARTIFACTS_DIR = ROOT / "artifacts"
REPORTS_DIR = ROOT / "reports"
DASHBOARD_DATA_DIR = ROOT / "dashboard" / "data"

RANDOM_STATE = 42
MAJOR_CATEGORIES = ("firewall", "link", "resource", "routing", "service")

# Columns that describe a row rather than a telemetry signal.
META_COLUMNS = ("archive", "timestamp", "device", "node", "node_type")
