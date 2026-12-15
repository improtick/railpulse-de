{#- EVA numbers come as 7 digits (OpenBoards, stations) or with a leading zero (history):
    one canonical text form so every source joins on the same key. -#}
{% macro eva(column) -%}
    cast(try_cast({{ column }} as bigint) as string)
{%- endmacro %}

{#- Great-circle distance in km between two points (haversine, Earth radius 6371 km). -#}
{% macro distance_km(lat1, lon1, lat2, lon2) -%}
    2 * 6371 * asin(sqrt(
        pow(sin(radians({{ lat2 }} - {{ lat1 }}) / 2), 2)
        + cos(radians({{ lat1 }})) * cos(radians({{ lat2 }}))
        * pow(sin(radians({{ lon2 }} - {{ lon1 }}) / 2), 2)
    ))
{%- endmacro %}

{#- Surrogate key for gold: a 64-bit hash of the business key (bigint joins fast, and the
    same input always gives the same key, so rebuilds and backfills keep facts linked).
    Nulls get a marker so (null, 'a') and ('a', null) differ. Pass timestamps as
    unix_micros(ts): cast(ts as string) depends on the session time zone. -#}
{% macro surrogate_key(columns) -%}
    xxhash64(concat_ws('|'
    {%- for column in columns -%}
        , coalesce(cast({{ column }} as string), '<null>')
    {%- endfor -%}
    ))
{%- endmacro %}
