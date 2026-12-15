import codecs

import pytest

from railpulse.sources.stations import german_float, read_stations

HEADER = "EVA_NR;DS100;IFOPT;NAME;Verkehr;Laenge;Breite;Betreiber_Name;Betreiber_Nr;Status\n"
ROWS = (
    "8000105;FF;de:06412:10;Frankfurt(Main)Hbf;FV;8,663789;50,107145;DB InfraGO AG;1866;\n"
    "8000261;MH;de:09162:100;München Hbf;FV;11,558339;48,140229;DB InfraGO AG;4234;\n"
    "abc;XX;;Broken Row;RV;1,0;2,0;;;\n"
)


def test_german_decimal_comma() -> None:
    assert german_float("8,663789") == pytest.approx(8.663789)
    assert german_float("8.663789") == pytest.approx(8.663789)


def test_old_windows_1252_file_keeps_umlauts_and_quarantines_bad_rows() -> None:
    good, bad = read_stations((HEADER + ROWS).encode("cp1252"))
    assert [s.name for s in good] == ["Frankfurt(Main)Hbf", "München Hbf"]
    assert good[0].lat == pytest.approx(50.107145)
    assert len(bad) == 1
    assert bad[0].line_no == 4
    assert "EVA_NR" in bad[0].reason


def test_utf8_bom_and_lowercase_headers() -> None:
    raw = codecs.BOM_UTF8 + (HEADER.lower() + ROWS).encode("utf-8")
    good, _ = read_stations(raw)
    assert good[1].name == "München Hbf"


def test_missing_column_fails_loudly() -> None:
    with pytest.raises(ValueError, match="missing columns"):
        read_stations(b"EVA_NR;NAME\n1;x\n")
