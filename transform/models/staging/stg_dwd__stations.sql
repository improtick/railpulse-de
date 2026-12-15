-- DWD weather stations, listed once per product file.
select
    station_id as weather_station_id,
    product,
    name,
    state,
    lat,
    lon,
    height_m,
    active_until,
    _file_modified_ts,
    _ingested_ts
from {{ source('bronze', 'dwd_stations') }}
