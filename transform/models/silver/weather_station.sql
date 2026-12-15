-- DWD weather stations (one row per station, latest description file wins).
with ranked as (
    select
        *,
        row_number() over (
            partition by weather_station_id order by _file_modified_ts desc, product asc
        ) as version_rank
    from {{ ref('stg_dwd__stations') }}
)

select
    weather_station_id,
    name,
    state,
    lat,
    lon,
    height_m
from ranked
where version_rank = 1
