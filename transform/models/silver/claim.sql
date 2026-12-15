-- Current state of every claim. A withdrawn claim is deleted at the source; we keep it,
-- flagged, because the backlog and the decision lags must still count it.
with latest as (
    select
        *,
        row_number() over (partition by claim_id order by change_id desc) as change_rank
    from {{ ref('stg_claims__claims') }}
)

select
    claim_id,
    ticket_id,
    status,
    submitted_utc,
    decided_utc,
    paid_utc,
    reject_reason,
    compensation_eur,
    reported_delay_min,
    op = 'D' as is_withdrawn,
    updated_utc
from latest
where change_rank = 1
