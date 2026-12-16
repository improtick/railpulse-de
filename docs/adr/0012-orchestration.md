# ADR-0012: Orchestration with Airflow 3, Cosmos and data-aware scheduling

Status: accepted · 2026-12-16 (Astro Runtime 3.3-13 / Airflow 3.3.2, Astro CLI, Cosmos
1.16.0, Databricks provider 7.20.0, Slack provider 9.10.2 checked the same day)

## Context

Until now every step ran by hand (`make claims-*`, `make bronze-files`, `make dbt-build`) or
on its own clock (the bronze job every 6 hours). The requirements (docs/requirements.md) need
gold for the previous Berlin service day by 07:00, a quality summary per run, alerts on
failure, and any past day rebuildable on demand. Three pipelines depend on each other:
claims CDC and the bronze load, the dbt build, and the gold checks.

## Decision

- **Airflow 3.3 on Astro Runtime 3.3-13 with Python 3.12**, run locally with the Astro CLI
  in Docker (`orchestration/`). Python 3.12 because the railpulse code and Databricks
  serverless use it; Runtime 3.4 (released 15 Dec 2026) supports only Python 3.13 and 3.14.
- **Three DAGs connected by assets** (data-aware scheduling, docs/orchestration.md):
  - `rpde_ingest`, every 6 hours at 02/08/14/20 UTC: claims simulate and CDC extract, then
    the bronze job, which emits the `bronze` asset event.
  - `rpde_daily`, 04:00 Berlin: waits for a bronze event after the service day ended, runs
    dbt through Cosmos, and emits the `gold` asset event with the service day.
  - `rpde_quality`, scheduled on the `gold` asset: mapped row checks per fact table,
    run metadata, Slack summary, Elementary alerts.
- **Runs keyed on the data interval.** `rpde_daily` uses an interval timetable
  (`0 4 * * *`, Europe/Berlin): the logical date is the service day, so a backfill of
  10 to 12 Dec rebuilds exactly those days. Backfill runs pass the day to dbt as
  `backfill_from/backfill_to` (ADR-0010); scheduled runs stay incremental.
- **Catchup off, backfill on purpose.** The incremental models load everything new since
  their last run, so one run after a gap catches up. Reprocessing is an explicit backfill
  (`make airflow-backfill`), with `max_active_runs=1` so MERGEs never overlap.
- **Cosmos renders dbt as one task per node** (`TestBehavior.BUILD`: `dbt build` of the
  node and its tests), from a manifest parsed when the image is built, so DAG parsing never
  runs dbt. A failed test stops everything downstream of it, which is the quality gate.
  Tests that read several models (e.g. the silver-to-gold reconciliation) run as their own
  task after all of those models (`should_detach_multiple_parents_tests`); inside one
  model's build they would compare new silver with gold that is not rebuilt yet.
- **Waiting without holding a worker:** the bronze job runs deferrable (the triggerer polls
  Databricks); the bronze sensor runs in reschedule mode and reads asset events from
  Airflow's own database, so waiting costs no warehouse queries.
- **Reliability:** retries with exponential backoff (2, 4, 8 min, at most 20); a
  `databricks_sql` pool (4 slots) for every task that queries the warehouse; Slack alerts on
  DAG and task failure; a deadline alert when `rpde_daily` runs longer than 3 hours after
  being queued (07:00 Berlin for the 04:00 run); bronze runs even if a claims task failed
  (trigger rule `all_done`), because Event Hubs keeps events for one day only.
- **Isolated environments in one image:** dbt and the railpulse code each get a virtualenv
  built from the uv lock files (exported with hashes); Airflow calls them as programs. Their
  pins (pydantic, httpx, azure-*) conflict with Airflow's constraints otherwise.
- **Credentials for containers** (no browser and no `az` inside Docker):
  - Databricks: a personal access token with a 14-day lifetime, **dev only**. Dev Airflow
    acts as the developer, so it can replace the tables the developer's own dbt runs own;
    a service principal would need ownership of every dev table. Production runs as a
    service principal that owns the prod catalog (Segment 13).
  - Raw storage: a user delegation SAS, signed with the developer's Entra login, valid 6
    days, read/add/create/write/list on `raw` only. Account keys stay disabled.
  - Both live only in `orchestration/.env` (git-ignored, mode 600), written by
    `make airflow-env`, which never prints a value.
- **Safety net in Databricks:** the stream job keeps its own daily schedule, so events are
  read within a day even when the laptop is off.

## Alternatives

| Option | Why not here |
| --- | --- |
| Databricks Workflows only | Fine for Databricks-only work, but the claims database runs on the laptop, and Airflow assets, backfills and per-model dbt tasks are the skill being shown |
| Azure Data Factory or Fabric pipelines | Better when most work is copy activities with Microsoft connectors or a Fabric shop; here the sources are code and the transformations are dbt |
| dbt as one `BashOperator` (`dbt build`) | One task hides which model failed and cannot retry a single model |
| Kubernetes (KubernetesPodOperator, Astro Hosted, MWAA) | The production answer for many teams and for isolation per task; overkill and paid for a two-week student build on one laptop |
| Time-based `rpde_quality` | A clock does not know whether gold was written; the asset event does |
| Sensor polling the warehouse for bronze rows | Keeps the serverless warehouse awake for hours; asset events are free |

## Consequences

- Scheduled runs happen only while the laptop and Docker are running; a missed run is
  caught up by the next one, and the deadline alert says when the SLA was missed.
- `make airflow-env` must run again before the SAS expires (6 days) and when the token is
  renewed. `make airflow-restart` rebuilds the image after a change to dbt models or
  railpulse code; DAG files reload on their own.
- Run metadata now covers gold too: `ops.pipeline_runs` gets one `gold_check` row per fact
  table and service day.
- **Known issue (Airflow 3.3.2):** clearing a finished run that still has an open
  queued-at deadline fails with `TypeError: unsupported type for timedelta seconds
  component: dict` (fixed in Airflow 3.4). Backfills clear finished runs, so
  `make airflow-backfill` first runs `include/rpde/backfill_prep.py`: it deletes open
  deadlines of finished runs (they can no longer be missed) and cancels empty backfills
  left by a failed attempt. Remove it when the image moves to Airflow 3.4.
- **Replay window:** a backfill rebuilds silver and gold from bronze; it cannot create
  train events that never reached bronze. Event Hubs keeps events for one day, so a day
  the stream missed stays empty, and the quality gate marks it red instead of passing it.

## Results (2026-12-16, dev)

| Check | Result |
| --- | --- |
| Full night: `rpde_ingest` → `rpde_daily` (service day 15 Dec) → `rpde_quality` | 19 min 22 s against the 3-hour deadline; Slack summary green |
| Gold for 15 Dec | 14,988 stop events, 40 station-days, 88 claims, 5 backlog rows, weather 23 rows (DWD had published about 1 hour of that day) |
| Backfill of 14 to 15 Dec | 15 Dec: 14,988 rows = 14,988 keys before and after, `_loaded_utc` 08:10 → 10:26 UTC (rewritten, no duplicates); 14 Dec: gate red, 0 stop events (not captured by the stream), weather 552 rows |
| Claims database stopped | `claims_simulate` retried at 2 and 4 min, failed, Slack task alert; `bronze_files` still succeeded |
| DAG integrity tests (`make airflow-test`) | 14 passed, without a metadata database |
| Deadline alert | Configured and shown in the UI; not observed firing (no run went past 3 hours) |
