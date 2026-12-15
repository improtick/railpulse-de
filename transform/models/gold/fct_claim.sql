-- Accumulating snapshot, grain: one row per claim, updated in place as it moves from
-- submitted to decided to paid. Rebuilt in full each run (thousands of rows).
with claims as (
    select
        c.*,
        t.customer_id,
        t.journey_id,
        t.from_eva,
        t.to_eva,
        t.price_eur,
        t.planned_arrival_utc
    from {{ ref('claim') }} as c
    left join {{ ref('ticket') }} as t on c.ticket_id = t.ticket_id
),

withdrawals as (
    select
        claim_id,
        max(changed_utc) as withdrawn_utc
    from {{ ref('claim_status_change') }}
    where status = 'withdrawn'
    group by claim_id
),

-- what really happened at the passenger's destination (the claim only says what they report)
arrivals as (
    select
        e.journey_id,
        e.eva,
        e.delay_min,
        e.is_cancelled
    from {{ ref('stop_event') }} as e
    where
        e.kind = 'arrival'
        and e.journey_id in (select t.journey_id from {{ ref('ticket') }} as t)
),

joined as (
    select
        c.*,
        w.withdrawn_utc,
        cast(a.delay_min as double) as actual_delay_min,
        coalesce(a.is_cancelled, false) as is_arrival_cancelled
    from claims as c
    left join withdrawals as w on c.claim_id = w.claim_id
    left join arrivals as a on c.journey_id = a.journey_id and c.to_eva = a.eva
)

select
    j.claim_id,
    cast({{ date_key(berlin_date('j.submitted_utc')) }} as int) as submitted_date_key,
    case
        when j.decided_utc is null then -2
        else cast({{ date_key(berlin_date('j.decided_utc')) }} as int)
    end as decided_date_key,
    case
        when j.paid_utc is null then -2
        else cast({{ date_key(berlin_date('j.paid_utc')) }} as int)
    end as paid_date_key,
    coalesce(cu.customer_sk, -1) as customer_sk,
    coalesce(fs.station_sk, -1) as from_station_sk,
    coalesce(ts.station_sk, -1) as to_station_sk,
    coalesce(l.train_line_sk, -1) as train_line_sk,
    case
        when j.is_arrival_cancelled then -2
        else coalesce(b.delay_band_sk, -1)
    end as delay_band_sk,
    j.ticket_id,
    j.journey_id,
    j.status,
    j.is_withdrawn,
    j.reject_reason,
    j.submitted_utc,
    j.decided_utc,
    j.paid_utc,
    j.withdrawn_utc,
    j.price_eur as ticket_price_eur,
    j.reported_delay_min,
    j.actual_delay_min,
    -- what the rules entitle the passenger to, from the measured delay (0 if unknown)
    cast(j.price_eur * coalesce(b.compensation_pct, 0) / 100 as decimal(10, 2))
        as expected_compensation_eur,
    j.compensation_eur,
    datediff({{ berlin_date('j.decided_utc') }}, {{ berlin_date('j.submitted_utc') }})
        as days_to_decision,
    datediff({{ berlin_date('j.paid_utc') }}, {{ berlin_date('j.decided_utc') }})
        as days_to_payment
from joined as j
left join {{ ref('int_customer_versions') }} as cu
    on
        j.customer_id = cu.customer_id
        and j.submitted_utc >= cu.valid_from
        and j.submitted_utc < cu.valid_to
left join {{ ref('dim_station') }} as fs
    on
        j.from_eva = fs.eva
        and j.planned_arrival_utc >= fs.valid_from
        and j.planned_arrival_utc < fs.valid_to
left join {{ ref('dim_station') }} as ts
    on
        j.to_eva = ts.eva
        and j.planned_arrival_utc >= ts.valid_from
        and j.planned_arrival_utc < ts.valid_to
left join {{ ref('journey') }} as jo on j.journey_id = jo.journey_id
left join {{ ref('dim_train_line') }} as l
    on
        jo.category <=> l.category
        and jo.line <=> l.line
        and l.train_line_sk <> -1
left join {{ ref('dim_delay_band') }} as b
    on
        j.actual_delay_min >= coalesce(b.min_delay_min, -1000000)
        and j.actual_delay_min < coalesce(b.max_delay_min, 1000000)
        and b.delay_band_sk > 0
