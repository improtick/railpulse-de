# ADR-0007: Bronze for file sources, quarantine and run metadata

Status: accepted · 2026-12-15

## Context

Five sources land files in the raw volume (`/Volumes/rpde_raw/landing/raw`): OpenBoards JSON
every 2 minutes, claims CDC as JSON Lines, monthly history Parquet (~14M rows each), DWD zips
and the station CSV. Bronze must load each file exactly once, keep up with new columns, never
drop a bad record silently, and tell us when a source stops landing (Segment 06 showed that a
silent stop can go unnoticed for hours).

## Decision

- **Auto Loader (`cloudFiles`), Trigger.AvailableNow, one stream per landing folder.** The
  checkpoint remembers every file it loaded, so re-runs pick up only new files; no listing
  logic of our own. Directory listing mode is enough at our volume (tens of thousands of
  files); file-notification mode would be the choice at millions of files per day.
- **Schema inference and evolution for JSON** with `addNewColumns`: a new column stops the
  stream once and the task retry (`max_retries: 1`) continues with the wider schema;
  `mergeSchema` carries it into the Delta table. Claims, manifests and dead letters keep
  Auto Loader's default `inferColumnTypes=false` (values stay text, typing happens in silver)
  with schema hints for the types we rely on; claims `row_data` stays JSON text because its
  shape differs per table. The board files infer types, because without them Auto Loader
  turns every object and array into a JSON string and we could not explode the events;
  a value that does not fit the inferred type is rescued and quarantined.
- **History Parquet through pyarrow.** The files store `TIMESTAMP(NANOS)`, which Databricks
  refuses in every Spark read (inference and an explicit BIGINT schema both fail; serverless
  cannot set `spark.sql.legacy.parquet.nanosAsLong`). Auto Loader reads them as `binaryFile`,
  and `mapInArrow` streams each file out in 100k-row record batches with pyarrow. The schema is
  the union of all footers (a new column in a later month appears by itself); timestamps land
  as BIGINT epoch nanoseconds, the exact source value, and silver converts them.
- **`binaryFile` + our tested Python parsers** for formats Spark cannot read itself (zipped
  DWD files, the station CSV with UTF-8/Windows-1252 and decimal commas). The parsing code is
  the same that Segment 03 profiled and tested.
- **Quarantine, never drop:** every row gets a `_quarantine_reason` from simple rules per
  source (missing keys, unknown CDC op, rescued data). Rows with a reason go to
  `bronze.quarantine` with the original payload; the rest go to the bronze table.
- **Exactly once across three tables:** each micro-batch writes bronze, quarantine and
  `ops.bronze_batches` with `txnAppId`/`txnVersion`, so a retried batch is skipped by Delta.
  The writer id is renewed with each new checkpoint (`_epoch` file), otherwise a fresh
  checkpoint's batch 0 would be skipped as "already written".
- **Run metadata:** `ops.ingest_runs` (landing manifests), `ops.ingest_deadletters`,
  `ops.bronze_batches` (per micro-batch) and `ops.pipeline_runs` (one row per task and
  source: status, files, rows in/good/quarantined, duration, error, job `run_id` for joining
  `system.billing.usage` cost later).
- **Freshness check** after every run, from the manifests: OpenBoards and Event Hubs within
  15 minutes, daily sources within 26 hours. A miss fails the job, and the job emails on
  failure.
- **One scheduled job** (every 6 hours, serverless standard performance mode for fewer DBUs)
  also triggers the Event Hubs stream job, so the 1-day Event Hubs retention is never at risk.
  Airflow takes over scheduling in Segment 12.

## Alternatives

- **Lakeflow Declarative Pipelines with expectations:** less code, built-in quarantine
  metrics; hides the checkpoint and idempotency mechanics we want to show and control.
- **`COPY INTO`:** idempotent file loads too, but no streaming state, weaker schema
  evolution and no `foreachBatch` for the three-table write.
- **Azure Data Factory copy activities:** a second tool for what Auto Loader does natively
  next to the data; better when many non-Azure sources need connectors.
