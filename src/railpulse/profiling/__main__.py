"""Command line: ``python -m railpulse.profiling fetch`` then ``... report``.

``fetch`` pulls small live samples (DB OpenBoards, DWD) into ``data/samples/``.
The station CSV and one history parquet file are downloaded by hand first.
``report`` profiles every sample and writes ``docs/profiling/profile-report.md``.
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl

from railpulse.profiling.profile import DatasetProfile, profile_frame, to_markdown
from railpulse.sources import dwd
from railpulse.sources.db_openboards import (
    DbOpenBoardsClient,
    Kind,
    parse_board,
    truncated_types,
)
from railpulse.sources.stations import read_stations

log = logging.getLogger("railpulse.profiling")

SAMPLES = Path("data/samples")
REPORT = Path("docs/profiling/profile-report.md")

# Five busy hubs: enough variety (ICE, regional, S-Bahn) for a profile.
DB_STATIONS = {
    "8000105": "Frankfurt(Main)Hbf",
    "8000261": "München Hbf",
    "8002549": "Hamburg Hbf",
    "8000207": "Köln Hbf",
    "8011160": "Berlin Hbf",
}
# DWD stations at the nearest airports (they measure every hour, every product).
DWD_STATIONS = ["01420", "01262", "01975", "02667", "00433"]


def fetch() -> None:
    """Download live samples, saving every response unchanged."""
    db_dir = SAMPLES / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    start = now - timedelta(minutes=60)  # the last hour has REAL times, the rest forecasts
    with DbOpenBoardsClient() as client:
        for eva in DB_STATIONS:
            for kind in ("arrivals", "departures"):
                raw = client.fetch_board(kind, eva, start, duration_min=180)
                (db_dir / f"{eva}_{kind}_{now:%Y%m%dT%H%M}Z.json").write_bytes(raw)
            log.info("DB %s: arrivals + departures saved", eva)

    dwd_dir = SAMPLES / "dwd"
    dwd_dir.mkdir(parents=True, exist_ok=True)
    for product in dwd.PRODUCTS:
        url = dwd.station_list_url(product)
        (dwd_dir / url.rsplit("/", 1)[1]).write_bytes(dwd.download(url))
        for station in DWD_STATIONS:
            url = dwd.zip_url(product, station)
            (dwd_dir / url.rsplit("/", 1)[1]).write_bytes(dwd.download(url))
            log.info("DWD %s %s saved", product, station)


def _db_profiles() -> list[DatasetProfile]:
    files = sorted((SAMPLES / "db").glob("*.json"))
    rows = []
    truncated: set[str] = set()
    for f in files:
        kind: Kind = "arrivals" if "_arrivals_" in f.name else "departures"
        raw = f.read_bytes()
        truncated.update(truncated_types(raw))
        rows += [asdict(e) | {"delay_min": e.delay_min} for e in parse_board(raw, kind)]
    if not rows:
        return []
    df = pl.DataFrame(rows)
    p = profile_frame(df, "DB OpenBoards: arrivals + departures", ["journey_id", "eva", "kind"])
    for time_type, n in df["time_type"].value_counts().sort("time_type").iter_rows():
        p.notes.append(f"time_type {time_type}: {n:,} events.")
    late = df.filter(pl.col("delay_min") >= 6).height  # DB punctuality: < 6 min counts on time
    p.notes.append(f"{late:,} of {df.height:,} events are 6+ minutes late.")
    p.notes.append(f"{int(df['is_cancelled'].sum()):,} cancelled events.")
    changed = df.filter(pl.col("platform") != pl.col("planned_platform")).height
    p.notes.append(f"{changed:,} platform changes.")
    if truncated:
        p.notes.append(f"Truncated by the 50-entry cap: {sorted(truncated)}; use shorter windows.")
    return [p]


def _station_profile() -> list[DatasetProfile]:
    files = sorted((SAMPLES / "stations").glob("*.[cC][sS][vV]"))
    if not files:
        log.warning("no station CSV in %s: download it first", SAMPLES / "stations")
        return []
    good, bad = read_stations(files[-1].read_bytes())
    df = pl.DataFrame([asdict(s) for s in good])
    p = profile_frame(df, f"DB stations: {files[-1].name}", ["eva"])
    p.notes.append(f"{len(bad):,} rows rejected (kept with reason, never dropped silently).")
    ds100_dupes = int(df["ds100"].is_duplicated().sum())
    p.notes.append(f"{ds100_dupes:,} rows share a DS100 code with another row.")
    return [p]


def _dwd_profiles() -> list[DatasetProfile]:
    rows = [
        asdict(o)
        for product in dwd.PRODUCTS
        for f in sorted((SAMPLES / "dwd").glob(f"stundenwerte_{dwd.PRODUCTS[product][1]}_*.zip"))
        for o in dwd.parse_product_zip(f.read_bytes(), product)
    ]
    if not rows:
        return []
    df = pl.DataFrame(rows)
    p = profile_frame(df, "DWD hourly observations", ["station_id", "observed_at_utc", "product"])
    first, last = df["observed_at_utc"].min(), df["observed_at_utc"].max()
    p.notes.append(f"Covers {first!s} to {last!s} (UTC).")
    return [p]


def _history_profile() -> list[DatasetProfile]:
    files = sorted((SAMPLES / "history").glob("*.parquet"))
    if not files:
        log.warning("no history parquet in %s: download one month first", SAMPLES / "history")
        return []
    lf = pl.scan_parquet(files)
    total = lf.select(pl.len()).collect().item()
    sample = lf.head(1_000_000).collect()  # profile a slice; count the whole file
    p = profile_frame(sample, "History: piebro/deutsche-bahn-data (first 1M rows)", ["id"])
    p.notes.append(f"Full file(s) hold {total:,} rows: this is the Spark-scale source.")
    if "delay_in_min" in sample.columns:
        q = sample["delay_in_min"].quantile(0.95)
        p.notes.append(f"95th percentile delay in the slice: {q} min.")
    return [p]


def report() -> None:
    """Profile every sample and write the Markdown report."""
    profiles = _db_profiles() + _station_profile() + _dwd_profiles() + _history_profile()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    head = (
        "# Source profiling report\n\n"
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `make profile-report`. "
        "Samples live in `data/samples/` (git-ignored).\n\n"
    )
    REPORT.write_text(head + "\n".join(to_markdown(p) for p in profiles), encoding="utf-8")
    log.info("wrote %s with %d sections", REPORT, len(profiles))


def main() -> None:
    """Entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="railpulse.profiling")
    parser.add_argument("command", choices=["fetch", "report"])
    {"fetch": fetch, "report": report}[parser.parse_args().command]()


if __name__ == "__main__":
    main()
