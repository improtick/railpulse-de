-- Current tickets from CDC (route, price, the journey they are for).
with latest as (
    select
        *,
        row_number() over (partition by ticket_id order by change_id desc) as change_rank
    from {{ ref('stg_claims__tickets') }}
)

select
    ticket_id,
    customer_id,
    journey_id,
    from_eva,
    to_eva,
    price_eur,
    travel_class,
    planned_arrival_utc,
    created_utc,
    updated_utc
from latest
where change_rank = 1 and op <> 'D'
