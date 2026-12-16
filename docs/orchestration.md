# Orchestration: DAGs and runbook

Local Airflow 3 (Astro CLI, Docker) in `orchestration/`. Decisions: [ADR-0012](adr/0012-orchestration.md).

```mermaid
flowchart LR
  subgraph ingest["rpde_ingest · 02/08/14/20 UTC"]
    S[claims_simulate] --> RT[claims_retention<br/>GDPR, 3 years] --> E[claims_extract] --> B[bronze_files<br/>Databricks job, deferrable]
  end
  subgraph daily["rpde_daily · 04:00 Berlin, one service day"]
    R[bronze_ready<br/>sensor, reschedule] --> D[dbt: one task per model<br/>Cosmos, pool databricks_sql] --> P[publish_gold]
  end
  subgraph quality["rpde_quality · on gold"]
    Q[service_day] --> C["count_rows × 5<br/>(mapped)"] --> G[record_and_gate] --> EA[elementary_alerts]
  end
  B -- "asset bronze" --> R
  P -- "asset gold + service_day" --> Q
  G --> SL[(Slack)]
  EA --> SL
```

| DAG | Schedule | Writes | Alerts |
| --- | --- | --- | --- |
| `rpde_ingest` | 02, 08, 14, 20 UTC | raw claims, bronze; asset `bronze` | task failure, DAG failure |
| `rpde_daily` | 04:00 Europe/Berlin, interval = service day | silver, gold; asset `gold` | DAG failure, 3-hour deadline |
| `rpde_quality` | each `gold` event | `ops.pipeline_runs` (`gold_check`) | summary per run, gate failure, Elementary test alerts |

## Runbook

| Situation | Do this |
| --- | --- |
| Start or stop Airflow | `make airflow-start` / `make airflow-stop`; UI at http://localhost:8080 |
| Changed a DAG file | Nothing: Airflow re-parses `dags/` within a minute |
| Changed dbt models or railpulse code | `make airflow-restart` (rebuilds the image) |
| Slack: SAS or token expired (403 from storage, 401/403 from Databricks) | Renew the token if needed, then `make airflow-env` and `make airflow-restart` |
| `claims_retention` failed | Read the task log: a customer id it could not erase. Fix, then clear the task (GDPR: [governance.md](governance.md)) |
| `claims_*` failed | `make claims-up`, then clear the failed task in the UI (Grid → task → Clear) |
| A dbt model failed | Fix it, `make airflow-restart`, then clear that task: its downstream tasks run after it |
| Rebuild past service days | `make airflow-backfill FROM=2026-12-10 TO=2026-12-12` (runs one day at a time). Only days that reached bronze can be rebuilt; a day the stream missed stays empty and the gate marks it red |
| Re-run a finished `rpde_daily` run from the UI (Clear) | First `docker exec "$(docker ps -qf name=scheduler)" python -m include.rpde.backfill_prep rpde_daily`, then Clear (Airflow 3.3.2 deadline bug, ADR-0012) |
| Backfill refused: "Another backfill is running" | A failed attempt left an empty backfill; `make airflow-backfill` cancels it in its prep step, so just run it again |
| `rpde_daily` waits at `bronze_ready` | No bronze load since the service day ended: trigger `rpde_ingest` |
| Deadline alert | The run is still going or stuck: open it, look at the running or failed task |
| Laptop was off | Nothing: the next runs load everything new; the stream job ran on its own daily schedule |
