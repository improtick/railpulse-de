-- Claim changes from CDC: every insert, status update and withdrawal (delete).
with changes as (
    select
        change_id,
        op,
        changed_at,
        from_json(
            row_data,
            'claim_id BIGINT, ticket_id BIGINT, status STRING, reject_reason STRING,
             compensation_eur DECIMAL(8,2), reported_delay_min INT, submitted_at STRING,
             decided_at STRING, paid_at STRING, updated_at STRING'
        ) as r,
        _ingested_ts
    from {{ source('bronze', 'claims_changes') }}
    where table_name = 'claim'
)

select
    change_id,
    op,
    changed_at as changed_utc,
    r.claim_id,
    r.ticket_id,
    r.status,
    r.reject_reason,
    r.compensation_eur,
    r.reported_delay_min,
    try_cast(r.submitted_at as timestamp) as submitted_utc,
    try_cast(r.decided_at as timestamp) as decided_utc,
    try_cast(r.paid_at as timestamp) as paid_utc,
    try_cast(r.updated_at as timestamp) as updated_utc,
    _ingested_ts
from changes
