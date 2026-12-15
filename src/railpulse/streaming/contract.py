"""The TrainEvent contract: one Avro schema file shared by producer and consumer."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from importlib.resources import files
from typing import Any

from railpulse.sources.db_openboards import BoardEvent

SCHEMA_NAME = "de.railpulse.v1.TrainEvent"
SCHEMA = files("railpulse.streaming").joinpath("train_event.avsc").read_text(encoding="utf-8")
# Fields that define a version of an event; observed_utc is left out on purpose, so the
# same unchanged event seen in 15 consecutive polls keeps one event_id (dedup key).
_CONTENT = ("journey_id", "eva", "kind", "effective_utc", "time_type", "platform",
            "is_cancelled", "is_additional")  # fmt: skip


def schema_json() -> str:
    """Compact schema text, as Spark's ``from_avro`` and the registry expect it."""
    return json.dumps(json.loads(SCHEMA), separators=(",", ":"))


def to_record(e: BoardEvent, observed: datetime) -> dict[str, Any]:
    """Map a parsed board event to the contract (timestamps stay timezone-aware UTC)."""
    record: dict[str, Any] = {
        "journey_id": e.journey_id,
        "eva": e.eva,
        "kind": e.kind,
        "category": e.category,
        "journey_number": e.journey_number,
        "line": e.line,
        "planned_utc": e.planned_utc,
        "effective_utc": e.effective_utc,
        "time_type": e.time_type,
        "planned_platform": e.planned_platform,
        "platform": e.platform,
        "is_cancelled": e.is_cancelled,
        "is_additional": e.is_additional,
        "observed_utc": observed,
    }
    content = "|".join(str(record[k]) for k in _CONTENT)
    record["event_id"] = hashlib.sha256(content.encode()).hexdigest()
    return record
