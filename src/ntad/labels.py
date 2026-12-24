"""Loading and applying ground-truth incident windows."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

from .config import REFERENCE_DIR


@dataclass(frozen=True)
class FaultEvent:
    event_id: str
    start: pd.Timestamp
    end: pd.Timestamp
    root_cause: str
    major: str
    subcategory: str
    site: str

    @property
    def duration_minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60.0


def _parse_ts(value: str) -> pd.Timestamp:
    return pd.Timestamp(datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)).tz_localize(None)


def load_events(phase: int, site: str = "chengdu", ref_dir: Path = REFERENCE_DIR) -> list[FaultEvent]:
    """Load site events from the upstream JSONL labels."""
    path = ref_dir / f"groundtruth__phase{phase}__ground_truth.jsonl"
    events: list[FaultEvent] = []
    prefix = f"{site}-"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        root = raw["root_cause"]["network_element_id"]
        if not root.startswith(prefix):
            continue
        events.append(
            FaultEvent(
                event_id=raw["ground_truth_id"],
                start=_parse_ts(raw["start_time"]),
                end=_parse_ts(raw["end_time"]),
                root_cause=root,
                major=raw["fault_category"]["major_category"],
                subcategory=raw["fault_category"]["sub_category"],
                site=site,
            )
        )
    events.sort(key=lambda e: (e.start, e.event_id))
    return events


def events_in_range(events: Iterable[FaultEvent], start: pd.Timestamp, end: pd.Timestamp) -> list[FaultEvent]:
    """Events whose labelled interval overlaps [start, end]."""
    return [e for e in events if e.start <= end and e.end >= start]


def event_minute_mask(timestamps: pd.Series | pd.DatetimeIndex, event: FaultEvent, post_buffer_min: float = 0.0) -> pd.Series:
    """Minutes inside an incident, optionally including a persistence cooldown."""
    ts = pd.DatetimeIndex(timestamps)
    end = event.end + pd.Timedelta(minutes=post_buffer_min)
    return pd.Series((ts >= event.start) & (ts <= end), index=ts)


def positive_mask(timestamps: pd.Series, events: Iterable[FaultEvent], post_buffer_min: float = 0.0) -> pd.Series:
    """Boolean mask for minute rows that fall inside any incident window."""
    ts = pd.DatetimeIndex(timestamps)
    mask = pd.Series(False, index=ts)
    for event in events:
        mask |= event_minute_mask(ts, event, post_buffer_min=post_buffer_min).to_numpy()
    return mask
