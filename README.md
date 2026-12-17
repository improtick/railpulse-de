# RailPulse DE

[![ci](https://github.com/improtick/railpulse-de/actions/workflows/ci.yml/badge.svg)](https://github.com/improtick/railpulse-de/actions/workflows/ci.yml)

> **Where, when and why are trains in Germany late, and what does that cost in passenger
> compensation (Fahrgastrechte)?** A lakehouse on Azure Databricks that ingests live
> departure boards, a Kafka stream, files and a CDC database, models them into a star
> schema with dbt, and runs on Airflow with CI/CD, data quality gates and GDPR controls.

**Status (17 Dec 2026):** built and run end to end on Azure from 14 to 17 Dec 2026, then
stopped when the student credit ran out. Code, docs and CI stay; the numbers below come
from those runs. To run it again, see [How to run](#how-to-run).

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    API[DB OpenBoards API]
    STA[DB station CSV]
    DWD[DWD weather files]
    HIS[History parquet<br/>82M stop events]
    PG[(Postgres in Docker<br/>simulated claims)]
  end
  subgraph Azure
    FN[Azure Function<br/>timer, 2 min]
    EH[[Event Hubs Kafka<br/>+ Schema Registry]]
    RAW[(ADLS Gen2 raw)]
  end
  subgraph DBX["Azure Databricks · Unity Catalog · dev + prod catalogs"]
    BR[Bronze<br/>Auto Loader + Structured Streaming]
    SI[Silver<br/>dbt, 3NF, pseudonymised]
    GO[Gold<br/>star schema, SCD2, contracts]
    MV[Metric views<br/>KPIs]
  end
  AF[Airflow 3<br/>Astro + Cosmos]
  GH[GitHub Actions<br/>OIDC CI/CD]
  API & STA & DWD --> FN --> RAW
  FN -- change events --> EH --> BR
  PG -- CDC --> RAW
  HIS --> RAW
  RAW --> BR --> SI --> GO --> MV
  AF -. schedules, backfills, Slack .-> BR & SI & GO
  GH -. tests, deploys prod .-> DBX
```

## Results

Data: 91 service days of history (31 Aug to 30 Nov 2026, 81.8M stop events) plus live
days. Punctuality = arrivals under 6 minutes late ÷ final arrivals. Details:
[docs/analyses.md](docs/analyses.md).

| Question | Answer |
| --- | --- |
| Where? | Severe delays (60+ min) are spread out: the top 20 stations cause only 25 % of them. 12 stations stayed under 80 % punctuality on **all 91 days** (Bielefeld Hbf 52.8 %, Fulda 53.6 %, München Hbf 56.7 %, Düsseldorf Hbf 61.7 %) |
| Where is delay created? | At a few places: Emmerich-Elten (+5.3 min per train, border crossing), Bielefeld Hbf (+3.0), Fulda (+2.7) |
| When? | Fernverkehr punctuality 44.1 % to 55.9 % per week, Regionalverkehr 78.1 % to 82.4 %. One clear incident: Stuttgart S-Bahn trunk line, 3 Nov 2026, 14:40 to 23:16 |
| Why? | Weather adds to it: punctuality 84.3 % in dry hours, 78.2 % in heavy rain, 81.7 % in frost (correlation, not cause) |
| What does it cost? | Simulated claims for real delays: 88 claims and 2,332.73 EUR open exposure on 15 Dec (25 % of the ticket from 60 min, 50 % from 120 min) |

**For the operations manager:** fix lines and corridors, not single stations; the chronic
stations and the delay-creating segments above are the shortlist.

### Engineering results

| Area | Result |
| --- | --- |
| Batch + files | First bronze load: 44.9M rows from 9 sources, 0 quarantined; reconciliation per 2-minute slot |
| Performance | Incremental MERGE fix: 125.8 s → 5.5 s, 15,900x fewer rows rewritten; liquid clustering 7.4x less data read; broadcast join 2.5x faster ([docs/performance.md](docs/performance.md)) |
| Data quality | 184 dbt nodes per build, PASS=181 WARN=3 ERROR=0 in dev and prod; the 3 warnings are known source quirks; Elementary history and alerts |
| Backfill | Re-running a service day rewrote 14,988 rows to the same 14,988 keys: idempotent |
| CI/CD | 5 required checks per pull request (about 6 min), incl. a full dbt build on a sample day; prod deploy on merge, 17 to 19 min |
| GDPR | Erasure of one customer removed them from gold, snapshot, silver and bronze, purged and vacuumed; rebuild still ERROR=0 |
| Tests | 77 Python tests (incl. Spark, Postgres), 9 dbt unit tests, DAG integrity tests |

## Data quality and governance
- Tests on every layer, contracts on gold, source freshness, a quarantine for bad rows,
  quality gates in Airflow, Elementary for history and alerts.
- Personal data (simulated): salted hashes from silver on; column masks and a row filter
  show it only to one group; right to erasure and retention in code
  ([docs/governance.md](docs/governance.md): record of processing, TOMs, Löschkonzept).

## Limits and caveats
- Live data covers only a few days; seasonal effects (winter) are missing.
- Weather and delay correlate; time of day and traffic also differ, so it is not a cause.
- Station punctuality counts every stop, so Fernverkehr looks worse than DB's official figure.
- 0.54 % of stop events have a station number missing from the station file; they count in
  totals, not in station rows.
- Claims are simulated from real delays; the EUR figures show the method, not DB's costs.
- The AI/BI dashboard was planned on the metric views but not built before the credit ran
  out; the metric views and analyses hold the same KPIs.
- Region Southeast Asia (student subscription policy); production would use Germany West
  Central ([ADR-0002](docs/adr/0002-region.md)).

## Costs
About **84 USD** of the 100 USD student credit from 14 to 17 Dec 2026: Azure Databricks
77 USD, storage 2 USD, NAT gateway 2 USD, the rest under 1 USD each. About half of the
Databricks cost came from one classic all-purpose cluster used for a performance lab;
serverless jobs and the 2X-Small warehouse (5 min auto-stop) cost little. Per run (from
the job durations): bronze batch about 7 min and dbt build about 11 min on serverless.
Cost per run was planned from `ops.pipeline_runs.run_id` joined to `system.billing.usage`;
it was not measured before the shutdown. Lesson: never leave a classic cluster running on
a credit budget.

## Tech stack
Azure (Functions, Event Hubs, ADLS Gen2, Key Vault) · Terraform · Azure Databricks
(Unity Catalog, Auto Loader, Structured Streaming, Delta, serverless SQL) · dbt Core +
dbt-databricks · Elementary · Airflow 3 (Astro Runtime, Cosmos) · Databricks Asset Bundles
· GitHub Actions (OIDC) · Postgres · Python 3.12 (uv, ruff, mypy, pytest) · Slack.

## Repository map
| Path | What |
| --- | --- |
| `src/railpulse/` | Python package: sources, ingestion, claims CDC, bronze loader, streaming, GDPR |
| `function_app/` | Azure Function (timer ingestion) |
| `pipelines/`, `resources/`, `databricks.yml` | Databricks jobs as an Asset Bundle |
| `transform/` | dbt project: staging, silver, gold, metric views, analyses, snapshots |
| `orchestration/` | Airflow DAGs (ingest, daily, quality) and DAG tests |
| `infra/` | Terraform: Azure stack and Unity Catalog stack |
| `docker/claims/` | The "on-prem" claims Postgres with CDC triggers |
| `docs/` | Requirements, sources, data model, ADRs 0001 to 0014, runbooks |

## How to run
Needs an Azure subscription, Databricks Premium, a Mac or Linux with uv, Docker, Terraform,
the Databricks CLI and the Astro CLI. Copy `.env.example` to `.env` and fill it, then:
`make setup` → `make infra-bootstrap infra-init infra-apply` → `make function-deploy` →
`make bundle-deploy` → `make claims-up` → `make airflow-start`. In GitHub, delete the
repository variable `DATA_CHECKS` to switch the data checks and CD back on.
`make help` lists every command; [docs/cicd.md](docs/cicd.md) and
[docs/orchestration.md](docs/orchestration.md) are the runbooks.

## What I learned
- Design the grain and the keys first; the star schema, SCD2 and backfills follow from them.
- An incremental model can be correct and still rewrite the whole table; measure rows
  rewritten, not just runtime.
- Idempotency is a design rule for every hop (file paths, checkpoints, MERGE, txn ids),
  not a feature of one tool.
- Verify a platform feature in the warehouse, not in the config: a mask config that parses
  can still do nothing.
- Cost is an engineering metric: one idle cluster cost more than all pipelines together.

## Kurzfassung (Deutsch)
RailPulse DE analysiert Verspätungen der Deutschen Bahn und die Kosten der
Fahrgastrechte. Live-Abfahrtstafeln, ein Kafka-Stream, Dateien und eine CDC-Datenbank
werden in Azure Databricks geladen, mit dbt in ein Sternschema modelliert und mit Airflow,
CI/CD, Datenqualitätsprüfungen und DSGVO-Maßnahmen (Pseudonymisierung, Maskierung,
Recht auf Löschung, Löschkonzept) betrieben. Ergebnis: Verspätungen sind breit verteilt;
12 Bahnhöfe lagen an allen 91 Tagen unter 80 % Pünktlichkeit, und Regen senkt die
Pünktlichkeit von 84,3 % auf 78,2 %.

## Data and licence
Code: see [LICENSE](LICENSE). **Data:** DB InfraGO AG, OpenBoards API (only aggregated
results are published); DB station data and the piebro/deutsche-bahn-data history,
CC BY 4.0. Data was transformed. Not affiliated with or endorsed by Deutsche Bahn.
Weather: Deutscher Wetterdienst (DWD), open data.
