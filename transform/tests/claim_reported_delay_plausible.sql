-- Passengers round their delay up, but a claim that reports 30+ minutes more than we
-- observed for the same train and station is worth a look (warn, not fail).
{{ config(severity='warn') }}

select
    c.claim_id,
    c.reported_delay_min,
    s.delay_min as observed_delay_min
from {{ ref('claim') }} as c
inner join {{ ref('ticket') }} as t on c.ticket_id = t.ticket_id
inner join {{ ref('stop_event') }} as s
    on t.journey_id = s.journey_id and t.to_eva = s.eva and s.kind = 'arrival'
where c.reported_delay_min > s.delay_min + 30
