-- Train lines (category + line) seen in any journey, grouped into the product classes the
-- KPIs are reported by. Type 1: a corrected label applies to all history.
with lines as (
    select distinct
        category,
        line
    from {{ ref('journey') }}
)

select
    {{ surrogate_key(['category', 'line']) }} as train_line_sk,
    category,
    line,
    case
        when upper(category) in (
            'ICE', 'IC', 'EC', 'ECE', 'ICD', 'FLX', 'RJ', 'RJX', 'NJ', 'EN', 'TGV', 'WB', 'EST'
        ) then 'Fernverkehr'
        when upper(category) in ('S', 'SBAHN', 'S-BAHN') then 'S-Bahn'
        when upper(category) in ('BUS', 'SEV', 'RBUS') then 'Bus'
        when upper(category) in (
            'RE', 'RB', 'IRE', 'MEX', 'RS', 'R', 'TER', 'ME', 'ERB', 'NWB', 'HLB', 'VIA', 'BRB',
            'AKN', 'ALX', 'ARV', 'EB', 'MRB', 'NBE', 'ODEG', 'SWEG', 'TLX', 'WFB', 'FEX'
        ) then 'Regionalverkehr'
        else 'Sonstige'
    end as product_class
from lines
union all
select
    -1 as train_line_sk,
    cast(null as string) as category,
    cast(null as string) as line,
    'Unbekannt' as product_class
