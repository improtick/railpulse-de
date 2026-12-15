import json
from collections.abc import Iterator
from datetime import UTC, date, datetime

import httpx
import pytest

from railpulse.ingest.config import Hub
from railpulse.ingest.jobs import (
    floor_slot,
    history_months,
    land_dwd,
    land_history,
    land_openboards,
    land_stations,
    openboards_path,
)
from railpulse.ingest.store import MemoryStore
from railpulse.sources.db_openboards import DbOpenBoardsClient

SLOT = datetime(2026, 12, 15, 17, 2, tzinfo=UTC)


def _runs(store: MemoryStore, source: str) -> list[dict[str, object]]:
    return [
        json.loads(v) for k, v in store.files.items() if k.startswith(f"landing/_runs/{source}/")
    ]


def test_floor_slot_makes_reruns_hit_the_same_path() -> None:
    assert floor_slot(datetime(2026, 12, 15, 17, 3, 59, tzinfo=UTC), 2) == SLOT
    assert openboards_path("departures", "8000105", SLOT) == (
        "landing/openboards/departures/date=2026-12-15/hour=17/8000105_20261215T1702Z.json"
    )


def test_openboards_lands_raw_and_dead_letters_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.sleep", lambda _s: None)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/arrivals"):
            return httpx.Response(403, json={"moreInformation": "no subscription"})
        return httpx.Response(200, content=b'{"departures": [], "meta": {}}')

    client = DbOpenBoardsClient(
        "id", "key", transport=httpx.MockTransport(handler), min_interval_s=0
    )
    store = MemoryStore()
    m = land_openboards(client, store, SLOT, stations=["8000105"])

    assert store.files[openboards_path("departures", "8000105", SLOT)] == (
        b'{"departures": [], "meta": {}}'
    )
    assert (m.requested, m.landed, m.failed) == (2, 1, 1)
    dead = [k for k in store.files if k.startswith("landing/_deadletter/openboards/")]
    assert dead == [
        "landing/_deadletter/openboards/date=2026-12-15/20261215T1702Z_8000105_arrivals.json"
    ]
    assert _runs(store, "openboards")[0]["landed"] == 1

    land_openboards(client, store, SLOT, stations=["8000105"])  # same slot again
    assert len(store.files) == 3  # replaced, not duplicated


STATION_LIST = (
    "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland\n"
    "----------- --------- --------- ------------- --------- --------- ------------ ----------\n"
    "01420 19490101 20261214     100     50.0259    8.5213 Frankfurt/Main      Hessen    Frei\n"
    "01262 19920517 20261214     446     48.3477   11.8134 München-Flughafen   Bayern    Frei\n"
)


def test_dwd_lands_nearest_station_per_hub() -> None:
    def download(url: str) -> bytes:
        if url.endswith("Beschreibung_Stationen.txt"):
            return STATION_LIST.encode("latin-1")
        if "_01262_" in url and "precipitation" in url:
            raise httpx.ConnectError("boom")
        return b"zip-bytes"

    hubs = {"8000105": Hub("Frankfurt", 50.1, 8.66), "8000261": Hub("München", 48.14, 11.56)}
    store = MemoryStore()
    m = land_dwd(store, date(2026, 12, 15), download=download, hubs=hubs)

    landed = sorted(k for k in store.files if k.endswith(".zip"))
    assert landed == [
        "landing/dwd/air_temperature/date=2026-12-15/stundenwerte_TU_01262_akt.zip",
        "landing/dwd/air_temperature/date=2026-12-15/stundenwerte_TU_01420_akt.zip",
        "landing/dwd/precipitation/date=2026-12-15/stundenwerte_RR_01420_akt.zip",
    ]
    assert (m.requested, m.landed, m.failed) == (4, 3, 1)


def test_stations_land_only_when_content_changes() -> None:
    store = MemoryStore()
    url = "https://example.org/D_Bahnhof_2020_alle.CSV"
    first = land_stations(store, url, lambda _u: b"v1", SLOT)
    again = land_stations(store, url, lambda _u: b"v1", SLOT)
    changed = land_stations(store, url, lambda _u: b"v2", SLOT)
    assert (first.landed, again.skipped, changed.landed) == (1, 1, 1)
    assert len([k for k in store.files if k.startswith("landing/stations/sha=")]) == 2


def test_history_months_crosses_the_year() -> None:
    assert history_months(date(2027, 2, 10), 3) == ["2026-11", "2026-12", "2027-01"]


def test_history_skips_landed_months_and_dead_letters_missing_ones() -> None:
    def stream(url: str) -> Iterator[bytes]:
        if "2026-10" in url:
            raise httpx.HTTPStatusError(
                "404", request=httpx.Request("GET", url), response=httpx.Response(404)
            )
        yield b"PAR1"
        yield b"data"

    store = MemoryStore()
    store.files["landing/history/month=2026-09/data-2026-09.parquet"] = b"old"
    m = land_history(store, ["2026-09", "2026-10", "2026-11"], stream=stream)

    assert store.files["landing/history/month=2026-11/data-2026-11.parquet"] == b"PAR1data"
    assert store.files["landing/history/month=2026-09/data-2026-09.parquet"] == b"old"
    assert (m.skipped, m.failed, m.landed) == (1, 1, 1)
