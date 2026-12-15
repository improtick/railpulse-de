-- Transaction fact, grain: DWD weather station x UTC hour (DWD's own grain). Temperature
-- and precipitation side by side, so a stop event joins one row on station and hour.
-- Rebuilt in full each run (~0.5 M rows).
with pivoted as (
    select
        weather_station_id,
        observed_utc as hour_utc,
        max(case when product = 'air_temperature' then value end) as temperature_c,
        max(case when product = 'precipitation' then value end) as precipitation_mm
    from {{ ref('weather_observation') }}
    group by weather_station_id, observed_utc
)

select
    coalesce(w.weather_station_sk, -1) as weather_station_sk,
    cast({{ date_key(berlin_date('p.hour_utc')) }} as int) as date_key,
    p.hour_utc,
    p.temperature_c,
    p.precipitation_mm
from pivoted as p
left join {{ ref('dim_weather_station') }} as w
    on p.weather_station_id = w.weather_station_id and w.weather_station_sk <> -1
