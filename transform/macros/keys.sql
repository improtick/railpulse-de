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
