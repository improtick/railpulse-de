{#- Incremental filter on the bronze load time, with a look-back window.
    Two Auto Loader streams can write the same bronze table at once, so a batch can commit
    after a later one was already read; re-reading the last hours catches it, and the MERGE
    makes the overlap harmless (same key, same or newer version). -#}
{% macro ingested_since(column='_ingested_ts', where_clause='true') -%}
    {%- if is_incremental() -%}
    {{ column }} > (
        select coalesce(max(_ingested_ts), timestamp'1970-01-01')
            - make_dt_interval(0, {{ var('lookback_hours', 3) }})
        from {{ this }}
        where {{ where_clause }}
    )
    {%- else -%}
    true
    {%- endif -%}
{%- endmacro %}
