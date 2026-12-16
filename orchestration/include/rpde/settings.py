"""Settings shared by the RailPulse DAGs: environment, paths, assets, alerts, defaults.

Values that differ per machine or contain secrets come from orchestration/.env (written by
``make airflow-env``); nothing secret is in this file.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from airflow.providers.slack.notifications.slack_webhook import SlackWebhookNotifier
from airflow.sdk import Asset

RPDE_ENV = os.environ.get("RPDE_ENV", "dev")
CATALOG = f"rpde_{RPDE_ENV}"
BERLIN = "Europe/Berlin"  # service days (Betriebstage) are Berlin calendar days

DATABRICKS_CONN_ID = "databricks_default"
SLACK_CONN_ID = "slack_alerts"
# Every task that queries the SQL warehouse takes a slot: the 2X-Small warehouse stays
# responsive and a backfill cannot flood it (slots set in airflow_settings.yaml).
DATABRICKS_POOL = "databricks_sql"

AIRFLOW_HOME = Path(os.environ.get("AIRFLOW_HOME", "/usr/local/airflow"))
# dbt and railpulse run from their own virtualenvs (see Dockerfile), called as programs.
RAILPULSE_PYTHON = AIRFLOW_HOME / "railpulse_venv" / "bin" / "python"
DBT_EXECUTABLE = AIRFLOW_HOME / "dbt_venv" / "bin" / "dbt"
EDR_EXECUTABLE = AIRFLOW_HOME / "dbt_venv" / "bin" / "edr"
DBT_PROJECT = AIRFLOW_HOME / "dbt_project"
DBT_PROFILES_DIR = AIRFLOW_HOME / "include" / "dbt"

# Data-aware scheduling: a task that finishes writing a layer emits its asset event.
BRONZE = Asset(name=f"{CATALOG}.bronze", uri=f"rpde://{CATALOG}/bronze")
GOLD = Asset(name=f"{CATALOG}.gold", uri=f"rpde://{CATALOG}/gold")

# The Berlin service day of a run: its data interval starts at 04:00 Berlin on that day.
SERVICE_DAY = "{{ data_interval_start.in_timezone('Europe/Berlin').strftime('%Y-%m-%d') }}"


def slack_alert(text: str) -> SlackWebhookNotifier:
    """A Slack message through the incoming webhook; ``text`` is a Jinja template."""
    return SlackWebhookNotifier(slack_webhook_conn_id=SLACK_CONN_ID, text=text)


FAILURE_TEXT = (
    ":red_circle: *{{ dag.dag_id }}* failed ({{ dag_run.run_type }} run {{ ds }}). "
    "Reason: {{ reason }}. Open Airflow: http://localhost:8080/dags/{{ dag.dag_id }}"
)
TASK_FAILURE_TEXT = (
    ":warning: *{{ dag.dag_id }}.{{ ti.task_id }}* failed after {{ ti.try_number }} tries "
    "({{ ds }}). Log: http://localhost:8080/dags/{{ dag.dag_id }}"
)

# Retries back off exponentially (2 min, 4 min, 8 min ...): Databricks and the Azure APIs
# mostly fail on short outages, and every task is idempotent, so a retry is safe.
DEFAULT_ARGS: dict[str, Any] = {
    "owner": "data-engineering",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": 2.0,
    "max_retry_delay": timedelta(minutes=20),
}
