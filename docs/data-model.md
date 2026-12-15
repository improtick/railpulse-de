# Data model

How RailPulse DE turns bronze into analysis-ready data: who uses it, the conceptual,
logical (silver, 3NF) and physical (gold, star schema) models, the bus matrix, the grain of
every fact, and how history, late data and unknown keys are handled. Built from the real
bronze columns of 15 Dec 2026. Decisions and alternatives: [ADR-0008](adr/0008-star-schema.md).

## Who uses the data, and for what

| Consumer | Question | Reads |
| --- | --- | --- |
| Regional operations manager | Which stations, hours and train lines to fix first? | `fct_station_day`, `fct_stop_event`, dashboard |
| Customer service lead | How many claims to expect, how fast we decide, EUR exposure? | `fct_claim`, `fct_claim_backlog_day` |
| Analysts / BI developers | Any KPI by any conformed dimension, without cleaning | gold star schema + metric view |
| Data scientists | Does weather or time of day predict delay? | `fct_stop_event` + `fct_weather_hourly` joined on station, date and hour |

Rules that make the datasets join and correlate cleanly:

- **One service day (Betriebstag):** `date_key` is the planned time's date in Europe/Berlin
  (a 23:50 train that leaves at 00:10 belongs to the day it was planned). All timestamps
  are stored in UTC.
- **One station key:** every fact uses `station_sk` from `dim_station`; the EVA number is the
  business key in every source (OpenBoards `evaNumber`, history `eva`, tickets `from_eva`/`to_eva`).
- **One time grain for joins:** `time_key` (minute of day) is Europe/Berlin local time, as
  the KPIs need; facts also carry `hour_utc`, because DWD reports in UTC, so weather joins
  stop events without DST guessing.

## Conceptual model

```mermaid
erDiagram
    STATION ||--o{ STOP_EVENT : "trains stop at"
    JOURNEY ||--|{ STOP_EVENT : "consists of"
    STATION }o--|| WEATHER_STATION : "nearest"
    WEATHER_STATION ||--o{ WEATHER_OBSERVATION : "measures"
    CUSTOMER ||--o{ TICKET : "buys"
    TICKET }o--|| JOURNEY : "is for"
    TICKET ||--o| CLAIM : "may lead to"
    CLAIM ||--o{ CLAIM_STATUS_CHANGE : "moves through"
```

A **journey** is one train run on one day (`journeyId`). It stops at many **stations**;
each arrival or departure is a **stop event** with a planned and an actual time. A
**customer** buys a **ticket** for a journey; a delayed arrival may lead to a **claim**
(Fahrgastrechte: 25 % of the price from 60 minutes, 50 % from 120 minutes).

## Logical model: silver (third normal form)

Silver removes duplicates and repeated attributes: every non-key column depends on the
whole key and nothing else. Journey attributes live once in `journey`, not on every stop;
station versions live in `station_version`. Personal data is pseudonymised here: raw names,
emails and IBANs never leave bronze.

```mermaid
erDiagram
    journey ||--|{ stop_event : has
    station_version }o..o{ stop_event : "eva"
    weather_station ||--o{ weather_observation : measures
    station_weather_map }o--|| weather_station : "maps to"
    customer ||--o{ ticket : buys
    journey ||--o{ ticket : "is for"
    ticket ||--o| claim : "leads to"
    claim ||--o{ claim_status_change : "history of"

    journey {
        string journey_id PK "OpenBoards journeyId; history: train_line_ride_id"
        date service_date "Europe/Berlin"
        string category "ICE, IC, RE, RB, S"
        string journey_number
        string line
        string origin_eva
        string destination_eva
        string source "live or history"
    }
    stop_event {
        string journey_id PK, FK
        string eva PK
        string kind PK "arrival or departure"
        timestamp planned_utc
        timestamp actual_utc "null if cancelled"
        string time_type "SCHEDULE, PREVIEW, REAL"
        string planned_platform
        string actual_platform
        boolean is_cancelled
        boolean is_additional
        double delay_min
        timestamp first_seen_utc
        timestamp last_seen_utc "latest observation wins"
    }
    station_version {
        string eva PK
        string version_sha PK "content hash of the CSV"
        string ds100
        string name
        string traffic "FV, RV, nur DPN"
        double lat
        double lon
        timestamp first_landed_utc "valid_from for SCD2"
    }
    station_weather_map {
        string eva PK
        string product PK "air_temperature, precipitation"
        string weather_station_id FK
        double distance_km
    }
    weather_station {
        string weather_station_id PK
        string name
        string state
        double lat
        double lon
        int height_m
    }
    weather_observation {
        string weather_station_id PK, FK
        string product PK
        timestamp observed_utc PK
        double value "null when DWD -999"
        int quality_level
    }
    customer {
        bigint customer_id PK
        string customer_hash "salted sha256, salt in secret scope"
        string email_hash
        string iban_hash
        string postcode_area "first 2 digits only"
        timestamp updated_utc
    }
    ticket {
        bigint ticket_id PK
        bigint customer_id FK
        string journey_id FK
        string from_eva
        string to_eva
        decimal price_eur
        int travel_class
        timestamp planned_arrival_utc
    }
    claim {
        bigint claim_id PK
        bigint ticket_id FK
        string status
        timestamp submitted_utc
        timestamp decided_utc
        timestamp paid_utc
        string reject_reason
        decimal compensation_eur
        int reported_delay_min
        boolean is_withdrawn "CDC delete"
    }
    claim_status_change {
        bigint change_id PK "CDC change_id"
        bigint claim_id FK
        string status
        timestamp changed_utc
    }
```

`stop_event` keeps the **latest observation** per `(journey_id, eva, kind)`: OpenBoards
repeats every event in each 2-minute poll and revises it until `time_type = REAL`, so the
silver MERGE replaces older versions (revised source data). History rows (one per stop with
arrival and departure columns) are unpivoted into the same two rows per stop.

## Physical model: gold (star schema)

Gold is denormalised on purpose: analysts filter and group by station name, line or delay
band without joining five tables, and the BI engine aggregates one fact table at a time.
All tables are Delta in `rpde_<env>.gold`, with liquid clustering on the columns most
filters use.

```mermaid
erDiagram
    dim_date ||--o{ fct_stop_event : "service date"
    dim_time_of_day ||--o{ fct_stop_event : "planned and actual time"
    dim_station ||--o{ fct_stop_event : station
    dim_train_line ||--o{ fct_stop_event : line
    dim_delay_band ||--o{ fct_stop_event : band
    dim_date ||--o{ fct_station_day : day
    dim_station ||--o{ fct_station_day : station
    dim_date ||--o{ fct_claim : "submitted, decided, paid"
    dim_station ||--o{ fct_claim : "from and to"
    dim_customer ||--o{ fct_claim : customer
    dim_delay_band ||--o{ fct_claim : band
    dim_train_line ||--o{ fct_claim : line
    dim_date ||--o{ fct_claim_backlog_day : day
    dim_date ||--o{ fct_weather_hourly : day
    dim_weather_station ||--o{ fct_weather_hourly : "weather station"

    fct_stop_event {
        bigint stop_event_sk PK
        int date_key FK "service day, Europe/Berlin"
        int planned_time_key FK "role: planned"
        int actual_time_key FK "role: actual, -2 if cancelled"
        bigint station_sk FK
        bigint train_line_sk FK
        int delay_band_sk FK
        string journey_id "degenerate"
        string kind "degenerate: arrival or departure"
        int hour_utc "join key to weather"
        double delay_min "additive (sum), average via metric view"
        int is_on_time "additive, delay under 6 min"
        int is_cancelled "additive"
        int is_severe "additive, delay 60 min or more"
        string source "live or history"
    }
    fct_station_day {
        int date_key PK, FK
        bigint station_sk PK, FK
        string kind PK
        int planned_events "additive"
        int cancelled_events "additive"
        int on_time_events "additive"
        int severe_events "additive"
        double delay_min_sum "additive"
        double delay_min_max "non-additive"
        double punctuality_rate "non-additive, derived"
    }
    fct_claim {
        bigint claim_id PK "one row per claim, updated in place"
        int submitted_date_key FK
        int decided_date_key FK "-2 until decided"
        int paid_date_key FK "-2 until paid"
        bigint customer_sk FK
        bigint from_station_sk FK
        bigint to_station_sk FK
        bigint train_line_sk FK
        int delay_band_sk FK
        string status
        decimal ticket_price_eur "additive"
        int reported_delay_min "non-additive"
        double actual_delay_min "non-additive, from fct_stop_event"
        decimal expected_compensation_eur "additive, 25 or 50 percent rule"
        decimal compensation_eur "additive"
        int days_to_decision "non-additive lag"
        int days_to_payment "non-additive lag"
    }
    fct_claim_backlog_day {
        int date_key PK, FK
        string status PK
        int open_claims "semi-additive: not across days"
        decimal open_exposure_eur "semi-additive: not across days"
        int new_claims "additive"
    }
    fct_weather_hourly {
        bigint weather_station_sk PK, FK
        int date_key PK, FK
        int hour_utc PK
        double temperature_c "non-additive"
        double precipitation_mm "additive over time"
    }
    dim_station {
        bigint station_sk PK
        string eva "business key"
        string ds100
        string name
        string traffic
        string weather_station_id "nearest active DWD station"
        timestamp valid_from
        timestamp valid_to
        boolean is_current
    }
    dim_customer {
        bigint customer_sk PK
        string customer_hash "business key, pseudonymised"
        string postcode_area
        string iban_hash "a change opens a new version"
        timestamp valid_from
        timestamp valid_to
        boolean is_current
    }
    dim_train_line {
        bigint train_line_sk PK
        string category
        string line
        string product_class "long distance, regional, S-Bahn"
    }
    dim_delay_band {
        int delay_band_sk PK
        string band "on time, 6-59, 60-119, 120+"
        int min_delay
        int max_delay
        decimal compensation_pct "0, 0, 25, 50"
    }
    dim_date {
        int date_key PK "yyyymmdd"
        date date
        int iso_week
        string weekday_de "Montag ..."
        boolean is_holiday_de
        string month_name_de
    }
    dim_time_of_day {
        int time_key PK "minute of day 0-1439, Europe/Berlin"
        int hour
        string day_part "Nacht, Morgen, HVZ, Tag, Abend"
        boolean is_peak "Hauptverkehrszeit"
    }
    dim_weather_station {
        bigint weather_station_sk PK
        string weather_station_id
        string name
        string state
        int height_m
    }
```

Clustering: `fct_stop_event` by `(date_key, station_sk)`, `fct_station_day` by `date_key`,
`fct_claim` by `submitted_date_key`, `fct_weather_hourly` by `(date_key, weather_station_sk)`.
Small dimensions are broadcast in joins; Segment 11 measures the effect.

## Bus matrix

Business processes (rows) against conformed dimensions (columns). Every ✓ is the same
dimension table with the same keys, so the facts can be compared side by side.

| Business process | Fact table | Date | Time of day | Station | Train line | Delay band | Customer | Weather station |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Train stops | `fct_stop_event` | ✓ | ✓ (planned, actual) | ✓ | ✓ | ✓ | | via station |
| Station punctuality per day | `fct_station_day` | ✓ | | ✓ | | | | |
| Compensation claims | `fct_claim` | ✓ (submitted, decided, paid) | | ✓ (from, to) | ✓ | ✓ | ✓ | |
| Claims backlog per day | `fct_claim_backlog_day` | ✓ | | | | | | |
| Weather | `fct_weather_hourly` | ✓ | | via mapping | | | | ✓ |

## Grain and fact type

| Fact | Type | Grain (one row per) | Why this type |
| --- | --- | --- | --- |
| `fct_stop_event` | Transaction | train journey × station × arrival/departure, latest state | The atomic event; every KPI can be rebuilt from it |
| `fct_station_day` | Periodic snapshot | station × service day × kind | Fast daily trends and the dashboard's main page; one row even on days without delay |
| `fct_claim` | Accumulating snapshot | claim, updated as it moves submitted → decided → paid | Lags between milestones (days to decision) are the service lead's question |
| `fct_claim_backlog_day` | Periodic snapshot | service day × claim status | Staffing needs the open backlog at the end of each day |
| `fct_weather_hourly` | Transaction | weather station × hour | DWD's own grain; aggregates up, never down |

Additivity is labelled on every measure above: counts and sums are **additive**; open
backlog and exposure are **semi-additive** (sum across status, never across days, use the
last day); rates, maxima, averages and lags are **non-additive** and are computed in the
metric view from additive parts (e.g. punctuality = `sum(on_time_events) / sum(planned_events - cancelled_events)`
for `kind = 'arrival'`, as defined in [requirements.md](requirements.md)).

## Dimensions and history

| Dimension | SCD type | Why |
| --- | --- | --- |
| `dim_station` | Type 2 (dbt snapshot on `station_version`) | Names, DS100 codes and traffic class change between CSV releases; old facts must keep the station as it was |
| `dim_customer` | Type 2 (dbt snapshot on silver `customer`) | A changed payout account (IBAN hash) or postcode is audit-relevant for claims |
| `dim_train_line` | Type 1 | A corrected category label should apply everywhere |
| `dim_weather_station` | Type 1 | Coordinates and names are master data without business history |
| `dim_delay_band` | Static (seeded) | Defined by the Fahrgastrechte rules |
| `dim_date`, `dim_time_of_day` | Static (generated) | Calendar; German weekday names and public holidays |

**Role-playing dimensions:** `dim_date` plays service date, submitted, decided and paid date;
`dim_time_of_day` plays planned and actual time; `dim_station` plays station, from-station
and to-station.

## Late and unknown data

- **Unknown members:** every dimension has `-1 = Unknown` (key not found, e.g. an EVA number
  that is not in the 2020 station file) and `-2 = Not applicable` (e.g. `paid_date_key` of an
  unpaid claim, `actual_time_key` of a cancelled stop). Facts never have null foreign keys,
  so inner joins never lose rows.
- **Late-arriving dimensions:** a new station first appears in a stop event and gets `-1`;
  when the station file contains it, the incremental model re-points those facts (tested in
  Segment 10).
- **Late-arriving and revised facts:** forecasts change until `REAL`; the silver MERGE on
  `(journey_id, eva, kind)` keeps the latest observation, and gold rebuilds the affected
  service days only.
- **Backfill:** history months and any past service day can be re-run by `date_key`; the
  models are idempotent (MERGE), so a re-run replaces and never duplicates.

## Table purposes

| Table | Purpose |
| --- | --- |
| `silver.journey` | One train run per service day with its line and endpoints |
| `silver.stop_event` | Latest known state of every arrival and departure, live and history |
| `silver.station_version` | Every version of the station master data, with when it first appeared |
| `silver.station_weather_map` | Nearest active DWD station per railway station and product |
| `silver.weather_station` | DWD station master data |
| `silver.weather_observation` | Hourly temperature and precipitation, deduplicated across daily zips |
| `silver.customer` | Pseudonymised customers (hashes, postcode area) |
| `silver.ticket` | Tickets with route, price and the journey they are for |
| `silver.claim` | Current state of every claim, withdrawn claims flagged |
| `silver.claim_status_change` | Every status change from CDC, for lags and backlog |
| `gold.fct_stop_event` | Atomic stop events for any delay analysis |
| `gold.fct_station_day` | Daily punctuality per station for trends and the dashboard |
| `gold.fct_claim` | Claim lifecycle with milestones and compensation |
| `gold.fct_claim_backlog_day` | Open claims and exposure at the end of each day |
| `gold.fct_weather_hourly` | Hourly weather per DWD station for correlation |
| `gold.dim_*` | Conformed dimensions described above |
