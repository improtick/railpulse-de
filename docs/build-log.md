# Build log

Every error, fix and changed decision. Feeds the runbook and quick-fix table.

| Date | Problem / change | Cause | Fix |
| --- | --- | --- | --- |
| 2026-12-14 | brew: "Refusing to load formula … from untrusted tap" | Homebrew 6 tap trust | `brew trust --formula <tap>/<formula>`, install by full name |
| 2026-12-14 | Power BI not usable with school account | Tenant licensing | Switched BI to Databricks AI/BI dashboard |
| 2026-12-14 | Only `southeastasia` allowed | Azure for Students region policy | ADR-0002 |
| 2026-12-15 | AccountNameInvalid "rpdetfstate" + placeholder | placeholder left in .env | generate suffix with tr/urandom; bootstrap script validates it |
| 2026-12-15 | terraform: "An argument named … is not expected here" | module variables.tf missing/empty | recreate file; check every module folder before init |
| 2026-12-15 | subscription ID "not known by Azure CLI" | placeholder in .env | fill from `az account show --query id` |
| 2026-12-15 | "Invalid for_each argument … known only after apply" | map key depended on an apply-time value | static keys + bool flag filter |
| 2026-12-15 | terraform asks for var.alert_email / var.my_ip | ran terraform directly, .env not loaded | always use make targets |
| 2026-12-15 | Budget 400 "invalid email addresses" | placeholder in .env | set ALERT_EMAIL |
| 2026-12-15 | Postgres SkuNotAvailable (B1ms, B2s) | Azure for Students blocks Burstable PG in southeastasia | postgres_enabled=false; claims DB in Docker (ADR-0003) |
| 2026-12-15 | tfvars "Missing newline after argument" | echo appended to a line without newline | edit the file directly |
| 2026-12-15 | Seg 03: DB Timetables API answered 401 "Cannot find valid subscription" | DB replaced it with OpenBoards | client rewritten, app subscribed to OpenBoards. |
| 2026-12-15 | Seg 03: DB Open Data portal no longer lists Haltestellendaten | | official 2020 CSV from a GitHub mirror. |
| 2026-12-15 | Seg 03: `source .env` failed on a `<placeholder>` | | `.env.example` uses empty values. |
| 2026-12-15 | Seg 03: OpenBoards truncates at 50 entries per transport type in a 3 h window | | ingestion will use 30 min windows. |
| 2026-12-15 | `func: command not found` | Homebrew tap not trusted, versioned formula not linked | `brew trust azure/functions`, `brew link --overwrite azure/functions/azure-functions-core-tools@4` |
| 2026-12-15 | `func publish`: "Can't determine project language" | Publishing from a generated build folder | Add `--python` to the publish command |
| 2026-12-15 | App unhealthy; 403 MAC signature on `azure-webjobs-secrets` | azurerm adds key-based `AzureWebJobsStorage` and `DEPLOYMENT_STORAGE_CONNECTION_STRING` (issue #29993); storage keys disabled | `make function-settings` + `lifecycle.ignore_changes` in the module |
| 2026-12-15 | `function-run` HTTP 000, make Error 6 | DNS miss right after deploy | Re-run after a minute; target prints the host and uses `curl -sS` |
| 2026-12-15 | Claims DB in Docker, CDC via trigger change table | Azure PostgreSQL blocked for the student offer; Debezium too heavy for 3 tables | ADR-0005 |
| 2026-12-15 | Healthcheck uses TCP (`pg_isready -h 127.0.0.1`) | Socket check passes during first-start init | Dockerfile |
| 2026-12-15 | Landing stopped after an infra apply (403 AuthenticationFailed in App Insights) | azurerm re-writes key-based `AzureWebJobsStorage` on every Function App update (#29993); `ignore_changes` only hides it. `infra-apply-azure` now ends with `function-settings`. Gap in raw ~08:40–11:15 UTC | Makefile |
| 2026-12-15 | Producer over AMQP (azure-eventhub), consumer over the Kafka endpoint | AMQP SDK + Schema Registry encoder is the native Azure path; Spark reads Kafka with a UC service credential, no keys | ADR-0006 |
| 2026-12-15 | Serverless streaming only with Trigger.AvailableNow | Serverless has no continuous triggers; scheduled runs also cost nothing between runs. Event Hubs keeps 1 day, so run at least daily | ADR-0006 |
| 2026-12-15 | PySpark in a separate `spark` dependency group | Keeps the Function and default env light; Spark test skips without it | pyproject.toml |
| 2026-12-15 | History load failed: `PARQUET_TYPE_ILLEGAL` TIMESTAMP(NANOS) | Databricks refuses nanosecond Parquet timestamps in every Spark read, even with an explicit BIGINT schema; serverless cannot set `nanosAsLong`. Read as `binaryFile` + pyarrow `mapInArrow`, timestamps as BIGINT epoch nanos | ADR-0007 |
| 2026-12-15 | Board load failed: `STAR_EXPAND_NON_STRUCT_TYPE` on `meta` | Auto Loader's default `inferColumnTypes=false` makes every JSON object a string; boards now infer types, others keep text + hints | ADR-0007 |
| 2026-12-15 | Error column kept only the start of long errors | Root cause sits at the end; `_short()` keeps head 800 + tail 3000 chars | loader.py |
| 2026-12-15 | First bronze run: 44.9M rows, 9 sources, 0 quarantined; reconciliation gap -20 = one slot still landing | Per-slot reconciliation shows where counts differ, not only by how much | ADR-0007 |
| 2026-12-15 | Data model designed from the real bronze columns (126 columns, claims samples) | Silver 3NF, gold star: 5 facts (transaction, periodic, accumulating snapshot), 7 conformed dimensions, SCD2 for station and customer | ADR-0008 |
| 2026-12-15 | dbt-databricks 1.13.1 pins pydantic < 2.13, the app needs 2.14 | dbt gets its own uv environment in `transform/` | ADR-0009 |
| 2026-12-15 | First silver build: PASS=77 WARN=3 ERROR=0; stop_event 81.8M history + 6,560 live rows | Reconciliation: live keys 6,560 = 6,560; history 81,848,921 → 81,824,406 (0.03 % same journey, station and kind twice, latest kept) | ADR-0009 |
| 2026-12-15 | Punctuality check from silver: history 83.9 %, live hubs 57.8 % (2,389 final arrivals) | Silver answers the business question before gold exists | data-model.md |
| 2026-12-15 | First gold build: PASS=72 ERROR=0; 81,830,966 facts = silver; 0.54 % on the unknown station; punctuality Fernverkehr 51.0 %, Regionalverkehr 80.6 %, S-Bahn 87.9 % | Reconciliation test and metric views confirm the numbers | ADR-0010 |
| 2026-12-15 | Daily run rewrote an untouched history day (backfill check showed `last_written` from the incremental run) | Window anchored on max `_ingested_ts` per source; the history landed in 2 minutes, so all of it stayed in the 3 h look-back. Anchored on each model's last run (`_loaded_utc`); one full refresh of 3 silver tables to add the column; a second daily run left every history row untouched | ADR-0010 |
| 2026-12-15 | Backfill of 2026-09-02: 921,893 events and 752,615 on time before and after | MERGE on the surrogate key makes a re-run idempotent | ADR-0010 |
| 2026-12-16 | `[DIVIDE_BY_ZERO]` in `bad_day_streaks` on Databricks | ANSI mode; the engine can compute a division before the `HAVING` guard removes zero rows | `try_divide` in all analyses (lessons row 26) |
| 2026-12-16 | `TABLE_OR_VIEW_NOT_FOUND` for `perf_stop_event_unclustered` | Step 4b (create the unclustered copy) was skipped | Run 4b first, then the queries |
| 2026-12-16 | Performance numbers | Measured in Query History / `DESCRIBE HISTORY` | MERGE 125.8 s to 5.5 s; key filters 446 MB to 60 MB read; broadcast join 2.67 s to 1.05 s (docs/performance.md) |
| 2026-12-16 | Seg 12: `make airflow-test`: 8 failed with `OperationalError: no such table: dag` | `DagBag.get_dag()` reads the metadata DB, which is empty in the test container | Tests read `dagbag.dags[...]` (parse only, no DB) |
| 2026-12-16 | Seg 12: `make help` showed "Makefile" as every target name | `-include .env` adds `.env` to `MAKEFILE_LIST`, so grep printed file-name prefixes | `grep -hE ... Makefile` |
| 2026-12-16 | Seg 12: rpde_daily: reconcile test failed inside `stop_event` build | Cosmos ran a multi-model test inside one model's `dbt build`, before gold was rebuilt | `RenderConfig(should_detach_multiple_parents_tests=True)` + DAG test |
| 2026-12-16 | Seg 12: `make airflow-backfill`: TypeError, then AlreadyRunningBackfill | Airflow 3.3.2 bug: clearing a finished run with an open queued-at deadline; each failed create left an empty backfill | `include/rpde/backfill_prep.py` before every backfill; run CLI via `docker exec` so errors show; remove on Airflow 3.4 |
| 2026-12-16 | Seg 12 run results | Full night 19 min 22 s; backfill 15 Dec 14,988 rows = keys before and after, `_loaded_utc` moved | ADR-0012 Results |
| 2026-12-16 | Backfill 14 Dec: gate red, 0 stop events | The stream never captured 14 Dec (Event Hubs keeps 1 day); a backfill cannot create missing source data | Replay window documented in ADR-0012 and the runbook |
| 2026-12-16 | Runbook check "connections in Admin → Connections" was wrong | Airflow 3 does not list connections that come from environment variables | Check with `airflow connections get` instead |
| 2026-12-16 | `make format`/`check`: 39 ruff errors in `orchestration/.astro/test_dag_integrity_default.py` | Astro-generated file (do not edit) was inside ruff's scope; `--fix` changed it | `extend-exclude` + `force-exclude` for `orchestration/.astro`; original restored from astro-cli v1.48.1 |
| 2026-12-16 | Seg 13: 39.82 USD of Databricks spend | A classic all-purpose cluster from Seg 11 kept running | Terminated; serverless only from now on |
| 2026-12-16 | Seg 13: `Error: Module not installed` on `make infra-fmt` | New Terraform module needs `terraform init` | `make infra-init` before plan/apply after adding a module |
| 2026-12-16 | Seg 13: first `dbt-ci` failed in 41 s, "dbt expects 2 packages" | Clean step ran a dbt macro before `dbt deps` on a fresh runner | `dbt deps` inside `make dbt-ci-clean` |
| 2026-12-16 | Seg 13: ruleset "targeting 0 branches" | Ruleset had no target, so new checks were not required | Target: default branch; 5 required checks |
| 2026-12-16 | Seg 13: first `cd` failed after 26 min, `UNKNOWN_FIELD_EXCEPTION` (`reliefBy`) | Prod replayed all raw history and met two new JSON fields; the task had 1 retry | Re-run failed jobs; `openboards` retries 3 |
| 2026-12-16 | Seg 13: person could not read `rpde_prod.ops.pipeline_runs` | Prod tables are owned by the service principal | Read the job run output via the Run URL; read roles in Seg 14 |
| 2026-12-16 | Seg 13: `ci` on main cancelled after 1 s at merge | Push run and PR-closed run shared one concurrency group | Group per pull request and event; cancel only PR runs |
| 2026-12-16 | Seg 13: audit found dev and prod streams on one Kafka group id | Spark: concurrent queries with one group id each read part of the data | `eventhub_group` per bundle target |
| 2026-12-16 | Seg 13: prod stream paused, Event Hubs keeps 1 day | Prod schedules paused to save credit | `bronze-train-events` daily in prod too (19:00 UTC) |
| 2026-12-16 | Seg 13: Dependabot High, pyarrow 22.0.0 | CVE-2026-25087 (not reachable from Python, still patched) | pyarrow 23.0.1 |
| 2026-12-16 | Seg 13 results | PR checks about 6 min; `dbt-ci` PASS=180 WARN=2; prod `dbt-prod` PASS=179 WARN=3, same warnings and unknown-station share as dev; deploy 19 min 14 s | ADR-0013 |
| 2026-12-17 | Seg 14: gold `dim_customer` showed hashes to a non-member | dbt-databricks applies the `column_mask` config only with `use_materialization_v2`; the default materialization ignores it silently | `apply_governance` macro sets every mask itself; checked in `information_schema.column_masks` |
| 2026-12-17 | Seg 14: erasure demo, bronze showed 0 customer rows, not 1 | The anonymised change row was in raw but not yet loaded into bronze | Expected: the next `make bronze-files` loads it; silver keeps the customer as anonymous |
| 2026-12-17 | Seg 14 results | Erasure deleted 1 row each from gold, snapshot, silver and bronze, then purged and vacuumed; rebuild PASS=181 WARN=3 ERROR=0 | ADR-0014 |
| 2026-12-17 | Seg 15: warehouse "BAD_REQUEST", subscription Disabled | Student credit used up (about 84 USD; one classic cluster was about half of Databricks) | Finished without the cloud: `DATA_CHECKS=off` skips the data checks and CD; README from the measured results |
