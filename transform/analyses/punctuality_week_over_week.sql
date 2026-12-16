-- Period over period: arrival punctuality per week (Monday to Sunday) and product class, and
-- the change against the previous week in percentage points (LAG). Full weeks only.
with weekly as (
    select
        l.product_class,
        cast(date_trunc('week', d.calendar_date) as date) as week_start,
        count(distinct d.calendar_date) as service_days,
        count_if(f.is_final and f.is_cancelled = 0) as final_arrivals,
        sum(f.is_on_time) as on_time_arrivals
    from {{ ref('fct_stop_event') }} as f
    inner join {{ ref('dim_date') }} as d on f.date_key = d.date_key
    inner join {{ ref('dim_train_line') }} as l on f.train_line_sk = l.train_line_sk
    where f.kind = 'arrival'
    group by l.product_class, cast(date_trunc('week', d.calendar_date) as date)
),

rated as (
    select
        product_class,
        week_start,
        final_arrivals,
        round(100 * try_divide(on_time_arrivals, final_arrivals), 1) as punctuality_pct
    from weekly
    where service_days = 7 and final_arrivals > 0
)

select
    product_class,
    week_start,
    final_arrivals,
    punctuality_pct,
    -- only against the week directly before; after a gap in the data there is no change
    case
        when
            lag(week_start) over (partition by product_class order by week_start)
            = date_sub(week_start, 7)
            then round(
                punctuality_pct
                - lag(punctuality_pct) over (partition by product_class order by week_start),
                1
            )
    end as wow_change_pp
from rated
order by product_class, week_start
