-- DB station master data, one row per station and CSV version.
select
    {{ eva('eva') }} as eva,
    version_sha,
    line_no,
    ds100,
    name,
    traffic,
    lat,
    lon,
    _file_modified_ts,
    _ingested_ts
from {{ source('bronze', 'stations') }}
