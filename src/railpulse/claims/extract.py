"""Change data capture: copy new change-table rows to the raw zone, in order, exactly once.

High-water mark = the highest change_id already landed (read from the file names in
raw), so a lost run or a crash never skips or repeats changes. Before reading, a short
SHARE lock waits for in-flight writes: without it, a transaction that took id 41 but
commits after id 42 was read would be skipped for ever (ADR-0005).
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import UTC, datetime

import psycopg
from psycopg.rows import dict_row

from railpulse.ingest.jobs import ROOT, RunManifest
from railpulse.ingest.store import RawStore

PREFIX = f"{ROOT}/claims/changes/"
BATCH = 50_000
_RANGE = re.compile(r"changes_(\d{12})_(\d{12})\.jsonl$")


def change_path(ts: datetime, first: int, last: int) -> str:
    """``landing/claims/changes/date=2026-12-15/changes_000000000001_000000000420.jsonl``."""
    return f"{PREFIX}date={ts:%Y-%m-%d}/changes_{first:012d}_{last:012d}.jsonl"


def high_water_mark(store: RawStore) -> int:
    """Highest change_id already in raw; 0 before the first run."""
    marks = [int(m.group(2)) for p in store.list_paths(PREFIX) if (m := _RANGE.search(p))]
    return max(marks, default=0)


def safe_upper_bound(conn: psycopg.Connection) -> int:
    """Highest change_id whose transaction has committed, with nothing missing below it."""
    with conn.transaction():
        conn.execute("SET LOCAL lock_timeout = '30s'")
        conn.execute("LOCK TABLE claims.change_log IN SHARE MODE")
        row = conn.execute("SELECT coalesce(max(change_id), 0) FROM claims.change_log").fetchone()
    return int(row[0]) if row else 0  # lock released here; writers continue


def _jsonl(rows: list[dict[str, object]]) -> bytes:
    return "".join(json.dumps(r, default=str, ensure_ascii=False) + "\n" for r in rows).encode()


def extract_changes(
    conn: psycopg.Connection, store: RawStore, now: datetime | None = None, batch: int = BATCH
) -> RunManifest:
    """Land every committed change after the high-water mark, ``batch`` rows per file."""
    now = now or datetime.now(UTC)
    m = RunManifest(source="claims_cdc", slot_utc=now.isoformat(), started_at_utc=now.isoformat())
    hwm = high_water_mark(store)
    upper = safe_upper_bound(conn)
    m.notes.append(f"high_water_mark={hwm} upper={upper}")
    while hwm < upper:
        with conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute(
                "SELECT change_id, table_name, op, pk, row_data, changed_at, tx_id::text AS tx_id "
                "FROM claims.change_log WHERE change_id > %s AND change_id <= %s "
                "ORDER BY change_id LIMIT %s",
                (hwm, upper, batch),
            ).fetchall()
        if not rows:  # only rolled-back ids left in the range
            break
        first, last = int(rows[0]["change_id"]), int(rows[-1]["change_id"])
        data = _jsonl(rows)
        store.write(change_path(now, first, last), data)
        m.requested += len(rows)
        m.landed += 1
        m.bytes_landed += len(data)
        hwm = last
    m.finished_at_utc = datetime.now(UTC).isoformat()
    store.write(f"{ROOT}/_runs/claims_cdc/date={now:%Y-%m-%d}/{now:%Y%m%dT%H%M%SZ}.json",
                json.dumps(asdict(m)).encode())  # fmt: skip
    return m
