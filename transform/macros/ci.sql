{#- Pull-request checks (ADR-0013). Both macros refuse to run outside the ci target, so they
    can never copy into or drop a real schema. -#}

{% macro _ci_guard() %}
    {%- if target.name != 'ci' or not target.schema.startswith('ci_') -%}
        {{ exceptions.raise_compiler_error("CI macros run only with --target ci and a ci_* schema") }}
    {%- endif -%}
{% endmacro %}

{#- One sample day of dev bronze into <ci schema>_bronze: the last 24 hours of events, the
    small reference tables in full, and a slice of the large history. A full build on it
    runs every model and test end to end in minutes. -#}
{% macro ci_sample(from_schema='bronze') %}
    {{ _ci_guard() }}
    {%- set src = target.database ~ '.' ~ from_schema -%}
    {%- set dst = target.database ~ '.' ~ target.schema ~ '_bronze' -%}
    {%- set last_day = "_ingested_ts > (select max(_ingested_ts) - interval 24 hours from " ~ src ~ ".openboards_events)" -%}
    {%- set filters = {
        'openboards_events': 'where ' ~ last_day,
        'dwd_observations': 'where ' ~ last_day,
        'history_stops': 'limit 5000',
        'stations': '',
        'dwd_stations': '',
        'claims_changes': '',
    } -%}
    {% do run_query('create schema if not exists ' ~ dst) %}
    {%- for table, filter in filters.items() %}
        {% do run_query('create or replace table ' ~ dst ~ '.' ~ table ~ ' as select * from ' ~ src ~ '.' ~ table ~ ' ' ~ filter) %}
        {%- set rows = run_query('select count(*) from ' ~ dst ~ '.' ~ table).columns[0].values()[0] %}
        {{ log(dst ~ '.' ~ table ~ ': ' ~ rows ~ ' rows', info=true) }}
    {%- endfor %}
{% endmacro %}

{#- Drop every schema of this CI build (<ci schema>_*), e.g. when the pull request closes. -#}
{% macro drop_ci_schemas() %}
    {{ _ci_guard() }}
    {%- set found = run_query("show schemas in " ~ target.database ~ " like '" ~ target.schema ~ "_*'") -%}
    {%- for row in found.rows %}
        {% do run_query('drop schema if exists ' ~ target.database ~ '.' ~ row[0] ~ ' cascade') %}
        {{ log('dropped ' ~ target.database ~ '.' ~ row[0], info=true) }}
    {%- endfor %}
{% endmacro %}
