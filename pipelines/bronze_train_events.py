"""Databricks job: Event Hubs to bronze Delta tables, then stop (Trigger.AvailableNow).

Run it as often as freshness needs (Airflow every 15 min later); each run continues
exactly where the checkpoints stopped. ``--replay`` rebuilds steps 2-4 from the raw
Kafka table, e.g. after a contract fix: dead letters become events again.
"""

from __future__ import annotations

import argparse

from databricks.sdk.runtime import dbutils
from pyspark.sql import SparkSession

from railpulse.streaming import bronze
from railpulse.streaming.contract import schema_json


def main() -> None:
    """Run the four bronze steps in order."""
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", required=True)
    p.add_argument("--fqdn", required=True, help="Event Hubs namespace host name")
    p.add_argument("--credential", default="rpde_eventhubs")
    p.add_argument("--topic", default="train-changes")
    p.add_argument("--group", default="databricks-bronze")
    p.add_argument("--replay", action="store_true")
    a = p.parse_args()

    spark = SparkSession.builder.getOrCreate()
    t = f"{a.catalog}.bronze"
    ck = f"/Volumes/{a.catalog}/ops/checkpoints/train_events"

    if a.replay:
        for name in ("events", "dlq", "windows"):
            dbutils.fs.rm(f"{ck}/{name}", True)
        for table in ("train_events", "train_events_dlq", "train_delay_15m"):
            spark.sql(f"DROP TABLE IF EXISTS {t}.{table}")

    kafka = (
        spark.readStream.format("kafka")
        .options(**bronze.kafka_options(a.fqdn, a.topic, a.credential, a.group))
        .load()
    )
    bronze.run_available_now(bronze.raw_records(kafka), f"{t}.train_events_raw", f"{ck}/raw")

    decoded = bronze.decode(spark.readStream.table(f"{t}.train_events_raw"), schema_json())
    bronze.run_available_now(bronze.good_events(decoded), f"{t}.train_events", f"{ck}/events")
    bronze.run_available_now(bronze.dead_letters(decoded), f"{t}.train_events_dlq", f"{ck}/dlq")

    events = spark.readStream.table(f"{t}.train_events")
    bronze.run_available_now(bronze.delay_windows(events), f"{t}.train_delay_15m", f"{ck}/windows")

    for table in ("train_events_raw", "train_events", "train_events_dlq", "train_delay_15m"):
        rows = spark.table(f"{t}.{table}").count()
        print(f"{t}.{table}: {rows} rows")


if __name__ == "__main__":
    main()
