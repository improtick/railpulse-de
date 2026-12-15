-- One row per train run (journey) with its line and end points. Live journeys come from
-- OpenBoards, past ones from the piebro history; the latest observation wins.
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key='journey_id',
    matched_condition='DBT_INTERNAL_SOURCE.last_seen_utc >= DBT_INTERNAL_DEST.last_seen_utc',
    liquid_clustered_by=['service_date'],
    on_schema_change='append_new_columns',
) }}

with live as (
    select
        journey_id,
        {{ berlin_date('coalesce(journey_start_utc, planned_utc)') }} as service_date,
        category,
        journey_number,
        line,
        origin_eva,
        destination_eva,
        'live' as source,
        observed_utc,
        _ingested_ts
    from {{ ref('stg_openboards__events') }}
    where {{ since_last_run('_ingested_ts', var('lookback_hours')) }}
),

history as (
    select
        journey_id,
        journey_start_date as service_date,
        category,
        journey_number,
        line,
        cast(null as string) as origin_eva,  -- history has the destination name only
        cast(null as string) as destination_eva,
        'history' as source,
        observed_utc,
        _ingested_ts
    from {{ ref('stg_history__stop_events') }}
    where {{ since_last_run('_ingested_ts', var('lookback_hours')) }}
),

ranked as (
    select
        *,
        row_number() over (
            partition by journey_id order by observed_utc desc, _ingested_ts desc
        ) as version_rank
    from (
        select * from live
        union all
        select * from history
    ) as unioned
)

select
    journey_id,
    service_date,
    category,
    journey_number,
    line,
    origin_eva,
    destination_eva,
    source,
    observed_utc as last_seen_utc,
    _ingested_ts,
    current_timestamp() as _loaded_utc
from ranked
where version_rank = 1
