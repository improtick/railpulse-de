-- Transaction fact, grain: train journey x station x arrival/departure, latest state.
-- Incremental MERGE on the event key: silver rows written since this model's last run
-- (silver _loaded_utc), plus facts still pointing at the unknown station whose EVA number
-- now exists in dim_station (late-arriving dimension: the next run re-points them).
-- Backfill: --vars '{backfill_from: 2026-10-01, backfill_to: 2026-10-07}' reloads those
-- service days from silver (make dbt-backfill); the MERGE makes it idempotent.
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key='stop_event_sk',
    liquid_clustered_by=['date_key', 'station_sk'],
    on_schema_change='append_new_columns',
) }}

{%- set backfill_from = var('backfill_from', none) -%}
{%- set backfill_to = var('backfill_to', backfill_from) %}

with changed as (
    select *
    from {{ ref('stop_event') }}
    where
        {{ since_last_run('_loaded_utc') }}
        {%- if is_incremental() %}
            or eva in (
                select distinct f.eva
                from {{ this }} as f
                inner join {{ ref('dim_station') }} as d
                    on
                        f.eva = d.eva
                        and f.planned_utc >= d.valid_from
                        and f.planned_utc < d.valid_to
                where f.station_sk = -1
            )
        {%- endif %}
        {%- if backfill_from %}
            or (
                planned_utc >= cast('{{ backfill_from }}' as timestamp) - make_dt_interval(1)
                and planned_utc < cast('{{ backfill_to }}' as timestamp) + make_dt_interval(2)
                and {{ berlin_date('planned_utc') }}
                between cast('{{ backfill_from }}' as date) and cast('{{ backfill_to }}' as date)
            )
        {%- endif %}
),

keyed as (
    select
        e.*,
        {{ berlin_date('e.planned_utc') }} as service_date,
        j.category,
        j.line
    from changed as e
    left join {{ ref('journey') }} as j on e.journey_id = j.journey_id
)

select
    {{ surrogate_key(['k.journey_id', 'k.eva', 'k.kind']) }} as stop_event_sk,
    cast({{ date_key('k.service_date') }} as int) as date_key,
    {{ berlin_minute_of_day('k.planned_utc') }} as planned_time_key,
    case
        when k.is_cancelled then -2
        when k.actual_utc is null then -1
        else {{ berlin_minute_of_day('k.actual_utc') }}
    end as actual_time_key,
    coalesce(s.station_sk, -1) as station_sk,
    coalesce(l.train_line_sk, -1) as train_line_sk,
    case
        when k.is_cancelled then -2
        else coalesce(b.delay_band_sk, -1)
    end as delay_band_sk,
    k.journey_id,
    k.eva,
    k.kind,
    k.time_type,
    k.planned_utc,
    k.actual_utc,
    {{ utc_hour('k.planned_utc') }} as planned_hour_utc,
    cast(k.delay_min as double) as delay_min,
    -- final = the event happened (REAL) or was cancelled; forecasts may still change
    k.time_type = 'REAL' or k.is_cancelled as is_final,
    case
        when k.time_type = 'REAL' and not k.is_cancelled and k.delay_min < 6 then 1 else 0
    end as is_on_time,
    case when k.is_cancelled then 1 else 0 end as is_cancelled,
    case
        when k.time_type = 'REAL' and not k.is_cancelled and k.delay_min >= 60 then 1 else 0
    end as is_severe,
    k.is_additional,
    k.source,
    k._ingested_ts,
    current_timestamp() as _loaded_utc
from keyed as k
left join {{ ref('dim_station') }} as s
    on
        k.eva = s.eva
        and k.planned_utc >= s.valid_from
        and k.planned_utc < s.valid_to
left join {{ ref('dim_train_line') }} as l
    on
        k.category <=> l.category
        and k.line <=> l.line
        and l.train_line_sk <> -1
left join {{ ref('dim_delay_band') }} as b
    on
        k.delay_min >= coalesce(b.min_delay_min, -1000000)
        and k.delay_min < coalesce(b.max_delay_min, 1000000)
        and b.delay_band_sk > 0
