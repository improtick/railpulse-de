-- Railway stations, SCD Type 2 (ranges from int_station_history), with the nearest DWD
-- station for air temperature and precipitation. Facts join on eva and planned time.
with weather as (
    select
        eva,
        max(case when product = 'air_temperature' then weather_station_id end)
            as temperature_station_id,
        max(case when product = 'precipitation' then weather_station_id end)
            as precipitation_station_id
    from {{ ref('station_weather_map') }}
    group by eva
)

select
    s.station_sk,
    s.eva,
    s.ds100,
    s.name,
    s.traffic,
    s.lat,
    s.lon,
    w.temperature_station_id,
    w.precipitation_station_id,
    s.valid_from,
    s.valid_to,
    s.is_current
from {{ ref('int_station_history') }} as s
left join weather as w on s.eva = w.eva
union all
select
    cast(-1 as bigint) as station_sk,
    cast(null as string) as eva,
    cast(null as string) as ds100,
    'Unbekannt' as name,
    cast(null as string) as traffic,
    cast(null as double) as lat,
    cast(null as double) as lon,
    cast(null as string) as temperature_station_id,
    cast(null as string) as precipitation_station_id,
    timestamp '1900-01-01 00:00:00Z' as valid_from,
    timestamp '9999-12-31 00:00:00Z' as valid_to,
    true as is_current
union all
select
    cast(-2 as bigint) as station_sk,
    null as eva,
    null as ds100,
    'Nicht zutreffend' as name,
    null as traffic,
    null as lat,
    null as lon,
    null as temperature_station_id,
    null as precipitation_station_id,
    timestamp '1900-01-01 00:00:00Z' as valid_from,
    timestamp '9999-12-31 00:00:00Z' as valid_to,
    true as is_current
