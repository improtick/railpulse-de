-- Calendar 2024-2027 with German names and nationwide public holidays. Role-playing:
-- service date, claim submitted / decided / paid date all use this one table.
with days as (
    select explode(sequence(date '2024-01-01', date '2027-12-31', interval 1 day)) as calendar_date
),

calendar as (
    select
        cast({{ date_key('d.calendar_date') }} as int) as date_key,
        d.calendar_date,
        year(d.calendar_date) as year,
        quarter(d.calendar_date) as quarter,
        month(d.calendar_date) as month,
        element_at(
            array(
                'Januar', 'Februar', 'März', 'April', 'Mai', 'Juni',
                'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'
            ),
            month(d.calendar_date)
        ) as month_name_de,
        weekofyear(d.calendar_date) as iso_week,
        weekday(d.calendar_date) + 1 as weekday_no,  -- 1 = Monday (ISO)
        element_at(
            array(
                'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'
            ),
            weekday(d.calendar_date) + 1
        ) as weekday_de,
        weekday(d.calendar_date) >= 5 as is_weekend,
        h.holiday_date is not null as is_holiday_de,
        h.holiday_name_de
    from days as d
    left join {{ ref('german_public_holidays') }} as h on d.calendar_date = h.holiday_date
),

unknown_members as (
    select
        -1 as date_key,
        cast(null as date) as calendar_date,
        cast(null as int) as year,
        cast(null as int) as quarter,
        cast(null as int) as month,
        'Unbekannt' as month_name_de,
        cast(null as int) as iso_week,
        cast(null as int) as weekday_no,
        'Unbekannt' as weekday_de,
        false as is_weekend,
        false as is_holiday_de,
        cast(null as string) as holiday_name_de
    union all
    select
        -2 as date_key,
        null as calendar_date,
        null as year,
        null as quarter,
        null as month,
        'Nicht zutreffend' as month_name_de,
        null as iso_week,
        null as weekday_no,
        'Nicht zutreffend' as weekday_de,
        false as is_weekend,
        false as is_holiday_de,
        null as holiday_name_de
)

select * from calendar
union all
select * from unknown_members
