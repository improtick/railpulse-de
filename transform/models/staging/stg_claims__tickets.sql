-- Ticket changes from CDC; train category and number stay out (they belong to the journey).
with changes as (
    select
        change_id,
        op,
        changed_at,
        from_json(
            row_data,
            'ticket_id BIGINT, customer_id BIGINT, journey_id STRING, from_eva STRING,
             to_eva STRING, planned_arrival STRING, price_eur DECIMAL(8,2),
             travel_class INT, created_at STRING, updated_at STRING'
        ) as r,
        _ingested_ts
    from {{ source('bronze', 'claims_changes') }}
    where table_name = 'ticket'
)

select
    change_id,
    op,
    changed_at as changed_utc,
    r.ticket_id,
    r.customer_id,
    r.journey_id,
    {{ eva('r.from_eva') }} as from_eva,
    {{ eva('r.to_eva') }} as to_eva,
    try_cast(r.planned_arrival as timestamp) as planned_arrival_utc,
    r.price_eur,
    r.travel_class,
    try_cast(r.created_at as timestamp) as created_utc,
    try_cast(r.updated_at as timestamp) as updated_utc,
    _ingested_ts
from changes
