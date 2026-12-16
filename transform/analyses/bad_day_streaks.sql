-- Gaps and islands: the longest runs of consecutive bad days per station (arrival
-- punctuality under 80 %). Consecutive dates minus their row number give one island key.
-- A day with too few arrivals to judge ends a streak.
with station_days as (
    select
        s.eva,
        d.calendar_date,
        try_divide(sum(f.on_time_events), sum(f.final_events)) as punctuality
    from {{ ref('fct_station_day') }} as f
    inner join {{ ref('dim_station') }} as s on f.station_sk = s.station_sk
    inner join {{ ref('dim_date') }} as d on f.date_key = d.date_key
    where f.kind = 'arrival' and f.station_sk > 0
    group by s.eva, d.calendar_date
    having sum(f.final_events) >= {{ var('min_daily_arrivals', 50) }}
),

bad_days as (
    select
        eva,
        calendar_date,
        punctuality,
        date_sub(
            calendar_date,
            cast(row_number() over (partition by eva order by calendar_date) as int)
        ) as island
    from station_days
    where punctuality < 0.8
),

streaks as (
    select
        eva,
        min(calendar_date) as first_day,
        max(calendar_date) as last_day,
        count(*) as bad_days,
        round(avg(punctuality), 3) as avg_punctuality
    from bad_days
    group by eva, island
)

select
    rank() over (order by st.bad_days desc) as streak_rank,
    s.name as station,
    st.first_day,
    st.last_day,
    st.bad_days,
    st.avg_punctuality
from streaks as st
inner join {{ ref('dim_station') }} as s on st.eva = s.eva and s.is_current
order by streak_rank, st.first_day, station
