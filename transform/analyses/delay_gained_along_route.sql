-- Where do trains lose time? For each arrival, the delay gained since the previous arrival
-- of the same train run (LAG over the journey), then the average per station. A positive
-- value means trains reach this station later than they left the previous one.
with arrivals as (
    select
        eva,
        delay_min
        - lag(delay_min) over (partition by journey_id order by planned_utc) as delay_gained_min
    from {{ ref('fct_stop_event') }}
    where kind = 'arrival' and is_final and is_cancelled = 0 and station_sk > 0
),

per_station as (
    select
        eva,
        count(*) as arrivals,
        avg(delay_gained_min) as avg_delay_gained_min,
        percentile_approx(delay_gained_min, 0.9) as p90_delay_gained_min
    from arrivals
    where delay_gained_min is not null
    group by eva
    having count(*) >= {{ var('min_arrivals', 1000) }}
)

select
    s.name as station,
    p.arrivals,
    round(p.avg_delay_gained_min, 2) as avg_gained_min,
    round(p.p90_delay_gained_min, 1) as p90_gained_min
from per_station as p
inner join {{ ref('dim_station') }} as s on p.eva = s.eva and s.is_current
order by avg_gained_min desc, station asc
