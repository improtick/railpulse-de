"""Is every live source still landing? Checked after each bronze run; a miss fails the job.

A run counts as successful when it landed something or had nothing to land
(``requested = 0``); a run where every request failed does not.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta

# Allowed age of the last successful landing run, from the schedules in function_app.py.
LIMITS: dict[str, timedelta] = {
    "openboards": timedelta(minutes=15),  # every 2 min
    "eventhubs": timedelta(minutes=15),  # with every openboards run
    "dwd": timedelta(hours=26),  # daily 05:30 UTC
    "stations": timedelta(hours=26),  # daily 06:00 UTC (skips when unchanged, still a run)
    "history": timedelta(hours=26),  # daily 06:15 UTC
}
# claims_cdc runs from the laptop when you run it, so it is reported but never alerts.

LAST_OK_SQL = """
SELECT source, unix_timestamp(max(finished_at_utc)) AS last_ok_epoch  -- time zone proof
FROM {catalog}.ops.ingest_runs
WHERE requested = 0 OR failed < requested
GROUP BY source
"""


def stale_sources(
    last_ok: Mapping[str, datetime | None],
    now: datetime,
    limits: Mapping[str, timedelta] = LIMITS,
) -> list[str]:
    """One message per source that is late or has never landed; empty when all is fresh."""
    problems = []
    for source, limit in limits.items():
        seen = last_ok.get(source)
        if seen is None:
            problems.append(f"{source}: no successful landing run yet")
        elif now - seen > limit:
            problems.append(f"{source}: last successful run {seen:%Y-%m-%d %H:%M} UTC, "
                            f"{(now - seen) // timedelta(minutes=1)} min ago (limit "
                            f"{limit // timedelta(minutes=1)} min)")  # fmt: skip
    return problems
