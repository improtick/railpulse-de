# ADR-0008: Silver in 3NF, gold as a Kimball star schema

Status: accepted · 2026-12-15

## Context

Bronze now holds every source as landed: OpenBoards stop events (repeated in every
2-minute poll and revised until real), 44M history stops, station master data, DWD weather
and simulated claims from Postgres CDC. Three groups read the result: an operations manager
(where and when do delays happen), a customer service lead (claims volume, speed and EUR
exposure) and analysts or data scientists who want to slice any KPI by station, line, day
and hour without cleaning data first. The model must keep history where it matters
(station renames, changed payout accounts), handle late and revised events, and stay cheap
to query on serverless SQL. Full model: [data-model.md](../data-model.md).

## Decision

- **Silver is third normal form.** One table per entity (`journey`, `stop_event`,
  `station_version`, `customer`, `ticket`, `claim`, ...). Each fact is stored once, so a
  revised forecast or a corrected station name changes one row. Silver is where
  deduplication, revisions (latest observation wins) and pseudonymisation happen.
- **Gold is a Kimball star schema.** Denormalised dimensions around narrow fact tables,
  because analysts group by names and categories, and the BI engine scans one fact with
  small broadcast dimensions instead of chaining five joins.
- **Five facts, three fact types:**
  - transaction: `fct_stop_event` (the atomic event; every KPI can be rebuilt from it) and
    `fct_weather_hourly` (DWD's own grain);
  - periodic snapshot: `fct_station_day` (daily trends, a row even on days without delay)
    and `fct_claim_backlog_day` (open claims at day end, semi-additive);
  - accumulating snapshot: `fct_claim` (one row per claim, milestones submitted, decided,
    paid, and the lags between them).
- **Conformed dimensions** with surrogate keys: date, time of day, station, train line,
  delay band, customer, weather station. Role-playing for date (service, submitted,
  decided, paid), time of day (planned, actual) and station (station, from, to).
- **SCD Type 2** for station and customer (dbt snapshots), Type 1 for train line and
  weather station, static seeds for delay band, date and time of day.
- **Unknown members** `-1` (not found yet) and `-2` (not applicable) in every dimension, so
  no fact has a null key and late dimensions can be re-pointed later.
- **Shared join keys** across facts: `date_key` (service day in Europe/Berlin), `station_sk`
  and `hour_utc`, so stop events and weather correlate without guesswork.

## Alternatives

| Option | Why not here | When it is the better fit |
| --- | --- | --- |
| Data Vault 2.0 (hubs, links, satellites) | Five sources and one team; the extra layer costs build time without a gain | Many source systems that change often, strict audit of every load, several teams adding sources in parallel |
| One Big Table per question | Fast to build and to scan, but KPIs drift between tables and each new question needs a new wide table | A single dashboard on one grain, or ML feature tables (we add one later where data science needs it) |
| Snowflake schema (normalised dimensions) | Saves little storage on small dimensions and adds joins for every analyst | Very large dimensions with deep hierarchies shared by many facts |
| Gold straight from bronze, no 3NF silver | Deduplication and revision logic would repeat in every mart | Tiny projects with one clean source |

## Consequences

- Silver to gold is a dbt project (Segments 09 and 10); the grains and keys in this ADR are
  the contract for those models.
- Averages and rates are never stored as additive measures; the metric view computes them
  from additive parts, so every tool shows the same punctuality.
- Backfills run by `date_key`; MERGE keeps them idempotent.
