"""Reader for the DB station master data CSV (Haltestellendaten).

Quirks handled here: ``;`` separator, decimal commas in coordinates,
UTF-8 with BOM in newer files but Windows-1252 in older ones, and
column names that change case between releases.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

REQUIRED = ("EVA_NR", "DS100", "NAME", "VERKEHR", "LAENGE", "BREITE")


@dataclass(frozen=True, slots=True)
class Station:
    """One station (Betriebsstelle) with its EVA number, DS100 code and coordinates."""

    eva: str
    ds100: str
    name: str
    traffic: str  # FV = long distance, RV = regional, nur DPN = only non-DB operators
    lon: float
    lat: float


@dataclass(frozen=True, slots=True)
class Rejected:
    """A row we could not read, kept with the reason so nothing is silently dropped."""

    line_no: int
    reason: str
    raw: dict[str, str]


def decode(raw: bytes) -> str:
    """Decode UTF-8 (with or without BOM), falling back to Windows-1252 for old files."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def german_float(value: str) -> float:
    """Parse ``"8,663789"`` as 8.663789 (German decimal comma); dots pass through."""
    return float(value.strip().replace(",", "."))


def read_stations(raw: bytes) -> tuple[list[Station], list[Rejected]]:
    """Parse the CSV into stations plus rejected rows."""
    reader = csv.DictReader(io.StringIO(decode(raw)), delimiter=";")
    reader.fieldnames = [f.strip().upper() for f in reader.fieldnames or []]
    missing = [c for c in REQUIRED if c not in reader.fieldnames]
    if missing:
        raise ValueError(f"station CSV is missing columns: {missing}")

    good: list[Station] = []
    bad: list[Rejected] = []
    for line_no, row in enumerate(reader, start=2):  # line 1 is the header
        try:
            eva = row["EVA_NR"].strip()
            if not eva.isdigit():
                raise ValueError("EVA_NR is not numeric")
            good.append(
                Station(
                    eva=eva,
                    ds100=row["DS100"].strip(),
                    name=row["NAME"].strip(),
                    traffic=row["VERKEHR"].strip(),
                    lon=german_float(row["LAENGE"]),
                    lat=german_float(row["BREITE"]),
                )
            )
        except (ValueError, AttributeError) as exc:
            bad.append(Rejected(line_no, str(exc), {k: v or "" for k, v in row.items()}))
    return good, bad
