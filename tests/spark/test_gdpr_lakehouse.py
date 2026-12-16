"""GDPR erasure on local Spark + Delta: deletes, the log, quarantine expiry, purge + vacuum.

``gold.dim_customer`` is left out here: its key uses Databricks' ``secret()`` function,
which local Spark does not have. Missing tables count as 0 rows, like a new catalog.
"""

# ruff: noqa: S608 - test SQL with fixed values

import json

import pytest

pytest.importorskip("pyspark")

from railpulse.gdpr import lakehouse  # noqa: E402
from railpulse.gdpr.request import ErasureRequest  # noqa: E402

CAT = "spark_catalog"
REQ = ErasureRequest("r1", 7, 9, "request", "2026-12-17T10:00:00+00:00")


@pytest.fixture
def tables(spark):
    for schema in ("bronze", "silver", "ops"):
        spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CAT}.{schema}")
    for t in ("bronze.claims_changes", "bronze.quarantine", "silver.customer",
              "silver.snap_customer", "ops.erasure_log"):  # fmt: skip
        spark.sql(f"DROP TABLE IF EXISTS {CAT}.{t}")
    changes = [
        (1, "customer", 7, '{"email": "anna@example.com"}'),
        (2, "customer", 8, '{"email": "ben@example.com"}'),
        (3, "ticket", 30, '{"customer_id": 7}'),
        (9, "customer", 7, '{"email": "customer-7@erased.invalid"}'),
    ]
    spark.createDataFrame(
        changes, "change_id BIGINT, table_name STRING, pk BIGINT, row_data STRING"
    ).write.format("delta").saveAsTable(f"{CAT}.bronze.claims_changes")
    anna_bad = json.dumps({"table_name": "customer", "pk": 7, "row_data": "anna"})
    ben_bad = json.dumps({"table_name": "customer", "pk": 8, "row_data": "ben"})
    spark.sql(
        f"CREATE TABLE {CAT}.bronze.quarantine (source STRING, payload STRING, "
        "ingested_ts TIMESTAMP) USING DELTA"
    )
    spark.sql(
        f"INSERT INTO {CAT}.bronze.quarantine VALUES "
        f"('claims_changes', '{anna_bad}', current_timestamp()), "
        f"('claims_changes', '{ben_bad}', current_timestamp()), "
        "('openboards_arrivals', '{}', current_timestamp() - INTERVAL 40 DAYS)"
    )
    for t in ("silver.customer", "silver.snap_customer"):
        spark.createDataFrame([(7, "h7"), (8, "h8")], "customer_id BIGINT, customer_hash STRING") \
            .write.format("delta").saveAsTable(f"{CAT}.{t}")  # fmt: skip
    return spark


def _count(spark, table, where="true"):
    return spark.sql(f"SELECT count(*) AS n FROM {CAT}.{table} WHERE {where}").first()["n"]


def test_erase_log_expire_purge(tables):
    spark = tables
    lakehouse.setup(spark, CAT)
    assert lakehouse.pending([REQ], lakehouse.done_ids(spark, CAT)) == [REQ]

    counts = lakehouse.erase(spark, CAT, REQ)
    assert counts == {
        "gold.dim_customer": 0,  # no such table here
        "silver.snap_customer": 1,
        "silver.customer": 1,
        "bronze.claims_changes": 1,  # the anonymised row 9 stays
        "bronze.quarantine": 1,
    }
    assert _count(spark, "bronze.claims_changes", "pk = 7") == 1
    assert _count(spark, "bronze.claims_changes", "pk = 8 OR table_name = 'ticket'") == 2
    assert _count(spark, "silver.customer", "customer_id = 7") == 0

    lakehouse.log(spark, CAT, REQ, counts, run_id="42")
    assert lakehouse.done_ids(spark, CAT) == {"r1"}
    assert lakehouse.pending([REQ], lakehouse.done_ids(spark, CAT)) == []
    assert lakehouse.erase(spark, CAT, REQ)["silver.customer"] == 0  # a re-run is harmless

    assert lakehouse.expire_quarantine(spark, CAT) == 1  # only the 40-day-old row
    assert _count(spark, "bronze.quarantine") == 1

    vacuumed = lakehouse.purge(spark, CAT, {"bronze.claims_changes", "bronze.quarantine"})
    assert vacuumed == [
        "silver.snap_customer",
        "silver.customer",
        "bronze.claims_changes",
        "bronze.quarantine",
    ]
