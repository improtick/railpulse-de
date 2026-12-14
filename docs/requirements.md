# Data requirements

## Business question
Where, when and why are trains in Germany late, and what does that cost in passenger compensation (Fahrgastrechte)?

## Stakeholders and decisions
| Stakeholder | Decision | Needs |
| --- | --- | --- |
| Regional operations manager | Which stations, hours and train categories to target first | Rankings, trends, weather context |
| Customer service lead | Staff planning for claims; expected EUR exposure | Daily claim volume and exposure |
| Analysts / BI developers | Self-service analysis | Analysis-ready marts, one KPI definition, conformed keys |

## KPIs (single definition in the Unity Catalog metric view)
| KPI | Formula | Grain | Filters |
| --- | --- | --- | --- |
| Punctuality rate (Pünktlichkeitsquote) | arrivals with delay < 6:00 min ÷ all arrivals | stop event | cancelled stops excluded, reported separately |
| Average arrival delay (min) | avg(actual − planned arrival) | stop event | non-cancelled arrivals |
| Cancellation rate | cancelled stop events ÷ planned stop events | stop event | — |
| Severe delay share | arrivals ≥ 60 min late ÷ all arrivals | stop event | non-cancelled |
| Compensation exposure (EUR) | Σ ticket price × 25 % (≥ 60 min) / 50 % (≥ 120 min) | claim | approved + pending claims |

Time zone: all timestamps stored in UTC; the service day (Betriebstag) and hour-of-day are derived in Europe/Berlin (DST-aware).

## Non-functional requirements
| Need | Target |
| --- | --- |
| Freshness | Gold ≤ 30 min behind real time during live runs; source freshness alert after 15 min without new files |
| Volume | ~50 hubs × ~300 stop events/hour ≈ 0.35 M stop events/day (own estimate); DWD history adds tens of millions of rows |
| History | Live data for the build window (3–5 days); DWD weather history for context |
| Replay | Raw zone unchanged; any day can be rebuilt from raw |
| Access | Gold readable by analysts; claims PII only for role `rpde_claims_restricted`; pseudonymised from silver on |
| Region | Southeast Asia (student policy); production target Germany West Central (ADR-0002) |
