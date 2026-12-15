-- piebro history in the OpenBoards event shape: one source row per stop becomes one
-- arrival and one departure event. Times are Berlin wall clock -> converted to UTC.
with source as (
    select * from {{ source('bronze', 'history_stops') }}
),

stops as (
    select
        -- stop id = <trip id>-<trip start yymmddHHMM>-<stop index>: one journey per trip run
        regexp_extract(id, '^(.*-[0-9]{10})-[0-9]+$', 1) as journey_id,
        {{ eva('eva') }} as eva,
        train_type as category,
        train_number as journey_number,
        line_number as line,
        coalesce(is_additional_stop, false) as is_additional,
        arrival_planned_time,
        arrival_change_time,
        coalesce(arrival_is_canceled, false) as arrival_is_cancelled,
        departure_planned_time,
        departure_change_time,
        coalesce(departure_is_canceled, false) as departure_is_cancelled,
        _file_modified_ts,
        _ingested_ts
    from source
),

events as (
    select
        journey_id,
        eva,
        category,
        journey_number,
        line,
        is_additional,
        'arrival' as kind,
        arrival_planned_time as planned_ns,
        arrival_change_time as effective_ns,
        arrival_is_cancelled as is_cancelled,
        _file_modified_ts,
        _ingested_ts
    from stops
    where arrival_planned_time is not null

    union all

    select
        journey_id,
        eva,
        category,
        journey_number,
        line,
        is_additional,
        'departure' as kind,
        departure_planned_time as planned_ns,
        departure_change_time as effective_ns,
        departure_is_cancelled as is_cancelled,
        _file_modified_ts,
        _ingested_ts
    from stops
    where departure_planned_time is not null
)

select
    journey_id,
    eva,
    kind,
    {{ berlin_ns_to_utc('planned_ns') }} as planned_utc,
    -- piebro fills a missing change time with the planned time (no news = on time)
    {{ berlin_ns_to_utc('effective_ns') }} as effective_utc,
    'REAL' as time_type,  -- history is past data: every value is final
    cast(null as string) as planned_platform,
    cast(null as string) as actual_platform,
    is_cancelled,
    is_additional,
    category,
    journey_number,
    line,
    case
        when journey_id rlike '[0-9]{10}$' then to_date(left(right(journey_id, 10), 6), 'yyMMdd')
    end as journey_start_date,
    _file_modified_ts as observed_utc,
    _ingested_ts
from events
