{#- GDPR: personal data leaves bronze only as a salted SHA-256 hash. The salt lives in the
    Databricks secret scope "rpde" (created by Terraform), never in code or in compiled SQL,
    so a hash cannot be reversed by hashing guessed e-mails without it. -#}
{% macro pii_salt() -%}
    secret('rpde', 'pii_salt')
{%- endmacro %}

{% macro pseudonymise(expression) -%}
    sha2(concat({{ pii_salt() }}, '|', {{ expression }}), 256)
{%- endmacro %}
