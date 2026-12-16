# ADR-0011: SQL analyses and performance on serverless Databricks

Status: accepted · 2026-12-16

## Context

Gold holds 82M stop events (2.76 GB) and is read by analysts, the dashboard and the daily
dbt run on a serverless 2X-Small SQL warehouse. Serverless has no Spark UI, does not allow
most Spark settings (for example `autoBroadcastJoinThreshold` or turning AQE off), and bills
by use, so every claim about performance must be measured with what serverless offers:
Query History, the Query Profile, `EXPLAIN` and `DESCRIBE HISTORY`.

## Decision

- **Analyses as dbt analyses** (`transform/analyses/`, `make dbt-show`): they use `ref()`,
  follow the dev or prod target, are linted by sqlfluff and versioned with the models, but
  create no tables. At most 6 columns each, because `dbt show` prints no more.
- **Every division is `try_divide`.** The warehouse runs in ANSI mode, and the engine may
  compute an expression before a `WHERE` or `HAVING` guard removes the zero rows.
- **Liquid clustering on the filter keys:** `fct_stop_event (date_key, station_sk)`,
  `fct_weather_hourly (date_key, weather_station_sk)`, `fct_claim (submitted_date_key)`,
  `dim_station (eva)`. Queries filter on these keys, never on a function of a timestamp;
  station names are resolved through the dimension so runtime filters can skip files.
- **Broadcast small dimensions.** Photon broadcasts them automatically; the measured
  alternative (a forced shuffle join) is 2.5x slower.
- **Skew:** measured, not guessed. The unknown member `-1` is the hottest key (52x the
  median). Broadcast joins avoid the shuffle; AQE handles skewed shuffles; no salting.
- **Time travel for audit and recovery** within the 7-day default retention; `RESTORE` is
  the first response to a bad write, a backfill (ADR-0010) the second.

## Alternatives

| Option | Why not here |
| --- | --- |
| Hive-style partitioning by `date_key` | 91 days x 6.5k stations would give tiny files; liquid clustering keeps ~50 MB files and can change keys without a rewrite |
| Z-ORDER | Needs a full rewrite to stay effective; liquid clustering is incremental and recommended for new Delta tables |
| Salting the station key | Extra code and a second aggregation step for a 52x skew that broadcast and AQE already handle at this size |
| Classic cluster with the Spark UI for tuning | Costs a running VM and quota on a student subscription; serverless Query Profile gives the same before/after evidence |
| Materialising the analyses as gold tables | They are exploratory; the dashboard reads the metric views (ADR-0010) |

## Consequences

- `make dbt-show NAME=...` reruns any analysis on current data, in dev or prod.
- New queries and dashboard tiles should filter on `date_key` and dimension keys; the
  performance doc shows the cost of not doing so (7.4x more data read).
- `dim_station` has no optimizer statistics (`EXPLAIN` lists it as missing). It is small and
  broadcast anyway; predictive optimization or `ANALYZE TABLE` would add them if plans
  ever go wrong.
