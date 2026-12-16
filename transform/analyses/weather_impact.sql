-- Does rain or frost make trains late? Each final arrival is joined to the hourly weather of
-- the nearest DWD station with data (as of the station version), then grouped into bands.
with arrivals as (
    select
        f.planned_hour_utc,
        f.is_on_time,
        f.delay_min,
        s.precipitation_station_id,
        s.temperature_station_id
    from {{ ref('fct_stop_event') }} as f
    inner join {{ ref('dim_station') }} as s on f.station_sk = s.station_sk
    where f.kind = 'arrival' and f.is_final and f.is_cancelled = 0 and f.station_sk > 0
),

weather as (
    select
        ws.weather_station_id,
        w.hour_utc,
        w.temperature_c,
        w.precipitation_mm
    from {{ ref('fct_weather_hourly') }} as w
    inner join {{ ref('dim_weather_station') }} as ws
        on w.weather_station_sk = ws.weather_station_sk
),

banded as (
    select
        a.is_on_time,
        a.delay_min,
        case
            when rain.precipitation_mm is null then '9 no data'
            when rain.precipitation_mm = 0 then '1 dry'
            when rain.precipitation_mm < 1 then '2 light (<1 mm/h)'
            when rain.precipitation_mm < 4 then '3 medium (1-4 mm/h)'
            else '4 heavy (4+ mm/h)'
        end as rain_band,
        case
            when air.temperature_c is null then '9 no data'
            when air.temperature_c < 0 then '1 frost (<0 °C)'
            when air.temperature_c < 25 then '2 mild (0-25 °C)'
            else '3 hot (25+ °C)'
        end as temperature_band
    from arrivals as a
    left join weather as rain
        on
            a.precipitation_station_id = rain.weather_station_id
            and a.planned_hour_utc = rain.hour_utc
    left join weather as air
        on
            a.temperature_station_id = air.weather_station_id
            and a.planned_hour_utc = air.hour_utc
)

select
    'rain' as factor,
    rain_band as band,
    count(*) as arrivals,
    round(avg(is_on_time), 3) as punctuality,
    round(avg(delay_min), 2) as avg_delay_min
from banded
group by rain_band

union all

select
    'temperature' as factor,
    temperature_band as band,
    count(*) as arrivals,
    round(avg(is_on_time), 3) as punctuality,
    round(avg(delay_min), 2) as avg_delay_min
from banded
group by temperature_band

order by factor, band
