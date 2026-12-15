-- Periodic snapshot, grain: station x service day x arrival/departure.
-- Incremental by whole service days: every day touched by a changed stop event since the
-- last run is rebuilt (delete+insert on date_key), so revised or re-pointed events move
-- between stations without leaving stale rows behind. Backfill = the same, for old days.
{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='date_key',
    liquid_clustered_by=['date_key'],
    on_schema_change='append_new_columns',
) }}

{#- The high-water mark is read once, before the delete+insert, and inlined as a literal:
    a subquery on this table would see it change between the delete and the insert. -#}
{%- set last_run = high_water_mark(this, '_loaded_utc') if is_incremental() else none %}

with events as (
    select *
    from {{ ref('fct_stop_event') }}
    {%- if last_run is not none %}
        where date_key in (
            select distinct changed.date_key
            from {{ ref('fct_stop_event') }} as changed
            where changed._loaded_utc > timestamp '{{ last_run }}'
        )
    {%- endif %}
)

select
    date_key,
    station_sk,
    kind,
    count(*) as planned_events,
    sum(is_cancelled) as cancelled_events,
    count_if(is_final and is_cancelled = 0) as final_events,
    sum(is_on_time) as on_time_events,
    sum(is_severe) as severe_events,
    sum(case when is_final and is_cancelled = 0 then delay_min end) as delay_min_sum,
    max(case when is_final and is_cancelled = 0 then delay_min end) as delay_min_max,
    -- convenience only: never sum or average this column, recompute it from the counts
    try_divide(sum(is_on_time), count_if(is_final and is_cancelled = 0)) as punctuality_rate,
    current_timestamp() as _loaded_utc
from events
group by date_key, station_sk, kind
