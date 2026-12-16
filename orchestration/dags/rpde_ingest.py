"""Every 6 hours: claims from the "on-prem" database into raw, then raw into bronze.

1. ``claims_simulate`` writes new claims for real delays of the last hours (Segment 05).
2. ``claims_retention`` erases customers past the retention period (GDPR, Segment 14).
3. ``claims_extract`` lands the new CDC change rows in raw (high-water mark = last file).
4. ``bronze_files`` runs the Databricks bronze job (Auto Loader + Event Hubs stream) and
   waits for it in the triggerer (deferrable), then emits the bronze asset event that
   the daily run waits for.

Bronze runs even when a claims task failed (trigger rule ``all_done``): Event Hubs keeps
train events for one day only, so a stopped claims database must not block them. The
failed claims task still sends its own Slack alert.

The other sources land on their own (Azure Function timers); bronze picks them up here.
Runs at 02, 08, 14 and 20 UTC, so one bronze load finishes right after each Berlin
service day has ended (the daily run starts at 04:00 Berlin).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from airflow.providers.databricks.operators.databricks import DatabricksRunNowOperator
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import CronTriggerTimetable, Param, TriggerRule, dag
from include.rpde.settings import (
    BRONZE,
    DATABRICKS_CONN_ID,
    DEFAULT_ARGS,
    FAILURE_TEXT,
    RAILPULSE_PYTHON,
    TASK_FAILURE_TEXT,
    slack_alert,
)


@dag(
    dag_id="rpde_ingest",
    schedule=CronTriggerTimetable("0 2,8,14,20 * * *", timezone="UTC"),
    start_date=datetime(2026, 12, 1, tzinfo=UTC),
    # Every run takes all new data (CDC high-water mark, Auto Loader checkpoints), so a
    # missed run needs no catch-up: the next one loads what it missed.
    catchup=False,
    max_active_runs=1,  # the bronze job shares checkpoints; runs never overlap
    dagrun_timeout=timedelta(hours=3),
    default_args=DEFAULT_ARGS,
    on_failure_callback=slack_alert(FAILURE_TEXT),
    params={
        "simulate_hours": Param(
            6, type="integer", minimum=1, maximum=48, description="Hours of arrivals to claim"
        )
    },
    tags=["railpulse", "ingest", "bronze"],
    doc_md=__doc__,
)
def rpde_ingest() -> None:
    """Claims to raw, then raw to bronze."""
    simulate = BashOperator(
        task_id="claims_simulate",
        bash_command=f"{RAILPULSE_PYTHON} -m railpulse.claims simulate"
        " --hours {{ params.simulate_hours }}",
        execution_timeout=timedelta(minutes=15),
        on_failure_callback=slack_alert(TASK_FAILURE_TEXT),
    )
    retention = BashOperator(
        task_id="claims_retention",
        bash_command=f"{RAILPULSE_PYTHON} -m railpulse.gdpr retention",
        execution_timeout=timedelta(minutes=15),
        on_failure_callback=slack_alert(TASK_FAILURE_TEXT),
    )
    extract = BashOperator(
        task_id="claims_extract",
        bash_command=f"{RAILPULSE_PYTHON} -m railpulse.claims extract",
        execution_timeout=timedelta(minutes=15),
        on_failure_callback=slack_alert(TASK_FAILURE_TEXT),
    )
    bronze = DatabricksRunNowOperator(
        task_id="bronze_files",
        databricks_conn_id=DATABRICKS_CONN_ID,
        job_id="{{ var.value.rpde_bronze_job_id }}",  # from AIRFLOW_VAR_RPDE_BRONZE_JOB_ID
        deferrable=True,  # waits in the triggerer, not in a worker slot
        trigger_rule=TriggerRule.ALL_DONE,
        execution_timeout=timedelta(hours=2),
        outlets=[BRONZE],
    )
    simulate >> retention >> extract >> bronze


rpde_ingest()
