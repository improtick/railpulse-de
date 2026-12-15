-- How long each claim stayed in each status, in service days (Europe/Berlin).
-- valid_to_date is exclusive: a status that changes again on the same day lasts 0 days,
-- so the end-of-day backlog counts the last status of the day only.
with changes as (
    select
        claim_id,
        status,
        changed_utc,
        {{ berlin_date('changed_utc') }} as valid_from_date,
        lead(changed_utc) over (partition by claim_id order by change_id) as next_changed_utc
    from {{ ref('claim_status_change') }}
)

select
    claim_id,
    status,
    changed_utc,
    valid_from_date,
    case when next_changed_utc is not null then {{ berlin_date('next_changed_utc') }} end
        as valid_to_date
from changes
