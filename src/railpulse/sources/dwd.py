"""Reader for DWD hourly climate observations (Climate Data Center open data).

Quirks handled here: one zip per station, ``;`` separator with padded
values, ``-999`` meaning missing, ``MESS_DATUM`` as ``YYYYMMDDHH`` in UTC,
and the station list as a fixed-width Latin-1 text file.
"""

from __future__ import annotations

import csv
import io
import math
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime

import httpx

BASE = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly"
MISSING = -999.0

# product -> (folder, file code, value column)
PRODUCTS = {
    "air_temperature": ("air_temperature", "TU", "TT_TU"),
    "precipitation": ("precipitation", "RR", "R1"),
}


@dataclass(frozen=True, slots=True)
class Observation:
    """One hourly measurement for one weather station."""

    station_id: str
    observed_at_utc: datetime
    product: str
    value: float | None
    quality_level: int | None


def zip_url(product: str, station_id: str) -> str:
    """URL of the 'recent' zip (about the last 500 days) for one station."""
    folder, code, _ = PRODUCTS[product]
    return f"{BASE}/{folder}/recent/stundenwerte_{code}_{station_id:0>5}_akt.zip"


def station_list_url(product: str) -> str:
    """URL of the fixed-width station description file for a product."""
    folder, code, _ = PRODUCTS[product]
    return f"{BASE}/{folder}/recent/{code}_Stundenwerte_Beschreibung_Stationen.txt"


def download(url: str) -> bytes:
    """Fetch one file; DWD needs no auth and publishes no rate limit."""
    response = httpx.get(url, timeout=60.0, follow_redirects=True)
    response.raise_for_status()
    return response.content


def _value(raw: str) -> float | None:
    number = float(raw.strip())
    return None if number == MISSING else number


def parse_product_zip(raw_zip: bytes, product: str) -> list[Observation]:
    """Read the ``produkt_*.txt`` file inside a station zip into observations."""
    _, _, value_col = PRODUCTS[product]
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
        name = next(n for n in zf.namelist() if n.startswith("produkt_"))
        text = zf.read(name).decode("latin-1")

    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    reader.fieldnames = [f.strip() for f in reader.fieldnames or []]
    quality_col = next(f for f in reader.fieldnames if f.startswith("QN"))
    out: list[Observation] = []
    for row in reader:
        quality = row[quality_col].strip()
        out.append(
            Observation(
                station_id=row["STATIONS_ID"].strip().zfill(5),
                observed_at_utc=datetime.strptime(row["MESS_DATUM"].strip(), "%Y%m%d%H").replace(
                    tzinfo=UTC
                ),
                product=product,
                value=_value(row[value_col]),
                quality_level=None if quality == "-999" else int(quality),
            )
        )
    return out


@dataclass(frozen=True, slots=True)
class WeatherStation:
    """A DWD station from the description file."""

    station_id: str
    name: str
    state: str
    lat: float
    lon: float
    height_m: int
    active_until: date


def parse_station_list(raw: bytes) -> list[WeatherStation]:
    """Parse the fixed-width station list (header line, dashed line, then rows).

    Names can contain spaces, so we split the numeric columns off the left and
    the state (Bundesland) off the right instead of cutting at fixed offsets.
    """
    lines = raw.decode("latin-1").splitlines()[2:]
    out: list[WeatherStation] = []
    for line in lines:
        parts = line.split()
        if len(parts) < 8:
            continue
        # id, from, to, height, lat, lon, name..., state, (newer files add "Abgabe")
        tail = parts[6:]
        if tail[-1] == "Frei":
            tail = tail[:-1]
        out.append(
            WeatherStation(
                station_id=parts[0].zfill(5),
                name=" ".join(tail[:-1]),
                state=tail[-1],
                lat=float(parts[4]),
                lon=float(parts[5]),
                height_m=int(parts[3]),
                active_until=date.fromisoformat(parts[2]),  # YYYYMMDD is valid ISO basic
            )
        )
    return out


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine); good enough to pick the nearest station."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def nearest_active(
    stations: list[WeatherStation], lat: float, lon: float, active_since: date
) -> WeatherStation:
    """Closest station that still reported on or after ``active_since``."""
    active = [s for s in stations if s.active_until >= active_since]
    if not active:
        raise ValueError("no active DWD station in the list")
    return min(active, key=lambda s: distance_km(lat, lon, s.lat, s.lon))
