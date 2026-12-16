-- Which stations cause most of the severe delays? Stations ranked by arrivals 60+ minutes
-- late, with the running share of all severe arrivals (Pareto). Pattern: ranking and
-- running totals with window functions.
with station_totals as (
    select
        s.eva,
        max_by(s.name, s.valid_from) as station,
        sum(f.final_events) as final_arrivals,
        sum(f.on_time_events) as on_time_arrivals,
        sum(f.severe_events) as severe_arrivals
    from {{ ref('fct_station_day') }} as f
    inner join {{ ref('dim_station') }} as s on f.station_sk = s.station_sk
    where f.kind = 'arrival' and f.station_sk > 0
    group by s.eva
    having sum(f.final_events) >= {{ var('min_arrivals', 1000) }}
)

select
    rank() over (order by severe_arrivals desc) as severe_rank,
    station,
    final_arrivals,
    severe_arrivals,
    round(try_divide(on_time_arrivals, final_arrivals), 3) as punctuality,
    round(
        try_divide(
            sum(severe_arrivals) over (
                order by severe_arrivals desc rows between unbounded preceding and current row
            ),
            sum(severe_arrivals) over ()
        ),
        3
    ) as cum_share_severe
from station_totals
order by severe_rank, station
