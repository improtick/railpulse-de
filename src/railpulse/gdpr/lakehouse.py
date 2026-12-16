"""The Databricks side of an erasure, run per catalog by the ``rpde-gdpr`` job.

For each new request: delete the customer from gold and silver, delete its personal CDC
rows from bronze (the anonymised row stays) and from the quarantine. Quarantine rows
older than 30 days go too (Löschkonzept). Then the deleted rows are removed from the
files (``REORG ... APPLY (PURGE)``: with deletion vectors a DELETE only marks rows) and
``VACUUM`` deletes old file versions after the 7-day retention, so time travel cannot
bring the data back. Erasure is logical at once and physical within 8 days.
"""

# SQL text is built only from a checked catalog name, fixed table names and integers.
# ruff: noqa: S608

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from railpulse.bronze.sources import LANDING
from railpulse.gdpr.request import ErasureRequest

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

REQUESTS = f"{LANDING}/gdpr/requests"
QUARANTINE_DAYS = 30
# Every table that holds personal or pseudonymised customer data.
PII_TABLES = (
    "gold.dim_customer",
    "silver.snap_customer",
    "silver.customer",
    "bronze.claims_changes",
    "bronze.quarantine",
)
LOG_DDL = """
    request_id STRING, reason STRING, received_utc TIMESTAMP,
    table_name STRING, rows_deleted BIGINT, erased_ts TIMESTAMP, run_id STRING"""
_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


def checked(catalog: str) -> str:
    """The catalog name, if it is a plain identifier (it is pasted into SQL)."""
    if not _NAME.match(catalog):
        raise ValueError(f"not a catalog name: {catalog!r}")
    return catalog


def customer_hash_sql(customer_id: int) -> str:
    """The silver/gold customer key, the same formula as dbt's pseudonymise macro."""
    return f"sha2(concat(secret('rpde', 'pii_salt'), '|', '{int(customer_id)}'), 256)"


def erase_statements(catalog: str, r: ErasureRequest) -> list[tuple[str, str]]:
    """(table, DELETE) for one request, gold first so a failed run leaves no orphan facts."""
    c, k = int(r.customer_id), int(r.keep_from_change_id)
    t = {name: f"{checked(catalog)}.{name}" for name in PII_TABLES}
    return [
        (
            "gold.dim_customer",
            f"DELETE FROM {t['gold.dim_customer']} WHERE customer_hash = {customer_hash_sql(c)}",
        ),
        (
            "silver.snap_customer",
            f"DELETE FROM {t['silver.snap_customer']} WHERE customer_id = {c}",
        ),
        ("silver.customer", f"DELETE FROM {t['silver.customer']} WHERE customer_id = {c}"),
        (
            "bronze.claims_changes",
            f"DELETE FROM {t['bronze.claims_changes']} "
            f"WHERE table_name = 'customer' AND pk = {c} AND change_id < {k}",
        ),
        (
            "bronze.quarantine",
            f"DELETE FROM {t['bronze.quarantine']} WHERE source = 'claims_changes' "
            "AND get_json_object(payload, '$.table_name') = 'customer' "
            f"AND try_cast(get_json_object(payload, '$.pk') AS BIGINT) = {c}",
        ),
    ]


def read_requests(folder: str = REQUESTS) -> list[ErasureRequest]:
    """Every request file in the landing volume, oldest first; none if the folder is new."""
    root = Path(folder)
    if not root.is_dir():
        return []
    return [ErasureRequest.from_json(p.read_bytes()) for p in sorted(root.glob("*.json"))]


def pending(requests: Iterable[ErasureRequest], done: set[str]) -> list[ErasureRequest]:
    """Requests this catalog has not carried out yet."""
    return [r for r in requests if r.request_id not in done]


def setup(spark: SparkSession, catalog: str) -> None:
    """The erasure log: proof of what was erased when (accountability, Art. 5(2))."""
    table = f"{checked(catalog)}.ops.erasure_log"
    spark.sql(f"CREATE TABLE IF NOT EXISTS {table} ({LOG_DDL}) USING DELTA")


def done_ids(spark: SparkSession, catalog: str) -> set[str]:
    """Request ids already in the erasure log."""
    rows = spark.sql(f"SELECT DISTINCT request_id FROM {checked(catalog)}.ops.erasure_log")
    return {r["request_id"] for r in rows.collect()}


def _deleted(spark: SparkSession, sql: str) -> int:
    row = spark.sql(sql).first()
    return int(row["num_affected_rows"]) if row is not None else 0


def erase(spark: SparkSession, catalog: str, r: ErasureRequest) -> dict[str, int]:
    """Run one request; tables that do not exist yet count as 0 rows."""
    counts = {}
    for table, sql in erase_statements(catalog, r):
        exists = spark.catalog.tableExists(f"{catalog}.{table}")
        counts[table] = _deleted(spark, sql) if exists else 0
    return counts


def log(
    spark: SparkSession, catalog: str, r: ErasureRequest, counts: dict[str, int], run_id: str
) -> None:
    """One log row per table, written after all deletes: a failed run repeats the request."""
    now = datetime.now(UTC).replace(tzinfo=None)
    received = datetime.fromisoformat(r.received_utc).astimezone(UTC).replace(tzinfo=None)
    rows = [(r.request_id, r.reason, received, t, n, now, run_id) for t, n in counts.items()]
    df = spark.createDataFrame(rows, LOG_DDL)
    df.write.format("delta").mode("append").saveAsTable(f"{checked(catalog)}.ops.erasure_log")


def expire_quarantine(spark: SparkSession, catalog: str, days: int = QUARANTINE_DAYS) -> int:
    """Delete quarantine rows older than ``days``: payloads may hold personal data."""
    table = f"{checked(catalog)}.bronze.quarantine"
    if not spark.catalog.tableExists(table):
        return 0
    cutoff = f"current_timestamp() - INTERVAL {int(days)} DAYS"
    return _deleted(spark, f"DELETE FROM {table} WHERE ingested_ts < {cutoff}")


def purge(spark: SparkSession, catalog: str, rewritten: set[str]) -> list[str]:
    """Rewrite files of tables with deleted rows, then vacuum every PII table."""
    done = []
    for name in PII_TABLES:
        table = f"{checked(catalog)}.{name}"
        if not spark.catalog.tableExists(table):
            continue
        if name in rewritten:
            spark.sql(f"REORG TABLE {table} APPLY (PURGE)")
        spark.sql(f"VACUUM {table}")  # table retention: 7 days (delta default)
        done.append(name)
    return done


def summary(counts: dict[str, int]) -> str:
    """One log line per request."""
    return json.dumps(counts, sort_keys=True)
