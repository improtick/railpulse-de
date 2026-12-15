-- Every version of the DB station master data, with the time it first landed
-- (valid_from for the SCD2 station dimension in gold).
with ranked as (
    select
        *,
        row_number() over (partition by eva, version_sha order by line_no) as row_in_version
    from {{ ref('stg_stations') }}
    where eva is not null  -- rows without an EVA number cannot join any event (tested in staging)
)

select
    eva,
    version_sha,
    ds100,
    name,
    traffic,
    lat,
    lon,
    min(_file_modified_ts) over (partition by version_sha) as first_landed_utc
from ranked
where row_in_version = 1
