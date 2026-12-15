-- Customer versions from the snapshot with the gold surrogate key. Gold facts look up the
-- version valid when the claim was submitted; customer_id stays in silver (GDPR).
with versions as (
    select
        customer_id,
        customer_hash,
        iban_hash,
        postcode_area,
        dbt_valid_from,
        dbt_valid_to,
        row_number() over (partition by customer_id order by dbt_valid_from) as version_no
    from {{ ref('snap_customer') }}
),

dated as (
    select
        *,
        -- the snapshot starts when dbt first ran; earlier claims belong to the first version
        case
            when version_no = 1 then timestamp '1900-01-01 00:00:00Z' else dbt_valid_from
        end as valid_from,
        dbt_valid_to as valid_to
    from versions
)

select
    {{ surrogate_key(['customer_hash', 'unix_micros(valid_from)']) }} as customer_sk,
    customer_id,
    customer_hash,
    iban_hash,
    postcode_area,
    valid_from,
    valid_to,
    valid_to = timestamp '9999-12-31 00:00:00Z' as is_current
from dated
