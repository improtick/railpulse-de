"""Bronze parsers and freshness rules: pure Python, no Spark needed."""

import io
import zipfile
from datetime import UTC, date, datetime, timedelta

from railpulse.bronze.freshness import stale_sources
from railpulse.bronze.parsers import (
    output_schema,
    parse_dwd_station_list,
    parse_dwd_zip,
    parse_stations,
)
from railpulse.bronze.sources import GROUPS, SPECS

STATIONS_CSV = (
    b"EVA_NR;DS100;IFOPT;NAME;Verkehr;Laenge;Breite\n"
    b"8000105;FF;de:06412:10;Frankfurt(Main)Hbf;FV;8,663789;50,107145\n"
    b"abc;XX;;Broken;RV;1,0;2,0\n"
)
PRODUCT = (
    "STATIONS_ID;MESS_DATUM;QN_9;TT_TU;RF_TU;eor\n"
    "       1420;2026121400;    3;   2.4;  91.0;eor\n"
    "       1420;2026121401;    3;-999;  92.0;eor\n"
)
STATION_LIST = (
    "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland\n"
    "----------- --------- --------- ------------- --------- --------- ------------ ----------\n"
    "01420 19490101 20261214     100     50.0259    8.5213 Frankfurt/Main      Hessen    Frei\n"
).encode("latin-1")
DWD = "/Volumes/rpde_raw/landing/raw/dwd/air_temperature/date=2026-12-15/"


def _zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("produkt_tu_stunde_20250601_20261213_01420.txt", PRODUCT.encode("latin-1"))
    return buf.getvalue()


def test_every_spec_belongs_to_one_group_and_parsers_exist() -> None:
    grouped = [name for names in GROUPS.values() for name in names]
    assert sorted(grouped) == sorted(SPECS)
    for spec in SPECS.values():
        if spec.fmt == "binaryFile" and spec.parser != "parquet":  # parquet: see arrow.py
            assert "_quarantine_reason STRING" in output_schema(spec.parser)


def test_stations_keep_version_and_quarantine_bad_rows() -> None:
    rows = parse_stations("/x/stations/sha=ab12/D_Bahnhof_2020_alle.CSV", STATIONS_CSV)
    good = [r for r in rows if "_quarantine_reason" not in r]
    bad = [r for r in rows if "_quarantine_reason" in r]
    assert good[0]["eva"] == "8000105" and good[0]["lat"] == 50.107145
    assert good[0]["version_sha"] == "ab12"
    assert bad[0]["line_no"] == 3 and "not numeric" in str(bad[0]["_quarantine_reason"])
    assert "Broken" in str(bad[0]["_payload"])


def test_stations_file_without_required_columns_is_one_quarantine_row() -> None:
    rows = parse_stations("/x/stations/sha=ab12/s.csv", b"EVA_NR;NAME\n1;x\n")
    assert len(rows) == 1 and "missing columns" in str(rows[0]["_quarantine_reason"])


def test_dwd_zip_rows_are_naive_utc_with_product_from_path() -> None:
    rows = parse_dwd_zip(DWD + "stundenwerte_TU_01420_akt.zip", _zip())
    assert len(rows) == 2
    assert rows[0]["product"] == "air_temperature"
    assert rows[0]["observed_at_utc"] == datetime(2026, 12, 14, 0, 0)  # noqa: DTZ001
    assert rows[1]["value"] is None  # -999 = missing


def test_broken_zip_is_quarantined_not_fatal() -> None:
    rows = parse_dwd_zip(DWD + "stundenwerte_TU_01420_akt.zip", b"not a zip")
    assert len(rows) == 1 and str(rows[0]["_quarantine_reason"]).startswith("unreadable zip")


def test_dwd_station_list() -> None:
    rows = parse_dwd_station_list(DWD + "TU_Stundenwerte_Beschreibung_Stationen.txt", STATION_LIST)
    assert rows == [{
        "product": "air_temperature", "station_id": "01420", "name": "Frankfurt/Main",
        "state": "Hessen", "lat": 50.0259, "lon": 8.5213, "height_m": 100,
        "active_until": date(2026, 12, 14),
    }]  # fmt: skip


NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def test_fresh_sources_give_no_problems() -> None:
    last = {s: NOW - timedelta(minutes=5) for s in ("openboards", "eventhubs")}
    last |= {s: NOW - timedelta(hours=6) for s in ("dwd", "stations", "history")}
    assert stale_sources(last, NOW) == []


def test_stopped_landing_and_missing_source_are_reported() -> None:
    last = {"openboards": NOW - timedelta(hours=2), "eventhubs": NOW, "dwd": NOW,
            "stations": NOW}  # fmt: skip
    problems = stale_sources(last, NOW)
    assert problems == [
        "openboards: last successful run 2026-12-15 10:00 UTC, 120 min ago (limit 15 min)",
        "history: no successful landing run yet",
    ]
