-- DWD weather stations, Type 1 (master data without business history).
select
    {{ surrogate_key(['weather_station_id']) }} as weather_station_sk,
    weather_station_id,
    name,
    state,
    lat,
    lon,
    height_m
from {{ ref('weather_station') }}
union all
select
    cast(-1 as bigint) as weather_station_sk,
    cast(null as string) as weather_station_id,
    'Unbekannt' as name,
    cast(null as string) as state,
    cast(null as double) as lat,
    cast(null as double) as lon,
    cast(null as int) as height_m
