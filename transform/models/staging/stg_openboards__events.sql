-- One row per event per OpenBoards poll: typed, renamed, keys normalised.
-- The same event repeats in every 2-minute poll until it is REAL; silver keeps the latest.
with source as (
    select * from {{ source('bronze', 'openboards_events') }}
)

select
    journeyId as journey_id,
    {{ eva('evaNumber') }} as eva,
    case kind when 'arrivals' then 'arrival' when 'departures' then 'departure' end as kind,
    -- ISO 8601 with offset (2026-12-15T18:34:00+01:00): the cast keeps the instant, in UTC
    try_cast(timeSchedule as timestamp) as planned_utc,
    try_cast(`time` as timestamp) as effective_utc,
    timeType as time_type,
    platformSchedule.name as planned_platform,
    platform.name as actual_platform,
    coalesce(cancelled, false) as is_cancelled,
    coalesce(additional, false) as is_additional,
    transport.category,
    cast(transport.journeyNumber as string) as journey_number,
    transport.line.name as line,
    {{ eva('journeyInfo.origin.evaNumber') }} as origin_eva,
    {{ eva('journeyInfo.destination.evaNumber') }} as destination_eva,
    try_cast(journeyInfo.scheduledStartTime as timestamp) as journey_start_utc,
    slot_utc as observed_utc,
    _source_file,
    _ingested_ts
from source
