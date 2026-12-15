"""Landing jobs that copy each source unchanged into the raw zone.

Each job is idempotent: a re-run for the same slot or day replaces its own files
and never duplicates them. Source failures go to a dead-letter file and the run
continues; storage failures raise, so the platform retries the whole run.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta

import httpx

from railpulse.ingest.config import (
    HISTORY_URL,
    HUBS,
    WINDOW_AHEAD_MIN,
    WINDOW_BACK_MIN,
    Hub,
)
from railpulse.ingest.store import RawStore
from railpulse.sources import dwd
from railpulse.sources.db_openboards import DbOpenBoardsClient, Kind, parse_board, truncated_types
from railpulse.streaming.contract import to_record
from railpulse.streaming.producer import Publisher

log = logging.getLogger(__name__)

ROOT = "landing"  # the Unity Catalog volume rpde_raw.landing.raw points here
KINDS: tuple[Kind, ...] = ("arrivals", "departures")

Download = Callable[[str], bytes]
StreamDownload = Callable[[str], Iterable[bytes]]


@dataclass(slots=True)
class RunManifest:
    """What one run did; landed next to the data and read into the run-metadata table."""

    source: str
    slot_utc: str
    started_at_utc: str
    finished_at_utc: str = ""
    requested: int = 0
    landed: int = 0
    skipped: int = 0
    failed: int = 0
    bytes_landed: int = 0
    notes: list[str] = field(default_factory=list)


def floor_slot(ts: datetime, minutes: int) -> datetime:
    """Round down to the schedule slot so a re-run in the same slot hits the same paths."""
    ts = ts.astimezone(UTC).replace(second=0, microsecond=0)
    return ts - timedelta(minutes=ts.minute % minutes)


def _day(ts: datetime) -> str:
    return f"date={ts:%Y-%m-%d}"


def openboards_path(kind: str, eva: str, slot: datetime) -> str:
    """``landing/openboards/departures/date=2026-12-15/hour=17/8000105_20261215T1702Z.json``."""
    return f"{ROOT}/openboards/{kind}/{_day(slot)}/hour={slot:%H}/{eva}_{slot:%Y%m%dT%H%MZ}.json"


def _dead_letter(store: RawStore, source: str, slot: datetime, key: str, error: str) -> None:
    record = {"source": source, "key": key, "slot_utc": slot.isoformat(), "error": error}
    path = f"{ROOT}/_deadletter/{source}/{_day(slot)}/{slot:%Y%m%dT%H%MZ}_{key}.json"
    store.write(path, json.dumps(record).encode())
    log.warning("dead-lettered %s %s: %s", source, key, error)


def _finish(store: RawStore, m: RunManifest, slot: datetime) -> RunManifest:
    m.finished_at_utc = datetime.now(UTC).isoformat()
    path = f"{ROOT}/_runs/{m.source}/{_day(slot)}/{slot:%Y%m%dT%H%MZ}.json"
    store.write(path, json.dumps(asdict(m)).encode())
    log.info("run %s %s: %d landed, %d failed", m.source, m.slot_utc, m.landed, m.failed)
    return m


def land_openboards(
    client: DbOpenBoardsClient,
    store: RawStore,
    slot: datetime,
    stations: Iterable[str] = HUBS,
    on_board: Callable[[Kind, bytes], None] | None = None,
) -> RunManifest:
    """Poll arrivals + departures for each hub and land the raw JSON.

    ``on_board`` gets every landed board, so the live path can publish it after landing.
    """
    m = RunManifest("openboards", slot.isoformat(), datetime.now(UTC).isoformat())
    start = slot - timedelta(minutes=WINDOW_BACK_MIN)
    for eva in stations:
        for kind in KINDS:
            m.requested += 1
            try:
                raw = client.fetch_board(kind, eva, start, WINDOW_BACK_MIN + WINDOW_AHEAD_MIN)
            except httpx.HTTPError as exc:
                m.failed += 1
                _dead_letter(store, "openboards", slot, f"{eva}_{kind}", repr(exc))
                continue
            store.write(openboards_path(kind, eva, slot), raw)
            if on_board:
                on_board(kind, raw)
            m.landed += 1
            m.bytes_landed += len(raw)
            if cut := truncated_types(raw):
                m.notes.append(f"{eva} {kind} truncated: {cut}")
    return _finish(store, m, slot)


def land_dwd(
    store: RawStore,
    day: date,
    download: Download = dwd.download,
    hubs: dict[str, Hub] = HUBS,
) -> RunManifest:
    """Land today's 'recent' zip of the nearest active DWD station for every hub."""
    slot = datetime(day.year, day.month, day.day, tzinfo=UTC)
    m = RunManifest("dwd", slot.isoformat(), datetime.now(UTC).isoformat())
    for product in dwd.PRODUCTS:
        list_url = dwd.station_list_url(product)
        raw_list = download(list_url)  # without the list nothing works: let it raise
        store.write(f"{ROOT}/dwd/{product}/{_day(slot)}/{list_url.rsplit('/', 1)[1]}", raw_list)
        stations = dwd.parse_station_list(raw_list)
        active_since = day - timedelta(days=7)
        wanted = {
            dwd.nearest_active(stations, h.lat, h.lon, active_since).station_id
            for h in hubs.values()
        }
        m.notes.append(f"{product}: {len(wanted)} stations for {len(hubs)} hubs")
        for station_id in sorted(wanted):
            m.requested += 1
            url = dwd.zip_url(product, station_id)
            try:
                raw = download(url)
            except httpx.HTTPError as exc:
                m.failed += 1
                _dead_letter(store, "dwd", slot, f"{product}_{station_id}", repr(exc))
                continue
            store.write(f"{ROOT}/dwd/{product}/{_day(slot)}/{url.rsplit('/', 1)[1]}", raw)
            m.landed += 1
            m.bytes_landed += len(raw)
    return _finish(store, m, slot)


def land_stations(store: RawStore, url: str, download: Download, now: datetime) -> RunManifest:
    """Land the station CSV only when its content changed (path = content hash).

    The first landing time of each version is what SCD Type 2 needs later.
    """
    slot = floor_slot(now, 60)
    m = RunManifest("stations", slot.isoformat(), datetime.now(UTC).isoformat(), requested=1)
    raw = download(url)
    digest = hashlib.sha256(raw).hexdigest()[:16]
    path = f"{ROOT}/stations/sha={digest}/{url.rsplit('/', 1)[1]}"
    if store.exists(path):
        m.skipped = 1
    else:
        store.write(path, raw)
        m.landed, m.bytes_landed = 1, len(raw)
    return _finish(store, m, slot)


def history_months(today: date, back: int) -> list[str]:
    """The last ``back`` complete months before ``today``, oldest first."""
    months: list[str] = []
    year, month = today.year, today.month
    for _ in range(back):
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        months.append(f"{year:04d}-{month:02d}")
    return sorted(months)


def stream_download(url: str) -> Iterator[bytes]:
    """Yield a large file in 4 MB chunks so a 512 MB Function instance never holds it."""
    with httpx.stream("GET", url, timeout=300.0, follow_redirects=True) as response:
        response.raise_for_status()
        yield from response.iter_bytes(chunk_size=4 * 1024 * 1024)


def land_history(
    store: RawStore,
    months: Iterable[str],
    stream: StreamDownload = stream_download,
    url_template: str = HISTORY_URL,
) -> RunManifest:
    """Land each monthly history file once. Landed months are the high-water mark."""
    now = datetime.now(UTC)
    m = RunManifest("history", floor_slot(now, 60).isoformat(), now.isoformat())
    for month in months:
        m.requested += 1
        path = f"{ROOT}/history/month={month}/data-{month}.parquet"
        if store.exists(path):
            m.skipped += 1
            continue
        try:
            store.write_stream(path, stream(url_template.format(month=month)))
        except httpx.HTTPError as exc:
            m.failed += 1
            _dead_letter(store, "history", floor_slot(now, 60), month, repr(exc))
            continue
        m.landed += 1
    return _finish(store, m, floor_slot(now, 60))


def publish_boards(
    boards: list[tuple[Kind, bytes]], slot: datetime, publisher: Publisher, store: RawStore
) -> RunManifest:
    """Send the events of the landed boards to Event Hubs.

    Raw is already landed, so a publish failure never loses data: it is dead-lettered and
    the bronze batch path from raw still sees every event.
    """
    m = RunManifest("eventhubs", slot.isoformat(), datetime.now(UTC).isoformat())
    records: dict[str, dict[str, object]] = {}
    for kind, raw in boards:
        for event in parse_board(raw, kind):
            r = to_record(event, slot)
            records[str(r["event_id"])] = r  # same journey seen at two hubs' boards: keep one
    m.requested = len(records)
    try:
        m.landed = publisher.publish(list(records.values()))
    except Exception as exc:  # noqa: BLE001 - any send failure is dead-lettered, never raised
        m.failed = m.requested
        _dead_letter(store, "eventhubs", slot, "publish", repr(exc))
    return _finish(store, m, slot)
