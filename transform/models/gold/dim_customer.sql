-- Pseudonymised customers, SCD Type 2 from the snapshot: a new IBAN hash or postcode area
-- opens a new version, so a claim keeps the payout account valid when it was submitted.
-- No source id, no e-mail hash: gold gets only what the analyses need (data minimisation).
select
    customer_sk,
    customer_hash,
    iban_hash,
    postcode_area,
    valid_from,
    valid_to,
    is_current
from {{ ref('int_customer_versions') }}
union all
select
    cast(-1 as bigint) as customer_sk,
    'unknown' as customer_hash,
    cast(null as string) as iban_hash,
    cast(null as string) as postcode_area,
    timestamp '1900-01-01 00:00:00Z' as valid_from,
    timestamp '9999-12-31 00:00:00Z' as valid_to,
    true as is_current
