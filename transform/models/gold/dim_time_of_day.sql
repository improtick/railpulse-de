-- One row per minute of the day on the Europe/Berlin wall clock, with the day parts the
-- operations team plans by. Role-playing: planned and actual time of a stop event.
with minutes as (
    select explode(sequence(0, 1439)) as time_key
),

clock as (
    select
        time_key,
        cast(time_key div 60 as int) as hour,
        time_key % 60 as minute,
        format_string('%02d:%02d', time_key div 60, time_key % 60) as time_label
    from minutes
),

parts as (
    select
        *,
        case
            when hour < 5 then 'Nacht'
            when hour < 6 then 'Morgen'
            when hour < 9 then 'HVZ'  -- Hauptverkehrszeit (rush hour)
            when hour < 16 then 'Tag'
            when hour < 19 then 'HVZ'
            else 'Abend'
        end as day_part
    from clock
)

select
    time_key,
    hour,
    minute,
    time_label,
    day_part,
    day_part = 'HVZ' as is_peak
from parts
union all
select
    -1 as time_key,
    cast(null as int) as hour,
    cast(null as int) as minute,
    'Unbekannt' as time_label,
    'Unbekannt' as day_part,
    false as is_peak
union all
select
    -2 as time_key,
    null as hour,
    null as minute,
    'Nicht zutreffend' as time_label,
    'Nicht zutreffend' as day_part,
    false as is_peak
