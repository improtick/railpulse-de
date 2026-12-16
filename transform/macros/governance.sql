{#- Unity Catalog policies for personal data (ADR-0014), applied per catalog with
    `make dbt-governance` (dev) and before every prod build (CD).

    rpde_claims_restricted is an attribute group: only its members see personal data.
    The pipelines' identities (you in dev, rpde-cicd in prod) are members, because they
    must read the real values to hash them; a runner outside it would hash masked values,
    which the not_null tests on silver.customer stop.

    - mask_pii: gold.dim_customer customer_hash and iban_hash
    - mask_claims_row: bronze.claims_changes.row_data of customer rows (name, e-mail, IBAN)
    - filter_quarantine: bronze.quarantine rows of the claims source (raw payloads)
    One place sets every policy: bronze tables are created by the Auto Loader job, and
    dbt-databricks applies a column_mask config only with use_materialization_v2. Policies
    stay when dbt replaces a table (CREATE OR REPLACE keeps masks on same-named columns).
    A table that does not exist yet is skipped; run this again after its first build. -#}
{% macro apply_governance() %}
    {% if target.name == 'ci' %}
        {{ exceptions.raise_compiler_error("Governance is applied per catalog (dev, prod), not in CI") }}
    {% endif %}
    {% set gov = target.catalog ~ '.governance' %}
    {% set member = "is_account_group_member('rpde_claims_restricted')" %}

    {% set mask_pii %}
        create or replace function {{ gov }}.mask_pii(val string)
        returns string
        comment 'Personal or pseudonymised value: only rpde_claims_restricted sees it'
        return case when {{ member }} then val else '***' end
    {% endset %}

    {% set mask_claims_row %}
        create or replace function {{ gov }}.mask_claims_row(row_data string, table_name string)
        returns string
        comment 'CDC customer rows hold name, e-mail and IBAN: others see only the customer id'
        return case
            when table_name <> 'customer' or {{ member }} then row_data
            else to_json(named_struct(
                'customer_id', try_cast(get_json_object(row_data, '$.customer_id') as bigint),
                'masked', true
            ))
        end
    {% endset %}

    {% set filter_quarantine %}
        create or replace function {{ gov }}.filter_quarantine(source string)
        returns boolean
        comment 'Quarantined claims rows keep the raw payload: only rpde_claims_restricted sees them'
        return coalesce(source, '') <> 'claims_changes' or {{ member }}
    {% endset %}

    {% for sql in [mask_pii, mask_claims_row, filter_quarantine] %}
        {% do run_query(sql) %}
    {% endfor %}
    {{ log("governance functions ready in " ~ gov, info=true) }}

    {% set policies = [
        ('bronze', 'claims_changes', 'alter column row_data set mask ' ~ gov ~ '.mask_claims_row using columns (table_name)'),
        ('bronze', 'quarantine', 'set row filter ' ~ gov ~ '.filter_quarantine on (source)'),
        ('gold', 'dim_customer', 'alter column customer_hash set mask ' ~ gov ~ '.mask_pii'),
        ('gold', 'dim_customer', 'alter column iban_hash set mask ' ~ gov ~ '.mask_pii'),
    ] %}
    {% for schema, table, policy in policies %}
        {% set rel = adapter.get_relation(database=target.catalog, schema=schema, identifier=table) %}
        {% if rel %}
            {% do run_query('alter table ' ~ rel ~ ' ' ~ policy) %}
            {{ log("policy set on " ~ rel ~ ": " ~ policy.split(' ' ~ gov)[0], info=true) }}
        {% else %}
            {{ log("skipped " ~ target.catalog ~ "." ~ schema ~ "." ~ table ~ ": not created yet", info=true) }}
        {% endif %}
    {% endfor %}
{% endmacro %}
