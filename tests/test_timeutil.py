from datetime import UTC, date, datetime

import pytest

from railpulse.common.timeutil import parse_db_timestamp, service_day, to_utc


def test_parse_winter_time_is_utc_plus_1() -> None:
    assert parse_db_timestamp("2612141830") == datetime(2026, 12, 14, 17, 30, tzinfo=UTC)


def test_parse_summer_time_is_utc_plus_2() -> None:
    assert parse_db_timestamp("2607011830") == datetime(2026, 7, 1, 16, 30, tzinfo=UTC)


def test_service_day_crosses_midnight_in_berlin() -> None:
    # 23:30 UTC on 14 Dec is already 00:30 on 15 Dec in Berlin
    assert service_day(datetime(2026, 12, 14, 23, 30, tzinfo=UTC)) == date(2026, 12, 15)


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError, match="naive"):
        to_utc(datetime(2026, 12, 14, 12, 0))  # noqa: DTZ001
