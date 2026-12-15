"""Client for the DB OpenBoards API (DB API Marketplace), successor of Timetables.

Two jobs, kept apart on purpose:
* ``fetch_board`` returns the raw JSON bytes unchanged, so the raw layer can replay them.
* ``parse_board`` turns JSON into typed events for profiling and tests.

One call returns planned *and* live times for a time window, so a board pulled
repeatedly is a series of snapshots: the latest snapshot of an event wins.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

log = logging.getLogger(__name__)

BASE_URL = "https://apis.deutschebahn.com/db-api-marketplace/apis/open-boards/v1"
REQUESTS_PER_SECOND = 10  # free plan limit
MAX_ENTRIES_PER_TRANSPORT_TYPE = 50  # API maximum; more gets cut (see meta.truncated...)
RETRYABLE_STATUS = {429, 500, 502, 503, 504}

Kind = Literal["arrivals", "departures"]


def _is_retryable(exc: BaseException) -> bool:
    """Retry on network errors and on rate-limit or server errors, never on 4xx bugs."""
    if isinstance(exc, httpx.TransportError):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in RETRYABLE_STATUS


@dataclass(frozen=True, slots=True)
class BoardEvent:
    """One arrival or departure of one journey at one station, as seen in one snapshot."""

    journey_id: str
    eva: str
    kind: str  # "arrival" | "departure"
    category: str | None
    journey_number: str | None
    line: str | None
    planned_utc: datetime
    effective_utc: datetime
    time_type: str  # SCHEDULE (no live data) | PREVIEW (forecast) | REAL (happened)
    planned_platform: str | None
    platform: str | None
    is_cancelled: bool
    is_additional: bool

    @property
    def delay_min(self) -> float:
        """Effective minus planned time in minutes; negative means early."""
        return (self.effective_utc - self.planned_utc).total_seconds() / 60


class DbOpenBoardsClient:
    """Thin, rate-limited client. Credentials come from the environment, never from code."""

    def __init__(
        self,
        client_id: str | None = None,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
        min_interval_s: float = 1 / REQUESTS_PER_SECOND,
    ) -> None:
        """Create the client; ``transport`` lets tests plug in a fake API."""
        client_id = client_id or os.environ["DB_CLIENT_ID"]
        api_key = api_key or os.environ["DB_API_KEY"]
        self._http = httpx.Client(
            base_url=BASE_URL,
            headers={
                "DB-Client-ID": client_id,
                "DB-Api-Key": api_key,
                "Accept": "application/json",
            },
            timeout=30.0,
            transport=transport,
        )
        self._min_interval_s = min_interval_s
        self._last_call = 0.0

    def close(self) -> None:
        """Close the HTTP connection pool."""
        self._http.close()

    def __enter__(self) -> DbOpenBoardsClient:
        """Use as a context manager so connections always close."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Close on exit."""
        self.close()

    def _throttle(self) -> None:
        """Space calls out so we stay under the plan's requests-per-second limit."""
        wait = self._min_interval_s - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    @retry(
        retry=retry_if_exception(_is_retryable),
        wait=wait_exponential_jitter(multiplier=2, max=60),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def _post(self, path: str, body: dict[str, Any]) -> bytes:
        self._throttle()
        response = self._http.post(path, json=body)
        if response.is_error:
            # The gateway explains 401/403 in the body (e.g. missing subscription).
            log.error("POST %s -> %s: %s", path, response.status_code, response.text[:300])
        response.raise_for_status()
        return response.content

    def fetch_board(
        self, kind: Kind, eva: str, start_utc: datetime, duration_min: int = 60
    ) -> bytes:
        """Arrivals or departures at one station for a time window; returns raw JSON."""
        end_utc = start_utc + timedelta(minutes=duration_min)
        body = {
            "stopPlaceOrStation": {"evaNumbers": [eva], "boardConfigurations": ["NONE"]},
            "timeWindow": {
                "timeStart": start_utc.astimezone(UTC).isoformat(),
                "timeEnd": end_utc.astimezone(UTC).isoformat(),
            },
            "maxEntriesPerTransportType": MAX_ENTRIES_PER_TRANSPORT_TYPE,
            "languages": ["deu"],
        }
        return self._post(f"/{kind}", body)


def _utc(value: str) -> datetime:
    """API times carry an offset (``+01:00``); store them in UTC."""
    return datetime.fromisoformat(value).astimezone(UTC)


def _name(obj: dict[str, Any] | None) -> str | None:
    return obj.get("name") if obj else None


def parse_board(raw: bytes, kind: Kind) -> list[BoardEvent]:
    """Parse an OpenBoards response into typed events (one per journey at the station)."""
    payload = json.loads(raw)
    events: list[BoardEvent] = []
    for e in payload.get(kind) or []:  # an empty board has no list at all
        transport = e.get("transport", {})
        events.append(
            BoardEvent(
                journey_id=e["journeyId"],
                eva=str(e["evaNumber"]),
                kind=kind.removesuffix("s"),
                category=transport.get("category"),
                journey_number=str(transport["journeyNumber"])
                if "journeyNumber" in transport
                else None,
                line=_name(transport.get("line")),
                planned_utc=_utc(e["timeSchedule"]),
                effective_utc=_utc(e["time"]),
                time_type=e["timeType"],
                planned_platform=_name(e.get("platformSchedule")),
                platform=_name(e.get("platform")),
                is_cancelled=bool(e.get("cancelled", False)),
                is_additional=bool(e.get("additional", False)),
            )
        )
    return events


def truncated_types(raw: bytes) -> list[str]:
    """Transport types the API cut off because the window held too many entries."""
    meta = json.loads(raw).get("meta") or {}
    return list(meta.get("truncatedTransportTypes") or [])
