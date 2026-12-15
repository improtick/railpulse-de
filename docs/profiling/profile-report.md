# Source profiling report

Generated 2026-12-15 06:06 UTC by `make profile-report`. Samples live in `data/samples/` (git-ignored).

## DB OpenBoards: arrivals + departures

Rows: **807** · key: `journey_id, eva, kind` · rows sharing a key: **0**

| column | type | nulls | null % | distinct | min | max | non-ASCII |
|---|---|---:|---:|---:|---|---|---:|
| journey_id | String | 0 | 0.0 | 620 | 20261214-211e84ec-794f-370f... | 20261215-ff836359-46fb-3af9... | 0 |
| eva | String | 0 | 0.0 | 5 | 8000105 | 8011160 | 0 |
| kind | String | 0 | 0.0 | 2 | arrival | departure | 0 |
| category | String | 0 | 0.0 | 26 | ALX | vlx | 0 |
| journey_number | String | 0 | 0.0 | 620 | 10002 | 996 | 0 |
| line | String | 236 | 29.24 | 66 | 10 | S8 | 0 |
| planned_utc | Datetime(time_unit='us', time_zone='UTC') | 0 | 0.0 | 185 | 2026-12-15 04:34:00+00:00 | 2026-12-15 08:04:00+00:00 | 0 |
| effective_utc | Datetime(time_unit='us', time_zone='UTC') | 0 | 0.0 | 351 | 2026-12-15 05:03:21+00:00 | 2026-12-15 10:09:00+00:00 | 0 |
| time_type | String | 0 | 0.0 | 3 | PREVIEW | SCHEDULE | 0 |
| planned_platform | String | 9 | 1.12 | 62 | 1 | 9 D-G | 0 |
| platform | String | 0 | 0.0 | 59 | 1 | 9 D-G | 0 |
| is_cancelled | Boolean | 0 | 0.0 | 2 | False | True | 0 |
| is_additional | Boolean | 0 | 0.0 | 1 | False | False | 0 |
| delay_min | Float64 | 0 | 0.0 | 188 | -38.0 | 151.0 | 0 |

Findings:

- time_type PREVIEW: 490 events.
- time_type REAL: 193 events.
- time_type SCHEDULE: 124 events.
- 108 of 807 events are 6+ minutes late.
- 51 cancelled events.
- 52 platform changes.
- Truncated by the 50-entry cap: ['CITY_TRAIN', 'REGIONAL_TRAIN']; use shorter windows.

## DB stations: D_Bahnhof_2020_alle.CSV

Rows: **6,519** · key: `eva` · rows sharing a key: **0**

| column | type | nulls | null % | distinct | min | max | non-ASCII |
|---|---|---:|---:|---:|---|---|---:|
| eva | String | 0 | 0.0 | 6,519 | 8000001 | 8098553 | 0 |
| ds100 | String | 0 | 0.0 | 6,519 | AA | WZS | 0 |
| name | String | 0 | 0.0 | 6,519 | Aachen Hbf | Ürzig(DB) | 1,527 |
| traffic | String | 0 | 0.0 | 5 | 78 | nur DPN | 0 |
| lon | Float64 | 0 | 0.0 | 6,512 | 6.070715 | 14.97908 | 0 |
| lat | Float64 | 0 | 0.0 | 6,513 | 47.411032 | 54.906839 | 0 |

Findings:

- 0 rows rejected (kept with reason, never dropped silently).
- 0 rows share a DS100 code with another row.

## DWD hourly observations

Rows: **132,000** · key: `station_id, observed_at_utc, product` · rows sharing a key: **0**

| column | type | nulls | null % | distinct | min | max | non-ASCII |
|---|---|---:|---:|---:|---|---|---:|
| station_id | String | 0 | 0.0 | 5 | 00433 | 02667 | 0 |
| observed_at_utc | Datetime(time_unit='us', time_zone='UTC') | 0 | 0.0 | 13,200 | 2025-06-12 00:00:00+00:00 | 2026-12-13 23:00:00+00:00 | 0 |
| product | String | 0 | 0.0 | 2 | air_temperature | precipitation | 0 |
| value | Float64 | 530 | 0.4 | 529 | -15.2 | 40.8 | 0 |
| quality_level | Int64 | 0 | 0.0 | 2 | 1 | 3 | 0 |

Findings:

- Covers 2025-06-12 00:00:00+00:00 to 2026-12-13 23:00:00+00:00 (UTC).

## History: piebro/deutsche-bahn-data (first 1M rows)

Rows: **1,000,000** · key: `id` · rows sharing a key: **0**

| column | type | nulls | null % | distinct | min | max | non-ASCII |
|---|---|---:|---:|---:|---|---|---:|
| station_name | String | 697 | 0.07 | 5,133 | Aachen Hbf | Ürzig (DB) | 263,663 |
| xml_station_name | String | 0 | 0.0 | 5,177 | Aachen Hbf | Ürzig(DB) | 252,691 |
| eva | String | 0 | 0.0 | 5,178 | 08000001 | 08098553 | 0 |
| train_number | String | 9,227 | 0.92 | 45,667 | 1 | 9997 | 0 |
| line_number | String | 17,050 | 1.71 | 316 |  | WIP | 2 |
| final_destination_station | String | 10,362 | 1.04 | 1,801 | Aachen Hbf | Übersee | 216,269 |
| delay_in_min | Int32 | 9,227 | 0.92 | 226 | -120 | 300 | 0 |
| time | Datetime(time_unit='ns', time_zone=None) | 0 | 0.0 | 3,344 | 2026-11-01 00:00:00 | 2026-11-03 07:43:00 | 0 |
| arrival_is_canceled | Boolean | 0 | 0.0 | 2 | False | True | 0 |
| departure_is_canceled | Boolean | 0 | 0.0 | 2 | False | True | 0 |
| train_type | String | 9,227 | 0.92 | 91 | ABR | vlx | 0 |
| is_additional_stop | Boolean | 0 | 0.0 | 2 | False | True | 0 |
| is_replacement_train | Boolean | 0 | 0.0 | 2 | False | True | 0 |
| replaced_train_type | String | 997,275 | 99.73 | 15 | CAN | vlx | 0 |
| replaced_train_number | String | 997,275 | 99.73 | 322 | 10017 | 9911 | 0 |
| has_plan_record | Boolean | 0 | 0.0 | 2 | False | True | 0 |
| train_line_ride_id | String | 0 | 0.0 | 54,982 | -1000774295649319585 | 999976718847540977 | 0 |
| train_line_station_num | Int32 | 0 | 0.0 | 102 | 1 | 127 | 0 |
| arrival_planned_time | Datetime(time_unit='ns', time_zone=None) | 86,784 | 8.68 | 3,400 | 2026-10-31 22:22:00 | 2026-11-03 07:46:00 | 0 |
| arrival_change_time | Datetime(time_unit='ns', time_zone=None) | 78,235 | 7.82 | 3,377 | 2026-10-31 22:59:00 | 2026-11-03 09:12:00 | 0 |
| departure_planned_time | Datetime(time_unit='ns', time_zone=None) | 84,570 | 8.46 | 3,399 | 2026-10-31 22:29:00 | 2026-11-03 07:47:00 | 0 |
| departure_change_time | Datetime(time_unit='ns', time_zone=None) | 76,773 | 7.68 | 3,345 | 2026-11-01 00:00:00 | 2026-11-03 07:43:00 | 0 |
| id | String | 0 | 0.0 | 1,000,000 | -1000774295649319585-261101... | 999976718847540977-26110304... | 0 |

Findings:

- Full file(s) hold 14,423,067 rows: this is the Spark-scale source.
- 95th percentile delay in the slice: 12.0 min.
