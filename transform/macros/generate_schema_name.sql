{#- Models land in the schema they name (silver, gold), not "<target schema>_silver":
    environments are separated by catalog (rpde_dev, rpde_prod), see ADR-0003. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name | trim if custom_schema_name else target.schema }}
{%- endmacro %}
