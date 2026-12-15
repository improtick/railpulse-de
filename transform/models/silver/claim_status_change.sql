-- Every status change of a claim (CDC keeps all versions): the lifecycle that feeds the
-- decision lags and the daily backlog. Updates that leave the status unchanged are dropped.
with changes as (
    select
        change_id,
        claim_id,
        case when op = 'D' then 'withdrawn' else status end as status,
        changed_utc
    from {{ ref('stg_claims__claims') }}
),

compared as (
    select
        *,
        lag(status) over (partition by claim_id order by change_id) as previous_status
    from changes
)

select
    change_id,
    claim_id,
    status,
    changed_utc
from compared
where previous_status is null or previous_status <> status
