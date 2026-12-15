# RailPulse DE: build plan

Agreed 14 Dec 2026 · build window 3 days + 1 spare · finish by 28 Dec 2026, then `make destroy`

## Business question

**Where, when and why are trains in Germany late, and what does that cost in passenger compensation (Fahrgastrechte)?**

| Stakeholder | Decision the data supports |
| --- | --- |
| Regional operations manager | Which stations, hours and train categories to target first |
| Customer service lead | How many staff to plan for compensation claims, and the expected EUR exposure |
| Data analysts / BI developers | Consume the gold marts and the metric view without extra cleaning |

**KPIs** (defined once, in a Unity Catalog metric view)

| KPI | Formula | Grain / filters |
| --- | --- | --- |
| Punctuality rate (Pünktlichkeitsquote) | arrivals with delay < 6:00 min ÷ all arrivals (cancellations excluded, reported separately) | per stop event; service day in Europe/Berlin |
| Average arrival delay | mean(actual − planned arrival) in minutes | non-cancelled arrivals |
| Cancellation rate | cancelled stop events ÷ planned stop events | per stop event |
| Severe delay share | arrivals ≥ 60 min late ÷ all arrivals | compensation-relevant |
| Compensation exposure (EUR) | Σ ticket price × 25 % (≥ 60 min) or 50 % (≥ 120 min) | simulated claims |

**Non-functional:** timestamps stored in UTC, displayed in Europe/Berlin (DST-aware) · gold ≤ 30 min behind real time during live runs · raw kept unchanged for replay · claims PII visible only to a restricted role.

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    API[DB OpenBoards API<br/>arrivals + departures]
    STA[DB station data CSV]
    DWD[DWD weather files<br/>recent + history]
    HIS[piebro history<br/>monthly parquet]
    PG[(Postgres in Docker<br/>simulated claims, on-prem)]
  end
  subgraph Azure["Azure (Southeast Asia)"]
    FN[Azure Function<br/>Python, timer 2 min]
    EH[[Event Hubs Kafka<br/>+ Schema Registry]]
    RAW[(ADLS Gen2<br/>raw zone)]
    KV[Key Vault]
  end
  subgraph DBX["Azure Databricks (Unity Catalog)"]
    BR[Bronze<br/>Auto Loader + Structured Streaming]
    SI[Silver<br/>dbt incremental, 3NF]
    GO[Gold<br/>star schema, SCD2, contracts]
    MV[Metric view<br/>KPIs]
  end
  AF[Airflow on Mac<br/>Astro + Cosmos]
  PBI[Databricks AI/BI dashboard]
  SL[Slack alerts]
  API --> FN
  STA --> FN
  DWD --> FN
  FN --> RAW
  FN -- change events --> EH --> BR
  PG -- CDC change table --> RAW
  HIS -- monthly files --> RAW
  RAW --> BR --> SI --> GO --> MV --> PBI
  AF -. runs .-> BR & SI & GO
  AF -. failures .-> SL
  KV -. secrets .-> FN
```

## Tools

| Layer | Tool |
| --- | --- |
| Cloud + IaC | Azure for Students (Southeast Asia), Terraform (azurerm + databricks), remote state in Azure Storage |
| Identity | Managed identities, Databricks Access Connector, Key Vault, GitHub OIDC via user-assigned managed identity |
| Sources | DB OpenBoards API, DB station CSV (2020), DWD files, piebro/deutsche-bahn-data history (parquet), Postgres in Docker on the laptop (claims, CDC) |
| Ingestion | Azure Function (Python) → ADLS Gen2 raw |
| Streaming | Event Hubs Standard (Kafka) + Schema Registry → Structured Streaming |
| Lakehouse | Azure Databricks Premium, serverless, Unity Catalog (dev + prod), Auto Loader, Delta |
| Transformation | dbt Core + dbt-databricks on a serverless 2X-Small SQL warehouse |
| Quality | dbt tests, unit tests, contracts, freshness, Elementary |
| Orchestration | Astro Runtime 3.3 (Airflow 3.3.2) + Cosmos |
| Deploy / CI/CD | Databricks Asset Bundles, GitHub Actions |
| BI | Databricks AI/BI dashboard on the metric view (Power BI dropped: no access via school account) |
| Alerting | Slack (Airflow, Databricks, Elementary); email for Azure budget |
| Tooling | uv, ruff, sqlfluff, pytest, pre-commit, gitleaks, Docker Desktop |

## Scorecard (planned design)

| Area | Target | Planned | How it gets there |
| --- | --- | --- | --- |
| SQL | 10 | 10 | Window functions, gaps and islands (delay streaks), sessionisation of train runs, period-over-period, EXPLAIN + one slow query fixed |
| Python for data | 10 | 10 | Typed client per source, Pydantic records, retries/backoff, pytest with fakes |
| Data modelling | 10 | 10 | ERD (conceptual/logical/physical), bus matrix, 3NF silver, star schema, role-playing date/time, 3 fact types, SCD2, unknown members |
| Data quality | 10 | 10 | Contracts at ingestion, tests per layer, freshness, volume anomalies, quality gates, e2e sample day in CI, reconciliation, quarantine |
| Orchestration | 10 | 10 | Data-interval runs, backfill, Assets, dynamic mapping, deferrable sensors, pools, SLA callback, DAG tests |
| Batch ingestion | 10 | 10 | API rate limits + retries, files with schema evolution, Postgres CDC with high-water mark, raw unchanged |
| Streaming | 10 | 10 | Schema Registry, keyed partitions, consumer groups, watermark + windowed agg, dedup, exactly-once, DLQ, replay |
| Lakehouse / Spark | 10 | 10 | MERGE, schema evolution, time travel, liquid clustering, broadcast + skew fix on the piebro history with before/after |
| dbt | 10 | 10 | Staging/intermediate/marts, incremental merge, snapshots, macros, contracts, unit tests, docs, exposures |
| Supporting (IaC, CI/CD, security, observability, BI, GDPR) | 8 | 8 | Terraform modules, slim CI + CD, OIDC, Slack alerts, run-metadata table, AI/BI dashboard, GDPR docs + erasure job |

Known caveat: only 3–5 days of live data. Covered by the piebro history (CC BY 4.0) and DWD history for volume and stated in the README limits.

## Segments

| # | Day | Segment | Outcome |
| --- | --- | --- | --- |
| 01 | 1 | Foundation | Tools installed, repo + ruleset, pre-commit, CI skeleton, requirements.md, ADR-001 stack, first PR green |
| 02 | 1 | Infrastructure | Terraform builds ADLS, Key Vault, Event Hubs, Function App, App Insights, Databricks + Unity Catalog, budget alerts |
| 03 | 1 | Source profiling | Profiling report + source catalogue for all 5 sources |
| 04 | 1 | Batch ingestion | Function lands OpenBoards snapshots, stations and weather in raw every 2 min, with retries and dead-letter (ingestion starts collecting data) |
| 05 | 2 | Claims DB + CDC | Postgres schema, claims simulator, change table, incremental extract to raw |
| 06 | 2 | Streaming | Producer with Schema Registry → Event Hubs → bronze stream: watermark, dedup, windowed agg, DLQ, replay |
| 07 | 2 | Bronze + run metadata | Auto Loader for all file sources, quarantine, run-metadata table |
| 08 | 2 | Data modelling | ERDs, bus matrix, grain per fact, ADR on star schema |
| 09 | 2 | Silver (dbt) | Incremental dedup, late corrections merged, plan matched to actuals, pseudonymised claims, unit tests |
| 10 | 3 | Gold (dbt) | Star schema, SCD2 stations, 3 fact types, contracts, metric view, Elementary, freshness |
| 11 | 3 | SQL + Spark performance | Analyses, EXPLAIN fix, Spark tuning before/after, liquid clustering, time travel |
| 12 | 3 | Orchestration | Airflow DAGs with Assets, backfill, Slack alerts, DAG tests |
| 13 | 3 | CI/CD | Slim CI, e2e sample day, bundle + Terraform deploy to prod on merge |
| 14 | 4 | GDPR + governance | Erasure job, column masks, VVT/TOMs/Löschkonzept, glossary |
| 15 | 4 | Dashboard + launch + destroy | AI/BI dashboard (4 pages), README results, demo video, dbt docs on Pages, `make destroy` |

**Why this order:** foundations and infrastructure first, ingestion on day 1 so data accumulates while you build the rest, modelling before dbt, automation once the data path works, and presentation last. Supporting segments (02, 13, 15) use templates so most of the time goes to data engineering.

## Choices made from the start

- Mac (Apple silicon), Homebrew for CLIs, uv for Python 3.12, Docker Desktop.
- Region: Southeast Asia (only allowed region). ADR documents the EU deviation; switching is one Terraform variable.
- Names: prefix `rpde`, plus a 4-character suffix for globally unique names (storage, Key Vault, Event Hubs).
- Tags on every resource: `project=railpulse-de`, `env`, `owner`, `cost-center=student`.
- Remote state: Azure Storage container `tfstate`, created once by a bootstrap step.
- Auth: Azure CLI login locally; GitHub OIDC via user-assigned managed identity in CI; no personal tokens in CI.
- `.gitignore` committed before anything else (`.env`, `*.tfstate*`, `*.tfvars`, `.venv`, `target/`).
- Ruleset on main: PR required, CI must pass, no force push, 0 approvals, squash merge, auto-delete branches.
- Secrets only in Key Vault and GitHub secrets.

## Suggestions (say yes or no; decisions go into an ADR)

- Short postmortem of a real incident from the build (shows ops maturity).
- One-page executive summary for a non-technical manager.
- SBOM in CI (Cyber Resilience Act awareness).
- Data contracts in ODCS format (emerging standard in EU data teams).
- OpenLineage from Airflow (end-to-end lineage beyond dbt).
