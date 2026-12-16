# ADR-0006: Streaming path (Event Hubs to bronze)

Status: accepted · 2026-12-15

## Context

Operations want punctuality per station within minutes, not after a daily batch. The
OpenBoards poll returns every visible event every 2 minutes, so the same unchanged event
is seen about 15 times; only changes are news. Raw files stay the complete record.

## Decision

- **Producer = the ingestion Function.** After landing a slot it publishes each event once
  to the Event Hub `train-changes` over AMQP with its managed identity. A publish failure is
  dead-lettered, never raised: raw is already landed, so no data is lost.
- **Contract:** Avro schema `TrainEvent` (`src/railpulse/streaming/train_event.avsc`) in the
  Schema Registry group `rpde-contracts` with **Backward** compatibility. The encoder sets
  the content type `avro/binary+<schema id>`; Kafka readers get it as the `content-type`
  header, and bronze keeps the `schema_id` per row.
- **Key and partitioning:** we hash `journey_id` to one of 4 partitions, so every version
  of a journey is ordered in one partition, and batches stay large (one per partition).
- **`event_id` = sha256 of the business content** (without the poll time): the same event
  seen in 15 polls has one id, a real change (new delay, platform, cancellation) a new one.
- **Consumer = Structured Streaming on serverless, Trigger.AvailableNow**, through the
  Kafka endpoint with a Unity Catalog service credential (no keys). Offsets live in the
  checkpoint. Each bundle target has its own Kafka consumer group (`databricks-bronze`,
  `databricks-bronze-prod`, ADR-0013): Spark queries that share a group id and run at the
  same time each read only part of the data.
  Serverless supports only AvailableNow, so the job runs on a schedule (Airflow later),
  which also costs nothing between runs.
- **Four steps, four checkpoints:** raw Kafka records → decoded events deduplicated with
  `dropDuplicatesWithinWatermark(event_id)` and a 1-hour watermark on `observed_utc` →
  dead letters (missing content type, not Avro, decode failure) with the original bytes →
  15-minute windows per station and kind on `effective_utc` with a 30-minute watermark
  (append mode: a window is written once, when final). Only `REAL` times count.
- **Exactly once:** Delta sinks with checkpoints commit offsets and data together; re-runs
  continue where they stopped.
- **Replay:** `train_events_raw` keeps every Kafka record, so `make stream-replay` rebuilds
  events, dead letters and windows after a contract fix. Beyond that, raw files in the
  landing zone hold every board.

## Alternatives

- **Lakeflow Declarative Pipelines (DLT):** less code and built-in expectations, but hides
  watermarks and checkpoints we want to show and control; a good choice in a team setting.
- **Event Hubs Capture to ADLS:** no consumer code at all, but Avro files every few minutes,
  no dedup and no event-time windows.
- **Kafka on Confluent Cloud:** native Schema Registry for Spark (`from_avro` with registry),
  but a second vendor; Event Hubs Standard is already in the Azure bill.
