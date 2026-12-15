-- Reconciliation: every silver stop event is in gold exactly once, and the daily
-- snapshot adds up to the transaction fact. Any row returned fails the build.
with counts as (
    select
        (select count(*) from {{ ref('stop_event') }}) as silver_events,
        (select count(*) from {{ ref('fct_stop_event') }}) as gold_events,
        (select sum(planned_events) from {{ ref('fct_station_day') }}) as station_day_events
)

select *
from counts
where silver_events <> gold_events or gold_events <> station_day_events
