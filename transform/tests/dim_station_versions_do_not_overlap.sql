-- SCD Type 2 integrity: the versions of one station never overlap, so an as-of join
-- (eva + planned time) finds at most one station_sk and cannot duplicate facts.
with versions as (
    select
        eva,
        valid_from,
        valid_to,
        lead(valid_from) over (partition by eva order by valid_from) as next_valid_from
    from {{ ref('dim_station') }}
    where station_sk > 0
)

select *
from versions
where valid_from >= valid_to or next_valid_from < valid_to
