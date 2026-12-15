# Source catalogue

Every source the platform reads, who owns it, what it costs us to trust it.
Profiling numbers live in [profiling/profile-report.md](profiling/profile-report.md).

| # | Source | Owner | Licence | Format | Update frequency | Access | Layer it feeds |
|---|---|---|---|---|---|---|---|
| 1 | DB OpenBoards API (`/arrivals`, `/departures`), successor of the Timetables API | DB InfraGO AG via DB API Marketplace | Product page points to the Web-Bahnhofstafel terms of use (not CC BY 4.0): we publish only aggregates, never raw data | JSON over HTTPS (POST with a time window) | Live: every call returns planned and current times | Client ID + API key (Key Vault), app subscribed to OpenBoards, 10 requests/s | Streaming (Event Hubs) + batch raw |
| 2 | DB station data (Haltestellendaten) | DB InfraGO AG (DB Open Data) | CC BY 4.0 | CSV, `;` separated | Irregular file releases | Official 2020 release (D_Bahnhof_2020_alle.CSV), via a GitHub mirror because the portal search no longer lists it | Batch raw → SCD2 station dimension |
| 3 | DWD hourly observations (air temperature, precipitation) | Deutscher Wetterdienst, Climate Data Center | DWD terms of use, `CDC/Terms_of_use.pdf` (attribution "Quelle: Deutscher Wetterdienst") | One zip per station, `;` separated text inside | Daily refresh of the `recent` folder (~500 days) | Anonymous HTTPS | Batch raw → weather fact |
| 4 | History: `piebro/deutsche-bahn-data` (Hugging Face) | Hugging Face user `piebro` (community scrape of the old DB Timetables API) | CC BY 4.0 | Monthly parquet (`monthly_processed_data/data-YYYY-MM.parquet`) | Monthly | Anonymous HTTPS | Batch raw → historical backfill, Spark tuning |
| 5 | Fahrgastrechte claims | RailPulse (simulated from real delayed arrivals, Segment 05) | Own data | Postgres 18 in Docker (on-prem stand-in): `customer`, `ticket`, `claim` + trigger-filled `change_log` | Continuous inserts, updates and deletes | Owner login for the simulator, read-only `cdc_reader` login for the extract (passwords in `.env`) | CDC → raw JSONL → pseudonymised silver |

## Known quirks

| Source | Quirk | How we handle it |
|---|---|---|
| DB API | The old Timetables API answers 401 even with valid keys: DB replaced it with OpenBoards | Client targets OpenBoards; app must be subscribed to OpenBoards |
| DB API | Times are ISO 8601 with a Berlin offset (`+01:00` / `+02:00`) | Converted to UTC on parse |
| DB API | Arrivals and departures are separate boards | Two calls per station; key is (`journey_id`, `eva`, `kind`) |
| DB API | At most 50 entries per transport type; extra entries are cut and listed in `meta.truncatedTransportTypes` | Profile reports truncation; ingestion uses windows short enough to avoid it |
| DB API | An empty board has no list at all, only `meta` | Treated as zero events, not an error |
| DB API | `timeType` is `SCHEDULE` (no live data), `PREVIEW` (forecast) or `REAL` (happened) | Kept per event; only `REAL` counts as final for KPIs |
| DB API | Cancellation is a flag, not a missing row | Keep the row, flag `is_cancelled` |
| DB API | Free plan 10 requests/s; 429 on overrun; 401/403 explain the reason in the body | Client throttles; retries 429/5xx with exponential backoff and jitter; logs the 401 body and never retries it |
| History | Scraped from the old Timetables API, so columns differ (`delay_in_min`, `arrival_planned_time`, ...) | Mapped to the OpenBoards event shape in silver |
| History | Timestamps stored as Parquet `TIMESTAMP(NANOS)`; Spark cannot infer them (serverless cannot set `nanosAsLong`) | Bronze reads them as BIGINT epoch nanoseconds with a schema from the file footers; silver converts with `timestamp_micros(x DIV 1000)` |
| Stations | Decimal comma in `Laenge`/`Breite` | `german_float` |
| Stations | Older files are Windows-1252, newer UTF-8 with BOM | `decode` tries `utf-8-sig`, falls back to `cp1252`; non-ASCII count in the profile proves umlauts survived |
| Stations | Column names change case between releases | Headers upper-cased before use; missing required columns fail loudly |
| Stations | DS100 is not unique across rows | EVA number is the business key |
| DWD | `-999` means "not measured" | Converted to NULL, never a real value |
| DWD | `MESS_DATUM` is `YYYYMMDDHH` in UTC (not local time) | Parsed as UTC directly |
| DWD | Values are space-padded; files end with an `eor` column | Strip every value; ignore `eor` |
| DWD | Station list is fixed-width Latin-1, names contain spaces | Parsed from both ends, decoded as Latin-1 |
| History | Community dataset, not an official DB product | Used for history and volume only; live KPIs come from the official API |
| Claims | Personal data (name, email, IBAN) in `customer` | Stays in raw; pseudonymised in silver; `cdc_reader` cannot read the business tables |
| Claims | Withdrawn claims are hard-deleted | The change table keeps a `D` row with the old values, so deletes reach the lake |
| Claims | Passengers round their reported delay up | Silver compares `reported_delay_min` with the observed delay of the same journey |
| Claims | Identity ids can commit out of order | Extract takes a short SHARE lock before reading the high-water mark (ADR-0005) |

## Revision behaviour

| Source | Does it revise published data? | Consequence for us |
|---|---|---|
| DB API | Yes: each poll is a new snapshot; forecasts change until `timeType` becomes `REAL` | Latest snapshot wins (MERGE on `journey_id`, `eva`, `kind`); raw keeps every snapshot for replay |
| Stations | Yes: names, operators and coordinates change between releases | SCD Type 2 on the station dimension |
| DWD | Yes: `recent` values are quality-checked later and the quality level (`QN`) can rise | Upsert on (station, hour, product); keep `quality_level` |
| History | No (monthly snapshot files) | Append once per month file; idempotent by file name |
| Claims | Yes: claim status moves through a lifecycle | CDC keeps every change; accumulating snapshot fact |

## Attribution (required by the licences)

- Live DB data: "Datenquelle: DB InfraGO AG, OpenBoards API". Only aggregated results are published.
- Station data: "Datenquelle: Deutsche Bahn AG, CC BY 4.0".
- Weather: "Quelle: Deutscher Wetterdienst".
- History dataset: "piebro/deutsche-bahn-data, CC BY 4.0".
