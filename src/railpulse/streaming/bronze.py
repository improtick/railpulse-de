"""Bronze for the live path: Event Hubs (Kafka endpoint) to Delta, exactly once.

Four incremental steps, each a Structured Streaming query with its own checkpoint:

1. ``train_events_raw``: Kafka records unchanged (bytes, headers, offsets). The stream's
   replay source once Event Hubs' 1-day retention has passed.
2. ``train_events``: decoded with the Avro contract, deduplicated on ``event_id`` within a
   1-hour watermark on ``observed_utc`` (one row per *version* of an event).
3. ``train_events_dlq``: records without the Avro content type or that fail to decode.
4. ``train_delay_15m``: 15-minute event-time windows per station and kind, with a
   30-minute watermark on ``effective_utc``; a window is written once it is final.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F  # noqa: N812 - Spark convention
from pyspark.sql.avro.functions import from_avro

AVRO_PREFIX = "avro/binary+"
DEDUP_WATERMARK = "1 hour"  # an unchanged event is re-sent for ~30 min, so 1 h covers it
LATE_WATERMARK = "30 minutes"  # REAL times arrive up to 20 min after the event (poll window)
WINDOW = "15 minutes"
ON_TIME_MIN = 6  # DB punctuality: less than 6 minutes late counts as on time


def kafka_options(fqdn: str, topic: str, credential: str, group: str) -> dict[str, str]:
    """Event Hubs Kafka endpoint with a Unity Catalog service credential (no keys).

    Offsets live in the checkpoint, not in the consumer group; the group is only how
    Event Hubs lists this reader.
    """
    return {
        "kafka.bootstrap.servers": f"{fqdn}:9093",
        "subscribe": topic,
        "databricks.serviceCredential": credential,
        "kafka.group.id": group,
        "startingOffsets": "earliest",  # first run reads everything still retained
        "includeHeaders": "true",
        "failOnDataLoss": "false",  # retention may expire between runs; raw keeps the copy
    }


def raw_records(kafka: DataFrame) -> DataFrame:
    """Keep the Kafka record as it came, plus when we ingested it."""
    return kafka.select(
        "topic",
        "partition",
        "offset",
        F.col("timestamp").alias("enqueued_ts"),
        "key",
        "value",
        "headers",
        F.current_timestamp().alias("ingested_ts"),
    )


CONTENT_TYPE_KEYS = ["content-type", "content_type", "contenttype"]  # spelling varies by client


def _content_type() -> Column:
    """The content-type header as text (Event Hubs sends AMQP system properties as UTF-8)."""
    match = F.filter("headers", lambda h: F.lower(h["key"]).isin(CONTENT_TYPE_KEYS))
    return F.when(F.size(match) > 0, F.decode(match[0]["value"], "UTF-8"))


def decode(raw: DataFrame, schema: str) -> DataFrame:
    """Decode with the contract; ``dlq_reason`` says why a record cannot be used."""
    content_type = _content_type()
    event = from_avro(F.col("value"), schema, {"mode": "PERMISSIVE"})
    reason = (
        F.when(content_type.isNull(), F.lit("missing_content_type"))
        .when(~content_type.startswith(AVRO_PREFIX), F.lit("not_avro"))
        .when(event.isNull() | event["event_id"].isNull(), F.lit("avro_decode_failed"))
    )
    return raw.select(
        "*",
        content_type.alias("content_type"),
        F.substring_index(content_type, "+", -1).alias("schema_id"),
        event.alias("event"),
        reason.alias("dlq_reason"),
    )


def good_events(decoded: DataFrame) -> DataFrame:
    """Valid events, one row per event version (stateful dedup bounded by the watermark)."""
    return (
        decoded.where(F.col("dlq_reason").isNull())
        .select("event.*", "schema_id", "partition", "offset", "enqueued_ts", "ingested_ts")
        .withColumn(
            "delay_min",
            (F.unix_timestamp("effective_utc") - F.unix_timestamp("planned_utc")) / 60,
        )
        .withWatermark("observed_utc", DEDUP_WATERMARK)
        .dropDuplicatesWithinWatermark(["event_id"])
    )


def dead_letters(decoded: DataFrame) -> DataFrame:
    """Unusable records with the original bytes, so they can be fixed and replayed."""
    return decoded.where(F.col("dlq_reason").isNotNull()).select(
        "topic", "partition", "offset", "enqueued_ts", "key", "value", "headers",
        "content_type", "dlq_reason", "ingested_ts",
    )  # fmt: skip


def delay_windows(events: DataFrame) -> DataFrame:
    """Live punctuality per station, kind and 15-minute window of actual time.

    Only REAL times count (forecasts still change). Counts are additive; avg delay is not,
    so the sum is kept for correct roll-ups.
    """
    real = events.where((F.col("time_type") == "REAL") & ~F.col("is_cancelled"))
    return (
        real.withWatermark("effective_utc", LATE_WATERMARK)
        .dropDuplicates(["journey_id", "eva", "kind", "effective_utc"])
        .groupBy(F.window("effective_utc", WINDOW), "eva", "kind")
        .agg(
            F.count("*").alias("events"),
            F.sum(F.when(F.col("delay_min") < ON_TIME_MIN, 1).otherwise(0)).alias("on_time"),
            F.sum("delay_min").alias("delay_min_sum"),
            F.max("delay_min").alias("delay_min_max"),
        )
        .select(
            F.col("window.start").alias("window_start_utc"),
            F.col("window.end").alias("window_end_utc"),
            "eva",
            "kind",
            "events",
            "on_time",
            "delay_min_sum",
            "delay_min_max",
        )  # fmt: skip
    )


def run_available_now(
    source: DataFrame,
    table: str,
    checkpoint: str,
    output_mode: str = "append",
) -> None:
    """Process everything available, then stop (serverless supports only this trigger)."""
    query = (
        source.writeStream.format("delta")
        .outputMode(output_mode)
        .option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)
        .toTable(table)
    )
    query.awaitTermination()
