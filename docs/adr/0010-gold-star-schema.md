# ADR-0010: Gold star schema: SCD2, late data, contracts, metric views and Elementary

Status: accepted · 2026-12-15 (dbt-databricks 1.13.1, Elementary package 0.26.1 and CLI
0.26.2, Unity Catalog metric view YAML 1.1 checked the same day)

## Context

Gold implements the physical model of [data-model.md](../data-model.md) (ADR-0008) on top of
silver (ADR-0009): about 82M stop events, 3.8M journeys, 0.45M hourly weather values and a
few hundred claims. Analysts, the dashboard and data scientists read it. It must keep
history (stations, customers), handle late stations and revised events, be re-runnable for
any past day, and define every KPI once.

## Decision

- **Layers:** `intermediate` views (`int_`, schema silver) hold reusable logic (SCD2 ranges,
  customer versions, claim status intervals); `gold` holds 7 dimensions and 5 facts;
  `semantic` holds the metric views. Seeds (holidays, delay bands) live in git.
- **Surrogate keys:** `xxhash64` of the business key (`surrogate_key()` macro): a bigint
  that joins fast and is the same on every rebuild or backfill, so facts never need a
  lookup table of sequence numbers. Timestamps go in as `unix_micros()` so the key does not
  depend on the session time zone. Collision risk at 82M rows is about 2 in 10,000; the
  `unique` tests would catch one.
- **SCD Type 2, two techniques, each where it fits:**

  | Dimension | Technique | Why |
  | --- | --- | --- |
  | `dim_station` | Derived from every landed version in `silver.station_version` (gaps and islands) | Silver already keeps every file version, so the history is exact and rebuildable, including versions that landed before gold existed and stations missing from a file |
  | `dim_customer` | dbt snapshot `snap_customer` (check strategy on the hashes, hard deletes invalidate) | Silver keeps only the current customer; the snapshot is the record of each change |

  The first version of each is valid from 1900-01-01, so facts older than the first file or
  the first snapshot still find their member. Facts join "as of" the event time.
- **Unknown members:** `-1` unknown, `-2` not applicable in every dimension; facts never have
  null keys, so inner joins never lose rows.
- **Incremental strategy per fact:**

  | Fact | Strategy | Why |
  | --- | --- | --- |
  | `fct_stop_event` | MERGE on `stop_event_sk`; silver rows written since its last run (silver `_loaded_utc`), plus facts on `-1` whose station now exists | Late-arriving dimension: the next run re-points them. Revised events update in place |
  | `fct_station_day` | `delete+insert` by `date_key`: every day touched since the last run is rebuilt whole | A re-pointed or revised event can move between stations; a MERGE would leave the old group behind. The high-water mark is read once and inlined, because the query must not change between the delete and the insert |
  | `fct_claim`, `fct_claim_backlog_day`, `fct_weather_hourly` | Full rebuild | Thousands of rows (claims) or 0.5M (weather): cheaper and always right |

- **Incremental windows anchor on the last run, not on the data:** every incremental model
  stores `_loaded_utc` and reads only rows newer than its own `max(_loaded_utc)` (macro
  `since_last_run`). Silver keeps a 3 h look-back for concurrent Auto Loader commits; gold
  needs none, because silver always finishes first. The first version anchored on the
  newest `_ingested_ts` per source: the history landed in one 2-minute batch, so all 81.8M
  history rows stayed inside the window and were re-merged on every run.
- **Backfill:** `make dbt-backfill FROM=... TO=...` reloads those service days from silver
  into `fct_stop_event` (MERGE, so idempotent); `fct_station_day` then rebuilds exactly those
  days. Tested locally: re-running a day changes no row counts.
- **Contracts:** enforced on every gold model (names, types, not-null keys). A change that
  would break the dashboard fails the run instead.
- **KPIs once:** Unity Catalog metric views (`mv_punctuality`, `mv_claims`, YAML 1.1) define
  punctuality, average delay, severe share, cancellation rate, exposure and approval rate.
  Ratios use `try_divide` (the warehouse is ANSI, a day without arrivals must not fail).
  `fct_station_day.punctuality_rate` exists for convenience only and is labelled
  non-additive.
- **Time:** `date_key` and `time_key` are the Europe/Berlin service day and minute;
  `planned_hour_utc` joins weather (DWD is UTC) without DST guessing. All time macros are
  independent of the session time zone (checked in UTC, New York and Kolkata sessions).
- **Data quality in gold:** relationships from every fact key to its dimension, unique
  grains, SCD2 ranges that never overlap, a reconciliation test (silver = gold = sum of the
  daily snapshot), and 3 dbt unit tests (SCD2 gaps and islands, keys and flags across DST,
  the compensation rule).
- **Observability:** Elementary package 0.26.1 stores every test result in schema
  `elementary`; volume and average-delay anomaly tests on live events (warn); `make
  dbt-report` builds the HTML report with the `edr` CLI 0.26.2 (same environment as dbt).
  Slack alerts from Elementary come with orchestration in Segment 12.

## Alternatives

| Option | Why not here |
| --- | --- |
| dbt snapshot for stations too | Would only start recording today; silver already has every version, and a derived SCD2 can be rebuilt any time |
| Sequence or identity keys | Change on every rebuild, so facts and dimensions must be rebuilt together and backfills need lookups |
| MERGE for `fct_station_day` | Cannot remove a station-day group that no longer exists after re-pointing |
| Delta Change Data Feed on silver | Exact row changes per commit, but needs the table property on every table and a stored version per consumer; the run-time anchor gives the same result for a daily batch |
| `replace_where` | Needs a static predicate; the affected days are only known at run time |
| Metric definitions in the dashboard or dbt semantic layer (MetricFlow) | The dashboard would own the logic; MetricFlow needs dbt Cloud for serving. UC metric views serve SQL, AI/BI dashboards and Genie from one definition |
| Data Vault 2.0 between silver and gold | Worth it with many changing source systems and audit needs per source; here, 4 sources and one team, the star schema on 3NF is simpler |
| Great Expectations / Soda instead of Elementary | Elementary uses the dbt tests we already have and adds history, anomalies and a report without a second test language |

## Consequences

- The first gold build reads all 82M stop events (minutes on the 2X-Small warehouse); later
  runs read only rows written since the last run (checked on Databricks: a daily run left
  every history row untouched).
- Adding `_loaded_utc` to an existing incremental table needs one full refresh of that
  table, because the filter reads the column before `on_schema_change` can add it.
- Changing the delay bands or holidays is a seed change in a pull request, then
  `make dbt-gold`.
- Rotating the PII salt changes every customer hash and therefore every `customer_sk`:
  rotate only with a full refresh of the snapshot and gold.
- The GDPR erasure job (right to erasure, Art. 17) must also delete the person's rows from
  `snap_customer`, then vacuum.
