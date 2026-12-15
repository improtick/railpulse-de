"""Parsers for raw files that Spark cannot read on its own (zips, odd encodings).

Each parser turns one landed file into rows. Rows it cannot read keep the reason and the
original text in ``_quarantine_reason`` and ``_payload``, so nothing is silently dropped.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from dataclasses import asdict
from datetime import UTC
from typing import TYPE_CHECKING

from railpulse.sources import dwd, stations

if TYPE_CHECKING:  # pandas exists where Spark runs; the core package does not need it
    import pandas as pd

Row = dict[str, object]
Parser = Callable[[str, bytes], list[Row]]

STATIONS_SCHEMA = (
    "version_sha STRING, line_no INT, eva STRING, ds100 STRING, name STRING, traffic STRING, "
    "lon DOUBLE, lat DOUBLE"
)
DWD_SCHEMA = (
    "product STRING, station_id STRING, observed_at_utc TIMESTAMP, value DOUBLE, quality_level INT"
)
DWD_STATIONS_SCHEMA = (
    "product STRING, station_id STRING, name STRING, state STRING, lat DOUBLE, lon DOUBLE, "
    "height_m INT, active_until DATE"
)
QUARANTINE_COLS = "_quarantine_reason STRING, _payload STRING"


def _bad(reason: str, payload: str) -> Row:
    return {"_quarantine_reason": reason, "_payload": payload}


def _between(path: str, pattern: str) -> str:
    m = re.search(pattern, path)
    return m.group(1) if m else ""


def parse_stations(path: str, content: bytes) -> list[Row]:
    """Station CSV: version = content hash from the landing path; bad rows kept with reason."""
    sha = _between(path, r"/sha=([0-9a-f]+)/")
    try:
        good, bad = stations.read_stations(content)
    except ValueError as exc:  # e.g. a required column is missing: the whole file is suspect
        return [_bad(str(exc), path)]
    rows: list[Row] = [
        {"version_sha": sha, "line_no": i, **asdict(s)} for i, s in enumerate(good, start=2)
    ]
    rows += [
        {"version_sha": sha, "line_no": r.line_no, **_bad(r.reason, json.dumps(r.raw))} for r in bad
    ]
    return rows


def parse_dwd_zip(path: str, content: bytes) -> list[Row]:
    """One station zip with about 500 days of hourly values (each daily zip overlaps)."""
    product = _between(path, r"/dwd/([a-z_]+)/")
    try:
        obs = dwd.parse_product_zip(content, product)
    except Exception as exc:  # noqa: BLE001 - any unreadable zip is quarantined, not fatal
        return [{"product": product, **_bad(f"unreadable zip: {exc!r}", path)}]
    return [
        {
            "product": o.product,
            "station_id": o.station_id,
            "observed_at_utc": o.observed_at_utc.astimezone(UTC).replace(tzinfo=None),
            "value": o.value,
            "quality_level": o.quality_level,
        }
        for o in obs
    ]


def parse_dwd_station_list(path: str, content: bytes) -> list[Row]:
    """The fixed-width DWD station description (Latin-1)."""
    product = _between(path, r"/dwd/([a-z_]+)/")
    try:
        found = dwd.parse_station_list(content)
    except Exception as exc:  # noqa: BLE001
        return [{"product": product, **_bad(f"unreadable station list: {exc!r}", path)}]
    return [{"product": product, **asdict(s)} for s in found]


PARSERS: dict[str, tuple[Parser, str]] = {
    "stations": (parse_stations, STATIONS_SCHEMA),
    "dwd_zip": (parse_dwd_zip, DWD_SCHEMA),
    "dwd_station_list": (parse_dwd_station_list, DWD_STATIONS_SCHEMA),
}


def output_schema(parser: str) -> str:
    """DDL of the rows a parser yields, plus lineage and quarantine columns."""
    return (
        f"_source_file STRING, _file_modified_ts TIMESTAMP, {PARSERS[parser][1]}, {QUARANTINE_COLS}"
    )


def map_files(parser: str, batches: Iterator[pd.DataFrame]) -> Iterator[pd.DataFrame]:
    """``mapInPandas`` body: each input row is one file (path, modified time, bytes)."""
    import pandas as pd

    fn, ddl = PARSERS[parser]
    columns = ["_source_file", "_file_modified_ts"]
    columns += [c.split()[0] for c in f"{ddl}, {QUARANTINE_COLS}".split(", ")]
    for batch in batches:
        rows: list[Row] = []
        for path, modified, content in batch[["path", "modified", "content"]].itertuples(
            index=False
        ):
            for r in fn(path, bytes(content)):
                rows.append({"_source_file": path, "_file_modified_ts": modified, **r})
        yield pd.DataFrame(rows, columns=columns)
