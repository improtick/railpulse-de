{{ config(materialized='metric_view') }}
# Claims KPIs for the customer service lead: volume, decision speed and EUR exposure.
version: 1.1
comment: Compensation claims (Fahrgastrechte) and their expected cost.
source: {{ ref('fct_claim') }}
joins:
  - name: dim_submitted_date
    source: {{ ref('dim_date') }}
    'on': source.submitted_date_key = dim_submitted_date.date_key
  - name: dim_to_station
    source: {{ ref('dim_station') }}
    'on': source.to_station_sk = dim_to_station.station_sk
  - name: dim_train_line
    source: {{ ref('dim_train_line') }}
    'on': source.train_line_sk = dim_train_line.train_line_sk
  - name: dim_delay_band
    source: {{ ref('dim_delay_band') }}
    'on': source.delay_band_sk = dim_delay_band.delay_band_sk
fields:
  - name: submitted_date
    expr: dim_submitted_date.calendar_date
    display_name: Eingangsdatum
  - name: status
    expr: source.status
    display_name: Status
  - name: is_withdrawn
    expr: source.is_withdrawn
    display_name: Zurückgezogen
  - name: destination_station
    expr: dim_to_station.name
    display_name: Zielbahnhof
  - name: product_class
    expr: dim_train_line.product_class
    display_name: Produktklasse
  - name: delay_band
    expr: dim_delay_band.band
    display_name: Verspätungsklasse
measures:
  - name: claims
    expr: COUNT(1)
    display_name: Anträge
  - name: exposure_eur
    expr: SUM(source.expected_compensation_eur) FILTER (WHERE source.status IN ('submitted', 'approved') AND NOT source.is_withdrawn)
    display_name: Offene Entschädigung (EUR)
    comment: Expected compensation of open claims (submitted or approved, not withdrawn).
    synonyms: [exposure, open liability]
  - name: paid_eur
    expr: SUM(source.compensation_eur) FILTER (WHERE source.status = 'paid')
    display_name: Ausgezahlt (EUR)
  - name: avg_days_to_decision
    expr: AVG(source.days_to_decision)
    display_name: Ø Tage bis Entscheidung
  - name: approval_rate
    expr: >-
      try_divide(
        COUNT(1) FILTER (WHERE source.status IN ('approved', 'paid')),
        COUNT(1) FILTER (WHERE source.decided_utc IS NOT NULL)
      )
    display_name: Bewilligungsquote
