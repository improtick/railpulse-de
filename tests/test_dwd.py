import io
import zipfile
from datetime import UTC, date, datetime

from railpulse.sources.dwd import (
    nearest_active,
    parse_product_zip,
    parse_station_list,
    zip_url,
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
    "01262 19920517 20261214     446     48.3477   11.8134 München-Flughafen   Bayern    Frei\n"
    "03379 19540101 20101231     515     48.1632   11.5429 München-Stadt       Bayern    Frei\n"
)


def _station_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Metadaten_Geographie_01420.txt", "ignored")
        zf.writestr("produkt_tu_stunde_20250601_20261213_01420.txt", PRODUCT.encode("latin-1"))
    return buf.getvalue()


def test_zip_url_pads_station_id() -> None:
    assert zip_url("air_temperature", "1420").endswith(
        "/hourly/air_temperature/recent/stundenwerte_TU_01420_akt.zip"
    )


def test_parse_zip_handles_utc_and_missing_values() -> None:
    obs = parse_product_zip(_station_zip(), "air_temperature")
    assert obs[0].station_id == "01420"
    assert obs[0].observed_at_utc == datetime(2026, 12, 14, 0, tzinfo=UTC)
    assert obs[0].value == 2.4
    assert obs[1].value is None  # -999 means "not measured", never a real -999 degrees


def test_station_list_keeps_umlauts_and_names_with_spaces() -> None:
    stations = parse_station_list(STATION_LIST.encode("latin-1"))
    assert stations[0].name == "Frankfurt/Main"
    assert stations[1].name == "München-Flughafen"
    assert stations[1].state == "Bayern"
    assert stations[1].height_m == 446


def test_nearest_active_skips_closed_stations() -> None:
    stations = parse_station_list(STATION_LIST.encode("latin-1"))
    # München Hbf: München-Stadt is closer but closed since 2010, so the airport wins
    best = nearest_active(stations, 48.140232, 11.558335, active_since=date(2026, 12, 1))
    assert best.station_id == "01262"
    assert stations[2].active_until == date(2010, 12, 31)
