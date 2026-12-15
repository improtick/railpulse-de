-- Delay bands with the Fahrgastrechte compensation share, from the reviewed seed.
select
    delay_band_sk,
    band,
    min_delay_min,
    max_delay_min,
    compensation_pct
from {{ ref('delay_bands') }}
