{#- Timestamps are stored in UTC. These helpers do not depend on the session time zone,
    so the same SQL gives the same answer on any warehouse or local Spark. -#}

{#- Service day (Betriebstag): the calendar date of a UTC timestamp in Europe/Berlin. -#}
{% macro berlin_date(ts) -%}
    date_from_unix_date(
        cast(floor(unix_micros(from_utc_timestamp({{ ts }}, 'Europe/Berlin')) / 86400000000) as int)
    )
{%- endmacro %}

{#- Minute of the day (0-1439) of a UTC timestamp on the Europe/Berlin wall clock:
    the key of dim_time_of_day. -#}
{% macro berlin_minute_of_day(ts) -%}
    cast(
        floor(pmod(unix_micros(from_utc_timestamp({{ ts }}, 'Europe/Berlin')), 86400000000) / 60000000)
        as int
    )
{%- endmacro %}

{#- The UTC hour a timestamp falls in (DWD's grain): the join key between stops and weather. -#}
{% macro utc_hour(ts) -%}
    timestamp_micros(unix_micros({{ ts }}) - pmod(unix_micros({{ ts }}), 3600000000))
{%- endmacro %}

{#- dim_date key yyyymmdd from a date, e.g. 2026-12-15 -> 20261215. -#}
{% macro date_key(d) -%}
    (year({{ d }}) * 10000 + month({{ d }}) * 100 + day({{ d }}))
{%- endmacro %}

{#- piebro history stores Berlin wall-clock time as epoch nanoseconds (no time zone):
    read the wall clock, then shift it to UTC with the right DST offset. -#}
{% macro berlin_ns_to_utc(ns) -%}
    to_utc_timestamp(timestamp_micros({{ ns }} div 1000), 'Europe/Berlin')
{%- endmacro %}

{#- Minutes between two timestamps, with seconds, null if either is null. -#}
{% macro minutes_between(start_ts, end_ts) -%}
    (unix_micros({{ end_ts }}) - unix_micros({{ start_ts }})) / 60000000.0
{%- endmacro %}
