# Changelog

All notable changes follow [Keep a Changelog](https://keepachangelog.com) and [Conventional Commits](https://www.conventionalcommits.org).

## [Unreleased]
### Added
- Repo foundation: uv project, ruff, mypy, pytest, pre-commit with gitleaks, CI, PR template.
- `railpulse.common.timeutil`: UTC storage and Berlin service-day rules with DST tests.
- Requirements, ADR-0001 (stack), ADR-0002 (region), build log.
- Terraform: remote state bootstrap, Azure stack (ADLS, Key Vault, Event Hubs + schema group, Function App, monitoring, Databricks workspace, budget alerts) and Unity Catalog stack (catalogs, schemas, volumes, SQL warehouse).
- ADR-0003: environments as catalogs, two Terraform stacks, claims DB on-prem in Docker.

## [0.3.0] - 2026-12-15
### Added
- Typed source clients: DB OpenBoards (rate-limited, retries), DB station CSV, DWD hourly zips.
- Profiling CLI (`make profile-fetch`, `make profile-report`) and `docs/profiling/profile-report.md`.
- Source catalogue `docs/sources.md` with licences, quirks and revision behaviour.
### Changed
- DB source: Timetables API → OpenBoards API (DB replaced the product).
- `.env.example` uses empty values instead of placeholders.

## [0.4.0] - 2026-12-15
### Added
- Azure Function (Flex Consumption, Python 3.12) with 4 timers: OpenBoards every 2 min, DWD, stations and history daily.
- `railpulse.ingest`: idempotent landing on deterministic paths, dead-letter files, run manifests in `landing/_runs/`.
- High-water mark for the monthly history files; streamed 4 MB chunk upload.
- Nearest active DWD station per hub (haversine, closed stations skipped).
- ADR-0004 batch ingestion.
### Fixed
- Function host used key-based storage settings added by the azurerm provider; removed with `make function-settings` and kept out with `ignore_changes`.

## [0.5.0] - 2026-12-15
### Added
- Claims back office: Postgres 18.7 in Docker (own Dockerfile), `customer`/`ticket`/`claim` with trigger-filled `change_log`.
- Claims simulator: claims from real delayed arrivals in raw; decide, pay, withdraw (delete), IBAN changes.
- CDC extract: high-water mark from landed files, SHARE lock against out-of-order commits, read-only `cdc_reader` login, JSONL in `raw/landing/claims/changes/`.
- Admin Storage Blob Data Contributor on the lake (Terraform) for laptop jobs.
- ADR-0005 claims CDC.

## [0.6.0] - 2026-12-15
### Added
- Streaming contract: Avro `TrainEvent` in the Event Hubs Schema Registry (group `rpde-contracts`, Backward).
- Producer: the ingestion Function publishes each event version once per slot to `train-changes` (AMQP, managed identity, partition by `journey_id`); publish failures dead-lettered to `_deadletter/eventhubs`, manifest in `_runs/eventhubs`.
- Bronze streaming job (Asset Bundle, serverless, AvailableNow) via the Kafka endpoint with a UC service credential: raw Kafka records, decoded events with `dropDuplicatesWithinWatermark(event_id)`, dead letters, 15-minute punctuality windows with watermark; `make stream-replay` rebuilds from raw.
- Terraform: Schema Registry Contributor for the Function, Event Hubs Data Receiver for the Databricks access connector, `rpde_eventhubs` service credential.
- Local Spark test of decode, dedup, DLQ and windows (`make test-spark`); ADR-0006.
### Fixed
- `make infra-apply-azure` now re-applies the identity-based Function settings, because every Function App update re-wrote key-based storage settings and stopped landing.

## [0.7.0] - 2026-12-15
### Added
- Bronze for every landing folder with Auto Loader (Trigger.AvailableNow, one checkpoint per source): OpenBoards events, claims CDC, history, stations, DWD observations and stations, landing manifests and dead letters.
- Quarantine table with reason and original payload; exactly-once writes to bronze, quarantine and batch metrics (`txnAppId`/`txnVersion`, writer id renewed per checkpoint).
- Run metadata: `ops.ingest_runs`, `ops.ingest_deadletters`, `ops.bronze_batches`, `ops.pipeline_runs` (status, files, rows in/good/quarantined, duration, error head and tail, job run id).
- Freshness check (OpenBoards and Event Hubs 15 min, daily sources 26 h) that fails the job and emails.
- Scheduled bronze job every 6 hours (serverless standard mode) that also runs the Event Hubs stream job; `make bronze-files`, `make bronze-reset`.
- History Parquet read with pyarrow (`mapInArrow`) because Databricks refuses nanosecond timestamps; local Spark + Delta tests; ADR-0007.

## [0.8.0] - 2026-12-15
### Added
- Data model (`docs/data-model.md`): conceptual, logical (silver, 3NF) and physical (gold, star schema) ERDs in Mermaid, built from the real bronze columns.
- Kimball bus matrix, grain and fact type per fact (transaction, periodic snapshot, accumulating snapshot), additivity of every measure, SCD type per dimension, role-playing dimensions, unknown members (-1/-2), late data and backfill rules.
- ADR-0008 (3NF silver, star schema gold, alternatives incl. Data Vault and One Big Table) and a German glossary (`docs/glossary.md`).

## [0.9.0] - 2026-12-15
### Added
- dbt project in `transform/` with its own environment (dbt Core 1.12.7, dbt-databricks 1.13.1), browser login, and a committed `profiles.yml` without secrets.
- Staging views over bronze and 10 silver tables in third normal form: journey, stop_event, station_version, station_weather_map, weather_station, weather_observation, customer, ticket, claim, claim_status_change.
- Incremental MERGE for stop events, journeys and weather (newest observation wins, 3-hour look-back); full rebuild for the claims CDC state, including withdrawals and status history.
- Pseudonymised customers (salted SHA-256, postcode area) with a Terraform-generated salt in the `rpde` secret scope.
- 57 data tests, 6 unit tests (DST, latest version, look-back, service day, CDC, PII), source freshness, and sqlfluff in pre-commit; `make dbt-setup`, `dbt-debug`, `dbt-silver`, `dbt-freshness`, `dbt-full-refresh`; ADR-0009.

## [0.10.0] - 2026-12-15
### Added
- Gold star schema in dbt: 7 conformed dimensions with `-1` unknown and `-2` not applicable members, and 5 facts (transaction `fct_stop_event` and `fct_weather_hourly`, periodic snapshots `fct_station_day` and `fct_claim_backlog_day`, accumulating snapshot `fct_claim`).
- SCD Type 2: `dim_station` derived from every station file version (gaps and islands), `dim_customer` from the dbt snapshot `snap_customer` (check strategy, hard deletes invalidate); as-of joins on event time.
- xxhash64 surrogate keys, independent of the session time zone; seeds for German public holidays and Fahrgastrechte delay bands; time macros for the Europe/Berlin service day and minute.
- Late-arriving stations re-pointed from `-1` on the next run; `fct_station_day` rebuilt by service day (delete+insert); `make dbt-backfill FROM= TO=`, proven idempotent on Databricks.
- Enforced contracts on all gold models; 3 dbt unit tests; reconciliation test (silver = gold = daily snapshot); SCD2 overlap test.
- Unity Catalog metric views `mv_punctuality` and `mv_claims` (YAML 1.1) as the single KPI definition.
- Elementary package 0.26.1 and edr CLI 0.26.2: test history, volume and average-delay anomaly tests, `make dbt-report`.
- `make dbt-gold`, `dbt-build`, `dbt-backfill`, `dbt-elementary`, `dbt-report`; ADR-0010; data model updated.
### Fixed
- Incremental models re-read the whole one-batch history (81.8M rows) on every run: the window was anchored on the newest `_ingested_ts` per source. It is now anchored on each model's own last run (`_loaded_utc`, macro `since_last_run`).

## [0.11.0] - 2026-12-16
### Added
- Six dbt analyses in `transform/analyses/`: severe-delay Pareto, delay gained along the route, bad-day streaks (gaps and islands), disruption episodes (sessionisation), week-over-week punctuality, weather impact.
- `make dbt-show NAME=<analysis>` to run one analysis and print its result.
- Performance lab on Databricks: liquid clustering with key filters (7.4x less data read), broadcast vs shuffle join (2.5x faster), skew check, time travel and RESTORE.
- `docs/analyses.md`, `docs/performance.md`, ADR-0011.
### Fixed
- DIVIDE_BY_ZERO in the analyses under ANSI mode: every division uses `try_divide`.

## [0.12.0] - 2026-12-16
### Added
- Local Airflow 3.3 (Astro Runtime 3.3-13, Python 3.12) in `orchestration/` with three DAGs linked by assets: `rpde_ingest` (claims CDC + bronze job, deferrable), `rpde_daily` (dbt per model via Cosmos, interval timetable keyed on the Berlin service day, 3-hour deadline alert), `rpde_quality` (mapped gold checks, `ops.pipeline_runs`, Slack summary, Elementary alerts).
- `make airflow-env|build|start|restart|stop|test|backfill`; `orchestration/.env` written by `railpulse.orchestration.env_file` (PAT + 6-day user delegation SAS, never printed).
- DAG integrity tests (14) that need no metadata database; ADR-0012 and `docs/orchestration.md` (diagram, runbook).
### Changed
- Databricks `bronze-files` job has no schedule (Airflow starts it); `bronze-train-events` keeps a daily safety schedule; both queue instead of skipping.
- `make help` lists target names correctly when `.env` exists.
### Fixed
- Multi-model dbt tests ran inside one model's build and compared new silver with old gold: they now run after all their models.
- `make airflow-backfill` works around the Airflow 3.3.2 deadline bug on clear and shows Airflow's own errors.

## [0.13.0] - 2026-12-16
### Added
- GitHub OIDC identity for CI/CD: Azure managed identity `rpde-dev-cicd-id` (federated credentials for pull requests and the `prod` environment, no Azure roles) and Databricks service principal `rpde-cicd` with least-privilege grants (Terraform).
- CI: five required checks: `python-quality`, `spark-tests`, `airflow-dags` (real Airflow image), `terraform` (fmt/validate), `dbt-ci` (bundle validate plus a full dbt build on one sample day in `ci_pr_<n>_*` schemas, dropped when the pull request closes).
- dbt `ci` target, `ci_sample` and `drop_ci_schemas` macros, `make dbt-ci|dbt-ci-clean|bundle-validate`.
- CD on merge to `main` (`cd.yml`): bundle deploy to the `prod` target (production mode, runs as `rpde-cicd`), prod bronze job, `dbt build --target prod`; `make prod-deploy|prod-bronze|dbt-prod`; GitHub environment `prod`.
- ADR-0013 and `docs/cicd.md` (runbook).
### Changed
- Prod batch runs on demand (schedules paused); `bronze-train-events` runs daily at 19:00 UTC in dev and prod (was 12:00).
- Each bundle target reads Event Hubs with its own Kafka consumer group.
- `openboards` bronze task retries 3 times (a first load meets every past schema change).
- pyarrow 23.0.1 in the `spark` group (CVE-2026-25087).
### Fixed
- CI on `main` was cancelled by the pull-request-closed run of the same merge (concurrency group per event and pull request).

## [0.14.0] - 2026-12-17
### Added
- Access roles as account groups with Terraform grants (`infra/databricks/access.tf`): `rpde_engineers` read every layer, `rpde_analysts` read prod gold, `rpde_claims_restricted` sees personal data; `governance` schema per catalog.
- Column masks on `bronze.claims_changes.row_data` and `gold.dim_customer` hashes, row filter on `bronze.quarantine` (`make dbt-governance`; CD applies them before every prod build); `not_null` guards on silver customer hashes.
- Right to erasure end to end: `railpulse.gdpr` (anonymise the source, scrub raw CDC files, request file), job `rpde-gdpr` (delete from gold, silver, bronze and quarantine, `REORG ... APPLY (PURGE)`, `VACUUM`, `ops.erasure_log`); `make gdpr-erase|gdpr-run`.
- Retention in code: customers erased after 3 years without activity (`claims_retention` task in `rpde_ingest`, `make gdpr-retention`); quarantine rows deleted after 30 days.
- ADR-0014, `docs/governance.md` (roles, record of processing, TOMs, Löschkonzept, erasure runbook), GDPR terms in the glossary.
### Fixed
- The user could not read `rpde_prod` tables owned by the CI/CD identity.

## [0.15.0] - 2026-12-17
### Added
- README: business question, architecture, results with real numbers, engineering results, limits, costs, repo map, how to run, what I learned, German summary, CI badge.
### Changed
- The Azure for Students credit ran out on 17 Dec 2026 and the subscription was disabled. The repository variable `DATA_CHECKS=off` skips `dbt-ci`, `dbt-ci-cleanup` and the prod deploy; code checks still run on every pull request.
