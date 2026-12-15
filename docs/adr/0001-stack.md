# ADR-0001: Technology stack

- Status: accepted · Date: 2026-12-14 · Versions/docs checked: 2026-12-14

## Context
Short, credit-funded build (100 USD Azure for Students, expiring 31 Dec 2026), 3–5 days of running, then full teardown. Target audience: German data engineering employers.

## Decision
| Layer | Choice | Why this tool for this data |
| --- | --- | --- |
| Cloud + IaC | Azure, Terraform (azurerm + databricks) | Common in German enterprises; whole platform rebuilt and destroyed with one command |
| Operational DB | PostgreSQL in Docker (on-prem simulation); Azure PostgreSQL module kept behind a flag | Claims live in an OLTP database; real CDC source. Azure PG blocked for student offer in region (ADR-0003) |
| Batch ingestion | Azure Functions (Python) → ADLS Gen2 raw | Pay per run; raw kept unchanged for replay |
| Streaming | Event Hubs Standard (Kafka API) + Schema Registry | Live change events need ordering per train and a shared schema |
| Lakehouse | Azure Databricks Premium, serverless, Unity Catalog | Reads ADLS natively via Access Connector; governance, lineage, masks |
| Transformation | dbt Core + dbt-databricks | Tested, documented SQL models; industry standard |
| Orchestration | Airflow (Astro Runtime 3.3 / Airflow 3.3.2) + Cosmos | Data-interval scheduling, backfills, dbt task-level visibility |
| Quality | dbt tests, unit tests, contracts, Elementary | Tests at every layer plus observability |
| BI | Databricks AI/BI dashboard on a UC metric view | No Power BI access via school tenant; Power BI would read the same gold marts |
| Alerting | Slack | Native in Airflow, Databricks and Elementary; independent of school tenant policies |
| CI/CD | GitHub Actions, Asset Bundles | Free for public repos; code-defined deployments |

## Rejected / considered
- **Databricks Free Edition:** free, but no external locations to ADLS and restricted outbound network (checked 2026-12-14).
- **Azure Data Factory / Fabric:** better when a team prefers low-code integration and Microsoft-native BI; here code-first pipelines and dbt show more engineering depth.
- **Kubernetes:** better for many long-running custom services; this platform uses serverless only.
- **Teams alerts:** Office 365 connector webhooks retired in May 2026; Workflows depend on tenant policy.

## Consequences
Processing costs DBUs, so batch runs hourly and streaming catch-up every 15 min only during the build window. Budget alerts at 25/50/75 USD.
