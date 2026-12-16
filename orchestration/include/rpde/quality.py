"""The gold row checks the quality DAG runs for one service day (pure logic, tested)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class GoldCheck:
    """One fact table and how its rows are tied to a service day."""

    table: str
    date_column: str
    required: bool  # True: zero rows for the day fails the run; False: reported only


# Stop events and station-days must exist for every service day. Weather comes from DWD
# once a day with a lag, and claims depend on passengers, so those are reported, not gated.
GOLD_CHECKS = (
    GoldCheck("fct_stop_event", "date_key", required=True),
    GoldCheck("fct_station_day", "date_key", required=True),
    GoldCheck("fct_weather_hourly", "date_key", required=False),
    GoldCheck("fct_claim", "submitted_date_key", required=False),
    GoldCheck("fct_claim_backlog_day", "date_key", required=False),
)


def date_key(service_day: str) -> int:
    """``2026-12-15`` -> ``20261215``, the integer key of dim_date."""
    return int(date.fromisoformat(service_day).strftime("%Y%m%d"))


def count_sql(catalog: str, check: GoldCheck, service_day: str) -> str:
    """Rows of one fact table for one service day.

    Table and column names come from GOLD_CHECKS (code, not input) and the day is parsed
    into an integer first, so nothing user-supplied reaches the SQL text.
    """
    key = date_key(service_day)
    return (
        f"SELECT count(*) FROM {catalog}.gold.{check.table} "  # noqa: S608
        f"WHERE {check.date_column} = {key}"
    )


def evaluate(results: list[dict[str, object]]) -> tuple[list[str], list[str]]:
    """Split the mapped results into Slack lines and failures (required table, 0 rows)."""
    lines, failures = [], []
    for r in sorted(results, key=lambda r: str(r["table"])):
        rows = int(str(r["rows"]))
        icon = "✅" if rows > 0 else ("❌" if r["required"] else "⚠️")
        lines.append(f"{icon} {r['table']}: {rows:,} rows")
        if icon == "❌":
            failures.append(str(r["table"]))
    return lines, failures
