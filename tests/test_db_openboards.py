import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from railpulse.sources.db_openboards import DbOpenBoardsClient, parse_board, truncated_types

FIXTURES = Path(__file__).parent / "fixtures" / "openboards"
START = datetime(2026, 12, 15, 17, 0, tzinfo=UTC)


def _client(handler: httpx.MockTransport) -> DbOpenBoardsClient:
    return DbOpenBoardsClient("id", "key", transport=handler, min_interval_s=0)


def test_request_shape_and_auth_headers() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b'{"departures": []}')

    with _client(httpx.MockTransport(handler)) as client:
        raw = client.fetch_board("departures", "8000105", START, duration_min=90)

    assert raw == b'{"departures": []}'  # raw bytes returned unchanged for the raw layer
    req = seen[0]
    assert req.method == "POST"
    assert req.url.path.endswith("/open-boards/v1/departures")
    assert req.headers["DB-Client-ID"] == "id"
    assert req.headers["DB-Api-Key"] == "key"
    body = json.loads(req.content)
    assert body["stopPlaceOrStation"]["evaNumbers"] == ["8000105"]
    assert body["timeWindow"] == {
        "timeStart": "2026-12-15T17:00:00+00:00",
        "timeEnd": "2026-12-15T18:30:00+00:00",
    }


def test_retries_on_429_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.sleep", lambda _s: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429) if calls["n"] < 3 else httpx.Response(200, content=b"{}")

    with _client(httpx.MockTransport(handler)) as client:
        assert client.fetch_board("arrivals", "8000105", START) == b"{}"
    assert calls["n"] == 3


def test_no_retry_on_401(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.sleep", lambda _s: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"moreInformation": "Cannot find valid subscription"})

    with _client(httpx.MockTransport(handler)) as client, pytest.raises(httpx.HTTPStatusError):
        client.fetch_board("departures", "8000105", START)
    assert calls["n"] == 1  # a wrong key never gets better by retrying


def test_parse_converts_offsets_to_utc_and_computes_delay() -> None:
    events = parse_board((FIXTURES / "departures_frankfurt.json").read_bytes(), "departures")
    ice, rb = events
    assert (ice.kind, ice.category, ice.journey_number, ice.line) == (
        "departure",
        "ICE",
        "571",
        "ICE 571",
    )
    assert ice.planned_utc == datetime(2026, 12, 15, 17, 34, tzinfo=UTC)
    assert ice.delay_min == 12
    assert (ice.planned_platform, ice.platform) == ("7", "9")
    assert rb.is_cancelled is True
    assert rb.platform is None


def test_empty_board_and_truncation() -> None:
    assert parse_board(b'{"meta": {"consideredStopPlaces": ["8000105"]}}', "arrivals") == []
    raw = (FIXTURES / "departures_frankfurt.json").read_bytes()
    assert truncated_types(raw) == ["CITY_TRAIN"]
