-- SCD Type 2 ranges for railway stations, derived from every landed version of the
-- station file (gaps and islands): consecutive file versions with the same attributes
-- collapse into one range; a change or a station missing from a file starts a new one.
-- Rebuilt in full each run, so history is exact even for versions landed before gold.
with versions as (
    select
        version_sha,
        first_landed_utc,
        dense_rank() over (order by first_landed_utc, version_sha) as version_no
    from (select distinct
        version_sha,
        first_landed_utc
    from {{ ref('station_version') }})
),

station_rows as (
    select
        s.eva,
        s.ds100,
        s.name,
        s.traffic,
        s.lat,
        s.lon,
        v.version_no,
        v.first_landed_utc,
        {{ surrogate_key(['s.ds100', 's.name', 's.traffic', 's.lat', 's.lon']) }} as attribute_hash
    from {{ ref('station_version') }} as s
    inner join versions as v on s.version_sha = v.version_sha
),

flagged as (
    select
        *,
        case
            when
                lag(version_no) over (partition by eva order by version_no) = version_no - 1
                and lag(attribute_hash) over (partition by eva order by version_no) = attribute_hash
                then 0
            else 1
        end as starts_island
    from station_rows
),

islands as (
    select
        *,
        sum(starts_island) over (partition by eva order by version_no) as island_no
    from flagged
),

ranges as (
    select
        eva,
        island_no,
        min_by(ds100, version_no) as ds100,
        min_by(name, version_no) as name,
        min_by(traffic, version_no) as traffic,
        min_by(lat, version_no) as lat,
        min_by(lon, version_no) as lon,
        min(first_landed_utc) as landed_utc,
        max(version_no) as last_version_no
    from islands
    group by eva, island_no
),

dated as (
    select
        r.*,
        -- the first version is valid back to the start, so facts older than the first
        -- file still find their station (otherwise they would all be "unknown")
        case
            when r.island_no = 1 then timestamp '1900-01-01 00:00:00Z' else r.landed_utc
        end as valid_from,
        -- valid until the next file version that no longer carries this island
        coalesce(next_version.first_landed_utc, timestamp '9999-12-31 00:00:00Z') as valid_to
    from ranges as r
    left join versions as next_version on r.last_version_no + 1 = next_version.version_no
)

select
    {{ surrogate_key(['eva', 'unix_micros(valid_from)']) }} as station_sk,
    eva,
    ds100,
    name,
    traffic,
    lat,
    lon,
    valid_from,
    valid_to,
    valid_to = timestamp '9999-12-31 00:00:00Z' as is_current
from dated
