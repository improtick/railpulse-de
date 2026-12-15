# ADR-0004: Batch ingestion into the raw zone

Status: accepted · 2026-12-15

## Context

Four sources land in batch: DB OpenBoards (live boards), DWD hourly weather, the DB
station CSV and the piebro monthly history. Profiling (Segment 03) showed that
OpenBoards cuts a board at 50 entries per transport type, that every poll is a new
snapshot of the same events, and that the history is ~14M rows per month.

## Decision

- **One Azure Function (Flex Consumption, Python 3.12) with four timers.** All logic is
  in `railpulse.ingest` and unit-tested with fakes; the Function file only wires schedules.
- **Raw is immutable and unchanged:** every response is stored byte for byte under
  `raw/landing/{source}/...`, partitioned by `date=` (and `hour=` for OpenBoards) for Auto Loader.
- **Idempotency by deterministic paths:** OpenBoards paths use the 2-minute schedule slot,
  DWD the day, stations the content hash, history the month. A re-run overwrites its own
  files and never duplicates them.
- **OpenBoards window:** 20 minutes back (captures `REAL` times) + 10 minutes ahead, every
  2 minutes, for 20 long-distance hubs: 40 calls per run, well under 10 requests/s, and
  short enough to stay under the 50-entry cap.
- **High-water marks:** history months already landed are skipped; the station CSV lands
  only when its hash changes (the first landing time per version feeds SCD Type 2).
- **Failures:** source errors (HTTP) go to `raw/landing/_deadletter/` and the run continues;
  storage errors raise so the platform retries. Daily jobs retry 3 times with exponential
  backoff. Every run writes a manifest to `raw/landing/_runs/` (requested, landed, skipped,
  failed, bytes) for the run-metadata table.
- **Identity:** user-assigned managed identity; DB credentials read from Key Vault at runtime.
- **`azure-functions==1.26.0`:** the 2.x line requires Python 3.13; we stay on 3.12 to match
  Databricks serverless.

## Alternatives

- **Azure Data Factory / Fabric pipelines:** better for many copy-only sources with a GUI
  and built-in connectors (SAP, on-prem databases via self-hosted IR). Here the sources need
  custom parsing, rate limiting and tests in Python, so code wins.
- **Databricks Jobs for polling:** a cluster or serverless job every 2 minutes costs far more
  than a Flex Consumption Function that bills per execution.
