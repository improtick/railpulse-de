-- Nearest DWD station with data, per railway station and product (air temperature,
-- precipitation can come from different stations). distance_km tells how far it is.
with stations as (
    select
        eva,
        lat,
        lon
    from (
        select
            *,
            row_number() over (partition by eva order by first_landed_utc desc) as version_rank
        from {{ ref('station_version') }}
    )
    where version_rank = 1 and lat is not null and lon is not null
),

measured as (
    select distinct
        weather_station_id,
        product
    from {{ ref('weather_observation') }}
),

candidates as (
    select
        m.product,
        w.weather_station_id,
        w.lat,
        w.lon
    from measured as m
    inner join {{ ref('weather_station') }} as w on m.weather_station_id = w.weather_station_id
),

distances as (
    select
        s.eva,
        c.product,
        c.weather_station_id,
        {{ distance_km('s.lat', 's.lon', 'c.lat', 'c.lon') }} as distance_km
    from stations as s
    cross join candidates as c
)

select
    eva,
    product,
    min_by(weather_station_id, distance_km) as weather_station_id,
    round(min(distance_km), 1) as distance_km
from distances
group by eva, product
