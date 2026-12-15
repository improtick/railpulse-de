-- Pseudonymised customers: current state from CDC, PII only as salted hashes, postcode
-- reduced to its area (2 digits). Deleted customers leave silver.
-- Full rebuild: a few thousand rows, so a rebuild is cheaper and simpler than MERGE + deletes.
with latest as (
    select
        *,
        row_number() over (partition by customer_id order by change_id desc) as change_rank
    from {{ ref('stg_claims__customers') }}
)

select
    customer_id,
    {{ pseudonymise('cast(customer_id as string)') }} as customer_hash,
    {{ pseudonymise('lower(trim(email))') }} as email_hash,
    {{ pseudonymise("upper(replace(iban, ' ', ''))") }} as iban_hash,
    left(postcode, 2) as postcode_area,
    created_utc,
    updated_utc
from latest
where change_rank = 1 and op <> 'D'
