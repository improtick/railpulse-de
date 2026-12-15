"""Databricks job task: fail (and alert) when a live source has stopped landing."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime

from pyspark.sql import SparkSession

from railpulse.bronze.freshness import LAST_OK_SQL, stale_sources


def main() -> None:
    """Print the age of every source and fail if one is over its limit."""
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", required=True)
    a = p.parse_args()

    spark = SparkSession.builder.getOrCreate()
    rows = spark.sql(LAST_OK_SQL.format(catalog=a.catalog)).collect()
    last_ok = {r["source"]: datetime.fromtimestamp(r["last_ok_epoch"], UTC) for r in rows}
    now = datetime.now(UTC)
    for source, seen in sorted(last_ok.items()):
        age = (now - seen).total_seconds() / 60
        print(f"{source:<12} last ok {seen:%Y-%m-%d %H:%M} UTC ({age:.0f} min ago)")
    problems = stale_sources(last_ok, now)
    if problems:
        raise RuntimeError("Stale sources:\n" + "\n".join(problems))
    print("All live sources are fresh.")


if __name__ == "__main__":
    main()
