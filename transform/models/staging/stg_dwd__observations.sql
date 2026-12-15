-- DWD hourly values; daily zips overlap (about 500 days each), so rows repeat across files.
select
    station_id as weather_station_id,
    product,
    observed_at_utc as observed_utc,
    value,
    quality_level,
    _file_modified_ts,
    _ingested_ts
from {{ source('bronze', 'dwd_observations') }}
