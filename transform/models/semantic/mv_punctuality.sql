{{ config(materialized='metric_view') }}
# The one definition of the punctuality KPIs (docs/requirements.md). Dashboards, Genie and
# SQL use MEASURE(...) on this view instead of writing their own formulas.
version: 1.1
comment: Punctuality KPIs of German rail stops (DB definition, under 6 minutes = on time).
source: {{ ref('fct_stop_event') }}
joins:
  - name: dim_station
    source: {{ ref('dim_station') }}
    'on': source.station_sk = dim_station.station_sk
  - name: dim_date
    source: {{ ref('dim_date') }}
    'on': source.date_key = dim_date.date_key
  - name: dim_planned_time
    source: {{ ref('dim_time_of_day') }}
    'on': source.planned_time_key = dim_planned_time.time_key
  - name: dim_train_line
    source: {{ ref('dim_train_line') }}
    'on': source.train_line_sk = dim_train_line.train_line_sk
  - name: dim_delay_band
    source: {{ ref('dim_delay_band') }}
    'on': source.delay_band_sk = dim_delay_band.delay_band_sk
fields:
  - name: service_date
    expr: dim_date.calendar_date
    display_name: Betriebstag
  - name: weekday
    expr: dim_date.weekday_de
    display_name: Wochentag
  - name: is_holiday
    expr: dim_date.is_holiday_de
    display_name: Feiertag
  - name: station
    expr: dim_station.name
    display_name: Bahnhof
  - name: station_traffic
    expr: dim_station.traffic
    display_name: Verkehrsart
  - name: planned_hour
    expr: dim_planned_time.hour
    display_name: Stunde (geplant)
  - name: day_part
    expr: dim_planned_time.day_part
    display_name: Tageszeit
  - name: is_peak
    expr: dim_planned_time.is_peak
    display_name: Hauptverkehrszeit
  - name: product_class
    expr: dim_train_line.product_class
    display_name: Produktklasse
  - name: train_category
    expr: dim_train_line.category
    display_name: Zuggattung
  - name: delay_band
    expr: dim_delay_band.band
    display_name: Verspätungsklasse
  - name: kind
    expr: source.kind
    display_name: Ankunft / Abfahrt
  - name: source_system
    expr: source.source
    display_name: Quelle
measures:
  - name: final_arrivals
    expr: COUNT(1) FILTER (WHERE source.kind = 'arrival' AND source.is_final AND source.is_cancelled = 0)
    display_name: Ankünfte (final)
    comment: Arrivals that happened (REAL), the denominator of every arrival KPI.
  - name: punctuality_rate
    expr: >-
      try_divide(
        SUM(source.is_on_time) FILTER (WHERE source.kind = 'arrival'),
        COUNT(1) FILTER (WHERE source.kind = 'arrival' AND source.is_final AND source.is_cancelled = 0)
      )
    display_name: Pünktlichkeitsquote
    comment: Arrivals under 6 minutes late / final arrivals; cancelled stops excluded.
    synonyms: [punctuality, on-time rate]
  - name: avg_arrival_delay_min
    expr: AVG(source.delay_min) FILTER (WHERE source.kind = 'arrival' AND source.is_final AND source.is_cancelled = 0)
    display_name: Durchschnittliche Verspätung (min)
  - name: severe_delay_share
    expr: >-
      try_divide(
        SUM(source.is_severe) FILTER (WHERE source.kind = 'arrival'),
        COUNT(1) FILTER (WHERE source.kind = 'arrival' AND source.is_final AND source.is_cancelled = 0)
      )
    display_name: Anteil 60+ min
  - name: cancellation_rate
    expr: try_divide(SUM(source.is_cancelled), COUNT(1))
    display_name: Ausfallquote
    comment: Cancelled stop events / all planned stop events.
