{#- Models land in the schema they name (silver, gold), not "<target schema>_silver":
    environments are separated by catalog (rpde_dev, rpde_prod), see ADR-0003.
    Exception: CI builds of a pull request go to ci_pr_<n>_silver, ci_pr_<n>_gold, ... so
    they never touch the real dev schemas and can be dropped as one group (ADR-0013). -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if target.name == 'ci' and custom_schema_name -%}
        {{ target.schema }}_{{ custom_schema_name | trim }}
    {%- elif custom_schema_name -%}
        {{ custom_schema_name | trim }}
    {%- else -%}
        {{ target.schema }}
    {%- endif -%}
{%- endmacro %}
