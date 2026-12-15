-- Ephemeral on purpose: this model still holds raw PII (e-mail, IBAN), so it is never
-- created as a view or table; silver.customer reads it inline and stores only hashes.
{{ config(materialized='ephemeral') }}

with changes as (
    select
        change_id,
        op,
        changed_at,
        from_json(
            row_data,
            'customer_id BIGINT, email STRING, iban STRING, postcode STRING,
             created_at STRING, updated_at STRING'
        ) as r,
        _ingested_ts
    from {{ source('bronze', 'claims_changes') }}
    where table_name = 'customer'
)

select
    change_id,
    op,
    changed_at as changed_utc,
    r.customer_id,
    r.email,
    r.iban,
    r.postcode,
    try_cast(r.created_at as timestamp) as created_utc,
    try_cast(r.updated_at as timestamp) as updated_utc,
    _ingested_ts
from changes
