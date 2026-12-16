"""After every gold update: row checks per fact table, run metadata, Slack summary.

Scheduled on the gold asset, so it runs when rpde_daily has published a service day
(also for backfill days), never on a clock.

1. ``count_rows`` is mapped: one task per fact table, run in parallel within the
   Databricks pool, each counting that table's rows for the service day.
2. ``record_and_gate`` writes one row per table into ``ops.pipeline_runs`` (the same
   run-metadata table the bronze job uses), posts the summary to Slack, and fails the run
   if a required table has no rows for the day.
3. ``elementary_alerts`` sends Elementary's Slack alerts for failed or warning dbt tests,
   also when the gate failed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import closing
from datetime import timedelta
from typing import Any

import pendulum
from airflow.providers.databricks.hooks.databricks_sql import DatabricksSqlHook
from airflow.providers.slack.hooks.slack_webhook import SlackWebhookHook
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import Asset, TriggerRule, dag, task
from airflow.sdk.exceptions import AirflowFailException
from include.rpde.quality import GOLD_CHECKS, count_sql, evaluate
from include.rpde.settings import (
    CATALOG,
    DATABRICKS_CONN_ID,
    DATABRICKS_POOL,
    DBT_PROFILES_DIR,
    DBT_PROJECT,
    DEFAULT_ARGS,
    EDR_EXECUTABLE,
    FAILURE_TEXT,
    GOLD,
    RPDE_ENV,
    SLACK_CONN_ID,
    slack_alert,
)

INSERT_RUN = f"""
INSERT INTO {CATALOG}.ops.pipeline_runs
  (run_id, task, source, target_table, status, rows_in, rows_good, started_ts, finished_ts)
VALUES (:run_id, 'gold_check', :source, :target_table, :status, :rows, :rows,
        current_timestamp(), current_timestamp())
"""  # noqa: S608 - only the catalog name (from code) is formatted in


@dag(
    dag_id="rpde_quality",
    schedule=[GOLD],
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=1),
    default_args=DEFAULT_ARGS,
    on_failure_callback=slack_alert(FAILURE_TEXT),
    tags=["railpulse", "quality", "gold"],
    doc_md=__doc__,
)
def rpde_quality() -> None:
    """Gold checks for the service day named by the triggering asset event."""

    @task
    def service_day(triggering_asset_events: Mapping[Asset, Sequence[Any]]) -> str:
        """The day rpde_daily published (newest event when several queued up)."""
        return str(triggering_asset_events[GOLD][-1].extra["service_day"])

    @task(pool=DATABRICKS_POOL, map_index_template="{{ task.op_kwargs['check']['table'] }}")
    def count_rows(check: dict[str, Any], day: str) -> dict[str, Any]:
        """Rows of one fact table for the service day."""
        gold_check = next(c for c in GOLD_CHECKS if c.table == check["table"])
        hook = DatabricksSqlHook(databricks_conn_id=DATABRICKS_CONN_ID)
        row = hook.get_first(count_sql(CATALOG, gold_check, day))
        return {**check, "rows": int(row[0]) if row else 0}

    @task
    def record_and_gate(results: list[dict[str, Any]], day: str, run_id: str) -> None:
        """Run metadata, Slack summary, then fail if a required table is empty."""
        lines, failures = evaluate(list(results))
        hook = DatabricksSqlHook(databricks_conn_id=DATABRICKS_CONN_ID)
        with closing(hook.get_conn()) as conn, closing(conn.cursor()) as cur:
            for r in results:
                cur.execute(
                    INSERT_RUN,
                    {
                        "run_id": run_id,
                        "source": day,
                        "target_table": f"{CATALOG}.gold.{r['table']}",
                        "status": "failed" if r["table"] in failures else "succeeded",
                        "rows": int(r["rows"]),
                    },
                )
        icon = ":large_green_circle:" if not failures else ":red_circle:"
        text = f"{icon} *Gold for {day}* ({RPDE_ENV})\n" + "\n".join(lines)
        SlackWebhookHook(slack_webhook_conn_id=SLACK_CONN_ID).send_text(text)
        if failures:
            raise AirflowFailException(f"No rows for {day} in: {', '.join(failures)}")

    elementary_alerts = BashOperator(
        task_id="elementary_alerts",
        bash_command=(
            f"{EDR_EXECUTABLE} monitor --project-dir {DBT_PROJECT}"
            f" --profiles-dir {DBT_PROFILES_DIR} --profile-target {RPDE_ENV}"
            ' --slack-webhook "$SLACK_WEBHOOK_URL" --days-back 1'
        ),
        cwd="/tmp",  # noqa: S108 - edr writes its run files to the working directory
        trigger_rule=TriggerRule.ALL_DONE,
        execution_timeout=timedelta(minutes=20),
    )

    day = service_day()
    counts = count_rows.partial(day=day).expand(
        check=[{"table": c.table, "required": c.required} for c in GOLD_CHECKS]
    )
    record_and_gate(counts, day, run_id="{{ run_id }}") >> elementary_alerts


rpde_quality()
