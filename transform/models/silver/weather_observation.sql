-- Hourly DWD values, deduplicated across the overlapping daily zips (newest file wins,
-- because DWD corrects values after quality control).
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['weather_station_id', 'product', 'observed_utc'],
    liquid_clustered_by=['observed_utc'],
    on_schema_change='append_new_columns',
) }}

with ranked as (
    select
        *,
        row_number() over (
            partition by weather_station_id, product, observed_utc
            order by _file_modified_ts desc, _ingested_ts desc
        ) as version_rank
    from {{ ref('stg_dwd__observations') }}
    where {{ since_last_run('_ingested_ts', var('lookback_hours')) }}
)

select
    weather_station_id,
    product,
    observed_utc,
    value,
    quality_level,
    _file_modified_ts as published_utc,
    _ingested_ts,
    current_timestamp() as _loaded_utc
from ranked
where version_rank = 1
