-- Periodic snapshot, grain: service day x claim status. How many claims are in each status
-- at the end of the day, and the EUR the open ones may cost. Rebuilt in full each run.
with days as (
    select
        date_key,
        calendar_date
    from {{ ref('dim_date') }}
    where
        calendar_date >= (
            select min(first_change.valid_from_date)
            from {{ ref('int_claim_status_interval') }} as first_change
        )
        and calendar_date <= {{ berlin_date('current_timestamp()') }}
),

intervals as (
    select
        i.claim_id,
        i.status,
        i.valid_from_date,
        i.valid_to_date,
        f.expected_compensation_eur
    from {{ ref('int_claim_status_interval') }} as i
    left join {{ ref('fct_claim') }} as f on i.claim_id = f.claim_id
),

end_of_day as (
    select
        d.date_key,
        i.status,
        count(*) as claims_in_status,
        sum(
            case when i.status in ('submitted', 'approved') then i.expected_compensation_eur end
        ) as open_exposure_eur
    from days as d
    inner join intervals as i
        on
            d.calendar_date >= i.valid_from_date
            and (i.valid_to_date is null or d.calendar_date < i.valid_to_date)
    group by d.date_key, i.status
),

entered as (
    select
        d.date_key,
        i.status,
        count(*) as entered_claims
    from days as d
    inner join intervals as i on d.calendar_date = i.valid_from_date
    group by d.date_key, i.status
),

statuses as (
    select explode(array('submitted', 'approved', 'rejected', 'paid', 'withdrawn')) as status
)

-- every day x status, also when nothing changed, so a dashboard line has no gaps
select
    d.date_key,
    s.status,
    coalesce(e.claims_in_status, 0) as claims_in_status,
    s.status in ('submitted', 'approved') as is_open_status,
    cast(coalesce(e.open_exposure_eur, 0) as decimal(12, 2)) as open_exposure_eur,
    coalesce(n.entered_claims, 0) as entered_claims
from days as d
cross join statuses as s
left join end_of_day as e on d.date_key = e.date_key and s.status = e.status
left join entered as n on d.date_key = n.date_key and s.status = n.status
