"""Databricks job task: carry out GDPR erasure requests in one catalog, then purge.

Reads the request files the laptop side wrote to the landing volume, erases each new one
in this catalog (``ops.erasure_log`` remembers what is done), deletes quarantine rows past
30 days, rewrites the touched files and vacuums every table with customer data.
"""

from __future__ import annotations

import argparse

from pyspark.sql import SparkSession

from railpulse.gdpr import lakehouse


def main() -> None:
    """Erase, expire, purge."""
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", required=True)
    p.add_argument("--run-id", default="manual", help="{{job.run_id}} in the job")
    a = p.parse_args()

    spark = SparkSession.builder.getOrCreate()
    lakehouse.setup(spark, a.catalog)
    todo = lakehouse.pending(lakehouse.read_requests(), lakehouse.done_ids(spark, a.catalog))
    rewritten: set[str] = set()
    for request in todo:
        counts = lakehouse.erase(spark, a.catalog, request)
        lakehouse.log(spark, a.catalog, request, counts, a.run_id)
        rewritten |= {table for table, n in counts.items() if n}
        print(f"erased {request.request_id} ({request.reason}): {lakehouse.summary(counts)}")
    expired = lakehouse.expire_quarantine(spark, a.catalog)
    if expired:
        rewritten.add("bronze.quarantine")
    vacuumed = lakehouse.purge(spark, a.catalog, rewritten)
    print(f"requests done: {len(todo)}; quarantine rows expired: {expired}")
    print(f"purged: {sorted(rewritten)}; vacuumed: {vacuumed}")


if __name__ == "__main__":
    main()
