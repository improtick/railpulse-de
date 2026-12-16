-- Sessionisation: late arrivals (15+ minutes) at one station form a disruption episode
-- until 30 minutes pass without another late arrival. LAG finds the gap, a running SUM of
-- "new episode" flags numbers the episodes. Times are shown in Europe/Berlin.
with late_arrivals as (
    select
        eva,
        planned_utc,
        delay_min
    from {{ ref('fct_stop_event') }}
    where
        kind = 'arrival'
        and is_final
        and is_cancelled = 0
        and delay_min >= 15
        and station_sk > 0
),

flagged as (
    select
        eva,
        planned_utc,
        delay_min,
        case
            when
                lag(planned_utc) over (partition by eva order by planned_utc)
                >= planned_utc - interval 30 minutes
                then 0
            else 1
        end as is_new_episode
    from late_arrivals
),

numbered as (
    select
        eva,
        planned_utc,
        delay_min,
        sum(is_new_episode) over (
            partition by eva order by planned_utc
            rows between unbounded preceding and current row
        ) as episode_no
    from flagged
),

episodes as (
    select
        eva,
        episode_no,
        min(planned_utc) as start_utc,
        max(planned_utc) as end_utc,
        count(*) as late_arrivals,
        max(delay_min) as max_delay_min
    from numbered
    group by eva, episode_no
)

select
    s.name as station,
    from_utc_timestamp(e.start_utc, 'Europe/Berlin') as start_berlin,
    from_utc_timestamp(e.end_utc, 'Europe/Berlin') as end_berlin,
    cast((unix_seconds(e.end_utc) - unix_seconds(e.start_utc)) / 60 as int) as duration_min,
    e.late_arrivals,
    e.max_delay_min
from episodes as e
inner join {{ ref('dim_station') }} as s on e.eva = s.eva and s.is_current
order by e.late_arrivals desc, duration_min desc, station asc
