{#- Incremental filter: rows that arrived since this model's last run, minus a look-back.
    The anchor is the target's own last run time (max _loaded_utc), not the newest row it
    holds: a source loaded in one batch (the history) would otherwise stay inside the
    window forever and be re-read on every run.
    look-back: two Auto Loader streams can write the same bronze table at once, so a batch
    can commit after the last run had already read; re-reading the last hours catches it,
    and the MERGE makes the overlap harmless. Gold reads silver after silver has finished
    (one dbt DAG), so gold needs no look-back. -#}
{% macro since_last_run(column, lookback_hours=0) -%}
    {%- if is_incremental() -%}
    {{ column }} > (
        select coalesce(max(_loaded_utc), timestamp'1970-01-01')
            - make_dt_interval(0, {{ lookback_hours }})
        from {{ this }}
    )
    {%- else -%}
    true
    {%- endif -%}
{%- endmacro %}

{#- Largest value of a column in an existing table, read once at run time. Used where the
    incremental filter must not change while the model writes to that same table
    (delete+insert deletes first, then inserts from the filtered query). -#}
{% macro high_water_mark(relation, column) -%}
    {%- if execute -%}
        {{ return(run_query('select max(' ~ column ~ ') from ' ~ relation).columns[0].values()[0]) }}
    {%- else -%}
        {{ return(none) }}
    {%- endif -%}
{%- endmacro %}
