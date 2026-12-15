-- Latest known state of every arrival and departure (grain: journey x station x kind).
-- OpenBoards repeats and revises each event until it is REAL: the MERGE replaces an older
-- version and never lets an older one overwrite a newer one (matched_condition).
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['journey_id', 'eva', 'kind'],
    matched_condition='DBT_INTERNAL_SOURCE.last_seen_utc >= DBT_INTERNAL_DEST.last_seen_utc',
    merge_exclude_columns=['first_seen_utc'],
    liquid_clustered_by=['planned_utc', 'eva'],
    on_schema_change='append_new_columns',
) }}

with live as (
    select
        journey_id,
        eva,
        kind,
        planned_utc,
        effective_utc,
        time_type,
        planned_platform,
        actual_platform,
        is_cancelled,
        is_additional,
        observed_utc,
        _ingested_ts,
        'live' as source
    from {{ ref('stg_openboards__events') }}
    where {{ since_last_run('_ingested_ts', var('lookback_hours')) }}
),

history as (
    select
        journey_id,
        eva,
        kind,
        planned_utc,
        effective_utc,
        time_type,
        planned_platform,
        actual_platform,
        is_cancelled,
        is_additional,
        observed_utc,
        _ingested_ts,
        'history' as source
    from {{ ref('stg_history__stop_events') }}
    where {{ since_last_run('_ingested_ts', var('lookback_hours')) }}
),

ranked as (
    select
        *,
        min(observed_utc) over (partition by journey_id, eva, kind) as first_seen_utc,
        row_number() over (
            partition by journey_id, eva, kind order by observed_utc desc, _ingested_ts desc
        ) as version_rank
    from (
        select * from live
        union all
        select * from history
    ) as unioned
)

select
    journey_id,
    eva,
    kind,
    planned_utc,
    case when not is_cancelled then effective_utc end as actual_utc,
    time_type,
    planned_platform,
    actual_platform,
    is_cancelled,
    is_additional,
    case
        when not is_cancelled
            then round({{ minutes_between('planned_utc', 'effective_utc') }}, 1)
    end as delay_min,
    first_seen_utc,
    observed_utc as last_seen_utc,
    source,
    _ingested_ts,
    current_timestamp() as _loaded_utc
from ranked
where version_rank = 1
