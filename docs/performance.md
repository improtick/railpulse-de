# Performance: measured on Databricks

All numbers come from the serverless 2X-Small SQL warehouse (Photon), the Query History and
`DESCRIBE HISTORY`, on 16 Dec 2026. Serverless has no Spark UI and fixed Spark settings, so
join strategies are chosen with hints and measured in the Query Profile. Decisions:
[ADR-0011](adr/0011-sql-and-spark-performance.md).

## Results

| Experiment | Before | After | Gain |
| --- | --- | --- | --- |
| Daily incremental MERGE of `fct_stop_event` (window anchored on the last run instead of the newest row, Segment 10 fix) | 81,829,547 rows / 3.14 GB rewritten, 125.8 s | 5,141 rows / 0.36 MB, 5.5 s | 23x faster, 15,900x fewer rows |
| One station, one month (Frankfurt(Main)Hbf, Oct 2026): unclustered copy + filter on a function of `planned_utc` vs liquid clustering + filter on the clustering keys | 446 MB read, 35 tasks | 60 MB read, 23 tasks | 7.4x less data |
| Same query, clustered table but still the function filter | 446 MB | 277 MB | 1.6x: clustering helps little if the filter hides the key |
| 82M stop events joined to 6.5k stations: shuffle join (`SHUFFLE_MERGE` hint) vs broadcast join (`BROADCAST`) | 2.67 s, 75 tasks | 1.05 s, 30 tasks | 2.5x faster, no shuffle of the fact rows |

All variants of a query return identical results (18,775 arrivals at 62.2 % for the
clustering test; both join variants read the same 39,497,172 rows). The one-station queries all ran
in under a second on a warm warehouse, so bytes read (what serverless bills) is the fair
measure there.

## The slow query and its fix

```sql
-- before: the date is hidden inside two functions, so file statistics cannot be used
WHERE eva = '8000105'
  AND to_date(from_utc_timestamp(planned_utc, 'Europe/Berlin')) BETWEEN '2026-10-01' AND '2026-10-31'

-- after: filter on the clustering keys; the station key comes from the dimension
WHERE f.date_key BETWEEN 20261001 AND 20261031
  AND f.station_sk IN (SELECT station_sk FROM rpde_dev.gold.dim_station WHERE eva = '8000105')
```

`EXPLAIN FORMATTED` of the "after" query shows both mechanisms on the `fct_stop_event` scan:
`RequiredDataFilters: date_key >= 20261001 AND date_key <= 20261031` (file skipping by
min/max statistics) and `OptionalDataFilters: hashedrelationcontains(station_sk)` (a runtime
filter built from the broadcast `dim_station` side of a `PhotonBroadcastHashJoin LeftSemi`).

## Table layout

`gold.fct_stop_event`: 57 files, 2.76 GB, liquid clustering on `(date_key, station_sk)`.
dbt-databricks runs `OPTIMIZE` after every incremental run; after the Segment 10 fix that
OPTIMIZE re-clusters 0.2 MB instead of 3.1 GB.

## Skew

5,268 station keys; median 8,543 events, maximum 440,319, a ratio of 52. The biggest key is
`station_sk = -1`, the unknown member (0.54 % of all events), followed by Berlin Ostkreuz (S)
(296,514) and Berlin Friedrichstraße (S) (261,485). In a shuffle join or a window
partitioned by station, all unknown rows would go to one task. Mitigations here: dimensions
are broadcast (no shuffle of fact rows), Adaptive Query Execution splits skewed shuffle
partitions on its own, and re-pointing late-arriving stations shrinks the hot key. Salting
was not needed at this size.

## Time travel

- `DESCRIBE HISTORY` shows every MERGE and OPTIMIZE with row and byte counts; it is where
  the incremental bug and its fix are visible (table above).
- Audit: `FROM rpde_dev.gold.fct_stop_event TIMESTAMP AS OF '2026-12-15 19:50:00'` returned
  the day 2026-09-02 as it was before the fix (same 921,893 events, written 19:46:49).
- Recovery: on a shallow clone of `fct_station_day`, deleting a day (10,180 rows to 0) and
  `RESTORE TABLE ... TO VERSION AS OF 0` brought all 10,180 rows back.
- Retention is the Delta default of 7 days, enough for a daily batch; the GDPR erasure job
  (Segment 14) vacuums personal data so it cannot be read back through time travel.
