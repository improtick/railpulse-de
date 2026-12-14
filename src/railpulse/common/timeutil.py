"""Time helpers shared by every layer.

Rule for the whole project: store timestamps in UTC, derive the German
service day (Betriebstag) in Europe/Berlin only when we need it.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


def to_utc(ts: datetime) -> datetime:
    """Return ``ts`` in UTC; naive input is rejected because its zone is unknowable."""
    if ts.tzinfo is None:
        raise ValueError("naive datetime: attach a time zone before converting")
    return ts.astimezone(UTC)


def parse_db_timestamp(raw: str) -> datetime:
    """Parse the DB Timetables format ``YYMMddHHmm`` (Berlin local time) into UTC.

    The API sends local wall-clock time without an offset, so DST is resolved here.
    During the autumn fall-back hour the earlier (summer-time) instant is chosen.
    """
    local = datetime.strptime(raw, "%y%m%d%H%M").replace(tzinfo=BERLIN)  # noqa: DTZ007
    return local.astimezone(UTC)


def service_day(ts_utc: datetime) -> date:
    """Return the Berlin calendar day a UTC instant belongs to (our fact grain's day)."""
    return to_utc(ts_utc).astimezone(BERLIN).date()
